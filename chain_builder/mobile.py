"""Mobile outputs use the same verified Mihomo graph as the desktop builder."""
from __future__ import annotations

from copy import deepcopy
from ipaddress import ip_address
import math
from pathlib import Path
import re

from .failover import CHECK_URL

ANDROID = "android"
IOS = "shadowrocket"
MOBILE = (ANDROID, IOS)
TARGETS = ("mihomo", "cfw", *MOBILE)
IOS_NOTE = "小火箭请用「配置」模式，逐条确认 HOP2 的「代理通过」为同号 HOP1。"


class MobileError(ValueError):
    """Safe to display. Never include raw credentials or proxy URLs."""


def target_name(value: str) -> str:
    return {"ios": IOS, "clash-meta": ANDROID, "cmfa": ANDROID}.get(value, value)


def output_targets(args) -> list[str]:
    targets = [args.target]
    for name, flag in ((ANDROID, "also_android"), (IOS, "also_ios")):
        if getattr(args, flag, False) and name not in targets:
            targets.append(name)
    return targets


def extension(target: str) -> str:
    return ".conf" if target == IOS else ".yaml"


def path_for(base: Path, target: str) -> Path:
    return base.with_name(f"{base.stem}_{target}{extension(target)}")


def mobile_profile(cfg: dict) -> dict:
    """Let Android manage its VPN, controller and local listeners."""
    mobile = deepcopy(cfg)
    for key in ("tun", "mixed-port", "port", "socks-port", "redir-port", "tproxy-port",
                "external-controller", "external-controller-pipe", "secret", "external-ui",
                "find-process-mode", "bind-address", "listeners", "interface-name", "routing-mark"):
        mobile.pop(key, None)
    mobile["allow-lan"] = False
    mobile["mode"] = "rule"
    mobile["dns"].pop("listen", None)
    mobile["rules"] = [rule for rule in mobile["rules"] if not rule.upper().startswith("PROCESS-")]
    for node in mobile["proxies"]:
        node.pop("interface-name", None)
        node.pop("routing-mark", None)
    return mobile


def _field(value) -> str:
    # Shadowrocket uses comma-delimited records. Never truncate a password or
    # let subscription input inject another option, proxy, section or rule.
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        raise MobileError("小火箭节点字段缺失或类型不支持，请检查协议及凭证。")
    text = str(value)
    if not text or text.strip() != text or re.search(r"[,\x00-\x1f\x7f\u0085\u2028\u2029]", text):
        raise MobileError("小火箭字段含逗号、控制字符或首尾空格，请更换节点或凭证。")
    return text


def _proxy(node: dict) -> str:
    kind = node["type"].lower()
    if kind not in {"ss", "trojan", "anytls", "vmess", "vless", "socks5", "http", "hysteria2", "tuic"}:
        raise MobileError("小火箭暂不支持此节点协议，请换用兼容节点。")
    network = node.get("network") or "tcp"
    smux = node.get("smux") or {}
    if (network not in {"tcp", "ws"} or node.get("plugin") or node.get("reality-opts")
            or node.get("ports") or node.get("ech-opts") or not isinstance(smux, dict) or smux.get("enabled")
            or node.get("shadow-tls") or node.get("certificate") or node.get("private-key")
            or (network == "ws" and kind not in {"vmess", "vless", "trojan"})):
        raise MobileError("小火箭暂不支持此传输层、插件或额外认证参数，请更换节点。")
    host = _field(node.get("server"))
    if ":" in host:
        try:
            host = "[" + str(ip_address(host.strip("[]"))) + "]"
        except ValueError:
            raise MobileError("小火箭节点地址无效。") from None
    port = _field(node.get("port"))
    if not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise MobileError("小火箭节点端口无效。")
    fields = [kind, host, port]

    def add(key, value):
        fields.append(key + "=" + _field(value))

    if kind in {"socks5", "http"}:
        if node.get("tls"):
            fields[0] = "socks5-tls" if kind == "socks5" else "https"
        if node.get("username") or node.get("password"):
            fields += [_field(node.get("username")), _field(node.get("password"))]
    elif kind == "ss":
        add("method", node.get("cipher"))
        add("password", node.get("password"))
    elif kind in {"vmess", "vless"}:
        add("password", node.get("uuid"))
        add("tls", "true" if node.get("tls") else "false")
        if kind == "vmess":
            add("alterId", node.get("alterId", 0))
            add("method", node.get("cipher", "auto"))
        elif node.get("flow"):
            add("flow", node["flow"])
    elif kind == "hysteria2":
        add("auth", node.get("password"))
        if node.get("obfs"):
            if node["obfs"] != "salamander":
                raise MobileError("小火箭不支持此 Hysteria2 混淆方式。")
            add("obfsParam", node.get("obfs-password"))
        add("udp", 1)
    else:
        add("password", node.get("password"))
        if kind == "tuic":
            add("user", node.get("uuid"))
            add("udp", 1)
    if network == "ws":
        ws = node.get("ws-opts") or {}
        if not isinstance(ws, dict):
            raise MobileError("小火箭 WebSocket 设置无效。")
        headers = ws.get("headers") or {}
        if (not isinstance(headers, dict) or any(str(k).lower() != "host" for k in headers)
                or ws.get("max-early-data") or ws.get("early-data-header-name")):
            raise MobileError("小火箭不支持此 WebSocket 附加参数。")
        add("obfs", "websocket")
        add("obfs-uri", ws.get("path", "/"))
        if headers:
            add("obfs-host", next(iter(headers.values())))
    if node.get("sni") or node.get("servername"):
        add("peer", node.get("sni") or node["servername"])
    if node.get("skip-cert-verify") is True:
        add("allowInsecure", 1)
    if node.get("alpn"):
        values = node["alpn"]
        add("alpn", "/".join(_field(v) for v in values) if isinstance(values, list) else values)
    return ",".join(fields)


