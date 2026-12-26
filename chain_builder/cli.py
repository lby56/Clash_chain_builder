"""CLI entry — simple wizard by default, advanced flags available."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from . import __version__, PROJECT_ROOT, mobile
from .builder import (
    PRESET_ALIASES,
    build_chain_config,
    dump_yaml,
    is_simple_full_chain,
    resolve_rules_source,
)
from .failover import Failover, validate_candidates
from .fetch import fetch_and_parse
from .geo import lookup_country, output_filename, sanitize_output_name
from .hop2 import parse_hop2
from .ipv4_only import ipv4_candidates, ipv6_literal
from .output_files import save_output
from .plugins.registry import list_plugins
from .ruleset import load_all_packs, load_all_presets, platform_packs
from .tui import filter_proxies, measure_latencies, pick_hop1
from .subscriptions import subscription_exit
from .verify import ExitUnavailable, validate_config_file, verify_chain, verify_fixed_exit

console = Console()
DEFAULT_OUT_DIR = PROJECT_ROOT / "output"


def resolve_output_path(args: argparse.Namespace, exit_ip: str, country: str) -> Path:
    """--out (full path) > --name (basename) > IP_region[_full-chain].yaml."""
    out_dir = Path(args.out_dir) if getattr(args, "out_dir", None) else DEFAULT_OUT_DIR
    target = getattr(args, "target", "mihomo")
    if getattr(args, "out", None):
        path = Path(args.out)
        if target == mobile.IOS and path.suffix.lower() != ".conf":
            raise mobile.MobileError("小火箭输出文件请使用 .conf 扩展名。")
        if target != mobile.IOS and path.suffix.lower() == ".conf":
            raise mobile.MobileError("Clash 输出文件请使用 .yaml 或 .yml 扩展名。")
        if target == mobile.ANDROID and path.suffix.lower() not in {".yaml", ".yml"}:
            raise mobile.MobileError("Clash Meta 输出文件请使用 .yaml 或 .yml 扩展名。")
        return path
    if getattr(args, "name", None):
        if target == mobile.IOS:
            stem = re.sub(r"(?i)\.(conf|ya?ml)$", "", args.name)
            return (out_dir / sanitize_output_name(stem)).with_suffix(".conf")
        return out_dir / sanitize_output_name(args.name)
    preset = getattr(args, "preset", None)
    suffix = preset if preset in {"full-chain", "full-chain-auto"} else None
    if getattr(args, "failover", None):
        suffix = f"{suffix}_failover" if suffix else "failover"
    if getattr(args, "no_verify", False):
        suffix = f"{suffix}_unverified" if suffix else "unverified"
    if getattr(args, "target", "mihomo") == "cfw":
        suffix = f"{suffix}_cfw" if suffix else "cfw"
    path = out_dir / output_filename(exit_ip, country, suffix=suffix)
    return mobile.path_for(path, target) if target in mobile.MOBILE else path


def apply_mode_flags(args: argparse.Namespace) -> argparse.Namespace:
    """Resolve the output target and rule preset. --full-chain wins over --preset."""
    args.target = getattr(args, "target", None) or "mihomo"
    args.disable_ipv6 = getattr(args, "disable_ipv6", True)
    if getattr(args, "full_chain", False):
        args.preset = "full-chain"
    elif not getattr(args, "preset", None) and not getattr(args, "packs", None):
        args.preset = "default"
    return args


def _prompt(msg: str, default: str | None = None) -> str:
    suffix = f" [{default}]" if default else ""
    val = console.input(f"[bold]{msg}{suffix}: [/]").strip()
    if not val and default is not None:
        return default
    return val


def _load_custom_rules(path: str | None) -> list[str] | None:
    if not path:
        return None
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#")]


def _resolve_build_rules(args: argparse.Namespace):
    """Return (ruleset, plugins, label, match_default, strict)."""
    extra = _load_custom_rules(getattr(args, "rules_file", None))
    if getattr(args, "target", "mihomo") == "cfw":
        from .cfw import validate_custom_rules
        validate_custom_rules(extra or [])
    packs = getattr(args, "packs", None)
    if getattr(args, "platforms", None) is not None:
        if packs or getattr(args, "preset", None) not in {None, "default"}:
            raise ValueError("--platforms 仅用于默认分流，不能与自定义规则包或其他预设一起使用")
        packs = platform_packs(args.platforms)
    ruleset, plugins, label = resolve_rules_source(
        getattr(args, "preset", None),
        packs=packs,
        match=getattr(args, "match_default", None),
        extra_rules=extra,
    )

    # Custom rules already folded into ruleset when ruleset path is used.
    custom_for_builder = None if ruleset is not None else extra

    if ruleset is not None:
        # Split routing (DIRECT / MATCH→HOP1) is the point of config presets.
        # --unsafe-split-routing kept for legacy; --strict-full-chain forces tunnel.
        # full-chain is a first-class all-tunnel preset (no split rules).
        if getattr(args, "strict_full_chain", False) or is_simple_full_chain(ruleset):
            strict = True
            match_default = "chain"
        else:
            strict = False
            match_default = ruleset.match
        return ruleset, plugins, label, match_default, strict, custom_for_builder

    # Legacy plugins
    strict = not getattr(args, "unsafe_split_routing", False)
    if strict and args.match_default not in (None, "chain", "hop2"):
        raise ValueError(
            "严格全隧道只允许 MATCH=chain；分流请用 config 预设（如 default），"
            "或显式 --unsafe-split-routing"
        )
    if strict:
        match_default = "chain"
    else:
        plugin_names = {p.name for p in (plugins or [])}
        default_target = "chain" if "full" in plugin_names else "hop1"
        match_default = args.match_default or default_target
    return ruleset, plugins, label, match_default, strict, custom_for_builder


def _core_kwargs(args: argparse.Namespace) -> dict:
    if getattr(args, "target", "mihomo") == "cfw":
        return {"target": "cfw", "binary": getattr(args, "_cfw_binary", None) or getattr(args, "cfw_core", None)}
    return {}


def _prepare_cfw_nodes(proxies: list[dict], args: argparse.Namespace) -> list[dict]:
    from .cfw import filter_compatible_nodes
    from .cfw_core import find_cfw_core

    args._cfw_binary = find_cfw_core(getattr(args, "cfw_core", None))
    if not args._cfw_binary and not args.no_verify:
        raise ValueError("CFW 测速与验证需要 Clash Premium，请设置 CFW_BIN 或 --cfw-core；仅生成可用 --no-verify --no-latency")
    nodes, rejected = filter_compatible_nodes(filter_proxies(proxies, args.filter))
    if args._cfw_binary and nodes:
        def probe(candidate_nodes):
            return validate_config_file({"dns": {"enable": False}, "proxies": candidate_nodes,
                                         "proxy-groups": [], "rules": ["MATCH,DIRECT"]}, **_core_kwargs(args))
        try:
            probe(nodes)
        except RuntimeError:
            valid = []
            for node in nodes:
                try:
                    probe([node])
                    valid.append(node)
                except RuntimeError:
                    rejected.append(f"{node.get('name', '?')}: 参数未通过 Clash Premium 校验")
            nodes = valid
    console.print(f"[cyan]CFW 兼容候选:[/] {len(nodes)} 个；排除 {len(rejected)} 个")
    for reason in rejected[:8]:
        console.print(f"[dim]  {reason}[/]")
    if not nodes:
        raise ValueError("订阅中没有兼容的 CFW 第一跳节点，请使用支持的 SS / VMess / Trojan 等节点")
    return nodes


def _prepare_hop1(
    proxies: list[dict], args: argparse.Namespace, *, interactive: bool = False,
) -> tuple[dict, list[dict] | None]:
    disable_ipv6 = getattr(args, "disable_ipv6", True)
    if disable_ipv6:
        filtered = ipv4_candidates(proxies)
        if len(filtered) < len(proxies):
            console.print(f"[yellow]IPv6 已禁用，排除 {len(proxies)-len(filtered)} 个 IPv6 地址节点[/]")
        if not filtered:
            raise ValueError("IPv6 已禁用，没有可用的 IPv4 中转节点。")
        proxies = filtered
    extra = {"disable_ipv6": disable_ipv6}
    if getattr(args, "target", "mihomo") == "cfw":
        proxies = _prepare_cfw_nodes(proxies, args)
        extra.update(_core_kwargs(args))
        if not extra["binary"]:
            args.no_latency = True
    args.failover = None
    candidates = filter_proxies(proxies, args.filter)
    if not candidates:
        raise ValueError("过滤后没有可用的机场节点")
    names = args.hop1 or []
    if isinstance(names, str):
        names = [names]
    count = getattr(args, "hop1_count", None)
    auto = args.preset == "full-chain-auto"
    if names:
        chosen = []
        for name in names:
            matches = [p for p in candidates if p.get("name") == name]
            if len(matches) != 1:
                raise ValueError(f"筛选后找不到唯一的兼容节点: {name}")
            chosen.append(matches[0])
    elif count is not None:
        if not 1 <= count <= len(candidates):
            raise ValueError(f"--hop1-count 应为 1 到 {len(candidates)}")
        if not args.no_latency:
            console.print(f"[cyan]测速选取 {count} 条中转线路…[/]")
            try:
                delays = measure_latencies(candidates, **extra)
            except Exception:
                if not interactive:
                    raise
                delays = {}
            available = sum(delays.get(p["name"]) is not None for p in candidates)
            if available < count:
                message = f"测速成功的节点只有 {available} 个"
                if not interactive:
                    raise ValueError(f"{message}，请减少数量或重新测速")
                choice = _prompt(f"{message}。1 = 用未测通的节点补足，2 = 取消", "2")
                if choice != "1":
                    raise SystemExit("已取消")
            candidates = sorted(
                candidates, key=lambda p: (delays.get(p["name"]) is None, delays.get(p["name"])),
            )
        chosen = candidates[:count]
    elif not auto:
        chosen = pick_hop1(candidates, skip_latency=args.no_latency, **extra)
    else:
        chosen = []

    policy = Failover(
        getattr(args, "strategy", "fallback"),
        getattr(args, "check_interval", 30),
        getattr(args, "check_timeout", 5000),
    )
    if count is not None or len(chosen) > 1:
        validate_candidates(chosen)
        args.failover = policy
        if getattr(args, "target", "mihomo") == "cfw" and policy.timeout != 5000:
            raise ValueError("CFW 不支持自定义 --check-timeout，请使用 mihomo")
        console.print(f"[green]固定落地自动切换[/] {len(chosen)} 条线路，策略 {policy.strategy}")
        return chosen[0], chosen

    if policy != Failover():
        raise ValueError("自定义切换策略或探测参数时，请用 --hop1-count 或多选节点")
    if not auto:
        return chosen[0], None
    if chosen:
        selected = chosen[0]
    elif args.no_latency:
        selected = candidates[0]
    else:
        console.print(f"[cyan]正在测试 {len(candidates)} 个第一跳候选节点…[/]")
        try:
            delays = measure_latencies(candidates, **extra)
        except Exception as exc:
            console.print(f"[yellow]测速失败，验证时先用第一个节点:[/] {exc}")
            delays = {}
        selected = min(candidates, key=lambda p: delays.get(p["name"]) or float("inf"))
    console.print(
        f"[green]自动第一跳:[/] {len(candidates)} 个候选；"
        f"用 {selected['name']} 验证第二跳，导入后由内核定期测速选择"
    )
    return selected, candidates


def _build_profile(args, hop1, hop1_candidates, hop2, *, progress=None):
    ruleset, plugins, label, match_default, strict, custom = _resolve_build_rules(args)
    console.print("[cyan]网络协议[/] " + ("仅 IPv4（规则模式拦截 IPv6）" if args.disable_ipv6 else "允许 IPv6 双栈"))

    if args.disable_ipv6 and ipv6_literal(hop2.server):
        raise ValueError("IPv6 已禁用，请选择 IPv4 落地或支持 IPv4 的网关域名。")
    if args.no_verify:
        if args.exit_ip:
            raise ValueError("--exit-ip 用于核验，使用 --no-verify 时请去掉 --exit-ip")
        effective, exit_ip = hop2, (hop2.exit_ip_hint or hop2.server)
        console.print("[yellow]已跳过出口验证，仅固定 SOCKS5 配置，未核实公网 IP[/]")
    elif args.failover or args.exit_ip or hop2.exit_ip_hint:
        effective, exit_ip = verify_fixed_exit(
            hop1_candidates or [hop1], hop2, expected_ip=args.exit_ip, progress=progress,
            disable_ipv6=args.disable_ipv6, **_core_kwargs(args)
        )
    else:
        effective, exit_ip, _ = verify_chain(hop1, hop2, disable_ipv6=args.disable_ipv6, **_core_kwargs(args))

    options = dict(
        plugins=plugins,
        ruleset=ruleset,
        match_default=match_default,
        exit_ip=exit_ip,
        custom_rules=custom,
        strict_leak_protection=strict,
        hop1_candidates=hop1_candidates,
        failover=args.failover,
        cfw_dns_port=args.cfw_dns_port,
        disable_ipv6=args.disable_ipv6,
    )

    profiles = {}
    mobile_cfg = None
    for target in mobile.output_targets(args):
        if target in mobile.MOBILE:
            if mobile_cfg is None:
                source = profiles.get("mihomo") or build_chain_config(hop1, effective, **options)
                mobile_cfg = mobile.mobile_profile(source)
            profiles[target] = mobile_cfg
        else:
            profiles[target] = build_chain_config(hop1, effective, target=target, **options)
    return profiles, effective, exit_ip, label, match_default, strict


def render_profiles(args, profiles):
    """Render and check every requested format before writing any output."""
    rendered, checks = {}, {}
    for target, cfg in profiles.items():
        rendered[target] = mobile.shadowrocket(cfg) if target == mobile.IOS else dump_yaml(cfg)
        if id(cfg) not in checks:
            kwargs = _core_kwargs(args) if target == "cfw" else {}
            msg = validate_config_file(cfg, **kwargs)
            checks[id(cfg)] = msg
            core = "CFW" if target == "cfw" else "Mihomo"
            console.print(f"[dim]{core} -t:[/] {msg}")
    if mobile.IOS in rendered:
        console.print("[yellow]小火箭 CONF 已做结构检查，内核校验仅针对转换前的 YAML。[/]")
        console.print(mobile.IOS_NOTE)
    return rendered, all(not msg.startswith("skip") for msg in checks.values())


def output_files(args, path, rendered):
    return {path if key == args.target else mobile.path_for(path, key): value
            for key, value in rendered.items()}


def write_profiles(args, path, rendered):
    saved = []
    for output, text in output_files(args, path, rendered).items():
        saved.append(save_output(output, text.encode("utf-8"), overwrite=getattr(args, "overwrite", False)))
        console.print("已写入", str(saved[-1]), markup=False)
    return saved[0]


def cmd_wizard(args: argparse.Namespace) -> None:
    if getattr(args, "target", None) is None:
        choice = _prompt("客户端：1 = Clash Verge，2 = CFW，3 = Android Clash Meta，4 = iOS 小火箭", "1")
        aliases = {str(i): target for i, target in enumerate(mobile.TARGETS, 1)}
        args.target = aliases.get(choice, mobile.target_name(choice))
        if args.target not in mobile.TARGETS:
            raise ValueError("客户端请选择 1 / 2 / 3 / 4")
    apply_mode_flags(args)
    is_full = args.preset in {"full-chain", "full-chain-auto"}
    flow = (
        "订阅 → 填第二跳 → 自动筛选第一跳 → 验证出口 → 输出配置"
        if args.preset == "full-chain-auto" else
        "订阅 → 填第二跳 → 选第一跳 → 验证出口 → 输出配置"
    )
    console.print(Panel.fit(
        "[bold]Clash 链式代理构建器[/]\n" + flow,
        title=f"chain-builder v{__version__}",
    ))
    if args.target == "cfw":
        console.print("[cyan]客户端:[/] Clash for Windows；导入后保持规则模式，relay 链路仅支持 TCP")
    elif is_full:
        console.print(
            "[cyan]模式:[/] 全链 — 全部走第二跳，不设分流；"
            "导入后使用规则模式（小火箭选择配置模式）"
        )
    else:
        console.print(
            "[dim]模式:[/] 分流  ·  全链请加 [bold]--full-chain[/]"
        )

    url = args.url or _prompt("机场订阅 URL")
    if not url:
        raise SystemExit("需要订阅 URL")

    if args.hop2_url:
        hop2 = subscription_exit(args.hop2_url, args.hop2_index)
    else:
        hop2 = parse_hop2(args.hop2 or _prompt("第二跳凭证（任意顺序: ip/host port user pass）"))
    console.print(
        f"[dim]解析结果:[/] server={hop2.server} port={hop2.port} "
        "user=*** pass=***"
        + (f" exit_hint={hop2.exit_ip_hint}" if hop2.exit_ip_hint else "")
    )

    console.print("[cyan]正在拉取订阅…[/]")
    data = fetch_and_parse(url)
    proxies = data["proxies"]
    console.print(f"共 [green]{len(proxies)}[/] 个节点")

    hop1, hop1_candidates = _prepare_hop1(proxies, args, interactive=True)

    if args.failover and not (args.no_verify or args.exit_ip or hop2.exit_ip_hint):
        args.exit_ip = _prompt("指定公网出口 IPv4（留空以第一条实测出口为准）") or None
    while True:
        try:
            profiles, effective, exit_ip, label, match_default, strict = _build_profile(
                args, hop1, hop1_candidates, hop2
            )
            break
        except ExitUnavailable:
            choice = _prompt("无法读取出口 IP。1 = 重试，2 = 跳过验证并生成，3 = 取消", "1")
            if choice == "2":
                args.no_verify = True
                args.exit_ip = None
            elif choice != "1":
                return

    country = "UNKNOWN" if args.no_verify else lookup_country(exit_ip)
    out_path = resolve_output_path(args, exit_ip, country)

    rendered, _ = render_profiles(args, profiles)
    out_path = write_profiles(args, out_path, rendered)
    rule_count = rule_size(args.target, profiles[args.target], rendered[args.target])
    chain_summary = (
        "CHAIN = 小火箭落地组，请核对每条线路的代理通过" if args.target == mobile.IOS else
        f"CHAIN = {args.strategy}，{len(hop1_candidates)} 条线路共享同一落地" if args.failover else
        "CHAIN = relay[第一跳, 第二跳]（任意一跳故障即断）" if args.target == "cfw" else
        "CHAIN = 仅第二跳（第二跳故障即断）" if is_full else
        "CHAIN = fallback[hop2, REJECT]（第二跳故障即断）"
    )
    display_exit = "未验证" if args.no_verify else f"{exit_ip} ({country})"
    console.print(Panel.fit(
        f"[green]已写入[/] {out_path}\n"
        f"hop1 = {'自动切换' if hop1_candidates is not None else hop1.get('name')}\n"
        f"hop2 = {effective.server}:{effective.port} → 出口 {display_exit}\n"
        f"规则源 = {label} | 规则数 = {rule_count}\n"
        f"{'FINAL' if args.target == mobile.IOS else 'MATCH'} → {match_default} | 严格全隧道 = {'开' if strict else '关（分流）'}\n"
        f"{chain_summary}",
        title="完成",
    ))
    if args.target in mobile.MOBILE:
        console.print("将配置传到手机，使用 Clash Meta 规则模式或小火箭配置模式。")
    elif args.target == "cfw":
        console.print("[cyan]CFW：[/]导入后保持 [bold]规则模式[/]；需要接管应用流量时在 CFW 开启系统代理 / TUN。DNS 隧道端口为 " + str(args.cfw_dns_port))
    elif is_full:
        console.print(
            "[cyan]Clash Verge：[/]保持 [bold]规则模式[/]，通过 MATCH,CHAIN 走全链，按需开启 TUN"
        )


def rule_size(target, config, text):
    return len(text.split("[Rule]\n", 1)[1].splitlines()) if target == mobile.IOS else len(config["rules"])


def cmd_build(args: argparse.Namespace) -> None:
    """Non-interactive build (for scripting)."""
    apply_mode_flags(args)
    if not args.url or not (args.hop2 or args.hop2_url):
        raise SystemExit("build 需要 --url 和 --hop2 或 --hop2-url")

    hop2 = subscription_exit(args.hop2_url, args.hop2_index) if args.hop2_url else parse_hop2(args.hop2)
    data = fetch_and_parse(args.url)
    hop1, hop1_candidates = _prepare_hop1(data["proxies"], args)

    profiles, _, exit_ip, label, _, _ = _build_profile(args, hop1, hop1_candidates, hop2)
    rendered, _ = render_profiles(args, profiles)
    count = rule_size(args.target, profiles[args.target], rendered[args.target])
    country = "UNKNOWN" if args.no_verify else lookup_country(exit_ip)
    out_path = resolve_output_path(args, exit_ip, country)
    out_path = write_profiles(args, out_path, rendered)
    console.print(
        f"Wrote {out_path}  exit={'unverified' if args.no_verify else exit_ip} ({country})  rules={label}  n={count}"
    )


def cmd_parse_hop2(args: argparse.Namespace) -> None:
    c = parse_hop2(args.hop2)
    console.print(c.as_dict())


def cmd_list_plugins(_: argparse.Namespace) -> None:
    console.print("[bold]Legacy 插件[/]")
    for p in list_plugins():
        console.print(f"  [cyan]{p.name:12}[/] {p.description}")
    console.print("\n[dim]legacy 别名:[/]", ", ".join(sorted(PRESET_ALIASES)))
    console.print("\n[dim]推荐改用[/] [cyan]python -m chain_builder presets[/]")


def cmd_list_presets(_: argparse.Namespace) -> None:
    presets = load_all_presets()
    packs = load_all_packs()

    table = Table(title="config/presets")
    table.add_column("ID", style="cyan")
    table.add_column("MATCH")
    table.add_column("compose")
    table.add_column("说明")
    for p in sorted(presets.values(), key=lambda x: x.id):
        table.add_row(p.id, p.match, ", ".join(p.compose), p.description[:48])
    console.print(table)

    table2 = Table(title="config/packs")
    table2.add_column("ID", style="cyan")
    table2.add_column("target")
    table2.add_column("pri", justify="right")
    table2.add_column("rules", justify="right")
    table2.add_column("说明")
    for p in sorted(packs.values(), key=lambda x: (-x.priority, x.id)):
        table2.add_row(
            p.id,
            p.target,
            str(p.priority),
            str(len(p.rules) + len(p.domains)),
            (p.description or "")[:40],
        )
    console.print(table2)


def cmd_find_core(args: argparse.Namespace) -> None:
    if args.target == "cfw":
        from .cfw_core import find_cfw_core
        path = find_cfw_core(args.cfw_core)
        console.print(f"CFW 内核: {path}" if path else "未找到 CFW 内核，请设置 CFW_BIN 或 --cfw-core")
        return
    from .core_locator import iter_candidates, locate_core, probe_version, searched_locations

    if args.all:
        table = Table(title="mihomo 内核候选")
        table.add_column("路径", overflow="fold")
        table.add_column("来源")
        table.add_column("版本")
        count = 0
        for cand in iter_candidates():
            table.add_row(cand.path, cand.source, probe_version(cand.path) or "[red]不可用[/]")
            count += 1
        if count:
            console.print(table)
        else:
            console.print("[red]没有找到任何候选内核[/]")
    else:
        path, source, version = locate_core()
        if path:
            console.print(f"[green]内核:[/] {path}")
            console.print(f"[green]来源:[/] {source}")
            console.print(f"[green]版本:[/] {version or '未知'}")
        else:
            console.print("[red]未找到 mihomo 内核。已尝试:[/]")
            for item in searched_locations():
                console.print(f"  - {item}")
            console.print("可设置环境变量 MIHOMO_BIN 指向内核可执行文件")


def cmd_show_ruleset(args: argparse.Namespace) -> None:
    """Preview merged rules without building a full profile."""
    apply_mode_flags(args)
    args.rules_file = getattr(args, "rules_file", None)
    # reuse resolver with a tiny namespace
    ns = argparse.Namespace(
        preset=args.preset,
        packs=args.packs,
        platforms=args.platforms,
        match_default=args.match_default,
        rules_file=args.rules_file,
        strict_full_chain=False,
        unsafe_split_routing=True,
    )
    ruleset, plugins, label, match_default, strict, _ = _resolve_build_rules(ns)
    if ruleset is None:
        console.print(f"[yellow]legacy 插件路径[/] {label} — 无 config ruleset 可预览")
        console.print(f"plugins: {[p.name for p in (plugins or [])]}")
        return

    console.print(Panel.fit(
        f"源 = {label}\n"
        f"packs = {', '.join(ruleset.pack_ids)}\n"
        f"{'FINAL' if args.target == mobile.IOS else 'MATCH'} → {match_default} ({ruleset.match_group})\n"
        f"rules = {len(ruleset.rules)} | dns_policy = {len(ruleset.dns_nameserver_policy)} | "
        f"sniffer = {len(ruleset.sniffer_force_domains)}\n"
        f"split = {ruleset.is_split_routing}",
        title="MergedRuleset",
    ))
    if args.head:
        for line in ruleset.rules[: args.head]:
            console.print(f"  {line}")
        if len(ruleset.rules) > args.head:
            console.print(f"  … 另有 {len(ruleset.rules) - args.head} 条")


def cmd_gui(args: argparse.Namespace) -> None:
    # Import Qt only when requested. Headless scripts need no GUI installation.
    try:
        from .desktop import launch
    except ModuleNotFoundError as exc:
        if exc.name and exc.name.startswith(("PySide6", "shiboken6")):
            raise RuntimeError("请在项目目录运行 uv sync --extra gui 安装图形界面") from exc
        raise
    launch(apply_mode_flags(args))


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="chain-builder",
        description="机场订阅 + SOCKS5 → Clash / Android Clash Meta / iOS Shadowrocket",
    )
    ap.add_argument("--version", action="version", version=__version__)
    ap.add_argument("--gui", action="store_true", help="打开桌面界面，用同一组参数预填设置")
    sub = ap.add_subparsers(dest="cmd")

    def add_platforms(p: argparse.ArgumentParser) -> None:
        p.add_argument("--platforms", default=None if p is ap else argparse.SUPPRESS,
                       help="默认分流的第二跳平台类别，默认 all，none 保留原分流，也可指定 social,dev 等")

    def add_common(p: argparse.ArgumentParser) -> None:
        add_platforms(p)
        p.add_argument("--target", type=mobile.target_name, choices=mobile.TARGETS,
                       default=None if p is ap else argparse.SUPPRESS,
                       help="主输出客户端（android 为 Clash Meta，shadowrocket 也可写 ios）")
        p.add_argument("--also-android", action="store_true", default=False if p is ap else argparse.SUPPRESS,
                       help="同时导出 Android Clash Meta YAML")
        p.add_argument("--also-ios", "--also-shadowrocket", action="store_true",
                       default=False if p is ap else argparse.SUPPRESS, help="同时导出 iOS 小火箭 CONF")
        p.add_argument("--cfw-core", default=None if p is ap else argparse.SUPPRESS,
                       help="Clash Premium 内核文件路径（或设置 CFW_BIN）")
        p.add_argument("--cfw-dns-port", type=int, default=10554 if p is ap else argparse.SUPPRESS,
                       help="CFW 本机 DoH 隧道端口（默认 10554）")
        p.add_argument("--url", help="机场订阅 URL")
        exits = p.add_mutually_exclusive_group()
        exits.add_argument("--hop2", help="第二跳凭证（任意顺序）")
        exits.add_argument("--hop2-url", help="返回 SOCKS5 凭证的 IP 订阅链接")
        p.add_argument("--hop2-index", type=int, help="IP 订阅中的落地序号，从 1 开始")
        selection = p.add_mutually_exclusive_group()
        selection.add_argument("--hop1", action="append", help="精确节点名，可重复指定，按输入顺序切换")
        selection.add_argument("--hop1-count", type=int, help="自动选择前 N 个中转节点，默认按延迟排序")
        p.add_argument("--strategy", choices=["fallback", "url-test"], default="fallback",
                       help="多选时按顺序故障切换（默认）或按完整链路延迟择优")
        p.add_argument("--check-interval", type=int, default=30, help="多线路探测间隔（秒，默认 30）")
        p.add_argument("--check-timeout", type=int, default=5000, help="mihomo 探测超时（毫秒，默认 5000）")
        p.add_argument("--exit-ip", "--expected-exit-ip", help="指定公网出口 IPv4，实测不一致则停止生成")
        p.add_argument("--filter", help="节点名过滤关键字，如 jp / 日本")
        p.add_argument(
            "--preset",
            default=None,
            help="config/presets 名（默认 default；自动第一跳用 full-chain-auto）",
        )
        p.add_argument(
            "--full-chain",
            action="store_true",
            help="全链模式：全部走第二跳、不设分流；YAML 不嵌入 TUN（向导流程不变）",
        )
        p.add_argument(
            "--packs",
            default=None,
            help="直接组合 pack id，逗号分隔，如 anthropic,openai,cn-direct",
        )
        p.add_argument(
            "--match-default",
            choices=["hop1", "hop2", "chain", "direct", "reject"],
            default=None,
            help="覆盖 MATCH 默认策略",
        )
        p.add_argument(
            "--strict-full-chain",
            action="store_true",
            help="强制全部 MATCH→CHAIN（忽略预设分流）",
        )
        p.add_argument(
            "--unsafe-split-routing",
            action="store_true",
            help="legacy 插件模式下允许分流（config 预设默认已分流）",
        )
        p.add_argument("--rules-file", help="额外自定义规则文件（每行一条，需含策略）")
        p.add_argument("--out", help="输出文件路径（最高优先，覆盖 --name 与默认命名）")
        p.add_argument("--name", help="输出文件名（不含目录；默认目录 ./output）")
        p.add_argument("--out-dir", help="输出目录（默认 ./output）")
        p.add_argument("--no-latency", action="store_true", help="跳过生成前的中转节点测速")
        p.add_argument("--no-verify", action="store_true", help="跳过临时内核验证")
        families = p.add_mutually_exclusive_group()
        families.add_argument("--disable-ipv6", action="store_true", dest="disable_ipv6",
                              default=True if p is ap else argparse.SUPPRESS,
                              help="全局禁用配置中的 IPv6（默认）")
        families.add_argument("--allow-ipv6", "--enable-ipv6", action="store_false",
                              dest="disable_ipv6", default=argparse.SUPPRESS, help="允许 IPv6 双栈")

    gui = sub.add_parser("gui", help="打开桌面界面（支持预填构建参数）")
    add_common(gui)
    gui.set_defaults(func=cmd_gui)

    w = sub.add_parser("wizard", help="交互向导（默认）")
    add_common(w)
    w.set_defaults(func=cmd_wizard)

    b = sub.add_parser("build", help="构建配置（可脚本化）")
    add_common(b)
    b.add_argument("--overwrite", action="store_true", help="明确允许覆盖同名配置，默认另存为带序号的文件")
    b.set_defaults(func=cmd_build)

    p = sub.add_parser("parse-hop2", help="测试第二跳凭证解析")
    p.add_argument("hop2")
    p.set_defaults(func=cmd_parse_hop2)

    p = sub.add_parser("plugins", help="列出 legacy 规则插件")
    p.set_defaults(func=cmd_list_plugins)

    p = sub.add_parser("presets", help="列出 config/ 预设与规则包")
    p.set_defaults(func=cmd_list_presets)

    p = sub.add_parser("find-core", help="定位 mihomo 内核（排查用）")
    p.add_argument("--target", choices=["mihomo", "cfw"], default=argparse.SUPPRESS)
    p.add_argument("--cfw-core", default=argparse.SUPPRESS)
    p.add_argument("--all", action="store_true", help="列出所有候选而非只取第一个可用的")
    p.set_defaults(func=cmd_find_core)

    p = sub.add_parser("show-ruleset", help="预览合并后的分流规则")
    add_platforms(p)
    p.add_argument("--preset", default="default")
    p.add_argument("--packs", default=None)
    p.add_argument("--match-default", choices=["hop1", "hop2", "chain", "direct", "reject"])
    p.add_argument("--rules-file", default=None)
    p.add_argument("--head", type=int, default=30, help="打印前 N 条规则")
    p.set_defaults(func=cmd_show_ruleset)

    ap.set_defaults(func=None)
    add_common(ap)
    return ap


def main(argv: list[str] | None = None) -> None:
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass

    ap = build_parser()
    args = ap.parse_args(argv)
    if getattr(args, "hop2_index", None) is not None and not getattr(args, "hop2_url", None):
        ap.error("--hop2-index 必须和 --hop2-url 一起使用")
    if args.gui and args.cmd not in {None, "gui"}:
        ap.error("--gui 不能与其他子命令混用")
    if args.func is None:
        args.func = cmd_gui if args.gui else cmd_wizard
    try:
        args.func(args)
    except KeyboardInterrupt:
        console.print("\n[yellow]已取消[/]")
        raise SystemExit(130)
    except Exception as e:
        console.print(f"[red]错误:[/] {e}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
