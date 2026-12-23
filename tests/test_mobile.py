"""Sample subscriptions only. No live phones or external proxy services needed."""
from __future__ import annotations

from copy import deepcopy
import os

import pytest
import yaml

from chain_builder import cli, mobile
from chain_builder.builder import build_chain_config
from chain_builder.failover import Failover
from chain_builder.hop2 import Hop2Creds
from chain_builder.ruleset import merge_preset

NODES = [dict(name=f"relay-{n}", type="socks5", server=f"relay-{n}.example.org", port=1080)
         for n in range(3)]
EXIT = Hop2Creds("exit.example.org", 1080, "user", "secret")


def config(preset="default", **kw):
    return build_chain_config(NODES[0], EXIT, ruleset=merge_preset(preset), **kw)


@pytest.mark.parametrize("preset", ["default", "ai-minimal", "ai-strict", "full-chain", "full-chain-auto"])
@pytest.mark.parametrize("strategy", ["fallback", "url-test"])
def test_mobile_routes(preset, strategy):
    cfg = config(preset, hop1_candidates=NODES, failover=Failover(strategy, 20, 3200), disable_ipv6=True)
    before = deepcopy(cfg)
    android = mobile.mobile_profile(cfg)
    assert cfg == before
    assert android["mode"] == "rule" and not android["allow-lan"]
    assert not {"tun", "mixed-port", "external-controller", "secret", "bind-address",
                "find-process-mode"} & android.keys()
    assert not android["ipv6"] and not android["dns"]["ipv6"] and "listen" not in android["dns"]
    assert android["rules"] == [r for r in cfg["rules"] if not r.startswith("PROCESS-")]
    assert android["proxy-groups"] == cfg["proxy-groups"]
    exits = [p for p in android["proxies"] if "dialer-proxy" in p]
    assert [p["dialer-proxy"] for p in exits] == [p["name"] for p in NODES]
    assert all(p["server"] == "exit.example.org" for p in exits)

    text = mobile.shadowrocket(android)
    assert "ipv6 = false" in text and "close-if-proxy-chain-missing = true" in text
    assert "IP-CIDR6,::/0,REJECT,no-resolve" in text
    assert all(token not in text for token in ("PROCESS-", "MATCH,", "GEOSITE,", "GEOIP,GOOGLE"))
    assert f"CHAIN = {strategy},HOP2-01,HOP2-02,HOP2-03,interval=20,timeout=4," in text
    assert ("tolerance=100" in text) == (strategy == "url-test")
    for n in range(1, 4):
        assert f"HOP2-0{n} = socks5,exit.example.org,1080,user,secret,chain=HOP1-0{n}" in text
    if preset.startswith("full-chain"):
        assert text.endswith("FINAL,CHAIN\n")
    elif preset == "default":
        assert text.endswith("FINAL,HOP1\n")
        for domain in ("gemini.google.com", "meta.ai", "ping0.cc", "chatgpt.com"):
            assert f"DOMAIN-SUFFIX,{domain},CHAIN" in text
        assert "GEOIP,CN,DIRECT,no-resolve" in text


def test_single_and_automatic():
    cfg = mobile.mobile_profile(config(disable_ipv6=False))
    text = mobile.shadowrocket(cfg)
    assert "CHAIN = select,HOP2-01\n" in text and "ipv6 = true" in text
    assert "IP-CIDR6,::/0,REJECT" not in text
    cfg = mobile.mobile_profile(config("full-chain-auto", hop1_candidates=NODES))
    text = mobile.shadowrocket(cfg)
    assert "CHAIN = url-test,HOP2-01,HOP2-02,HOP2-03,interval=300" in text
    assert text.endswith("FINAL,CHAIN\n")


@pytest.mark.parametrize("options,expected", [
    (dict(type="ss", password="test", cipher="aes-128-gcm"), "method=aes-128-gcm,password=test"),
    (dict(type="trojan", password="test", sni="s.example.org"), "password=test,peer=s.example.org"),
    (dict(type="vless", uuid="uuid", tls=True, network="ws", **{"ws-opts": {"path": "/path"}}),
     "password=uuid,tls=true,obfs=websocket,obfs-uri=/path"),
    (dict(type="anytls", password="test"), "password=test"),
    (dict(type="vmess", uuid="uuid"), "password=uuid,tls=false,alterId=0,method=auto"),
    (dict(type="hysteria2", password="test"), "auth=test,udp=1"),
    (dict(type="tuic", uuid="uuid", password="test"), "password=test,user=uuid,udp=1"),
    (dict(type="http", username="u", password="p", tls=True), "https,relay-0.example.org,1080,u,p"),
])
def test_basic_proxy_fields(options, expected):
    assert expected in mobile._proxy({**NODES[0], **options})


