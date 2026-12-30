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
    "microsoft": ("aka.ms", "login.windows.net", "office.com", "azure.com", "microsoftstore.com"),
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
        # Microsoft's standalone switch intentionally overlaps existing categories.
        if key != "microsoft":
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
    covered.update(packs["platform-microsoft"].domains)
    assert not covered.intersection({"cn", "com", "net", "org", "douyin.com", "amazonaws.com",
                                     "cloudfront.net", "akamaihd.net", "steamchina.com", "msftconnecttest.com", "msftncsi.com"})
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


def test_microsoft_standalone_does_not_enable_unrelated_cloud_tenants():
    selected = resolve("--platforms", "microsoft")
    assert "platform-microsoft" in selected.pack_ids
    assert not set(selected.pack_ids) & {"platform-work", "platform-dev", "platform-games", "platform-info"}
    hosts = {r.split(",")[1] for r in selected.rules
             if r.startswith("DOMAIN-SUFFIX,") and r.endswith(",CHAIN")}

    def matches(host):
        return any(host == d or host.endswith("." + d) for d in hosts)

    for host in ("login.live.com", "login.microsoftonline.com", "login.windows.net", "account.microsoft.com",
                 "outlook.office365.com", "cdn.onenote.net", "teams.cloud.microsoft", "1drv.ms",
                 "copilot.microsoft.com", "www.bing.com", "assets.msn.com", "edge.microsoft.com",
                 "learn.microsoft.com", "management.azure.com", "hosting.portal.azure.net", "dev.azure.com",
                 "marketplace.visualstudio.com", "download.visualstudio.microsoft.com", "xboxlive.com",
                 "store-images.s-microsoft.com", "storeedgefd.dsx.mp.microsoft.com", "officecdn.microsoft.com",
                 "download.windowsupdate.com", "tlu.dl.delivery.mp.microsoft.com"):
        assert matches(host), host
    for host in ("tenant.blob.core.windows.net", "tenant.azureedge.net", "tenant.azurefd.net",
                 "tenant.azurewebsites.net", "www.msftconnecttest.com", "dns.msftncsi.com",
                 "microsoft.com.example.org", "notmicrosoft.com", "office365.cn", "login.chinacloudapi.cn",
                 "slack.com", "netflix.com", "store.steampowered.com"):
        assert not matches(host), host


def test_microsoft_overlap_is_deduplicated_and_previous_categories_are_preserved():
    before = resolve("--platforms", "work,dev,info,games,ai")
    both = resolve("--platforms", "work,dev,info,games,ai,microsoft")
    for domain in ("office.com", "xboxlive.com", "visualstudio.com", "bing.com", "copilot.microsoft.com"):
        rule = f"DOMAIN-SUFFIX,{domain},CHAIN"
        assert before.rules.count(rule) == both.rules.count(rule) == 1
        assert both.sniffer_force_domains.count("+." + domain) == 1
    for host in ("login.windows.net", "microsoftstore.com", "windowsupdate.com", "aka.ms"):
        assert "+." + host not in before.dns_nameserver_policy
        assert "+." + host not in resolve("--platforms", "none").dns_nameserver_policy
        assert "+." + host in both.dns_nameserver_policy
    assert resolve("--packs", "platform-microsoft").match_group == "HOP1"


def test_microsoft_mobile_exports():
    relay = {"type": "socks5", "name": "test", "server": "relay.example.org", "port": 1080}
    desktop = build_chain_config(relay, Hop2Creds("exit.example.org", 1080, "user", "demo"),
                                 ruleset=resolve("--platforms", "microsoft"), disable_ipv6=True)
    android = mobile.mobile_profile(desktop)
    ios = mobile.shadowrocket(android)
    for host in ("aka.ms", "office.com", "azure.com", "login.windows.net", "windowsupdate.com"):
        rule = f"DOMAIN-SUFFIX,{host},CHAIN"
        assert android["rules"].count(rule) == 1
        assert ios.splitlines().count(rule) == 1
        assert ios.index(rule) < ios.index("GEOIP,CN,DIRECT")
    assert ios.endswith("FINAL,HOP1\n")
