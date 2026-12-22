"""Read SOCKS5 subscriptions without including the URL or raw response in errors."""
from __future__ import annotations

import base64
from ipaddress import IPv4Address
import re
from urllib.parse import urlsplit

import requests
import yaml

from .fetch import CLASH_UA
from .hop2 import Hop2Creds, parse_hop2


def parse_exits(text: str) -> list[Hop2Creds]:
    """Accept provider text, a JSON object/list or a Clash proxies list."""
    text = text.strip().lstrip("\ufeff")
    if ":" not in text and " " not in text:
        try:
            text = base64.b64decode(text, validate=True).decode().strip()
        except (ValueError, UnicodeError):
            pass
    if not text or text.startswith("<"):
        raise ValueError("没有 SOCKS5 数据")
    if text.startswith("{") or re.match(r'\[\s*[\]"{]', text) or re.search(r"(?m)^\s*proxies\s*:", text):
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError:
            data = None
        if isinstance(data, dict):
            data = data.get("proxies", data.get("data", data))
        rows = data if isinstance(data, list) else [data]
    else:
        rows = text.splitlines()
    result = []
    for row in rows:
        try:
            if isinstance(row, dict):
                if str(row.get("type", "socks5")).lower() not in {"socks5", "socks", "socks5h"}:
                    continue
                host = row.get("server") or row.get("host") or row.get("ip")
                user = row.get("username", row.get("user"))
                password = row.get("password", row.get("pass"))
                if not host or not user or not password:
                    continue
                hint = row.get("exit_ip") or row.get("exit_ip_hint")
                item = Hop2Creds(str(host), int(row["port"]), str(user), str(password),
                                 str(IPv4Address(str(hint))) if hint else None)
            elif isinstance(row, str) and row.strip() and not row.lstrip().startswith("#"):
                if "://" in row and not row.lower().startswith(("socks5://", "socks5h://", "socks://")):
                    continue
                item = parse_hop2(row)
            else:
                continue
            if 1 <= item.port <= 65535:
                result.append(item)
        except (ValueError, KeyError, TypeError):
            continue
    if not result:
        raise ValueError("订阅中没有带账号和密码的 SOCKS5 落地。")
    return result


def fetch_exits(url: str) -> list[Hop2Creds]:
    try:
        if urlsplit(url).scheme not in {"http", "https"}:
            raise ValueError
        with requests.get(url, headers={"User-Agent": CLASH_UA}, timeout=20, stream=True) as r:
            r.raise_for_status()
            body = bytearray()
            for chunk in r.iter_content(65536):
                body.extend(chunk)
                if len(body) > 4 * 1024 * 1024:
                    raise ValueError
        return parse_exits(body.decode("utf-8-sig"))
    except Exception:
        raise ValueError("无法读取 IP 订阅，请检查链接和返回的 SOCKS5 数据。") from None


def subscription_exit(url: str, index: int | None) -> Hop2Creds:
    items = fetch_exits(url)
    if index is None and len(items) > 1:
        raise ValueError(f"IP 订阅有 {len(items)} 个落地，请通过 --hop2-index 指定一个（从 1 开始）")
    index = 1 if index is None else index
    if not 1 <= index <= len(items):
        raise ValueError(f"--hop2-index 应为 1 到 {len(items)}")
    return items[index - 1]
