"""Apply the same IPv4-only policy to exported profiles and temporary cores."""
from __future__ import annotations

from ipaddress import IPv6Address

BLOCK_IPV6 = "IP-CIDR6,::/0,REJECT,no-resolve"


def ipv6_literal(server: object) -> bool:
    try:
        IPv6Address(str(server).strip().strip("[]"))
    except ValueError:
        return False
    return True


def ipv4_candidates(nodes: list[dict]) -> list[dict]:
    return [n for n in nodes if not ipv6_literal(n.get("server"))]


def enforce_ipv4(cfg: dict, *, target: str) -> None:
    """Call after building the final proxy graph. Never edit source subscription nodes."""
    cfg["ipv6"] = False
    dns = cfg["dns"]
    dns["ipv6"] = False
    # Do not bootstrap via an unknown family of system resolvers.
    if "default-nameserver" in dns:
        dns["default-nameserver"] = [s for s in dns["default-nameserver"] if s != "system"]
    if any(ipv6_literal(node.get("server")) for node in cfg["proxies"]):
        raise ValueError("IPv6 已禁用，请改用 IPv4 或支持 IPv4 的节点和落地。")
    if target == "mihomo":
        cfg["proxies"] = [{**node, "ip-version": "ipv4"} for node in cfg["proxies"]]
    # Reject literal destinations before private DIRECT, custom and catch-all rules.
    # no-resolve keeps the guard from triggering local DNS for proxied names.
    cfg["rules"] = [BLOCK_IPV6] + [
        rule for rule in cfg["rules"] if rule.split(",", 1)[0].strip().upper() != "IP-CIDR6"
    ]
