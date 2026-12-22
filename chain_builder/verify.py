"""Verify chain by temporarily running mihomo and curling IP check sites."""
from __future__ import annotations

from ipaddress import IPv4Address
from typing import Callable
import re

import requests
from rich.console import Console

from .builder import build_chain_config, dump_yaml
from .hop2 import Hop2Creds, swap_user_pass
from .mihomo import MihomoTemp
from .plugins.registry import get_plugin
from .ruleset import merge_preset

console = Console()

class ExitUnavailable(RuntimeError):
    """No response from IP checks. A mismatched IP or a failed safety check is different."""


IP_CHECK_URLS = [
    "https://api.ipify.org",
    "https://ifconfig.me/ip",
    "https://icanhazip.com",
    "https://ipv4.ping0.cc",
]


def _fetch_ip_via_proxy(proxy_url: str, timeout: float = 20.0) -> str | None:
    proxies = {"http": proxy_url, "https": proxy_url}
    for url in IP_CHECK_URLS:
        try:
            r = requests.get(url, proxies=proxies, timeout=timeout, allow_redirects=False)
            if r.status_code == 200:
                return str(IPv4Address(r.text.strip()))
        except (requests.RequestException, ValueError):
            continue
    return None


def _verify_broken_hop2_is_closed(
    hop1: dict, hop2: Hop2Creds, *, target: str = "mihomo", binary: str | None = None,
    disable_ipv6: bool = True,
) -> None:
    """Inject an unreachable hop2 and ensure CHAIN never falls back to an IP."""
    broken = Hop2Creds(
        server="127.0.0.1",
        port=1,
        username=hop2.username,
        password=hop2.password,
    )
    cfg = build_chain_config(
        hop1,
        broken,
        plugins=[get_plugin("full")],
        match_default="chain",
        target=target, disable_ipv6=disable_ipv6,
    )
    with _temp_core(cfg, binary) as m:
        try:
            response = requests.get(
                IP_CHECK_URLS[0],
                proxies={"http": m.proxy_url, "https": m.proxy_url},
                timeout=5,
            )
        except requests.exceptions.RequestException:
            return
        leaked_ip = re.search(
            r"(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}"
            r"(?:25[0-5]|2[0-4]\d|[01]?\d\d?)",
            response.text,
        )
        detail = leaked_ip.group(0) if leaked_ip else f"HTTP {response.status_code}"
        raise RuntimeError(f"第二跳故障时仍可访问公网，检测到旁路 {detail}")


def verify_fixed_exit(
    nodes: list[dict], hop2: Hop2Creds, *, expected_ip: str | None = None,
    progress: Callable[[str], None] | None = None,
    disable_ipv6: bool = True,
    target: str = "mihomo", binary: str | None = None,
) -> tuple[Hop2Creds, str]:
    """Force each complete path in a private core so fallback cannot hide a bad route."""
    if not nodes:
        raise ValueError("缺少待验证的中转节点")
    if expected_ip and hop2.exit_ip_hint and expected_ip != hop2.exit_ip_hint:
        raise ValueError("--exit-ip 与第二跳凭证中的出口 IP 提示冲突")
    expected = expected_ip or hop2.exit_ip_hint
    if expected:
        expected = str(IPv4Address(expected))
    if target == "cfw" and not binary:
        from .cfw_core import find_cfw_core
        binary = find_cfw_core()
        if not binary:
            raise RuntimeError("未找到 CFW 内核，请设置 CFW_BIN 或 --cfw-core")

    for attempt, creds in enumerate((hop2, swap_user_pass(hop2))):
        cfg = build_chain_config(
            nodes[0], creds, ruleset=merge_preset("full-chain"),
            hop1_candidates=nodes, target=target, disable_ipv6=disable_ipv6,
        )
        chain = next(g for g in cfg["proxy-groups"] if g["name"] == "CHAIN")
        paths = chain["proxies"]
        if len(paths) != len(nodes):
            raise RuntimeError("待验证线路数与候选节点数不符")
        chain.clear()
        chain.update(name="CHAIN", type="select", proxies=paths)
        with _temp_core(cfg, binary) as m:
            for index, (node, path) in enumerate(zip(nodes, paths)):
                if progress:
                    progress(f"验证第 {index + 1} / {len(nodes)} 条线路的出口 IP…")
                m.select_proxy("CHAIN", path)
                actual = _fetch_ip_via_proxy(m.proxy_url, timeout=8)
                if not actual:
                    if index == 0 and attempt == 0:
                        console.print("[yellow]首条线路失败，交换账号和密码重试一次[/]")
                        break
                    raise ExitUnavailable(f"{node['name']} 无法验证出口，请移除该线路或重试")
                expected = expected or actual
                if actual != expected:
                    raise RuntimeError(f"{node['name']} 出口不一致，要求 {expected}，实测 {actual}，停止生成")
                console.print(f"[green]出口一致 {index+1}/{len(nodes)}[/] {node['name']} → {actual}")
            else:
                _verify_broken_hop2_is_closed(nodes[0], creds, target=target, binary=binary, disable_ipv6=disable_ipv6)
                return creds, expected
    raise RuntimeError("无法验证第二跳出口")


