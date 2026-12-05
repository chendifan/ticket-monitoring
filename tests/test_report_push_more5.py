# -*- coding: utf-8 -*-
"""由轮号钉归并生成的模块（tests/ 归并工程，映射见 _scratch/w2a_mapping.json）。

本文件按主题收拢下列源文件，测试函数名与原实现逐字保留：
- tests/test_r331_push_ops.py

合并约定：import 区去重合并；每个源文件的模块级语句、辅助函数、
fixture 以 `# ---- merged from ... ----` 分段原样保留；
`if __name__ == "__main__"` 块移至文件尾。
"""

import logging
import os
import sys

from report import _daily_ops_notes


# ---- merged from tests/test_r331_push_ops.py ----

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_LOG = logging.getLogger("t_r331_ops")


def _sec(seen=("qunar",)):
    return {"date": "2026-11-16",
            "top_direct": [], "top_transfer": [],
            "best_direct": None, "best_transfer": None,
            "best_transfer_mkt": None,
            "seen_plats": list(seen),
            "all_flights": [],
            "xphans": [], "qd": [], "qt": []}


# ---- P2-1：国际段零供给渠道豁免 ----





def test_daily_ops_notes_intl_exempt():
    """日报姊妹路径同律（能力对称）：国际段缺同程无注。"""
    notes = _daily_ops_notes(
        ["qunar", "ctrip", "fliggy", "tongcheng"],
        seen={"qunar", "ctrip", "fliggy"},
        names=("上海", "东京"), date="2026-11-16",
        codes=("SHA", "NRT"))
    joined = "；".join(notes)
    assert "同程" not in joined, joined
    # 国内域对照：缺同程照注
    notes_dom = _daily_ops_notes(
        ["qunar", "tongcheng"], seen={"qunar"},
        names=("乌鲁木齐", "上海"), date="2026-11-16",
        codes=("URC", "SHA"))
    assert any("同程" in n for n in notes_dom), notes_dom
