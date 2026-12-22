"""User-initiated subscription bookmarks. Never fall back to a plaintext file."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sys
import tempfile

SERVICE = "ClashChainBuilder"
ACCOUNT = "subscriptions-v1"


class Blob(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("data", ctypes.c_void_p)]


def _dpapi(data: bytes, encrypt: bool) -> bytes:
    # DPAPI defaults to the current Windows user. UI_FORBIDDEN avoids hidden prompts.
    buf = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buf))
    result = Blob()
    dll = ctypes.WinDLL("crypt32", use_last_error=True)
    operation = dll.CryptProtectData if encrypt else dll.CryptUnprotectData
    if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.data, result.length)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))


def _path():
    return Path(os.environ["LOCALAPPDATA"]) / SERVICE / "subscriptions.bin"


def _keyring():
    import keyring
    if not type(keyring.get_keyring()).__module__.startswith(("keyring.backends.macOS", "keyring.backends.SecretService")):
        raise RuntimeError("需要系统钥匙串或 Secret Service")
    return keyring


def load() -> dict:
    if sys.platform == "win32":
        path = _path()
        raw = _dpapi(path.read_bytes(), False) if path.exists() else None
    else:
        raw = _keyring().get_password(SERVICE, ACCOUNT)
    return json.loads(raw) if raw else {"airport": {}, "exit": {}}


def save(bookmarks: dict) -> None:
    raw = json.dumps(bookmarks, ensure_ascii=False)
    if sys.platform != "win32":
        _keyring().set_password(SERVICE, ACCOUNT, raw)
        return
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    encrypted = _dpapi(raw.encode(), True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        tmp = Path(temp.name)
        temp.write(encrypted)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
