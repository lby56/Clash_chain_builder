"""Health-check complete two-hop routes sharing one SOCKS5 exit."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass

CHECK_URL = "https://www.gstatic.com/generate_204"
RESERVED = {"GLOBAL", "CHAIN", "HOP1", "HOP1-AUTO", "DIRECT", "REJECT",
            "REJECT-DROP", "PASS", "COMPATIBLE"}


@dataclass(frozen=True)
class Failover:
    strategy: str = "fallback"
    interval: int = 30
    timeout: int = 5000

    def __post_init__(self):
        if self.strategy not in {"fallback", "url-test"}:
            raise ValueError("切换策略须为 fallback 或 url-test")
        if self.interval <= 0 or self.timeout <= 0:
            raise ValueError("健康检查间隔（秒）和超时（毫秒）必须为正数")

    def group(self, name: str, members: list[str], *, premium: bool = False) -> dict:
        group = {
            "name": name, "type": self.strategy, "proxies": members,
            "url": CHECK_URL, "interval": self.interval, "lazy": False,
        }
        if not premium:
            group.update({"timeout": self.timeout, "expected-status": 204,
                          "max-failed-times": 2})
        if self.strategy == "url-test":
            group["tolerance"] = 100
        return group


def is_standalone(node: dict) -> bool:
    return not node.get("dialer-proxy") and node.get("type", "").lower() not in {
        "", "direct", "reject", "dns", "pass", "compatible", "reject-drop",
    }


def validate_candidates(nodes: list[dict]) -> list[str]:
    names = [node.get("name") for node in nodes]
    if not names:
        raise ValueError("至少选择一个中转节点")
    if any(not isinstance(n, str) or not n.strip() or n in RESERVED for n in names):
        raise ValueError("中转节点名称为空或与内置策略冲突")
    if len(set(names)) != len(names):
        raise ValueError("中转节点名称重复")
    for node in nodes:
        if not is_standalone(node):
            raise ValueError(f"请选择独立的代理节点作为中转: {node['name']}")
    return names


def install_failover(cfg: dict, nodes: list[dict], options: Failover, *, premium: bool = False) -> dict:
    """Keep routing and DNS from the single-route builder, replace only its proxy graph.

    mihomo probes one SOCKS5 adapter per dialer. Premium needs a relay per
    dialer instead. Neither group can choose a bare first hop for CHAIN.
    """
    exit_node = cfg["proxies"][0]
    # Premium already converted the subscription nodes and built DNS exceptions.
    candidates = cfg["proxies"][1:] if premium else deepcopy(nodes)
    names = validate_candidates(candidates)
    label = exit_node["name"].removesuffix(" via hop1")
    paths = [f"{label} via {name}" for name in names]
    if set(names).intersection([exit_node["name"], *paths]):
        raise ValueError("中转节点名称与第二跳线路冲突")
    groups = [options.group("CHAIN", paths, premium=premium)]
    if not premium:
        groups.insert(0, {"name": "GLOBAL", "type": "select", "proxies": ["CHAIN"]})
    if any(rule.endswith((",HOP1", ",HOP1,no-resolve")) for rule in cfg["rules"]):
        groups.append(options.group("HOP1", names, premium=premium))
    if premium:
        groups.extend({"name": path, "type": "relay", "proxies": [name, exit_node["name"]]}
                      for path, name in zip(paths, names))
    else:
        cfg["proxies"] = [
            {**exit_node, "name": path, "dialer-proxy": name}
            for path, name in zip(paths, names)
        ] + candidates
    cfg["proxy-groups"] = groups
    return cfg
