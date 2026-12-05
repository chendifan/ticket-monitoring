# -*- coding: utf-8 -*-
"""由轮号钉归并生成的模块（tests/ 归并工程，映射见 _scratch/w2a_mapping.json）。

本文件按主题收拢下列源文件，测试函数名与原实现逐字保留：
- tests/test_r278_obsfix.py
- tests/test_v15133_round.py

合并约定：import 区去重合并；每个源文件的模块级语句、辅助函数、
fixture 以 `# ---- merged from ... ----` 分段原样保留；
`if __name__ == "__main__"` 块移至文件尾。
"""
from support_webui_src import webui_full_src

import json
import logging
import os
import pytest
import report as rep
import sys

from core.alerter import Alerter, _dedup_tie
from core.models import Route
from crawlers.ctrip import CtripCrawler


# ---- merged from tests/test_r278_obsfix.py ----

def _fp(price=1000, plat="qunar"):
    return {"price": price, "name": "国航CA1234", "code": "国航CA1234",
            "depTime": "08:00", "arrTime": "11:00", "depDate": "2027-01-29",
            "arrDate": "2027-01-29", "transCity": "", "crossDayDesc": "",
            "totalDuration": "3时", "_platform": plat}




def test_notifier_none_wording_agg_source_pin():
    """直飞聚合路径同构词面（镜像块）：源码钉锁两处消费点全部走
    三分支形态，防只改一处（镜像同构块批量替换判例）。"""
    src = open("core/alerter.py", encoding="utf-8").read()
    n = src.count('"推送" if self.notifier else "跳过(未启用推送)"')
    assert n == 2, "三分支词面消费点期望 2 处，实为 %d" % n


def test_daily_report_notifier_none_guard(caplog, monkeypatch, tmp_path):
    """日报路径：notifier=None 入口守卫 INFO「日报跳过」早退，不落
    NoneType 异常栈词面（配置面预期静默打 INFO，异常才 WARNING）。"""
    import report
    monkeypatch.setattr(report, "_ROOT", str(tmp_path))
    log = logging.getLogger("r278_probe_daily")
    cfg = {"users": [{"name": "日报演练",
                      "notifier": {"report_hour": 9, "digest": True},
                      "routes": []}]}
    with caplog.at_level(logging.INFO, logger="r278_probe_daily"):
        report.maybe_daily_report(cfg, log, None, user="日报演练")
    msgs = [r.getMessage() for r in caplog.records]
    assert any("日报跳过" in m for m in msgs), msgs


# ---- merged from tests/test_v15133_round.py ----

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from core.alerter import _tie_any_ok  # noqa: E402
except ImportError:   # TDD 红：_tie_any_ok 尚未实现（P-1 功能缺失）
    _tie_any_ok = None

_LOG = logging.getLogger("t15133")
_CT = CtripCrawler({}, _LOG)


# ---- D-1 ctrip 二段起飞时刻组 -------------------------------

def _seg(dd, ad, flgno="GS7529", city=""):
    ap = {"bsname": "T2", "aport": "SHA"}
    if city:
        ap["city"] = city
    return {"dateinfo": {"ddate": dd, "adate": ad},
            "basinfo": {"flgno": flgno},
            "dportinfo": {"bsname": "", "aport": "URC"},
            "aportinfo": ap}


def _item(segs, price=2457):
    return {"pid": "", "mutilstn": segs,
            "policyinfo": [{"tprice": price, "quantity": 5, "drate": 5.2}]}


def _one(item):
    rows = _CT._extract_ctrip_flights(json.dumps([item]))
    assert rows, "中转行应解析成功"
    return rows[0]


def test_ctrip_lay2dep_crossday():
    """跨天中转：lay2dep=二段起飞 HH:MM，transGoDate=二段出发日期。"""
    r = _one(_item([
        _seg("2026-10-06 16:40:00", "2026-10-06 19:30:00", "GS7529", "兰州"),
        _seg("2026-10-07 07:25:00", "2026-10-07 09:55:00", "MU5700")]))
    assert r["transCity"] == "兰州"
    assert r["lay2dep"] == "07:25"
    assert r.get("transGoDate") == "2026-10-07"


def test_ctrip_lay2dep_sameday_no_tgd():
    """同天中转：lay2dep 照落（换机规划信息），transGoDate 不落
    （晚于出发日才落——同天二段日期无辨识增量）。"""
    r = _one(_item([
        _seg("2026-10-06 08:00:00", "2026-10-06 10:30:00", "GS7529", "兰州"),
        _seg("2026-10-06 13:00:00", "2026-10-06 15:40:00", "MU5700")]))
    assert r["lay2dep"] == "13:00"
    assert "transGoDate" not in r


def test_ctrip_lay2dep_copy_guard():
    """复制态守卫：二段起飞==整体起飞（渠道复制态假值）不落。"""
    r = _one(_item([
        _seg("2026-10-06 08:00:00", "2026-10-06 10:30:00", "GS7529", "兰州"),
        _seg("2026-10-06 08:00:00", "2026-10-06 15:40:00", "MU5700")]))
    assert "lay2dep" not in r


def test_ctrip_lay2dep_direct_absent():
    """直飞行：两键均不落（仅中转行）。"""
    r = _one(_item([_seg("2026-10-06 16:40:00", "2026-10-06 21:30:00")]))
    assert "lay2dep" not in r
    assert "transGoDate" not in r


