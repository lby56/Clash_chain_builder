"""Local integration with real mihomo cores. No subscription or Internet needed."""
from __future__ import annotations

import os
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import time

import pytest
import requests

from chain_builder import verify
from chain_builder.builder import build_chain_config
from chain_builder.mobile import mobile_profile
from chain_builder.failover import Failover
from chain_builder.hop2 import Hop2Creds
from chain_builder.mihomo import MihomoTemp
from chain_builder.ruleset import merge_preset

pytestmark = pytest.mark.skipif(not os.environ.get("MIHOMO_BIN"), reason="set MIHOMO_BIN for local failover test")
HOST = "127.0.0.1"


class _Probe(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(204 if self.path == "/health" else 200)
        self.end_headers()
        if self.path == "/ip":
            self.wfile.write(self.client_address[0].encode("ascii"))
        elif self.path != "/health":
            self.wfile.write(b"ok")

    do_HEAD = do_GET

    def log_message(self, *_args):
        pass


def _gate(port):
    # Only the connection towards the chosen exit can be cut. Bare hop1
    # remains able to reach the test server for the entire experiment.
    return {
        "mode": "rule", "log-level": "error",
        "proxy-groups": [{"name": "GATE", "type": "select", "proxies": ["DIRECT", "REJECT"]}],
        "rules": [f"DST-PORT,{port},GATE", "MATCH,DIRECT"],
    }


def _wait_for(client, core, path):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        current = client.get(f"{core.api}/proxies/CHAIN", timeout=2).json()["now"]
        if current == path:
            return
        time.sleep(0.15)
    pytest.fail(f"expected {path}, got {current}")


@pytest.mark.parametrize("target", ["mihomo", "cfw", "android"])
def test_failover_recovers_and_never_bypasses_exit(target, monkeypatch):
    if target == "cfw" and not os.environ.get("CFW_BIN"):
        pytest.skip("set CFW_BIN for live Premium validation")
    with ExitStack() as stack:
        server = stack.enter_context(ThreadingHTTPServer((HOST, 0), _Probe))
        Thread(target=server.serve_forever, daemon=True).start()
        stack.callback(server.shutdown)
        base = f"http://{HOST}:{server.server_port}"
        client = stack.enter_context(requests.Session())
        client.trust_env = False
        exit_core = stack.enter_context(MihomoTemp({
            "mode": "rule", "authentication": ["test:secret"], "rules": ["MATCH,DIRECT"],
        }))
        hop2 = Hop2Creds(HOST, exit_core.mixed_port, "test", "secret")
        a, b = [stack.enter_context(MihomoTemp(_gate(hop2.port))) for _ in range(2)]
        nodes = [{"name": name, "type": "socks5", "server": HOST, "port": m.mixed_port}
                 for name, m in (("primary", a), ("backup", b))]
        engine = "mihomo" if target == "android" else target
        cfg = build_chain_config(nodes[0], hop2, ruleset=merge_preset("full-chain"),
                                 hop1_candidates=nodes, target=engine,
                                 failover=Failover(interval=1, timeout=700))
        if target == "android":
            cfg = mobile_profile(cfg)
        chain = next(g for g in cfg["proxy-groups"] if g["name"] == "CHAIN")
        chain["url"] = base + "/health"
        primary, backup = chain["proxies"]
        binary = os.environ.get("CFW_BIN") if target == "cfw" else None
        # Use a local IP echo instead of contacting a public IP service. The
        # disconnect is tested below by actually taking down the shared exit.
        with monkeypatch.context() as patch:
            patch.setattr(verify, "IP_CHECK_URLS", [base + "/ip"])
            patch.setattr(verify, "_verify_broken_hop2_is_closed", lambda *a, **kw: None)
            _, actual = verify.verify_fixed_exit(nodes, hop2, expected_ip=HOST, target=engine, binary=binary)
            assert actual == HOST

        core = stack.enter_context(MihomoTemp(cfg, binary=binary))

        def reachable(proxy):
            try:
                response = client.get(base + "/ip", proxies={"http": proxy.proxy_url},
                                      headers={"Connection": "close"}, timeout=2)
                return response.status_code == 200 and response.text == HOST
            except requests.RequestException:
                return False

        _wait_for(client, core, primary)
        assert reachable(core)
        a.select_proxy("GATE", "REJECT")
        assert reachable(a)
        _wait_for(client, core, backup)
        assert reachable(core)
        b.select_proxy("GATE", "REJECT")
        assert reachable(b) and not reachable(core)
        a.select_proxy("GATE", "DIRECT")
        _wait_for(client, core, primary)
        assert reachable(core)
        exit_core.close()
        assert not reachable(core)
