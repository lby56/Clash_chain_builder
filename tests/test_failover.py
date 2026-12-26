"""Fixed-exit path selection, routing and verification regressions."""
from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace

import pytest
import yaml

from chain_builder import cli, tui, verify
from chain_builder.builder import build_chain_config
from chain_builder.failover import Failover
from chain_builder.hop2 import Hop2Creds
from chain_builder.ruleset import merge_preset

NODES = [
    {"name": f"relay-{n}", "type": "socks5", "server": f"relay-{n}.example.org", "port": 1080}
    for n in range(4)
]
EXIT = Hop2Creds("exit.example.org", 1080, "user", "secret")
IP = "192.0.2.5"


def _args(*flags):
    return cli.apply_mode_flags(cli.build_parser().parse_args(["build", *flags]))


@pytest.mark.parametrize("preset", ["default", "ai-minimal", "ai-strict", "full-chain", "full-chain-auto"])
@pytest.mark.parametrize("strategy", ["fallback", "url-test"])
def test_chain_only_contains_complete_routes(preset, strategy):
    cfg = build_chain_config(
        NODES[0], EXIT, ruleset=merge_preset(preset), hop1_candidates=NODES,
        failover=Failover(strategy, 20, 3200), exit_ip=IP,
    )
    groups = {g["name"]: g for g in cfg["proxy-groups"]}
    assert groups["GLOBAL"]["proxies"] == ["CHAIN"]
    chain = groups["CHAIN"]
    assert chain["type"] == strategy and not chain["lazy"]
    assert (chain["interval"], chain["timeout"], chain["expected-status"]) == (20, 3200, 204)
    assert (chain.get("tolerance") == 100) == (strategy == "url-test")
    proxies = {p["name"]: p for p in cfg["proxies"]}
    assert len(proxies) == 2 * len(NODES)
    assert len(chain["proxies"]) == len(NODES)
    for name, node in zip(chain["proxies"], NODES):
        route = proxies[name]
        assert route["type"] == "socks5" and route["dialer-proxy"] == node["name"]
        assert all(route[key] == getattr(EXIT, key) for key in ("server", "port", "username", "password"))
        assert proxies[node["name"]] == node
    if preset.startswith("full-chain"):
        assert cfg["rules"] == ["MATCH,CHAIN"] and "HOP1" not in groups
    else:
        assert cfg["rules"][-1] == "MATCH,HOP1"
        assert groups["HOP1"]["proxies"] == [n["name"] for n in NODES]
        assert groups["HOP1"]["type"] == strategy


@pytest.mark.parametrize("preset", ["default", "ai-minimal", "ai-strict"])
def test_google_ai_domain_dns_and_sniffing(preset):
    rs = merge_preset(preset)
    cn = rs.rules.index("GEOSITE,CN,DIRECT")
    for host in ("gemini.google.com", "generativelanguage.googleapis.com", "aistudio.google.com",
                 "notebooklm.google.com", "notebook.google", "aiplatform.googleapis.com",
                 "cloudaicompanion.googleapis.com", "cloudcode-pa.googleapis.com", "antigravity.google"):
        assert rs.rules.index(f"DOMAIN-SUFFIX,{host},CHAIN") < cn
        assert all("#CHAIN" in resolver for resolver in rs.dns_nameserver_policy["+." + host])
        assert "+." + host in rs.sniffer_force_domains
    assert rs.rules.index("DOMAIN-KEYWORD,-aiplatform.googleapis.com,CHAIN") < cn
    assert ("DOMAIN-SUFFIX,youtube.com,CHAIN" in rs.rules) == (preset == "default")


@pytest.mark.parametrize("preset", ["default", "ai-minimal", "ai-strict"])
def test_meta_ai_and_ping0_route_through_fixed_exit(preset):
    cfg = build_chain_config(NODES[0], EXIT, ruleset=merge_preset(preset), hop1_candidates=NODES)
    rules = cfg["rules"]
    cn = rules.index("GEOSITE,CN,DIRECT")
    core = ["meta.ai", "ai.meta.com", "auth.meta.com", "ping0.cc"]
    shared = ["www.facebook.com", "www.instagram.com", "fbcdn.net", "fbsbx.com", "cdninstagram.com"]
    for suffix in core + shared:
        rule = f"DOMAIN-SUFFIX,{suffix},CHAIN"
        key = "+." + suffix
        policy = cfg["dns"]["nameserver-policy"]
        sniff = cfg["sniffer"]["force-domain"]
        if preset == "ai-minimal" and suffix in shared:
            assert rule not in rules and key not in policy and key not in sniff
        else:
            assert rules.index(rule) < cn
            assert policy[key] and all("#CHAIN" in url for url in policy[key])
            assert key in sniff
    assert rules[-1] == "MATCH,HOP1"
    for domain in ("facebook.com", "instagram.com"):
        assert (f"DOMAIN-SUFFIX,{domain},CHAIN" in rules) == (preset == "default")


def test_ping0_is_an_ipv4_fallback_only(monkeypatch):
    calls = []

    def echo(url, **kwargs):
        calls.append(url)
        assert kwargs["proxies"]["https"] == "http://127.0.0.1:7890"
        assert not kwargs["allow_redirects"]
        return SimpleNamespace(status_code=200, text=IP + "\n" if url == "https://ipv4.ping0.cc" else "<html>")

    monkeypatch.setattr(verify.requests, "get", echo)
    assert verify._fetch_ip_via_proxy("http://127.0.0.1:7890") == IP
    assert calls == verify.IP_CHECK_URLS and calls[-1] == "https://ipv4.ping0.cc"


