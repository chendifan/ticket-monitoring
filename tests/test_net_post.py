# -*- coding: utf-8 -*-
"""TLS 指纹出口：有 curl_cffi 用指纹通道，没有就平静退回 httpx。"""
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import net  # noqa: E402


class _Resp:
    status_code = 200
    text = "ok"
    headers = {}






def test_impersonate_empty_skips_curl_cffi(monkeypatch):
    import httpx
    called = {}
    monkeypatch.setattr(httpx, "post",
                        lambda *a, **k: called.setdefault("httpx", _Resp()))
    net.post("https://example.invalid/z", payload=b"{}", impersonate="")
    assert called.get("httpx") is not None




def test_new_client_falls_back_to_httpx_client(monkeypatch):
    import httpx
    monkeypatch.setitem(sys.modules, "curl_cffi", None)
    c = net.new_client("chrome", timeout=5, follow_redirects=True)
    assert isinstance(c, httpx.Client)
    c.close()
