"""IPv4-only policy must cover the complete generated graph and temporary cores."""
from __future__ import annotations

from contextlib import ExitStack
from copy import deepcopy
from http.server import ThreadingHTTPServer
import os
import socket
from threading import Thread

import pytest
import requests
import yaml

from chain_builder import cli, tui, verify
from chain_builder.builder import build_chain_config
from chain_builder.hop2 import Hop2Creds
from chain_builder.ipv4_only import BLOCK_IPV6, enforce_ipv4
from chain_builder.mihomo import MihomoTemp
from chain_builder.ruleset import merge_preset
from chain_builder.verge_import import InvalidProfile, deliver
from tests.test_failover_live import _Probe

NODES = [
    dict(name="a", server="127.0.0.1", type="socks5", port=1080, **{"ip-version": "ipv6-prefer"}),
    dict(name="b", server="dual.example.org", type="socks5", port=1081),
]
V6 = dict(name="v6", server="2001:db8::1", type="socks5", port=1082)
EXIT = Hop2Creds("exit.example.org", 1080, "user", "password")


@pytest.mark.parametrize("preset", ["default", "full-chain", "full-chain-auto", "ai-minimal", "ai-strict"])
@pytest.mark.parametrize("multiple", [True, False])
def test_export_ipv4(preset, multiple):
    nodes = deepcopy(NODES)
    cfg = build_chain_config(nodes[0], EXIT, ruleset=merge_preset(preset), disable_ipv6=True,
                             hop1_candidates=nodes if multiple or preset == "full-chain-auto" else None)
    assert nodes == NODES
    assert cfg["ipv6"] is cfg["dns"]["ipv6"] is False
    assert "system" not in cfg["dns"]["default-nameserver"]
    assert cfg["rules"][0] == BLOCK_IPV6
    assert not any(r.startswith("IP-CIDR6,") for r in cfg["rules"][1:])
    assert all(node["ip-version"] == "ipv4" for node in cfg["proxies"])
    if preset.startswith("full-chain"):
        assert cfg["rules"][-1] == "MATCH,CHAIN"


def test_cfwpremium_no_mihomo_fields():
    cfg = build_chain_config(NODES[0], EXIT, ruleset=merge_preset("full-chain"), target="cfw",
                             disable_ipv6=True, hop1_candidates=NODES)
    assert cfg["ipv6"] is cfg["dns"]["ipv6"] is False
    assert cfg["rules"] == [BLOCK_IPV6, "MATCH,CHAIN"]
    assert all("ip-version" not in n for n in cfg["proxies"])


@pytest.mark.parametrize("cmd", [[], ["build"], ["gui"], ["wizard"]])
def test_flag_defaults_and_dual_stack(cmd):
    parser = cli.build_parser()
    assert parser.parse_args(cmd).disable_ipv6
    assert parser.parse_args([*cmd, "--disable-ipv6"]).disable_ipv6
    assert not parser.parse_args([*cmd, "--allow-ipv6"]).disable_ipv6
    assert not parser.parse_args(["--allow-ipv6", *cmd]).disable_ipv6


def test_no_verify_does_not_disable_ipv4_guard(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "fetch_and_parse", lambda url: {"proxies": [V6, *NODES]})
    monkeypatch.setattr(cli, "validate_config_file", lambda *_a, **_k: "ok")
    path = tmp_path / "profile.yaml"
    cmd = ["build", "--url", "dummy", "--hop1-count", "2", "--no-verify", "--no-latency", "--out", str(path)]
    with pytest.raises(ValueError, match="IPv6"):
        cli.cmd_build(cli.build_parser().parse_args(cmd + ["--hop2", "[2001:db8::2]:1080:u:p"]))
    assert not path.exists()
    cmd += ["--hop2", "exit.example.org:1080:u:p"]
    cli.main(cmd)
    cfg = yaml.safe_load(path.read_bytes())
    assert cfg["rules"][0] == BLOCK_IPV6 and not cfg["dns"]["ipv6"]
    assert [n["name"] for n in cfg["proxies"][-2:]] == ["a", "b"]
    assert not deliver(path, lambda _: False, lambda: False, require_ipv4=True)
    cli.main(cmd + ["--allow-ipv6", "--overwrite"])
    cfg = yaml.safe_load(path.read_bytes())
    assert cfg["ipv6"] and cfg["dns"]["ipv6"] and BLOCK_IPV6 not in cfg["rules"]
    assert cfg["proxies"][-2]["name"] == "v6"
    with pytest.raises(InvalidProfile, match="IPv6"):
        deliver(path, lambda _: pytest.fail("sent dual-stack config"), lambda: False, require_ipv4=True)


def test_temporary_cores_are_ipv4_only(monkeypatch):
    observed = []

    class Core:
        proxy_url = "unused"

        def __init__(self, cfg):
            observed.append(cfg)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def proxy_delay(self, *_a, **_k):
            return 42

    monkeypatch.setattr(tui, "MihomoTemp", Core)
    monkeypatch.setattr(verify, "_temp_core", lambda cfg, _: Core(cfg))
    monkeypatch.setattr(verify, "_fetch_ip_via_proxy", lambda _: "192.0.2.1")
    monkeypatch.setattr(verify.requests, "get", lambda *_a, **_k: (_ for _ in ()).throw(requests.ConnectionError()))
    tui.measure_latencies(NODES, disable_ipv6=True)
    verify.verify_chain(NODES[0], EXIT, disable_ipv6=True)
    assert len(observed) == 3
    for cfg in observed:
        assert cfg["ipv6"] is cfg["dns"]["ipv6"] is False
        assert cfg["rules"][0] == BLOCK_IPV6


@pytest.mark.parametrize("binary", ["MIHOMO_BIN", "CFW_BIN"])
def test_real_core_rejects_ipv6_while_ipv4_works(binary):
    if not os.environ.get(binary):
        pytest.skip("set " + binary + " to exercise the local core")

    class IPv6HTTP(ThreadingHTTPServer):
        address_family = socket.AF_INET6

    with ExitStack() as stack:
        urls = []
        for cls, host in [(ThreadingHTTPServer, "127.0.0.1"), (IPv6HTTP, "::1")]:
            try:
                server = stack.enter_context(cls((host, 0), _Probe))
            except OSError:
                if host == "::1":
                    pytest.skip("IPv6 loopback unavailable")
                raise
            Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.shutdown)
            urls.append(f"http://{'[::1]' if ':' in host else host}:{server.server_port}/ip")
        session = stack.enter_context(requests.Session())
        session.trust_env = False
        for guard in (False, True):
            cfg = {"mode": "rule", "ipv6": True, "dns": {"enable": True, "ipv6": True,
                   "nameserver": ["127.0.0.1:1"]}, "proxies": [], "rules": ["MATCH,DIRECT"]}
            if guard:
                enforce_ipv4(cfg, target="cfw" if binary == "CFW_BIN" else "mihomo")
            with MihomoTemp(cfg, os.environ[binary]) as m:
                proxies = {"http": m.proxy_url}
                assert session.get(urls[0], proxies=proxies, timeout=3).text == "127.0.0.1"
                response = session.get(urls[1], proxies=proxies, timeout=3)
                if guard:
                    assert response.status_code == 502
                else:
                    assert response.text == "::1"
