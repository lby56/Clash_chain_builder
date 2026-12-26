"""Fixed-exit platform selection, independent of private subscriptions."""
from __future__ import annotations

import pytest

from chain_builder import cli, mobile
from chain_builder.builder import build_chain_config
from chain_builder.hop2 import Hop2Creds
from chain_builder.ruleset import RulePack, load_all_packs, merge_preset, platform_ids

HOSTS = {
    "social": ("x.com", "twimg.com", "facebook.com", "instagram.com", "tiktokcdn.com", "reddit.com"),
    "messaging": ("telegram.org", "discordapp.net", "whatsapp.net", "signal.org"),
    "ai": ("grok.com", "perplexity.ai", "cursorapi.com", "hf.co", "mistral.ai"),
    "media": ("netflix.com", "nflxvideo.net", "spotify.com", "ttvnw.net", "disneyplus.com"),
    "dev": ("githubassets.com", "docker.io", "npmjs.org", "pypi.org", "gitlab.com"),
    "work": ("office.com", "microsoftonline.com", "teams.live.com", "slack.com", "notion.so"),
    "shopping": ("amazon.com", "ebay.com", "paypalobjects.com", "stripe.com"),
    "games": ("steamcontent.com", "steamcommunity.com", "epicgames.com", "xboxlive.com"),
    "info": ("bing.com", "wikipedia.org", "wikimedia.org", "reuters.com"),
}


def resolve(*flags):
    args = cli.apply_mode_flags(cli.build_parser().parse_args(["build", *flags]))
    return cli._resolve_build_rules(args)[0]


def test_platform_pack_domain_coverage():
    merged = merge_preset("default")
    packs = load_all_packs()
    assert set(platform_ids()) == set(HOSTS)
    cn = merged.rules.index("GEOSITE,CN,DIRECT")
    covered = set()
    for key, examples in HOSTS.items():
        domains = packs["platform-" + key].domains
        assert not covered.intersection(domains)
        covered.update(domains)
        for host in examples:
            assert any(host == d or host.endswith("." + d) for d in domains)
        for d in domains:
            rule = "DOMAIN-SUFFIX," + d + ",CHAIN"
            assert merged.rules.index(rule) < cn
            assert merged.rules.count(rule) == 1
            assert "+." + d in merged.sniffer_force_domains
            assert all("#CHAIN" in v for v in merged.dns_nameserver_policy["+." + d])
    assert not covered.intersection({"cn", "com", "net", "org", "douyin.com", "amazonaws.com",
                                     "cloudfront.net", "akamaihd.net", "steamchina.com", "windowsupdate.com"})
    assert "DOMAIN-SUFFIX,bilibili.com,DIRECT" in merged.rules
    assert "DOMAIN-SUFFIX,apple.com.cn,DIRECT" in merged.rules
    assert merged.match_group == "HOP1"


def test_select_categories_without_replacing_default_base():
    baseline = resolve("--platforms", "none")
    assert not any(x.startswith("platform-") for x in baseline.pack_ids)
    assert "DOMAIN-SUFFIX,netflix.com,CHAIN" not in baseline.rules
    for name in ("google", "google-ai", "meta-ai", "ping0", "cn-direct", "private-direct"):
        assert name in baseline.pack_ids
    chosen = resolve("--platforms", "social,dev,dev")
    assert set(chosen.pack_ids) == set(baseline.pack_ids) | {"platform-social", "platform-dev"}
    assert "DOMAIN-SUFFIX,x.com,CHAIN" in chosen.rules
    assert "DOMAIN-SUFFIX,docker.io,CHAIN" in chosen.rules
    assert "+.spotify.com" not in chosen.dns_nameserver_policy
    assert resolve("--platforms", "all").rules == merge_preset("default").rules
    assert resolve("--platforms", "none", "--match-default", "reject").match_group == "REJECT"


@pytest.mark.parametrize("bad", ["*", "*.example.org", "com", "one.com,REJECT", "a.b\n[Proxy]", "", 23])
def test_invalid_suffixes_rejected(bad):
    with pytest.raises(ValueError, match="domains"):
        RulePack.from_dict({"id": "check", "target": "hop2", "domains": [bad]})


@pytest.mark.parametrize("flags", [
    ["--platforms", "invalid"], ["--platforms", "all,dev"],
    ["--platforms", "social", "--packs", "cn-direct"],
    ["--platforms", "dev", "--preset", "ai-minimal"],
    ["--platforms", "work", "--full-chain"],
])
def test_invalid_combination(flags):
    with pytest.raises(ValueError, match="平台分组|--platforms"):
        resolve(*flags)


@pytest.mark.parametrize("v4", [True, False])
def test_mobile_and_ip_routes(v4):
    relay = {"type": "socks5", "name": "test", "server": "relay.example.org", "port": 1080}
    cfg = build_chain_config(relay, Hop2Creds("exit.example.org", 1080, "user", "demo"),
                             ruleset=merge_preset("default"), disable_ipv6=v4)
    android = mobile.mobile_profile(cfg)
    text = mobile.shadowrocket(android)
    for rule in ("IP-CIDR,149.154.160.0/20,CHAIN,no-resolve", "DOMAIN-SUFFIX,discord.com,CHAIN",
                 "DOMAIN-SUFFIX,steamcontent.com,CHAIN", "DOMAIN-SUFFIX,tiktok.com,CHAIN"):
        assert rule in android["rules"] and rule in text
        assert text.index(rule) < text.index("GEOIP,CN,DIRECT")
    assert ("IP-CIDR6,::/0,REJECT,no-resolve" in text) == v4
    assert ("IP-CIDR6,2001:b28:f23d::/48,CHAIN,no-resolve" in text) != v4
    assert text.endswith("FINAL,HOP1\n")