@pytest.mark.parametrize("options", [
    dict(type="ss", plugin="obfs"), dict(type="vless", **{"reality-opts": {"x": "y"}}),
    dict(type="vmess", network="grpc"), dict(type="unknown"), dict(username="me", password="abc,secret"),
    dict(username="me", password="secret\n[Rule]"), dict(username="me", password="secret\u2028#"),
])
def test_unsupported_nodes_and_conf_injection_do_not_disclose_secrets(options):
    with pytest.raises(mobile.MobileError) as exc:
        mobile._proxy({**NODES[0], "password": "secret", **options})
    assert "secret" not in str(exc.value)


def test_reject_changed_chain():
    text = mobile.shadowrocket(mobile.mobile_profile(config(hop1_candidates=NODES, failover=Failover())))
    for old, new in (("chain=HOP1-01", "chain=HOP1-02"), ("exit.example.org", "other.example.org"),
                     ("CHAIN = fallback,HOP2-01", "CHAIN = fallback,DIRECT"), ("[Proxy]", "# missing")):
        with pytest.raises(mobile.MobileError):
            mobile.check_conf(text.replace(old, new, 1), generated=True)


def build(monkeypatch, tmp_path, *flags, nodes=NODES):
    monkeypatch.setattr(cli, "fetch_and_parse", lambda _: {"proxies": nodes})
    monkeypatch.setattr(cli, "validate_config_file", lambda *a, **kw: "ok")
    cli.main(["build", "--url", "local", "--hop2", "exit.example.org:1080:user:secret",
              "--no-latency", "--no-verify", "--hop1-count", "2", "--out-dir", str(tmp_path), *flags])


def test_optional_files_share_input_and_do_not_overwrite(monkeypatch, tmp_path):
    build(monkeypatch, tmp_path, "--name", "sample")
    assert [p.name for p in tmp_path.iterdir()] == ["sample.yaml"]
    first = (tmp_path / "sample.yaml").read_bytes()
    build(monkeypatch, tmp_path, "--name", "sample", "--also-android", "--also-ios")
    assert (tmp_path / "sample (2).yaml").read_bytes() == first
    assert (tmp_path / "sample.yaml").read_bytes() == first
    assert yaml.safe_load((tmp_path / "sample_android.yaml").read_bytes()) == mobile.mobile_profile(yaml.safe_load(first))
    conf = tmp_path / "sample_shadowrocket.conf"
    mobile.check_conf(conf.read_text("utf-8"), generated=True)
    build(monkeypatch, tmp_path, "--target", "ios", "--name", conf.name, "--also-ios")
    assert (tmp_path / "sample_shadowrocket (2).conf").read_bytes() == conf.read_bytes()


@pytest.mark.parametrize("target,suffix", [("android", "_android.yaml"), ("ios", "_shadowrocket.conf"),
                                           ("shadowrocket", "_shadowrocket.conf")])
def test_standalone_files(monkeypatch, tmp_path, target, suffix):
    build(monkeypatch, tmp_path, "--target", target)
    files = list(tmp_path.iterdir())
    assert len(files) == 1 and files[0].name.endswith(suffix)


def test_invalid_extra_profile_does_not_leave_partial_export(monkeypatch, tmp_path):
    with pytest.raises(SystemExit):
        build(monkeypatch, tmp_path, "--also-ios", nodes=[dict(NODES[0], network="grpc"), *NODES[1:]])
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(not os.environ.get("MIHOMO_BIN"), reason="set MIHOMO_BIN for Android YAML validation")
def test_android_core():
    cfg = mobile.mobile_profile(config(hop1_candidates=NODES, failover=Failover(), disable_ipv6=True))
    assert not cli.validate_config_file(cfg).startswith("skip")