def test_count_ranks_only_available_candidates(monkeypatch):
    args = _args("--hop1-count", "2", "--strategy", "url-test", "--check-interval", "15")
    monkeypatch.setattr(cli, "measure_latencies", lambda _, **kw: {
        "relay-0": None, "relay-1": 200, "relay-2": 90, "relay-3": 130,
    })
    assert cli._prepare_hop1(NODES, args) == (NODES[2], NODES[2:])
    assert args.failover == Failover("url-test", 15)
    assert cli.resolve_output_path(args, IP, "US").name.endswith("_failover.yaml")
    with pytest.raises(ValueError, match="测速成功"):
        cli._prepare_hop1(NODES, _args("--hop1-count", "4"))


def test_explicit_order_and_no_latency():
    assert cli._prepare_hop1(NODES, _args("--hop1", "relay-2", "--hop1", "relay-0")) == (
        NODES[2], [NODES[2], NODES[0]])
    assert cli._prepare_hop1(NODES, _args("--hop1-count", "3", "--no-latency"))[1] == NODES[:3]
    assert cli._prepare_hop1(NODES, _args("--hop1", "relay-0")) == (NODES[0], None)


def test_interactive_range_and_filter(monkeypatch):
    replies = iter(["relay", "3,0，1-2"])
    monkeypatch.setattr(tui.console, "input", lambda _: next(replies))
    assert tui.pick_hop1(NODES, skip_latency=True) == [NODES[3], *NODES[:3]]


@pytest.mark.parametrize("bad", ["0,0", "3-2", "0-4", "0-1,1", "-1", "1-2-3"])
def test_invalid_selection(bad):
    with pytest.raises(ValueError):
        tui.parse_selection(bad, 4)


@pytest.mark.parametrize("flags", [
    ["--hop1-count", "0"], ["--hop1-count", "5"], ["--hop1", "missing"],
    ["--hop1", "relay-1", "--filter", "relay-0"], ["--hop1", "relay-2", "--hop1", "relay-2"],
    ["--hop1-count", "2", "--check-interval", "0"], ["--hop1-count", "2", "--check-timeout", "-1"],
])
def test_invalid_options(flags):
    with pytest.raises(ValueError):
        cli._prepare_hop1(NODES, _args("--no-latency", *flags))


@pytest.mark.parametrize("change", [{"name": "CHAIN"}, {"name": "DIRECT"}, {"type": "direct"},
                                   {"dialer-proxy": "unknown"}, {"name": "relay-0"}])
def test_invalid_dialers(change):
    with pytest.raises(ValueError):
        build_chain_config(NODES[0], EXIT, hop1_candidates=[NODES[0], {**NODES[1], **change}])


def _fake_verification(monkeypatch, replies):
    selections = []
    results = iter(replies)

    def select(group, name):
        assert group == "CHAIN"
        selections.append(name)

    def temp(cfg, binary):
        group = next(g for g in cfg["proxy-groups"] if g["name"] == "CHAIN")
        assert group["type"] == "select" and "tun" not in cfg
        return nullcontext(SimpleNamespace(select_proxy=select, proxy_url="http://localhost"))

    monkeypatch.setattr(verify, "_temp_core", temp)
    monkeypatch.setattr(verify, "_fetch_ip_via_proxy", lambda *a, **kw: next(results))
    monkeypatch.setattr(verify, "_verify_broken_hop2_is_closed", lambda *a, **kw: None)
    return selections


def test_verification_forces_each_route_and_accepts_one_exit(monkeypatch):
    seen = _fake_verification(monkeypatch, [IP] * len(NODES))
    assert verify.verify_fixed_exit(NODES, EXIT) == (EXIT, IP)
    assert len(set(seen)) == len(NODES)


@pytest.mark.parametrize("replies,expected", [([IP, "192.0.2.7"], None), (["192.0.2.7"], IP), ([IP, None], IP)])
def test_bad_exit_never_writes_a_profile(monkeypatch, tmp_path, replies, expected):
    _fake_verification(monkeypatch, replies)
    monkeypatch.setattr(cli, "fetch_and_parse", lambda _: {"proxies": NODES})
    path = tmp_path / "existing.yaml"
    path.write_text("keep")
    flags = ["--exit-ip", expected] if expected else []
    args = _args("--url", "dummy", "--hop2", "exit.example.org:1080:user:pass",
                 "--hop1-count", "2", "--no-latency", "--out", str(path), *flags)
    with pytest.raises(RuntimeError, match="出口"):
        cli.cmd_build(args)
    assert path.read_text() == "keep"


def test_build_uses_same_routes_as_verification(monkeypatch, tmp_path):
    _fake_verification(monkeypatch, [IP, IP])
    monkeypatch.setattr(cli, "fetch_and_parse", lambda _: {"proxies": NODES})
    monkeypatch.setattr(cli, "lookup_country", lambda _: "US")
    monkeypatch.setattr(cli, "validate_config_file", lambda _: "ok")
    path = tmp_path / "chain.yaml"
    args = _args("--url", "dummy", "--hop2", "exit.example.org:1080:user:pass",
                 "--hop1", "relay-3", "--hop1", "relay-0", "--exit-ip", IP, "--out", str(path))
    cli.cmd_build(args)
    cfg = yaml.safe_load(path.read_text(encoding="utf8"))
    assert [p["dialer-proxy"] for p in cfg["proxies"][:2]] == ["relay-3", "relay-0"]
    assert all(IP in p["name"] for p in cfg["proxies"][:2])
    args.no_verify = True
    with pytest.raises(ValueError, match="no-verify"):
        cli.cmd_build(args)
