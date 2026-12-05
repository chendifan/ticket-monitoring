# -*- coding: utf-8 -*-
"""由轮号钉归并生成的模块（tests/ 归并工程，映射见 _scratch/w2a_mapping.json）。

本文件按主题收拢下列源文件，测试函数名与原实现逐字保留：
- tests/test_v15134_soldier.py

合并约定：import 区去重合并；每个源文件的模块级语句、辅助函数、
fixture 以 `# ---- merged from ... ----` 分段原样保留；
`if __name__ == "__main__"` 块移至文件尾。
"""
from support_webui_src import webui_full_src

import os
import sys


# ---- merged from tests/test_v15134_soldier.py ----

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _src(*rel):
    with open(os.path.join(_ROOT, *rel), encoding="utf-8") as f:
        return f.read()


def test_sustain_bell_note_single_source():
    """S-M-3：🔔 持续达标正文头词面全文件只允许出现 1 次（定义处）。"""
    src = _src("core", "alerter.py")
    assert src.count("🔔 持续达标（电话已提醒过）") == 1, (
        "持续达标词面残留多处裸字面量（改词面只改一处再分叉的温床）")
    assert "_SUSTAIN_HEAD = " in src, "单源常量 _SUSTAIN_HEAD 未定义"