# ---- P-1 tie 组达标 OR -------------------------------

def _tie_row(plat, tbg="", lm=None, qual=None, price=1000):
    f = {"code": "MU5700", "depTime": "10:00", "arrTime": "15:00",
         "transCity": "兰州", "crossDayDesc": "", "stopover": "",
         "price": price, "_platform": plat,
         "transferBaggage": tbg, "layoverM": lm}
    if qual is not None:
        f["_qual"] = qual
    return f


def test_dedup_tie_qual_or_aggregate():
    """report 路径（_qual 预打）：首成员不合规、第二成员合规——
    合并行 _qual 应为组 OR（现状只保首成员=假，漏标达标）。"""
    a = _tie_row("qunar", "", None, qual=False)
    b = _tie_row("ctrip", "direct", 120, qual=True)
    out = _dedup_tie([a, b])
    assert len(out) == 1
    assert out[0]["_qual"] is True
    # 双 False 保持 False（无假绿）
    out2 = _dedup_tie([_tie_row("qunar", "", None, qual=False),
                       _tie_row("ctrip", "", None, qual=False)])
    assert out2[0]["_qual"] is False


def test_dedup_tie_snapshot_members():
    """合并行携带第 2+ 成员快照 (platform, transferBaggage, layoverM)。"""
    out = _dedup_tie([_tie_row("qunar", "direct", 120),
                      _tie_row("ctrip", "", None),
                      _tie_row("fliggy", "direct", 90)])
    assert out[0]["_tie_rows"] == [("ctrip", "", None),
                                   ("fliggy", "direct", 90)]
    # 无合并的单行不携带快照（零漂移）
    assert "_tie_rows" not in _dedup_tie([_tie_row("qunar")])[0]


class _Route:
    transfer_arrival_max = "02:00"
    transfer_layover_min = 0
    transfer_baggage = "direct"


def test_tie_any_ok_transfer_member():
    """alerter 路径（dedup 后设判定）：首成员无直挂标注、成员快照
    有——transfer_baggage=direct 配置下组 OR 应真（现状假=漏标达标）。"""
    g = _dedup_tie([_tie_row("qunar", "", None),
                    _tie_row("ctrip", "direct", 100)])[0]
    assert _tie_any_ok(g, 1200, _Route, transfer=True) is True
    # 全员不合规保持不真（无假绿）
    g2 = _dedup_tie([_tie_row("qunar", "", None),
                     _tie_row("ctrip", "", None)])[0]
    assert _tie_any_ok(g2, 1200, _Route, transfer=True) is False


def test_tie_any_ok_fliggy_pad_member(monkeypatch):
    """首成员 fliggy 税垫后超线、qunar 成员合规：直飞 kind 组 OR 真。
    （FLIGGY_TAX_PAD 生产现值 0=潜伏态，monkeypatch 激活验证语义。）"""
    import core.alerter as _al
    monkeypatch.setattr(_al, "FLIGGY_TAX_PAD", 50)
    g = _dedup_tie([_tie_row("fliggy", price=1000),
                    _tie_row("qunar", price=1000)])[0]
    assert _tie_any_ok(g, 1049, _Route, transfer=False) is True
    assert _tie_any_ok(g, 999, _Route, transfer=False) is False


def test_tie_any_ok_no_snapshot_zero_drift():
    """无快照行按本体判定（无合并的普通行零漂移）。"""
    f = _tie_row("qunar", "direct", 120)
    assert _tie_any_ok(f, 1200, _Route, transfer=True) is True
    f2 = _tie_row("qunar", "", None)
    assert _tie_any_ok(f2, 1200, _Route, transfer=True) is False


# ---- P-2 trend PNG 租户段 -------------------------------

def _cfg2users():
    def _r(th_d):
        return {"from": "URC", "to": "SHA", "dates": ["2026-10-05"],
                "from_name": "乌鲁木齐", "to_name": "上海",
                "enabled": True, "alert_direct": th_d,
                "alert_transfer": th_d + 200}
    return {"notifier": {"image_host": {"provider": "ghimg"}},
            "users": [
                {"name": "甲", "notifier": {}, "routes": [_r(1000)]},
                {"name": "乙", "notifier": {}, "routes": [_r(2000)]}]}


def _patch_charts(monkeypatch, cap):
    def _rounds(db_path, fc, tc, date, am, layover_min=0, dep_win=None,
                rc=None, th_d=0.0, th_t=0.0):
        cap["th_d"] = th_d
        cap["th_t"] = th_t
        return {"09:00": (1000, 0, ""), "10:00": (1100, 0, "")}
    def _render(series, title, thresholds=(), out_path="", hours=48):
        cap["out_path"] = out_path
    monkeypatch.setattr(rep, "_rounds", _rounds)
    monkeypatch.setattr(rep, "render_chart", _render)
    monkeypatch.setattr(rep, "upload_chart",
                        lambda png, cfg, logger: "http://x/t.png")








def test_notify_touch_floor_source_pin():
    """NOTIFY_PAGE CTA/页脚链触控外扩声明：主站同位件（#foot a/
    .kpisum a）已有热区外扩，轻页同族清点补齐。"""
    src = webui_full_src()
    seg = src[src.find("NOTIFY_PAGE"):]
    assert ".md a::after" in seg and ".foot a::after" in seg
    assert "inset:-10px -4px" in seg
