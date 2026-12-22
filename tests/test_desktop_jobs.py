"""Tests that do not require Qt, a live subscription or a running Clash client."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import sys
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import yaml

from chain_builder import cli, desktop_jobs as jobs, local_store, subscriptions
from chain_builder.output_files import save_output
from chain_builder.verge_import import InvalidProfile, deliver

NODES = [dict(name=n, type="socks5", server="127.0.0.1", port=1088)
         for n in ("A", "B", "C")]
CREDS = "exit.example.org:1080:test:secret"


def args(*flags):
    return cli.apply_mode_flags(cli.build_parser().parse_args(["gui", *flags]))


def test_gui_flags_and_existing_entry_points(monkeypatch):
    dispatch = []
    monkeypatch.setattr(cli, "cmd_gui", lambda a: dispatch.append(("gui", a.hop1_count)))
    monkeypatch.setattr(cli, "cmd_wizard", lambda a: dispatch.append(("wizard", a.hop1_count)))
    monkeypatch.setattr(cli, "cmd_build", lambda a: dispatch.append(("build", a.hop1_count)))
    cli.main(["gui", "--hop1-count", "3"])
    cli.main(["--gui", "--hop1-count", "5"])
    cli.main([])
    cli.main(["--hop1-count", "2"])
    cli.main(["build", "--hop1-count", "4"])
    assert dispatch == [("gui", 3), ("gui", 5), ("wizard", None), ("wizard", 2), ("build", 4)]


def test_order_and_noninteractive_export(monkeypatch, tmp_path):
    items = jobs.first_n(NODES, {"A": None, "B": 20, "C": 5}, 2)
    assert items == ["C", "B"]
    opts = args("--no-verify", "--hop1", "C", "--hop1", "B", "--hop2", CREDS, "--out-dir", str(tmp_path))
    monkeypatch.setattr(cli, "validate_config_file", lambda *_a, **_k: "ok")
    monkeypatch.setattr(cli, "lookup_country", lambda _: pytest.fail("unverified export queried geo"))
    monkeypatch.setattr(cli, "verify_fixed_exit", lambda *_a, **_k: pytest.fail("unexpected IP check"))
    export = jobs.build_export(opts, NODES, lambda _: None)
    assert not export.verified and "secret" not in repr(export)
    assert export.path.name.endswith("_unverified.yaml") and not export.path.exists()
    assert [x["dialer-proxy"] for x in yaml.safe_load(export.content)["proxies"][:2]] == items


def test_bad_credentials_and_failed_subscription_are_not_echoed(monkeypatch):
    monkeypatch.setattr(cli, "fetch_and_parse", lambda _: (_ for _ in ()).throw(RuntimeError("token=hidden")))
    with pytest.raises(jobs.InputError) as exc:
        jobs.load_nodes("https://test.example.org/?token=hidden", "mihomo")
    assert "hidden" not in str(exc.value)
    with pytest.raises(jobs.InputError) as exc:
        jobs.build_export(args("--hop2", "verysecret", "--hop1", "A"), NODES, lambda _: None)
    assert "verysecret" not in str(exc.value)


def test_ip_selection_preserves_same_endpoint(monkeypatch):
    rows = subscriptions.parse_exits("socks5://u:p@a.example.org:1234\n" + CREDS)
    monkeypatch.setattr(subscriptions, "fetch_exits", lambda _: rows)
    with pytest.raises(ValueError, match="hop2-index"):
        subscriptions.subscription_exit("url", None)
    assert subscriptions.subscription_exit("url", 2).server == "exit.example.org"
    assert subscriptions.parse_exits('{"data":{"ip":"192.0.2.1","port":"5678","user":"a","pass":"b"}}')[0].port == 5678
    assert subscriptions.parse_exits(yaml.safe_dump({"proxies": [
        dict(type="socks5", server="example.org", port=1234, username="u", password="p"),
    ]}))[0].username == "u"


def test_terminal_verification_timeout_allows_skip(monkeypatch, tmp_path):
    path = tmp_path / "saved.yaml"
    monkeypatch.setattr(cli, "fetch_and_parse", lambda _: {"proxies": NODES})
    monkeypatch.setattr(cli, "validate_config_file", lambda _: "ok")
    monkeypatch.setattr(cli, "_prompt", lambda *a: "2")
    monkeypatch.setattr(cli, "verify_fixed_exit", lambda *a, **kw: (_ for _ in ()).throw(cli.ExitUnavailable()))
    cli.main(["wizard", "--target", "mihomo", "--url", "demo", "--hop1", "A", "--hop1", "B",
              "--hop2", CREDS, "--exit-ip", "192.0.2.40", "--out", str(path)])
    assert len(yaml.safe_load(path.read_text(encoding="utf-8"))["proxies"]) == 4


@pytest.mark.skipif(sys.platform != "win32", reason="Windows DPAPI")
def test_encrypted_bookmarks(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    records = {"airport": {"A": "https://test.example.org/PRIVATE"}, "exit": {"B": CREDS}}
    local_store.save(records)
    assert local_store.load() == records
    blob = local_store._path().read_bytes()
    assert b"secret" not in blob and b"PRIVATE" not in blob
    local_store.save({"airport": {}, "exit": {}})
    assert not local_store.load()["exit"]


def test_one_time_verge_import(tmp_path):
    path = tmp_path / "测试 #1.yaml"
    path.write_bytes(b"proxies: []\nrules: [MATCH]\n")
    with ThreadPoolExecutor(max_workers=1) as pool:
        client = requests.Session()
        client.trust_env = False
        urls = []

        def consume(url):
            assert client.get(url.replace("profile.yaml", "other.yaml"), timeout=2).status_code == 404
            return client.get(url, timeout=2)

        def open_link(link):
            parsed = urlsplit(link)
            assert parsed.scheme == "clash-verge" and parsed.netloc == "install-config"
            info = parse_qs(parsed.query)
            assert info["name"] == [path.stem]
            url = info["url"][0]
            assert urlsplit(url).hostname == "127.0.0.1"
            urls.append((url, pool.submit(consume, url)))
            return True

        assert deliver(path, open_link, lambda: False, 5)
        url, response = urls[0]
        assert response.result().content == path.read_bytes()
        with pytest.raises(requests.RequestException):
            client.get(url, timeout=0.35)
        assert not deliver(path, lambda _: False, lambda: False)
        assert not deliver(path, lambda _: True, lambda: True)


def test_wizard_allows_timed_out_nodes_without_weakening_build(monkeypatch):
    opts = args("--hop1-count", "2")
    monkeypatch.setattr(cli, "measure_latencies", lambda _, **kw: {"A": None, "B": 51, "C": None})
    monkeypatch.setattr(cli, "_prompt", lambda *a: "1")
    _, nodes = cli._prepare_hop1(NODES, opts, interactive=True)
    assert [n["name"] for n in nodes] == ["B", "A"]
    with pytest.raises(ValueError, match="测速成功"):
        cli._prepare_hop1(NODES, opts)


def test_mixed_local_profile_and_ip_subscription(tmp_path):
    path = tmp_path / "profile.yaml"
    profile = {
        "mode": "rule",
        "proxies": [dict(name="DIRECT", type="direct"), NODES[0],
                    dict(NODES[1], username="u", password="p", **{"dialer-proxy": "A"})],
    }
    text = "# export\n" + yaml.safe_dump(profile)
    path.write_text(text, encoding="utf-8")
    assert jobs.load_nodes(str(path), "mihomo") == NODES[:1]
    assert subscriptions.parse_exits(text)[0].username == "u"


def test_import_checks_saved_file_before_handoff(tmp_path):
    path = tmp_path / "relay.yaml"
    for invalid in ("proxy-groups: [{type: relay}]", "proxies: [", "[]"):
        path.write_text(invalid, encoding="utf-8")
        with pytest.raises(InvalidProfile):
            deliver(path, lambda _: pytest.fail("unexpected handoff"), lambda: False)


def test_parallel_exports_reserve_distinct_files(tmp_path):
    path = tmp_path / "美国.yaml"
    path.write_bytes(b"original")
    payloads = [str(i).encode() for i in range(12)]
    with ThreadPoolExecutor(max_workers=6) as pool:
        files = list(pool.map(lambda data: save_output(path, data), payloads))
    assert {p.name for p in files} == {f"美国 ({i}).yaml" for i in range(2, 14)}
    assert [p.read_bytes() for p in files] == payloads
    assert path.read_bytes() == b"original"
    assert save_output(files[0], b"copy").name == "美国 (14).yaml"


def test_cli_keeps_existing_output_unless_overwrite_requested(tmp_path, monkeypatch):
    path = tmp_path / "export.yml"
    path.write_bytes(b"original")
    monkeypatch.setattr(cli, "fetch_and_parse", lambda _: {"proxies": NODES})
    monkeypatch.setattr(cli, "validate_config_file", lambda _: "ok")
    flags = ["--url", "dummy", "--hop2", CREDS, "--hop1", "A", "--no-verify", "--out", str(path)]
    cli.main(["build", *flags])
    cli.main(["wizard", "--target", "mihomo", *flags])
    second = tmp_path / "export (2).yml"
    assert second.read_bytes() == (tmp_path / "export (3).yml").read_bytes()
    assert path.read_bytes() == b"original"
    cli.main(["build", "--overwrite", *flags])
    assert path.read_bytes() == second.read_bytes()