def verify_chain(
    hop1: dict,
    hop2: Hop2Creds,
    *,
    try_swap_userpass: bool = True,
    disable_ipv6: bool = True,
    target: str = "mihomo",
    binary: str | None = None,
) -> tuple[Hop2Creds, str, dict]:
    """Start temp mihomo with full-chain config, confirm exit IP.

    Returns (effective_creds, exit_ip, config_used_for_verify).
    Tries swapped user/pass once if first attempt fails.
    """
    if target == "cfw":
        from .cfw_core import find_cfw_core
        binary = find_cfw_core(binary)
        if not binary:
            raise RuntimeError("未找到 CFW 内核，请设置 CFW_BIN 或 --cfw-core")
    attempts = [hop2]
    if try_swap_userpass:
        attempts.append(swap_user_pass(hop2))

    last_err: Exception | None = None
    for i, creds in enumerate(attempts):
        label = "原始顺序" if i == 0 else "交换 user/pass 后"
        console.print(f"[cyan]验证链式出口[/]（{label}）…")
        cfg = build_chain_config(
            hop1,
            creds,
            plugins=[get_plugin("full")],
            match_default="chain",
            exit_ip=creds.exit_ip_hint,
            target=target, disable_ipv6=disable_ipv6,
        )
        try:
            with _temp_core(cfg, binary) as m:
                # Ensure CHAIN/fallback picks hop2
                exit_ip = _fetch_ip_via_proxy(m.proxy_url)
                if not exit_ip:
                    raise ExitUnavailable("无法通过链式代理获取出口 IP")
                console.print(f"[green]出口 IP:[/] {exit_ip}")
                if creds.exit_ip_hint and creds.exit_ip_hint != exit_ip:
                    console.print(
                        f"[yellow]提示:[/] 凭证中的 IP 提示为 {creds.exit_ip_hint}，"
                        f"实际出口为 {exit_ip}"
                    )
                console.print("[cyan]验证故障闭锁[/]（注入不可达第二跳）…")
                _verify_broken_hop2_is_closed(hop1, creds, target=target, binary=binary, disable_ipv6=disable_ipv6)
                console.print("[green]故障闭锁通过:[/] 第二跳不可达时无公网出口")
                # Rebuild with confirmed exit ip in hop2 name
                final_cfg = build_chain_config(
                    hop1,
                    creds,
                    plugins=[get_plugin("full")],
                    match_default="chain",
                    exit_ip=exit_ip,
                    target=target, disable_ipv6=disable_ipv6,
                )
                return creds, exit_ip, final_cfg
        except Exception as e:
            last_err = e
            console.print(f"[yellow]尝试失败:[/] {e}")

    if isinstance(last_err, ExitUnavailable):
        raise last_err
    raise RuntimeError(f"链式验证失败: {last_err}")


def _temp_core(cfg: dict, binary: str | None):
    # Verification uses only the loopback mixed port. Never take over system routes.
    cfg = {k: v for k, v in cfg.items() if k != "tun"}
    return MihomoTemp(cfg, binary=binary) if binary else MihomoTemp(cfg)


def validate_config_file(cfg: dict, *, target: str = "mihomo", binary: str | None = None) -> str:
    """Run mihomo -t and return output; raise on failure."""
    import os
    import shutil
    import subprocess
    import tempfile
    from pathlib import Path

    from .core_locator import NO_WINDOW_KW
    from .mihomo import find_mihomo

    if target == "cfw":
        from .cfw_core import find_cfw_core
        binary = find_cfw_core(binary)
    else:
        binary = binary or find_mihomo()
    if not binary:
        return f"skip: no {target} binary"

    tmp = Path(tempfile.mkdtemp(prefix="chain-test-"))
    try:
        if target == "cfw":
            from .cfw_core import copy_country_mmdb
            copy_country_mmdb(binary, tmp)
        elif os.environ.get("MIHOMO_GEODATA_DIR") or os.environ.get("APPDATA"):
            # Reuse local databases for offline validation without modifying the client.
            directory = (Path(os.environ["MIHOMO_GEODATA_DIR"]) if os.environ.get("MIHOMO_GEODATA_DIR")
                         else Path(os.environ["APPDATA"]) / "io.github.clash-verge-rev.clash-verge-rev")
            for filename in ("Country.mmdb", "geoip.dat", "geosite.dat"):
                if (directory / filename).is_file():
                    shutil.copyfile(directory / filename, tmp / filename)
        path = tmp / "config.yaml"
        path.write_text(dump_yaml(cfg), encoding="utf-8")
        r = subprocess.run(
            [binary, "-t", "-f", str(path), "-d", str(tmp)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            **NO_WINDOW_KW,
        )
        out = ((r.stdout or "") + (r.stderr or "")).strip()
        if r.returncode != 0 and "successful" not in out.lower():
            raise RuntimeError(out)
        return out.splitlines()[-1] if out else "ok"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
