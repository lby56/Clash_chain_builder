"""Qt-free operations used by the desktop worker. Never invoke terminal prompts."""
from __future__ import annotations

from argparse import Namespace
from dataclasses import dataclass, field
from ipaddress import IPv4Address
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from . import cli, mobile
from .failover import is_standalone, validate_candidates
from .fetch import parse_subscription

Progress = Callable[[str], None]


class InputError(ValueError):
    """A message safe for display, without raw credentials or subscription data."""


@dataclass
class Export:
    path: Path
    content: str = field(repr=False)
    exit_ip: str
    verified: bool
    checked: bool
    rule_count: int
    extra_files: dict[Path, str] = field(default_factory=dict, repr=False)


def load_nodes(source: str, target: str) -> list[dict]:
    try:
        if urlsplit(source).scheme.lower() in {"http", "https"}:
            data = cli.fetch_and_parse(source)
        else:
            path = Path(source)
            if path.suffix.lower() not in {".yaml", ".yml"} or not path.is_file():
                raise InputError("请填写 HTTP(S) 订阅地址，或选择本地 YAML 文件。")
            data = parse_subscription(path.read_text(encoding="utf-8-sig"))
        nodes = data["proxies"]
        if not all(isinstance(n, dict) and isinstance(n.get("type"), str) for n in nodes):
            raise InputError("订阅的 proxies 列表中存在无效节点。")
        # A local Clash profile may also contain DIRECT, REJECT or chained exits.
        nodes = [n for n in nodes if is_standalone(n)]
        if not nodes:
            raise InputError("订阅中没有可独立使用的中转节点。")
        if target == "cfw":
            from .cfw import filter_compatible_nodes
            nodes, _ = filter_compatible_nodes(nodes)
            if not nodes:
                raise InputError("没有兼容 Clash Premium 的节点，请检查订阅或切换客户端。")
        validate_candidates(nodes)
        return nodes
    except InputError:
        raise
    except ValueError as exc:
        if str(exc).startswith("中转节点"):
            raise InputError("节点名称为空、重复或与内置策略冲突。") from None
        raise InputError("订阅格式有误，请使用包含 proxies 列表的 Clash YAML。") from None
    except Exception:
        # Network and YAML parser exceptions may contain the entire URL or secret lines.
        raise InputError("加载失败，请检查订阅地址、网络连接和 YAML 格式。") from None


def measure(args: Namespace, nodes: list[dict], report: Progress) -> dict:
    report("正在启动临时内核，测试中转延迟…")
    try:
        return cli.measure_latencies(
            nodes, disable_ipv6=args.disable_ipv6, **cli._core_kwargs(args),
            on_progress=lambda n, total: report(f"测试中转延迟  {n} / {total}"),
        )
    except Exception:
        raise InputError("测速失败，请检查客户端内核及节点协议。仍可手动选择节点。") from None


def ranked(nodes: list[dict], delays: dict) -> list[dict]:
    if not delays:
        return list(nodes)
    return sorted(nodes, key=lambda n: delays.get(n["name"]) or float("inf"))


def first_n(nodes: list[dict], delays: dict, count: int) -> list[str]:
    available = [n["name"] for n in ranked(nodes, delays) if not delays or delays.get(n["name"])]
    if count < 1 or count > len(available):
        raise InputError(f"当前可选 {len(available)} 个节点，请调整数量或筛选条件。")
    return available[:count]


def build_export(args: Namespace, nodes: list[dict], report: Progress, hop2=None) -> Export:
    """Construct and validate in memory. Only the UI thread confirms and saves."""
    if not args.hop1 and not args.hop1_count and args.preset != "full-chain-auto":
        raise InputError("请先选择中转节点。")
    if not args.hop2 and not hop2:
        raise InputError("请填写第二跳 SOCKS5 凭证。")
    try:
        hop2 = hop2 or cli.parse_hop2(args.hop2)
    except Exception:
        raise InputError("无法识别第二跳凭证，请检查地址、端口、用户名和密码。") from None
    if args.exit_ip:
        try:
            IPv4Address(args.exit_ip)
        except ValueError:
            raise InputError("指定出口应为 IPv4 地址，也可以留空。") from None
    if args.no_verify and args.exit_ip:
        raise InputError("指定出口 IP 时必须启用出口验证。")
    allowed = {".conf"} if args.target == mobile.IOS else {".yaml", ".yml"}
    if args.out and Path(args.out).suffix.lower() not in allowed:
        raise InputError(f"输出文件请使用 {mobile.extension(args.target)} 扩展名。")

    # The UI has already filtered, measured and ordered this snapshot.
    args.no_latency = True
    args.filter = None
    report("正在检查候选节点…")
    try:
        primary, candidates = cli._prepare_hop1(nodes, args)
        report("正在构建规则…" if args.no_verify else "正在验证出口 IP 和故障闭锁…")
        profiles, _, ip, _, _, _ = cli._build_profile(args, primary, candidates, hop2, progress=report)
    except cli.ExitUnavailable:
        raise
    except (ValueError, RuntimeError, KeyError) as exc:
        reason = str(exc)
        if "出口不一致" in reason or "无法验证出口" in reason:
            raise InputError(reason.splitlines()[0]) from None
        if reason.startswith(("平台分组", "--platforms", "IPv6 ", "CFW ", "未找到", "指定出口", "自定义切换", "--exit-ip", "健康检查")):
            raise InputError(reason.splitlines()[0]) from None
        raise InputError("生成失败，请检查节点、落地凭证、分流规则和内核路径。") from None
    report("正在转换并检查所选配置…")
    try:
        rendered, checked = cli.render_profiles(args, profiles)
    except mobile.MobileError as exc:
        raise InputError(str(exc)) from None
    except Exception:
        raise InputError("内核校验失败，请检查节点协议、规则和本地 Geo 数据库。") from None
    if not args.out and not args.name and not args.no_verify:
        report("正在查询出口属地…")
        country = cli.lookup_country(ip)
    else:
        country = "UNKNOWN"
    path = cli.resolve_output_path(args, ip, country).absolute()
    files = cli.output_files(args, path, rendered)
    content = files.pop(path)
    return Export(path, content, ip, not args.no_verify, checked,
                  cli.rule_size(args.target, profiles[args.target], content), files)
