# -*- coding: utf-8 -*-
"""由轮号钉归并生成的模块（tests/ 归并工程，映射见 _scratch/w2a_mapping.json）。

本文件按主题收拢下列源文件，测试函数名与原实现逐字保留：
- tests/test_v15105_fields.py

合并约定：import 区去重合并；每个源文件的模块级语句、辅助函数、
fixture 以 `# ---- merged from ... ----` 分段原样保留；
`if __name__ == "__main__"` 块移至文件尾。
"""

import base64
import json
import logging
import os
import pytest
import sys
import zstandard

from crawlers.ctrip import CtripCrawler
from font_probe import cjk_font_path, has_cjk_font


# ---- merged from tests/test_v15105_fields.py ----

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_LOG = logging.getLogger("t15105")
_CT = CtripCrawler({}, _LOG)


def _mk_pid(free_kg, price, grade="Y"):
    payload = {"trlinfos": [
        {"policies": {"price": price, "grade": grade,
                      "tag": [f"freeLuggageAmount_{free_kg}"]}}]}
    blob = zstandard.ZstdCompressor().compress(
        json.dumps(payload).encode("utf-8"))
    return "__Zstd__|" + base64.b64encode(blob).decode("ascii")


def _ctrip_seg(dd, ad, flgno="GS7529"):
    return {"dateinfo": {"ddate": dd, "adate": ad},
            "basinfo": {"flgno": flgno},
            "dportinfo": {"bsname": "", "aport": "URC"},
            "aportinfo": {"bsname": "T2", "aport": "SHA"}}


def _ctrip_policy(price=2457, ci=None, qty=5):
    p = {"tprice": price, "quantity": qty, "drate": 5.2}
    if ci is not None:
        p["classinfor"] = [ci]
    return p


def _item(pid, policies, aset=None):
    it = {"pid": pid,
          "mutilstn": [_ctrip_seg("2026-10-06 16:40:00",
                                  "2026-10-06 21:30:00")],
          "policyinfo": policies}
    if aset is not None:
        it["aset"] = aset
    return it


def _one(item):
    rows = _CT._extract_ctrip_flights(json.dumps([item]))
    assert rows
    return rows[0]


_CI_Y = {"cgrd": 0, "classNoteList": [{"notetype": 2, "notecnt": "Y"}]}


def test_aset_exclusive_lounge_label():
    """aset「专属休息」（tcode=G_CSZZZSXX0617）→ labels 白名单：
    中转休息权益，既有白名单（住宿/中转免费休息）不覆盖。"""
    aset = [{"tagarea": [{"tcode": "G_CSZZZSXX0617",
                          "tagcnt": "专属休息"}]}]
    r = _one(_item(_mk_pid(20, 2457, "Y"),
                   [_ctrip_policy(ci=_CI_Y)], aset=aset))
    assert "专属休息" in r["labels"]


def test_aset_one_security_label():
    """aset「一次安检/免二次安检」（tcode=G_CSZZYCAJ0617）→ labels：
    dump 实证 tagcnt 为斜杠连写的单一词面（非两独立词）。"""
    aset = [{"tagarea": [{"tcode": "G_CSZZYCAJ0617",
                          "tagcnt": "一次安检/免二次安检"}]}]
    r = _one(_item(_mk_pid(20, 2457, "Y"),
                   [_ctrip_policy(ci=_CI_Y)], aset=aset))
    assert "一次安检/免二次安检" in r["labels"]


def test_aset_existing_words_unchanged():
    """既有白名单词不受本轮扩展扰动（同轮回归钉）。"""
    aset = [{"tagarea": [
        {"tcode": "G_HETXXS", "tagcnt": "中转免费休息"},
        {"tcode": "", "tagcnt": "宠物友好"}]}]
    r = _one(_item(_mk_pid(20, 2457, "Y"),
                   [_ctrip_policy(ci=_CI_Y)], aset=aset))
    assert "中转免费休息" in r["labels"]
    assert "宠物友好" in r["labels"]


def test_aset_marketing_churn_still_excluded():
    """营销/排序 churn 词面维持不采（同轮回归钉：收编不放宽边界）。"""
    aset = [{"tagarea": [
        {"tcode": "", "tagcnt": "中转高性价比"},
        {"tcode": "", "tagcnt": "优质中转·耗时短"},
        {"tcode": "", "tagcnt": "已优惠￥200·优惠后￥1999"}]}]
    r = _one(_item(_mk_pid(20, 2457, "Y"),
                   [_ctrip_policy(ci=_CI_Y)], aset=aset))
    assert "中转高性价比" not in (r.get("labels") or [])
    assert "优质中转·耗时短" not in (r.get("labels") or [])


# ---- 推送总表二段列双载 transGoDate（E 路审校 P2-1）：跨天中转
#      「二段哪天起飞」进图，与 webui「二段 MM-DD HH:MM 起飞」同词面 ----