def _group(name: str, members: list[str], policy: dict) -> str:
    if len(members) == 1:
        return f"{name} = select,{members[0]}"
    kind = policy["type"]
    if kind not in {"url-test", "fallback"}:
        raise MobileError("小火箭不支持该自动切换策略。")
    opts = [f"interval={policy['interval']}", f"timeout={math.ceil(policy.get('timeout', 5000)/1000)}",
            "url=" + CHECK_URL]
    if kind == "url-test":
        opts.append("tolerance=" + str(policy.get("tolerance", 100)))
    return name + " = " + ",".join([kind, *members, *opts])


# Offline additions to the explicit rules already in config/packs. These are
# intentionally not represented as a complete copy of Mihomo's geosite.dat.
_DOMAINS = {
    "anthropic": ("anthropic.com", "claude.ai", "claude.com"),
    "openai": ("openai.com", "chatgpt.com", "oaistatic.com", "oaiusercontent.com"),
    "google": ("google.com", "google.cn", "google.com.hk", "google.co.jp", "google.co.uk",
               "googleapis.com", "googleusercontent.com", "gstatic.com", "google.dev"),
    "youtube": ("youtube.com", "youtu.be", "googlevideo.com", "ytimg.com"),
    "apple-cn": ("apple.com.cn", "icloud.com.cn"),
    "cn": ("cn", "中国"),
}


def _rules(cfg: dict):
    for rule in cfg["rules"]:
        if re.search(r"[\x00-\x1f\x7f\u0085\u2028\u2029]", rule):
            raise MobileError("小火箭规则包含无效字符。")
        parts = [p.strip() for p in rule.split(",")]
        kind = parts[0].upper()
        fields = parts[:-1] if parts[-1] == "no-resolve" else parts
        if len(fields) != (2 if kind == "MATCH" else 3) or not all(fields):
            raise MobileError("小火箭规则参数不完整或包含不支持的选项。")
        action = fields[-1]
        if action not in {"HOP1", "CHAIN", "REJECT", "DIRECT"}:
            raise MobileError("小火箭规则引用了不支持的策略。")
        if kind == "MATCH":
            yield "FINAL," + action
        elif kind == "GEOSITE":
            tag = parts[1].lower()
            if tag not in _DOMAINS:
                raise MobileError("小火箭无法离线转换此 GEOSITE，请使用域名规则。")
            for domain in _DOMAINS[tag]:
                yield f"DOMAIN-SUFFIX,{domain},{action}"
        elif kind == "GEOIP" and parts[1].upper() in {"PRIVATE", "GOOGLE"}:
            # PRIVATE already has explicit CIDRs in the pack. GOOGLE is not a
            # country code. Explicit Google DNS and domain rules remain in place.
            continue
        elif kind in {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "IP-CIDR", "IP-CIDR6", "GEOIP"}:
            if kind == "GEOIP" and not re.fullmatch("[A-Za-z]{2}", parts[1]):
                raise MobileError("小火箭仅支持国家或地区代码 GEOIP 规则。")
            yield ",".join(parts)
        else:
            raise MobileError("小火箭无法转换此自定义规则类型，请检查附加规则。")


