"""Serve a private one-time snapshot to the local Clash Verge URL handler."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import secrets
import time
from urllib.parse import quote, urlencode

import yaml

from .ipv4_only import BLOCK_IPV6, ipv6_literal


class InvalidProfile(ValueError):
    """The saved file is not a usable Clash Verge configuration."""


def deliver(path: Path, open_url, cancelled, timeout=60, *, require_ipv4=False) -> bool:
    # Validate the bytes we actually send. The user may have changed the GUI
    # target or edited the file elsewhere since the previous export.
    if path.suffix.lower() == ".conf":
        raise InvalidProfile("小火箭 CONF 文件请在 Shadowrocket 中导入。")
    payload = path.read_bytes()
    try:
        config = yaml.safe_load(payload)
    except (UnicodeError, yaml.YAMLError):
        raise InvalidProfile("文件格式有误，请在编辑器中检查 YAML 语法。") from None
    if not isinstance(config, dict) or not config:
        raise InvalidProfile("无法读取 Clash 配置，请先检查 YAML 文件。")
    strategies = config.get("proxy-groups") or []
    if any(isinstance(g, dict) and g.get("type") == "relay" for g in strategies):
        raise InvalidProfile("Clash Premium 使用 relay，请先按 mihomo 目标重新生成。")
    if require_ipv4:
        dns = config.get("dns") or {}
        if (config.get("ipv6") is not False or not isinstance(dns, dict)
                or dns.get("ipv6") is not False or not dns.get("enable")
                or config.get("mode", "rule") != "rule"
                or (config.get("rules") or [])[:1] != [BLOCK_IPV6]
                or any(ipv6_literal(n.get("server")) or n.get("ip-version") != "ipv4"
                       for n in config.get("proxies", []))):
            raise InvalidProfile("当前文件缺少 IPv6 防护。请重新生成，或明确取消勾选全局禁用 IPv6 后再导入。")
    route = "/" + secrets.token_urlsafe(32) + "/profile.yaml"
    delivered = False

    class Snapshot(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(2)
            super().setup()

        def do_GET(self):
            nonlocal delivered
            if self.path != route or self.headers.get("Host") != address:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/yaml; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(path.name))
            self.end_headers()
            self.wfile.write(payload)
            delivered = True

        def log_message(self, *_):
            pass

    with HTTPServer(("127.0.0.1", 0), Snapshot) as server:
        server.socket.settimeout(2)
        server.timeout = 0.25
        address = f"127.0.0.1:{server.server_port}"
        query = urlencode({"name": path.stem, "url": f"http://{address}{route}"}, quote_via=quote)
        if not open_url("clash-verge://install-config?" + query):
            return False
        deadline = time.monotonic() + timeout
        while not delivered and not cancelled() and time.monotonic() < deadline:
            server.handle_request()
    return delivered
