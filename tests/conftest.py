# -*- coding: utf-8 -*-
"""测试隔离：合成数据不得写进生产文件（推送账本、日报状态、哨兵状态、
资料目录），测试也不得读生产数据面。

这些都是进程级/环境变量级锚点，逐用例补注定漏，所以在 conftest 集中
归零；显式 setenv / setattr 的用例照常自覆（monkeypatch LIFO）。
"""
import os
import sys

import pytest


@pytest.fixture(autouse=True)
def _isolate_push_history(tmp_path, monkeypatch):
    monkeypatch.setenv("PUSH_HISTORY_FILE", str(tmp_path / "push_history.jsonl"))


@pytest.fixture(autouse=True)
def _isolate_report_state(tmp_path, monkeypatch):
    monkeypatch.setenv("REPORT_STATE_FILE", str(tmp_path / "report_state.json"))


@pytest.fixture(autouse=True)
def _isolate_sentinel_state(tmp_path, monkeypatch):
    import main as _m
    sent = str(tmp_path / "sentinel_state.json")
    monkeypatch.setenv("SENTINEL_STATE_FILE", sent)
    monkeypatch.setattr(_m, "_SENT_PATH", sent, raising=False)
    monkeypatch.setattr(_m, "_SENT_LAST", {}, raising=False)
    monkeypatch.setattr(_m, "_SENT_CNT", {}, raising=False)
    monkeypatch.setattr(_m, "_SENT_SUPPLIED", {}, raising=False)


@pytest.fixture(autouse=True)
def _isolate_recent_flights(monkeypatch):
    import report as _rep
    # 真身暂存模块属性：直调型的用例显式取回它测函数本体，不经隔离面
    if not hasattr(_rep, "_recent_platform_flights_raw"):
        _rep._recent_platform_flights_raw = _rep.recent_platform_flights
    monkeypatch.setattr(_rep, "recent_platform_flights", lambda *a, **k: {})


@pytest.fixture(autouse=True)
def _isolate_user_data(tmp_path, monkeypatch):
    d = tmp_path / "user_data"
    d.mkdir()
    monkeypatch.setenv("TM_USER_DATA_DIR", str(d))


@pytest.fixture(autouse=True)
def _isolate_webui_probe_auth(monkeypatch):
    """webui 的进程级证据缓存逐用例归零：同一 worker 先后跑多个文件时，
    上一文件留下的明细会把下一文件的登录态推成 available。"""
    if "webui" not in sys.modules:
        return
    import webui as _w
    monkeypatch.setattr(_w, "_PROBE_AUTH", {}, raising=False)
    monkeypatch.setattr(_w, "_IN_HEALTH_DECORATE", False, raising=False)
    monkeypatch.setattr(_w, "_recent_path_rows", lambda hours=24: {}, raising=False)
    monkeypatch.setattr(_w, "_SLOT_VERIFY", {}, raising=False)


@pytest.fixture(autouse=True)
def _neutralize_host_proxy_env(monkeypatch):
    """测试不得依赖本机代理配置：本机 NO_PROXY 含 [::1] 时 httpx 解析会抛
    InvalidURL，红绿取决于跑测机器而不是代码。"""
    for var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
                "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1,::1")
    monkeypatch.setenv("no_proxy", "localhost,127.0.0.1,::1")


@pytest.fixture(autouse=True)
def _pretend_graphical(monkeypatch):
    """登录窗口类用例与「跑测机有没有图形环境」解耦；专门验 no_gui 分支的
    用例在自身内部 setattr 回 True（monkeypatch LIFO，后设者胜）。"""
    if "webui" not in sys.modules:
        return
    import webui as _w
    if not hasattr(_w, "_NO_GRAPHICAL_ORIG"):
        _w._NO_GRAPHICAL_ORIG = _w._no_graphical_env
    monkeypatch.setattr(_w, "_no_graphical_env", lambda: False, raising=False)