def shadowrocket(cfg: dict) -> str:
    """Render a self-contained .conf, one SOCKS5 adapter per first hop."""
    nodes = {p["name"]: p for p in cfg["proxies"]}
    groups = {g["name"]: g for g in cfg["proxy-groups"]}
    chain = groups["CHAIN"]
    if "HOP1-AUTO" in groups:
        chain = groups["HOP1-AUTO"]
        exits = [nodes[groups["CHAIN"]["proxies"][0]]] * len(chain["proxies"])
        names = chain["proxies"]
    else:
        exits = [nodes[n] for n in chain["proxies"] if n != "REJECT"]
        names = [node["dialer-proxy"] for node in exits]
    if not names or len(set(names)) != len(names):
        raise MobileError("小火箭中转线路为空或重复。")
    first, last, proxies = [], [], []
    for i, (name, exit_node) in enumerate(zip(names, exits), 1):
        a, b = f"HOP1-{i:02}", f"HOP2-{i:02}"
        first.append(a)
        last.append(b)
        try:
            proxies += [f"{a} = {_proxy(nodes[name])}", f"{b} = {_proxy(exit_node)},chain={a}"]
        except MobileError as e:
            raise MobileError(f"小火箭第 {i} 条线路：{e}") from None

    rules = list(dict.fromkeys(_rules(cfg)))
    general = ["[General]", "bypass-system = false", "ipv6 = " + str(bool(cfg.get("ipv6"))).lower(),
               "prefer-ipv6 = false", "ipv6-only-if-no-ipv4-dns = false",
               "close-if-proxy-chain-missing = true", "udp-policy-not-supported-behaviour = REJECT",
               "dns-server = https://223.5.5.5/dns-query", "block-quic = all-proxy"]
    lines = ["# Clash Chain Builder | Shadowrocket", "# " + IOS_NOTE,
             "# 若客户端未识别 chain，请手动设置代理通过。用 CONNECT 和浏览器核对实际出口。",
             "# 仅使用显式域名和 IP 规则，未包含完整 GeoSite 库。配置含明文凭证，请勿分享。",
             *general, "", "[Proxy]", *proxies,
             "", "[Proxy Group]", _group("HOP1", first, chain), _group("CHAIN", last, chain),
             "", "[Rule]", *rules]
    content = "\n".join(lines) + "\n"
    check_conf(content, generated=True)
    return content


def check_conf(content: str, *, generated: bool = False) -> None:
    """Basic file checks, not a substitute for the iOS app's native parser."""
    sections = {}
    section = None
    for raw in content.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";", "//")):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            sections.setdefault(section, [])
        elif not section:
            raise MobileError("小火箭配置缺少段标题。")
        else:
            sections[section].append(line)
    rules = sections.get("rule", [])
    if not sections.get("general") or not rules or not rules[-1].upper().startswith("FINAL,"):
        raise MobileError("小火箭配置需要 [General]、[Rule] 和结尾的 FINAL 规则。")
    if not generated:
        return
    def records(name):
        values = {}
        for row in sections.get(name, []):
            key, sep, value = row.partition("=")
            if not sep or not key.strip() or not value.strip() or key.strip() in values:
                raise MobileError("小火箭节点或分组定义有误。")
            values[key.strip()] = value.strip()
        return values

    proxies = records("proxy")
    groups = records("proxy group")

    def members(group):
        return [s.strip() for s in groups.get(group, "").split(",")[1:] if "=" not in s]

    routes = members("CHAIN")
    if not routes or len(routes) * 2 != len(proxies) or len(members("HOP1")) != len(routes):
        raise MobileError("小火箭链路数量错误。")
    fixed = None
    for i, (relay, route) in enumerate(zip(members("HOP1"), routes), 1):
        first = f"HOP1-{i:02}"
        endpoint, sep, through = proxies.get(route, "").rpartition(",chain=")
        if (route != f"HOP2-{i:02}" or relay != first or first not in proxies or not sep
                or not endpoint.startswith("socks5,") or through != first):
            raise MobileError("小火箭代理链映射不完整。")
        if fixed is not None and endpoint != fixed:
            raise MobileError("小火箭各条线路必须使用同一 SOCKS5 落地。")
        fixed = endpoint
