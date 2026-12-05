# -*- coding: utf-8 -*-
"""由轮号钉归并生成的模块（tests/ 归并工程，映射见 _scratch/w2a_mapping.json）。

本文件按主题收拢下列源文件，测试函数名与原实现逐字保留：
- tests/test_r236_push.py
- tests/test_r244_push.py
- tests/test_r249_push.py
- tests/test_r254_push.py
- tests/test_r257_push.py
- tests/test_r285_push.py
- tests/test_r293_push.py
- tests/test_r304_push_rc_lure.py
- tests/test_r315_push.py
- tests/test_r323_push_pins.py
- tests/test_r329_push.py
- tests/test_v15117_push.py
- tests/test_v15121_push.py
- tests/test_v1589_push.py
- tests/test_v167_push.py
- tests/test_v178_push.py
- tests/test_v199_push.py
- tests/test_v200_push.py
- tests/test_v201_push.py
- tests/test_v225_push.py

合并约定：import 区去重合并；每个源文件的模块级语句、辅助函数、
fixture 以 `# ---- merged from ... ----` 分段原样保留；
`if __name__ == "__main__"` 块移至文件尾。
"""
from support_webui_src import webui_full_src

import core.notifier as nm
import inspect
import json
import logging
import logging as _lg
import os
import pytest
import re
import report
import report as _rep
import report as rep
import sys
import urllib.parse

from core import notifier
from core.alerter import Alerter, _TREND_MISSING_NOTE, _storm_title
from core.models import FlightPrice, Route
from datetime import date, datetime, timedelta
from report import _TBL_TIER_LEGEND, _transfer_layover_line
from types import SimpleNamespace


# ---- merged from tests/test_r236_push.py ----

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def _route(ad=1900, at=1700):
    from core.models import Route as _R
    return _R(from_code="SHA", to_code="URC", from_name="上海",
              to_name="乌鲁木齐", dates=["2026-09-25"],
              alert_direct=ad, alert_transfer=at)


def _sect(direct_price, transfer_price=None, name="MU8369"):
    s = {"date": "2026-09-25", "best_direct": None, "best_transfer": None,
         "seen_plats": ["qunar"]}
    if direct_price:
        bd = {"price": direct_price, "name": name,
              "depTime": "19:55", "arrTime": "01:25", "_platform": "qunar"}
        s["best_direct"] = bd
        # top3 池同填（生产 _build_sections 恒填；图挂兜底 _top3_blocks
        # 明细行嵌 name——污染向量真实可达的载体）
        s["top_direct"] = [bd]
        s["top_transfer"] = []
        s["platform_mins"] = {"qunar": direct_price}
        s["plat_top3"] = {"qunar": [bd]}
    if transfer_price:
        s["best_transfer"] = {"price": transfer_price, "name": "CZ6976转",
                              "depTime": "12:05", "arrTime": "23:50",
                              "transCity": "郑州", "_platform": "ctrip"}
    return [s]


def _alerter(sent):
    class FakeN:
        def send(self, t, d="", **kw):
            sent.append((t, d))
            return True

    import logging as _lg
    return Alerter(_lg.getLogger("t236"), notifier=FakeN(), storage=None,
                   digest=True, user="t")


def _img_down(a, monkeypatch):
    """图挂兜底形态（与 test_push_digest_table_fail_fallback 同款）：
    表格图渲染失败走 _top3_blocks 文本兜底，确定性不渲染 PNG。"""
    import report as _rep

    def _boom(*_a, **_k):
        raise RuntimeError("img down")

    monkeypatch.setattr(_rep, "render_flights_table", _boom)
    monkeypatch.setattr(_rep, "upload_freeimage", lambda p, lg=None: "")


BAD = "MU<8369"






# ---- merged from tests/test_r244_push.py ----

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def _m(t):
    return len(t)


# ---- _summary_lines：消费契约钉 ----

def test_lines_all_fit_no_tail():
    """全容：单行装下全部 bits，无尾注。"""
    out = _rep._summary_lines(_m, ["aaaa"] * 8, 100000)
    assert len(out) == 1 and "等" not in out[0], out


def test_lines_overflow_tail_merged():
    """超容并入形：4 宽位 25 条预算 45 → 3 行×6 条（39）余 7，
    尾注「 ｜ 等7条」恰 45 并回尾行；渲染段=前 18 条原序。"""
    bits = ["b%02dx" % i for i in range(25)]
    out = _rep._summary_lines(_m, bits, 45)
    assert len(out) == 3, out
    assert out[-1].endswith("等7条"), out
    got = out[0].split(" ｜ ") + out[1].split(" ｜ ") \
        + out[2].split(" ｜ ")[:-1]
    assert got == bits[:18], (got, bits[:18])


def test_lines_overflow_tail_own_line():
    """超容独立形：尾注并回超预算（5 宽位行恰满 45，+尾注 51>45）
    → 尾注独立成行，尾注行被调用端渲染不参与切片。"""
    out = _rep._summary_lines(_m, ["aaaaa"] * 25, 45)
    assert out[-1] == "等7条", out
    assert len(out) == 4, out
    got = [s for ln in out[:3] for s in ln.split(" ｜ ")]
    assert got == ["aaaaa"] * 18, got


def test_lines_empty_items():
    """空 items → 无行（调用端 elif 分支语义不变）。"""
    assert _rep._summary_lines(_m, [], 880) == []


def test_lines_max_three_lines_cap():
    """数据行上限 3（尾注行是额外落点不计入）：溢出位全部进尾注
    计数——接受丢弃但留痕，渲染+尾注计数守恒。"""
    bits = ["b%02dx" % i for i in range(40)]
    out = _rep._summary_lines(_m, bits, 45)
    assert out[-1] == "等22条", out                 # 尾注独立成行
    assert len(out) == 4 and len(out[:-1]) <= 3, out  # 数据行 ≤3
    n_rendered = sum(len(ln.split(" ｜ ")) for ln in out[:-1])
    assert n_rendered + 22 == len(bits), (n_rendered, out)


# ---- 结构钉：join 恒纯 + 两路单源 ----

def test_summary_join_stays_pure():
    """join 函数体（docstring 剔除）禁出现「等」标记逻辑（r244 P0
    判例锁面：标记混入 join 即污染按分隔符切片的调用端）。"""
    import ast
    tree = ast.parse(inspect.getsource(_rep._summary_join))
    fn = tree.body[0]
    body = fn.body
    if body and isinstance(body[0], ast.Expr) \
            and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    code = ast.unparse(ast.Module(body=body, type_ignores=[]))
    assert "等" not in code, "标记混入 _summary_join"




# ---- merged from tests/test_r249_push.py ----

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---------- P1-1: 联程双码行剥「/」后段档 ----------

def _fbase():
    return {"_platform": "qunar", "price": 2218,
            "name": "UQ2509/Y87520", "code": "UQ2509/Y87520",
            "depTime": "08:30", "arrTime": "00:40",
            "transCity": "郑州", "layoverT": "1:30"}


def test_flight_line_codeshare_stop_keeps_first_seg():
    from core.alerter import Alerter, _disp_dw
    line = Alerter._fmt_flight_line(dict(_fbase()), idx=2)
    assert "UQ2509/" not in line, "悬垂「UQ2509/」在场（逐字截截码）：%r" % line
    assert "UQ2509" in line, "首段码丢失：%r" % line
    assert _disp_dw(line) <= 40, "行宽 %d 超 40：%r" % (_disp_dw(line), line)


def test_flight_line_codeshare_stop_crossday_keeps_first_seg():
    """停+跨天形态航班号曾整体消失（码截空再舍停）——取票辨识信息。"""
    from core.alerter import Alerter, _disp_dw
    line = Alerter._fmt_flight_line(dict(_fbase(), crossDayDesc="+1天"), idx=2)
    assert "UQ2509" in line, "停+跨天形态航班号整体消失：%r" % line
    assert _disp_dw(line) <= 40, "行宽超 40：%r" % line


def test_flight_line_single_code_no_regress():
    """单码/无「/」行不生成剥段档（与 bare 恒同串=死档）——全码照旧。"""
    from core.alerter import Alerter
    line = Alerter._fmt_flight_line(
        dict(_fbase(), name="UQ2509", code="UQ2509"), idx=2)
    assert "UQ2509" in line and "/" not in line.replace("→", "")


def test_flight_line_codeshare_full_code_survives_when_fits():
    """Soldier P1-1：剥段判据必须折入 bare 地板（全码→首段→逐字截）
    而非独立档置 bare 前——独立档曾吞「bare 全码可放下」档，144 组
    经停/直飞双码行第二段码无谓丢失（修复动机自相矛盾）。"""
    from core.alerter import Alerter
    line = Alerter._fmt_flight_line(
        dict(_fbase(), price=599, transCity="", layoverT=""), idx=1)
    assert "UQ2509/Y87520" in line, (
        "bare 全码可放下时被剥段档吞掉第二段码：%r" % line)
    # 全码放不下时才降首段（双码+停形态既有钉覆盖）


def test_trim_nested_paren_all_levels():
    """Soldier P2-2：剥括号须 while 化——嵌套括号名单轮剥除后仍残留
    孤立「（」（「北京（首都（T3）机场」截断形态）。"""
    from core.alerter import Alerter
    import report
    out = Alerter._section_title("北京（首都（T3）机场）", "上海（虹桥+浦东）",
                                 "10/03~10/09", "08:00-10:00 出发")
    assert out.count("（") == out.count("）"), "嵌套括号残留：%r" % out[:60]
    out2 = report._zero_data_line(
        "北京（首都（T3）机场）→上海（虹桥+浦东）", "2026-10-06")
    assert out2.count("（") == out2.count("）"), "嵌套括号残留：%r" % out2[:60]


# ---------- P2-1: 逐字截剥孤立「（」（三处同轮） ----------

def test_section_title_no_lone_paren():
    from core.alerter import Alerter
    out = Alerter._section_title("乌鲁木齐（地窝堡）", "上海（虹桥+浦东）",
                                 "10/03~10/09", "08:00-10:00 出发")
    assert out.count("（") == out.count("）"), "未配对全角括号：%r" % out[:60]


def test_route_section_title_no_lone_paren():
    import report
    out = report._route_section_title(
        ["乌鲁木齐（地窝堡）", "上海（虹桥+浦东）"], "2026-10-06")
    assert out.count("（") == out.count("）"), "未配对全角括号：%r" % out[:60]


def test_zero_data_line_no_lone_paren():
    import report
    out = report._zero_data_line(
        "乌鲁木齐（地窝堡）→上海（虹桥+浦东）", "2026-10-06")
    assert out.count("（") == out.count("）"), "未配对全角括号：%r" % out[:60]


# ---------- P2-2: last_push.md 写实收 text（与落账同源） ----------

class _FakeResp:
    def __init__(self):
        self.text = '{"errcode":0,"errmsg":"ok"}'

    def json(self):
        return {"errcode": 0, "errmsg": "ok"}


class _CapturePost:
    def __call__(self, url, **kw):
        self.payload = kw.get("json")
        return _FakeResp()


def _mk_notifier():
    n = nm.DingTalkNotifier.__new__(nm.DingTalkNotifier)
    n.logger = logging.getLogger("t249")
    n.last_errcode = None
    n._fail_streak = 0
    n._signed_url = lambda: "http://127.0.0.1/fake-webhook"
    return n




# ---------- P2-3: 日报补 7 天趋势行（能力对称三十§3） ----------

def test_trend_bits_str_wording():
    from core.alerter import _trend_bits_str
    hist = [("t0", 1000, 1000, False, False), ("t1", 840, 900, False, False)]
    assert _trend_bits_str(hist) == "直飞 ↓16%｜中转 ↓10%"
    assert _trend_bits_str(
        [("t0", 1000, 1000, 0, 0), ("t1", 999, 1000, 0, 0)]) == "", (
        "<1% 横盘「→0%」是噪音（线上实锤），整段省略")
    assert _trend_bits_str([]) == ""


def test_trend_block_wording():
    from core.alerter import _trend_block
    assert _trend_block("直飞 ↓16%｜中转 ↓3%") == (
        "> 📉 近7天 直飞 ↓16%｜中转 ↓3%\n\n")
    assert _trend_block("直飞 ↑8%") == "> 📈 近7天 直飞 ↑8%\n\n"
    assert _trend_block("") == ""
    assert _trend_block(None) == ""


def test_alerter_trend_line_consumes_single_source():
    """告警 _trend_line 词面组装走单源（函数体内不再手抄 bits 循环）。"""
    with open(ROOT + "/core/alerter.py", encoding="utf-8") as f:
        src = f.read()
    m = src.index("def _trend_line(self, route, date")
    body = src[m:src.index("\n    def ", m + 10)]
    assert "_trend_line_str(" in body, "_trend_line 未消费词面单源"
    assert "bits = []" not in body, "bits 构造仍手抄在 _trend_line（未单源）"




# ---- merged from tests/test_r254_push.py ----

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))













# ---- merged from tests/test_r257_push.py ----

sys.path.insert(0, __import__("os").path.dirname(
    __import__("os").path.dirname(__import__("os").path.abspath(__file__))))

_DATE = "2026-09-25"
_ROUTES = [
    {"from": "SHA", "to": "URC", "from_name": "上海",
     "to_name": "乌鲁木齐", "dates": [_DATE],
     "alert_direct": 2000, "alert_transfer": 1800,
     "transfer_arrival_max": "02:00"},
]
_ZD_ROUTES = _ROUTES + [
    {"from": "SHA", "to": "SYN", "from_name": "上海",
     "to_name": "三亚", "dates": [_DATE],
     "alert_direct": 1600, "alert_transfer": 0,
     "transfer_arrival_max": "02:00"},
]


def _cfg(routes):
    return {"notifier": {"image_host": {"provider": "freeimage"}},
            "users": [{"name": "u", "routes": routes,
                       "platforms": ["qunar", "ctrip"],
                       "notifier": {"image_host": {"provider": "freeimage"}}}]}


class FakeN:
    def __init__(self):
        self.sent = {}

    def send(self, title, desp="", **kw):
        self.sent["title"], self.sent["desp"] = title, desp
        return True


def _strip_images(desp):
    return re.sub(r"!\[[^\]]*\]\([^)]*\)", "", desp)


@pytest.fixture()
def env(monkeypatch):
    """build_and_push 离线夹具：图床/渲染/明细查询全部桩化，
    _rounds 按 (from,to) 分派（三亚=零数据，上海→乌鲁木齐=旧代
    3 位低价样本供 p7 参照回算）。"""
    import report as rep
    seen = {"rounds": []}

    def _rounds(db, fc, tc, d, am, **kw):
        seen["rounds"].append((fc, tc, d))
        if (fc, tc) == ("SHA", "SYN"):
            return []
        return [(datetime(2026, 9, 20, 8, 0), 576.0, None)]

    monkeypatch.setattr(rep, "_rounds", _rounds)
    monkeypatch.setattr(rep, "prepare_round_charts",
                        lambda c, lg, *a, **k: {("SHA", "URC", _DATE):
                                                "http://x/t.png"})
    monkeypatch.setattr(rep, "render_flights_table", lambda *a, **k: None)
    monkeypatch.setattr(rep, "upload_freeimage",
                        lambda p, lg: "http://x/f.png")
    return {"rep": rep, "seen": seen}










# ---- 备案② bare 档半截码（token 边界律投影） ----

def test_flight_line_bare_cut_at_code_token_boundary():
    """bare 地板档逐字截截进字母数字段=半截码（「川航3U8」形，真函数
    网格实证三形态；三十一§2 token 边界律投影）——截点落码段中时整
    token 回退（丢整段码优于半截噪音，价格+时刻+跨天地板恒落位）。"""
    from core.alerter import Alerter, _disp_dw
    f = {"price": 9876, "name": "川航3U8863", "code": "川航3U8863",
         "depTime": "17:55", "arrTime": "18:50", "crossDayDesc": "+1天",
         "_platform": "qunar", "transCity": "郑州", "layoverT": "2:05"}
    line = Alerter._fmt_flight_line(f, 1)
    assert "川航3U8" not in line, "半截码在场：" + line
    assert "川航" in line, "CJK 名前缀随整 token 回退丢失：" + line
    assert "￥9876" in line and "17:55→18:50" in line and "+1天" in line, line
    assert _disp_dw(line) <= 40, line
    # 全字母数字码（裸航班号行）：码要么完整在、要么整 absent——
    # 无半截第三形态（放得下时全码照常在，子串断言不成立）
    f2 = dict(f, name="3U8863", code="3U8863")
    line2 = Alerter._fmt_flight_line(f2, 1)
    assert "3U8863 17:55" in line2 or "￥9876 17:55" in line2, \
        "半截码形态：" + line2
    assert _disp_dw(line2) <= 40, line2


# ---- 备案③ 日报图挂兜底容量对齐（[:3]→[:5]，与告警 _top3_blocks 同量） ----

def test_daily_fallback_top5_capacity_aligned():
    """日报图挂文本兜底两池各取 5 行——v15133 立项语义=TOP5（与告警
    路径 _top3_blocks[:5] 能力对称），实现曾 [:3] 漂移。"""
    from report import _daily_top_fallback
    pool = [{"price": 1000 + k, "name": "南航CZ697%d" % k,
             "code": "CZ697%d" % k, "depTime": "10:00", "arrTime": "15:00",
             "_platform": "qunar", "transCity": ""} for k in range(6)]
    out = _daily_top_fallback(pool, [])
    assert out.count("CZ697") == 5, "兜底容量应=5（告警侧同量）：" + out


# ---- merged from tests/test_r285_push.py ----

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def _al():
    from core.alerter import Alerter
    return Alerter(logging.getLogger("r285"), storage=None)


def _disp_dw(s):
    from core import alerter as _a
    return _a._disp_dw(s)


# ---- T1 P2-1 bare_mk 收域到 ∈hits ----

def _fire_base(**kw):
    f = {"name": "海航｜海南航空HU7815", "code": "HU7815", "price": 1595,
         "depTime": "19:55", "arrTime": "01:25", "crossDayDesc": "+1天",
         "_platform": "qunar"}
    f.update(kw)
    return f


class TestBareMkScopedToHits:
    """bare_mk 保码剥跨天档的启用域=「该行 ∈ hits」（hits 区 seg 行
    承载时刻+跨天）；非命中 🔥 行跨天恒保到地板。"""

    def test_non_hit_fire_row_keeps_cross(self):
        """TOP5 次优达标 🔥 行（非 hits）：跨天恒保（消息内无第二承载
        位——旧形态剥掉=误判当日达破口）。码在病理宽度下整码丢弃是
        既定地板语义（三十一§2，r257 钉面），本钉锁跨天恒保与无半截。"""
        ln = _al()._fmt_flight_line(_fire_base(), 2, "🔥 ")
        assert "+1天" in ln, ln
        assert _disp_dw(ln) <= 40, ln

    def test_hit_fire_row_keeps_code_drops_cross(self):
        """∈hits 的 🔥 行：hits 区 seg 行承载时刻+跨天，保码剥跨天
        语义保持（r283 P2-1 立项语义收域后不变）。"""
        ln = _al()._fmt_flight_line(_fire_base(), 1, "🔥 ", in_hits=True)
        assert "HU7815" in ln, ln
        assert "+1天" not in ln, ln
        assert _disp_dw(ln) <= 40, ln

    def test_non_hit_wide_name_cross_floor_and_no_half_code(self):
        """病理宽名非命中 🔥 行：跨天恒保到地板 + 无半截码（三十一§2）
        + 预算恒达标——跨天保全不得靠超宽实现。"""
        ln = _al()._fmt_flight_line(
            _fire_base(name="川航3U8863", code="川航3U8863", price=9876),
            2, "🔥 ")
        assert "+1天" in ln, ln
        assert _disp_dw(ln) <= 40, ln

    def test_top3_blocks_scopes_bare_mk_to_best_only(self):
        """接线行为钉：_top3_blocks 对 best（∈hits）传 in_hits=True、
        次优 🔥 行不传——同消息内两行分工：best 行码保跨天让位
        （hits 区 seg 承载）、次优行跨天恒保。"""
        a = _al()
        route = SimpleNamespace(
            from_code="SHA", to_code="URC", from_name="上海",
            to_name="乌鲁木齐", alert_direct=1700, alert_transfer=0,
            transfer_baggage="", transfer_arrival_max="02:00",
            dep_time_min="", dep_time_max="")
        best = _fire_base(price=1600, name="海航HU7815",
                          depTime="21:10", arrTime="02:35")
        second = _fire_base(price=1650, name="国航CA1295", code="CA1295",
                            depTime="19:55", arrTime="01:25")
        s = {"date": "2026-10-27", "best_direct": best,
             "top_direct": [best, second], "best_transfer": None,
             "top_transfer": [], "seen_plats": ["qunar"],
             "all_flights": [best, second]}
        desp = a._top3_blocks(route, [s])
        b_line = [l for l in desp.split("\n\n") if "HU7815" in l]
        s_line = [l for l in desp.split("\n\n") if "19:55" in l]
        assert b_line and s_line, desp
        # best ∈ hits：hits 区 seg 行承载跨天，TOP3 行保码剥跨天
        assert "+1天" not in b_line[0], b_line[0]
        # 次优 🔥 行不在 hits：跨天恒保（修复断言）
        assert "+1天" in s_line[0], s_line[0]


# ---- T2 P2-2 档序对齐（经X 不先于停X 丢） ----

def _transfer_base(**kw):
    f = {"price": 870, "name": "南航CZ6949/HO1108",
         "code": "CZ6949/HO1108", "depTime": "08:30", "arrTime": "20:00",
         "crossDayDesc": "", "transCity": "郑州", "layoverT": "2:05",
         "totalDuration": "11时30分", "_platform": "ctrip"}
    f.update(kw)
    return f


class TestViaOrderAlignedWithSegChain:
    """停多久必配经哪（配对不变量）：任何降级档输出行含「 停」⟹
    含经郑州——seg 链档序（丢停留时长→丢经停城市→保时刻跨天）投影
    到 TOP3 行降级链。"""

    @pytest.mark.parametrize("name", [
        "MU6716",
        "南航CZ6949",
        "南航CZ6949/HO1108",
        "海南航空｜金鹏航空Y87519",
        "中国联合航空KN5977｜中联航KN5977超长双名形态",
    ])
    @pytest.mark.parametrize("cross,lay", [("", "2:05"),
                                           ("+1天", "2:05"),
                                           ("+1天", "22:55")])
    def test_stop_always_paired_with_via(self, name, cross, lay):
        ln = _al()._fmt_flight_line(
            _transfer_base(name=name, code=name, crossDayDesc=cross,
                           layoverT=lay), 1)
        assert _disp_dw(ln) <= 40, ln
        if " 停" in ln:
            assert "经郑州" in ln, f"裸停无城市（不知停哪）：{ln!r}"
        if cross:
            assert cross in ln, f"跨天恒保到地板：{ln!r}"

    def test_stop_never_naked_in_deep_band(self):
        """深降级带不产「裸停」（停X 无经X 配对）——旧 slim3 带
        「…20:00 停2:05（携程）」形态（城市先于时长被丢，兜底区只见
        停多久不知停哪）翻案；40 半角下经X+停X+渠道同框本属稀有，
        实效锁语义：停X 或与经X 同框、或整段让位。"""
        a = _al()
        f = _transfer_base(name="南航CZ6949", code="CZ6949")
        ln = a._fmt_flight_line(f, 1)
        assert _disp_dw(ln) <= 40, ln
        assert " 停" not in ln or "经郑州" in ln, ln

    def test_long_name_band_keeps_via_after_stop_dropped(self):
        """骨架/地板带（名字段让位后）：经X 仍在（舍停先于舍经，
        城市辨识不先于时长量化被丢）。"""
        a = _al()
        f = _transfer_base(name="海南航空｜金鹏航空Y87519双名长形态",
                           code="Y87519")
        ln = a._fmt_flight_line(f, 1)
        assert "Y87519" in ln and "经郑州" in ln, ln
        assert _disp_dw(ln) <= 40, ln

    def test_bare_drops_stop_before_via(self):
        """bare 档超宽：先舍停X（时长量化）保经X（城市辨识）——
        seg 链同律；经X 只在码放不下时最后让位，跨天恒保。"""
        a = _al()
        f = _transfer_base(name="中国联合航空KN5977｜中联航KN5977长双名",
                           code="KN5977/KN1234", crossDayDesc="+1天",
                           layoverT="2:05")
        ln = a._fmt_flight_line(f, 1)
        assert _disp_dw(ln) <= 40, ln
        assert "+1天" in ln, f"跨天恒保：{ln!r}"


# ---- T3 P3-1 降级 mini 行挂航线短名 ----

class TestMiniRouteTag:
    """整节降级替身语境（minis 顶替全节文本）：mini 行头部带航线短名
    「📍 广→乌 10/27」——离链辨识归属；节内第 2+ 日期语境（默认）
    不带（上方 #### 标题托底，常态不加状态标识律）。"""

    def _payload_many_routes(self):
        """多航线把节预算吃爆，触发整节降级替身（minis 顶替全节）。"""
        a = _al()
        from core.models import Route as _R
        cities = [("广州", "乌海", "CAN", "WUA"),
                  ("上海", "乌鲁木齐", "SHA", "URC"),
                  ("北京", "西安", "BJS", "SIA"),
                  ("成都", "杭州", "CTU", "HGH"),
                  ("深圳", "昆明", "SZX", "KMG"),
                  ("重庆", "南京", "CKG", "NKG"),
                  ("武汉", "青岛", "WUH", "TAO"),
                  ("长沙", "厦门", "CSX", "XMN"),
                  ("南京", "兰州", "NKG", "LHW"),
                  ("天津", "贵阳", "TSN", "KWE"),
                  ("合肥", "宁波", "HFE", "NGB"),
                  ("郑州", "海口", "CGO", "HAK"),
                  ("济南", "大连", "TNA", "DLC"),
                  ("太原", "南宁", "TYN", "NNG"),
                  ("南昌", "石家庄", "KHN", "SJW"),
                  ("长春", "银川", "CGQ", "INC"),
                  ("哈尔滨", "西宁", "HRB", "XNN"),
                  ("沈阳", "拉萨", "SHE", "LXA"),
                  ("呼和浩特", "桂林", "HET", "KWL"),
                  ("无锡", "丽江", "WUX", "LJG"),
                  ("烟台", "佛山", "YNT", "FUO"),
                  ("温州", "包头", "WNZ", "BAV"),
                  ("珠海", "洛阳", "ZUH", "LYA"),
                  ("泉州", "榆林", "JJN", "UYN")]
        rs = []
        # r318 心跳轻量化随迁：整节降级替身的载体在达标/回落轮（未达标
        # 轮 desp 压缩为单行 KPI 摘要恒低于预算，无降级面）——夹具改
        # 达标价（1650+k ≤ 1700+k 线）触发全量小节的预算竞争，钉面
        # 语义不变
        for k, (fn, tn, fc, tc) in enumerate(cities):
            r = _R(from_code=fc, to_code=tc, from_name=fn, to_name=tn,
                   dates=["2026-10-27", "2026-10-28"],
                   alert_direct=1700 + k, alert_transfer=1500 + k)

            def _sec(date, dp):
                return {"date": date,
                        "best_direct": {"price": dp, "name": "CZ3341",
                                        "depTime": "08:00",
                                        "arrTime": "11:20",
                                        "_platform": "qunar"},
                        "best_transfer": None, "seen_plats": ["qunar"]}

            rs.append((r, [_sec("2026-10-27", 1650 + k),
                           _sec("2026-10-28", 1655 + k)]))
        return a._digest_payload(rs, fresh=True)

    def test_demoted_mini_rows_carry_route_tag(self):
        import re as _re
        p = self._payload_many_routes()
        d = p["desp"]
        # r318 心跳轻量化随迁：达标多航线轮的预算让位由 hits 行区
        # 主导（sec 节超共享池转 mini 替身）——降级说明行走
        # hit_demoted 态 mid 档「命中行仅价格」；「仅列关键价」full
        # 档的可达面（未达标全量小节降级）已随轻量化退役
        assert "航线较多" in d, "夹具未触发降级，先修夹具"
        # 降级替身与命中行带航线短名——离链可辨识；前段完整节走全名
        # 标题不降级。断言按「📍 短名 日期」模式计数，不锚具体航线
        # （预算边界上最末节可能整体让位静默消失）
        tagged = _re.findall(r"📍 .→. \d{2}/\d{2}", d)
        assert len(tagged) >= 4, f"带航线短名的降级 mini 行不足: {tagged!r}"

    def test_in_section_mini_rows_untagged(self):
        """节内第 2+ 日期语境：mini 行不带航线短名（标题托底）——
        旧行为零变化。
        r318 随迁：📍 日期标签载体在全量小节，夹具改达标轮。"""
        a = _al()
        from core.models import Route as _R
        r = _R(from_code="CAN", to_code="WUA", from_name="广州",
               to_name="乌海", dates=["2026-10-27", "2026-10-28"],
               alert_direct=1900, alert_transfer=1700)

        def _sec(date, dp):
            return {"date": date,
                    "best_direct": {"price": dp, "name": "CZ3341",
                                    "depTime": "08:00", "arrTime": "11:20",
                                    "_platform": "qunar"},
                    "best_transfer": None, "seen_plats": ["qunar"]}

        p = a._digest_payload(
            [(r, [_sec("2026-10-27", 1800), _sec("2026-10-28", 1820)])],
            fresh=True)
        d = p["desp"]
        assert "📍 10/28" in d, d
        assert "📍 广→乌" not in d, d


# ---- T4 P3-2 日报兜底补渠道最低段 ----

class TestDailyMarketFallback:
    def test_lines_shape_and_budget(self):
        from report import _daily_market_fallback
        out = _daily_market_fallback(
            {"qunar": (1660.0, True), "ctrip": (1700.0, True),
             "fliggy": (1710.0, True)})
        assert "- 去哪儿 最低 ￥1660" in out, out
        assert "- 携程 最低 ￥1700" in out, out
        assert "- 飞猪 最低 ￥1710" in out, out
        for ln in out.strip().split("\n\n"):
            assert _disp_dw(ln) <= 40, ln

    def test_empty_pmins_silent(self):
        from report import _daily_market_fallback
        assert _daily_market_fallback({}) == ""



# ---- T5 P3-4 预览注插入 @ 段之前 ----

def _lum(rgb):
    def _c(c):
        c /= 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (_c(x) for x in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _ratio(fg, bg):
    lf, lb = _lum(fg), _lum(bg)
    hi, lo = max(lf, lb), min(lf, lb)
    return (hi + 0.05) / (lo + 0.05)


def _qual_row_bg():
    """达标行底色真值：从 report.py 源码正则提取（qual 分支整行
    rectangle 的 fill 字面量），不硬编码——调色日钉随新值复算。"""
    src = inspect.getsourcefile(report)
    with open(src, "rb") as fh:
        text = fh.read().decode("utf-8", errors="ignore")
    # 行尾归一：Windows autocrlf 工作树是 CRLF，钉锁字面量形态不锁
    # 换行表示（否则新鲜 clone 恒红而 CI 恒绿=环境脆弱钉）
    text = text.replace("\r\n", "\n")
    m = re.search(
        r"fill=\((\d+),\s*(\d+),\s*(\d+)\)\)\n\s*elif alt % 2:", text)
    assert m, "达标行底字面量形态迁移（qual rectangle 正则失配，钉需随形态改写）"
    return tuple(int(x) for x in m.groups())






# ---- merged from tests/test_r304_push_rc_lure.py ----

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _rsrc(name="report.py"):
    return open(os.path.join(_BASE, name), encoding="utf-8").read()


def _flight(**kw):
    f = {"price": 2150, "name": "东航MU8352", "code": "MU8352",
         "depTime": "08:20", "arrTime": "11:35", "_platform": "ctrip"}
    f.update(kw)
    return f


# ---------------------------------------------------------------- _rc_word







# ---------------------------------------------------------------- 槽位注册





# ---------------------------------------------------------------- 丢档链



# ---------------------------------------------------------------- 行为钉





# ---- merged from tests/test_r315_push.py ----

_C_QUAL = _rep.C_QUAL          # (14, 131, 69) 达标绿
_BODY_Y0, _BODY_Y1 = 64, 400   # 图体区（顶部小注 <64、底部小注 >400 排除）


def _count_qual(path):
    """图体区达标绿像素计数（RGB 距离 ≤30 容差，抗 LANCZOS 扩散）。"""
    from PIL import Image
    img = Image.open(path).convert("RGB")
    w, h = img.size
    px = img.load()
    n = 0
    for y in range(_BODY_Y0, min(_BODY_Y1, h)):
        for x in range(w):
            r, g, b = px[x, y]
            if abs(r - _C_QUAL[0]) <= 30 and abs(g - _C_QUAL[1]) <= 30 \
                    and abs(b - _C_QUAL[2]) <= 30:
                n += 1
    return n


def _render(vals, qd, name, tmp_path):
    from datetime import datetime, timedelta
    t0 = datetime(2026, 10, 10, 8, 0, 0)
    ser = [(t0 + timedelta(minutes=30 * i), vals[i], None, qd[i], False)
           for i in range(len(vals))]
    out = str(tmp_path / name)
    _rep.render_chart(ser, "吞环对照", thresholds=(1800.0, 0.0), out_path=out)
    assert os.path.isfile(out)
    return out




# ---- P2-1 direct 组空态词面 ----------

def test_direct_group_empty_note_not_transfer_wording():
    """空态词面按 kind 分派单源：direct 组空态说「未回直飞班次」，
    不复用中转归因词面——「直飞最优」组头下印「未回中转班次」是词面
    与组语义颠倒（日报 directs 空+mkt 非空形态生产可达）。"""
    note = _rep._group_empty_note("direct", 0, None)
    assert "中转" not in note
    assert "直飞" in note


def test_direct_group_empty_note_skips_transfer_constraints():
    """direct 组即使带 meta（衔接下限/到达约束）也不拼中转判据段——
    「衔接≥N 分钟·02:00 前到达」对直飞组是错位约束词面。"""
    note = _rep._group_empty_note("direct", 90, "02:00")
    assert "衔接" not in note and "到达" not in note
    assert "直飞" in note


def test_transfer_group_empty_note_unchanged():
    """transfer 组空态三档词面原样（r271 单源钉语义不丢）：双约束
    缺省归因渠道未回中转班次、带约束拼约束段。"""
    assert "中转" in _rep._group_empty_note("transfer", 0, None)
    note = _rep._group_empty_note("transfer", 90, "02:00")
    assert "衔接≥90 分钟" in note and "02:00 前到达" in note




# ---- P2-2 日报兜底分支图例（RED 先行）----------



# ---- merged from tests/test_r323_push_pins.py ----

sys.path.insert(0, __import__("os").path.dirname(
    __import__("os").path.dirname(__import__("os").path.abspath(__file__))))

_DATE = "2026-09-25"
_ROUTES = [
    {"from": "SHA", "to": "URC", "from_name": "上海",
     "to_name": "乌鲁木齐", "dates": [_DATE],
     "alert_direct": 2000, "alert_transfer": 1800,
     "transfer_arrival_max": "02:00"},
]


def _cfg(routes):
    return {"notifier": {"image_host": {"provider": "freeimage"}},
            "users": [{"name": "u", "routes": routes,
                       "platforms": ["qunar", "ctrip"],
                       "notifier": {"image_host": {"provider": "freeimage"}}}]}


class FakeN:
    def __init__(self):
        self.sent = {}

    def send(self, title, desp="", **kw):
        self.sent["title"], self.sent["desp"] = title, desp
        return True


def test_transfer_layover_line_tokens():
    """token 链（单源）：停[·二段]。跨楼 token 不在此链（挂到达列，
    挤进本链会随中转列宽截断面常态被吃——目检实录）。"""
    f = {"layoverT": "2:05", "lay2dep": "14:30",
         "transGoDate": "2027-01-30",
         "transTerminal": "T1", "transDepTerminal": "T2"}
    assert _transfer_layover_line(f) == "停2:05·二段01-30 14:30"
    assert _transfer_layover_line({"layoverT": "2:05"}) == "停2:05"
    assert _transfer_layover_line(
        {"layoverT": "1:10", "lay2dep": "16:30"}) == "停1:10·二段16:30"
    assert _transfer_layover_line({"transTerminal": "T1"}) == ""
    assert _transfer_layover_line({}) == ""






def test_trend_missing_note_single_source():
    """对账注词面单源在 alerter（日报 import 消费，零手抄第二份）。"""
    assert _TREND_MISSING_NOTE == "> ⚠️ 近7天趋势暂缺"
    with open("core/alerter.py", encoding="utf-8") as f:
        assert f.read().count("近7天趋势暂缺") == 1
    with open("report.py", encoding="utf-8") as f:
        assert "近7天趋势暂缺" not in f.read()


def test_tbl_tier_legend_purchasability_note():
    """图例带「未必可出手」购买性语义（行情破线档动作语义入图）。"""
    assert "未必可出手" in _TBL_TIER_LEGEND


# ---- merged from tests/test_r329_push.py ----

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_LOG = logging.getLogger("t_r329_push")
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _fp(price, name, dpt, art, trans="", cross="", plat="qunar",
        dep="2026-11-16", **over):
    d0 = date.fromisoformat(dep)
    days = 1 if cross == "+1天" else (2 if cross == "+2天" else 0)
    f = {"price": price, "name": name, "code": name, "depTime": dpt,
         "arrTime": art, "depDate": dep,
         "arrDate": str(d0 + timedelta(days=days)),
         "transCity": trans, "crossDayDesc": cross,
         "totalDuration": "6时", "_platform": plat}
    f.update(over)
    return f


def _ps(plist, fc, tc, d):
    return [FlightPrice(platform=f["_platform"], from_city=fc, to_city=tc,
                        depart_date=d, price=f["price"],
                        extra=json.dumps([f], ensure_ascii=False))
            for f in plist]


class _FakeN:
    def __init__(self):
        self.calls = []

    def send(self, t, d, launch=""):
        self.calls.append((t, d, launch))
        return True


# ---- P1-1：shareAirline 单独在场「承运·」档（webui 同语言三档）----



# ---- P2-3：舱码括注门扩国际段级值域（webui 任意非空即显对齐）----



# ---- P2-1：日历价行空时刻跳过 seg 段（生产 13 条推送裸「> →」根治）----

def test_calendar_row_never_enters_push_hits():
    a = Alerter(_LOG, notifier=_FakeN(), storage=None, digest=True,
                storm_repeat=1, user="演练")
    r = Route(from_code="PVG", to_code="NRT", from_name="上海",
              to_name="东京", dates=["2026-11-16"],
              alert_direct=3000, alert_transfer=0)
    # 日历最低价行：name=「日历最低价」、时刻双空。它不是可出手机票，
    # 不得进入推送分类池/命中，也不得产出「日历最低价 →」空段。
    p = _ps([_fp(2580, "日历最低价", "", "", plat="ctrip")],
            "PVG", "NRT", "2026-11-16")
    assert a._build_sections(r, p) == []
    # 同一轮里的正常航班仍必须命中（守卫不误杀真实低价）
    r2 = Route(from_code="NRT", to_code="PVG", from_name="东京",
               to_name="上海", dates=["2026-11-16"],
               alert_direct=3000, alert_transfer=0)
    p2 = _ps([_fp(2620, "东航MU524", "15:10", "18:25", plat="qunar")],
             "NRT", "PVG", "2026-11-16")
    built = [(r, a._build_sections(r, p)), (r2, a._build_sections(r2, p2))]
    pv = a._digest_payload(built, fresh=True,)
    desp = pv["desp"]
    # 裸「> →」零信息段绝迹（含「> →(+1天)」变体）
    assert "> →" not in desp, desp
    assert "日历最低价 →" not in desp, desp
    # 正常航班命中且 seg 完整；日历航线不冒充命中
    assert "🔥" in desp and "东→上" in desp, desp[-400:]
    assert "15:10→18:25" in desp


# ---- P2-4：机场码辨识槽（国际 city 级查询 PVG/SHA 分辨）----



# ---- P3-1：风暴标题保尾「等N条」计数 ----

def test_p31_storm_title_keeps_count_tail():
    # 主推标题（≤51 字符主体+「等21条」尾）：风暴前缀拼入后
    # 「等N条」规模感知不再被切点吃掉
    body = "上海→洛阳 11/16 · 北京→上海 11/17 · 成都→拉萨 11/18" \
           " · 西安→昆明 11/19 · 广州→厦门 11/20"
    full = body + "等21条"
    t = _storm_title(2, 3, full)
    assert t.startswith("📞 达标提醒 2/3 ")
    assert len(t) <= 60, (len(t), t)
    assert t.endswith("等21条"), t
    # 短标题（不触发截断）原样保留
    t2 = _storm_title(1, 3, "上海→洛阳 11/16")
    assert t2 == "📞 达标提醒 1/3 上海→洛阳 11/16"
    # 无计数尾的长标题：旧切法行为不变
    t3 = _storm_title(2, 3, body)
    assert len(t3) <= 60 and t3.startswith("📞 达标提醒 2/3 ")


# ---- merged from tests/test_v15117_push.py ----

def test_plat_tag_tie_precedes_stale():
    from report import _plat_tag
    cn = {"tongcheng": "同程", "qunar": "去哪儿"}
    # tie+stale 同现：tie 前置（被截的恒是 stale 尾段）
    assert _plat_tag({"_platform": "tongcheng", "_tie_n": 2,
                      "_stale_h": 99.0}, cn) == "同程·同价×2·99h前"
    # 无 stale / 无 tie 行形态不变
    assert _plat_tag({"_platform": "tongcheng", "_tie_n": 3}, cn) == \
        "同程·同价×3"
    assert _plat_tag({"_platform": "tongcheng", "_stale_h": 1.0}, cn) == \
        "同程·1h前"
    assert _plat_tag({"_platform": "qunar"}, cn) == "去哪儿"


def test_plat_full_tie_precedes_stale():
    # 文本版同序：两段同现时 tie 必在 stale 前；全形态超 40 半角走
    # 骨架档（渠道·同价×N）时 stale 可丢、tie 必保
    from core.alerter import Alerter
    f = {"_platform": "tongcheng", "_tie_n": 2, "_stale_h": 99.0,
         "price": 900, "name": "9C6928", "depTime": "08:30",
         "arrTime": "11:20"}
    line = Alerter._fmt_flight_line(f, idx=1)
    i_tie, i_stale = line.find("同价×2"), line.find("99h前")
    if i_stale >= 0:
        assert 0 <= i_tie < i_stale
    else:
        assert i_tie >= 0


# ---- merged from tests/test_v15121_push.py ----

# ==================== P1-1 / P2-5 / P2-2: 日报图注与词面 ====================

_ROUTE = {"from": "SHA", "to": "URC", "from_name": "上海",
          "to_name": "乌鲁木齐", "dates": ["2026-09-25"],
          "alert_direct": 2000, "alert_transfer": 1800,
          "transfer_arrival_max": "02:00"}
_FLIGHTS = [
    {"price": 2690, "transCity": "", "_platform": "qunar"},
    {"price": 2150, "transCity": "郑州", "depTime": "12:05",
     "arrTime": "00:35", "arrDate": "2026-09-26", "_platform": "ctrip"},
]


def _daily_cfg():
    return {"notifier": {"image_host": {"provider": "ghimg"}},
            "users": [{"name": "u", "routes": [_ROUTE],
                       "notifier": {"image_host": {"provider": "ghimg"}}}]}


def _build_daily(monkeypatch):
    import report as rep
    monkeypatch.setattr(rep, "prepare_round_charts",
                        lambda c, lg, *a, **k: {("SHA", "URC", "2026-09-25"):
                                       "http://x/t.png"})
    monkeypatch.setattr(rep, "_route_latest_flights",
                        lambda db, fc, tc, d, **kw: _FLIGHTS)
    monkeypatch.setattr(rep, "render_flights_table", lambda *a, **k: None)
    monkeypatch.setattr(rep, "upload_chart", lambda p, c, lg: "http://x/t.png")
    sent = {}

    class FakeN:
        def send(self, title, desp="", **kw):
            sent["desp"] = desp
            return True

    ok = rep.build_and_push(_daily_cfg(), logging.getLogger("t"),
                            FakeN(), user="u")
    assert ok and sent.get("desp")
    return sent["desp"]


class TestDailyTableHeading:
    """P1-1：日报明细表图行前必须有档位图注（图例就近律）；
    P2-5：alt 词面与主推送同词「明细总表」。"""






# ==================== P1-2: 达标日期小节置顶 ====================

class TestHitSectionFirst:
    """同航线多日期：达标日期 section 排前（组内稳定排序）。"""

    def _two_date_payload(self):
        import logging as _lg
        from core.alerter import Alerter
        from core.models import Route as _R
        a = Alerter(_lg.getLogger("t"), storage=None, digest=True)
        r = _R(from_code="SHA", to_code="URC", from_name="上海",
               to_name="乌鲁木齐", dates=["2026-10-05", "2026-10-06"],
               alert_direct=1900, alert_transfer=1700)

        def _sec(date, direct_price):
            return {"date": date, "best_direct": None,
                    "best_transfer": None, "seen_plats": ["qunar"],
                    "best_direct": {"price": direct_price,
                                    "name": "MU8369",
                                    "depTime": "19:55",
                                    "arrTime": "01:25",
                                    "_platform": "qunar"}
                    if direct_price else None}

        # 列表序：10/05（1950 未达标）在前、10/06（1800 达标）在后
        return a._digest_payload(
            [(r, [_sec("2026-10-05", 1950), _sec("2026-10-06", 1800)])],
            fresh=True,)

    def test_hit_date_section_before_non_hit(self):
        p = self._two_date_payload()
        d = p["desp"]
        # 达标日期 10/06 得完整 KPI（￥1800 带 🎯），未达标 10/05
        # 降 mini 行（￥1950）——达标信息须在前
        i_hit = d.find("￥1800")
        i_plain = d.find("￥1950")
        assert i_hit != -1 and i_plain != -1
        assert i_hit < i_plain, "达标日期小节应排在未达标日期之前"
        assert "📍 10/05" in d, "未达标日期保留 mini 行不丢覆盖"

    def test_date_span_keeps_calendar_order(self):
        """小节标题日期跨度按日历序（重排后不得出现 10/06-10/05）。"""
        p = self._two_date_payload()
        assert "10/06-10/05" not in p["desp"]
        assert "10/05-10/06" in p["desp"]

    def test_stable_when_no_hits(self):
        """无达标轮：日期序原样（稳定排序零扰动）。"""
        import logging as _lg
        from core.alerter import Alerter
        from core.models import Route as _R
        a = Alerter(_lg.getLogger("t"), storage=None, digest=True)
        r = _R(from_code="SHA", to_code="URC", from_name="上海",
               to_name="乌鲁木齐", dates=["2026-10-05", "2026-10-06"],
               alert_direct=1000, alert_transfer=900)

        def _sec(date):
            return {"date": date, "best_direct": {"price": 1950,
                    "name": "MU8369", "depTime": "19:55",
                    "arrTime": "01:25", "_platform": "qunar"},
                    "best_transfer": None, "seen_plats": ["qunar"]}

        p = a._digest_payload(
            [(r, [_sec("2026-10-05"), _sec("2026-10-06")])],
            fresh=False,)
        d = p["desp"]
        assert d.find("10/05") < d.find("10/06")


# ==================== P2-4: 强提醒通道死链词 ====================

_DESP_TAIL = ("> 🎯直飞 ￥1540　线￥1700　已达标\n\n"
              "> 乌→上 10/06 · 携程 · 低￥160 · "
              "[打开携程](https://flights.ctrip.com/x)")

class TestDeadJumpWord:
    """[打开XX](url) 进纯文本通道剥壳后是死文字，按动词前缀整段剥。"""






# ---- merged from tests/test_v1589_push.py ----

def _dw(s):
    from core.alerter import _disp_dw
    return _disp_dw(s)


# ---- ServerChan：发送端截断留痕 ----

class _FakeUrlResp:
    def read(self):
        return b'{"code":0}'

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _sc_send(monkeypatch, tmp_path, desp):
    """捕获 ServerChan 实际发出的 desp（零网络）。"""
    cap = {}

    def fake_urlopen(req, timeout=None):
        cap["req"] = req
        return _FakeUrlResp()

    monkeypatch.chdir(tmp_path)   # push_history 落 CWD logs/
    monkeypatch.setattr(nm.urllib.request, "urlopen", fake_urlopen)
    n = nm.ServerChanNotifier("SCT_test", logging.getLogger("t"))
    n.send("t", desp)
    qs = urllib.parse.parse_qs(cap["req"].data.decode("utf-8"))
    return qs["desp"][0]








# ---- 钉钉：无链分支尾注词面去重 ----

class _FakeResp:
    def json(self):
        return {"errcode": 0, "errmsg": "ok"}


class _CapturePost:
    def __call__(self, url, **kw):
        self.payload = kw.get("json")
        return _FakeResp()






# ---- _cross_compare：头行终档守卫 ----

def test_cross_compare_head_long_name_fits_40():
    """双航司长名+日期+结论（45 半角实发形态）：头行逐行 ≤40 半角，
    航班号与结论保留（地板档=航班号+价格结论，核心判据最小集）。"""
    from core.alerter import Alerter as _A
    base = {"code": "HU7849", "depTime": "08:15", "arrTime": "12:40",
            "depDate": "2026-10-05", "arrDate": "2026-10-05",
            "transCity": "", "crossDayDesc": ""}
    secs = [{"date": "2026-10-05", "pool": [
        dict(base, name="新海航｜海南航空HU7849", price=2546,
             _platform="qunar"),
        dict(base, name="新海航｜海南航空HU7849", price=2746,
             _platform="ctrip")]}]
    secs.append({"date": "2026-10-06", "pool": [
        dict(base, depDate="2026-10-06", name="新海航｜海南航空HU7849",
             price=2688, _platform="qunar"),
        dict(base, depDate="2026-10-06", name="新海航｜海南航空HU7849",
             price=2888, _platform="ctrip")]})
    txt = _A._cross_compare(secs)
    assert txt
    for ln in txt.splitlines():
        assert _dw(ln) <= 40, f"头行超宽 {ln!r} ({_dw(ln)} 半角)"
    head_ln = next(ln for ln in txt.splitlines() if "💰" in ln)
    assert "HU7849" in head_ln, "地板档丢航班号"


# ---- _ops_fallbacks：地板档全角感知截 ----

def test_ops_fallbacks_floor_cjk_width_safe():
    """全 CJK 长注（无冒号形态）：末档地板按 _disp_dw 预算截，
    恒 ≤40 半角（字符数截曾 47 半角超宽）。"""
    from core.alerter import _ops_fallbacks
    tiers = _ops_fallbacks("航变免费退改与直挂标注缺失" * 4)
    assert tiers
    assert _dw(tiers[-1]) <= 40, \
        f"地板档超宽 {tiers[-1]!r} ({_dw(tiers[-1])} 半角)"


def test_ops_fallbacks_floor_colon_head_width_safe():
    """冒号形态：地板保前缀——前缀本身超长时按宽截，恒 ≤40。"""
    from core.alerter import _ops_fallbacks
    n = "超长事由前缀不需要这么长但是为了测试宽度守卫必须写满：" + "内容" * 30
    tiers = _ops_fallbacks(n)
    assert tiers
    assert _dw(tiers[-1]) <= 40, \
        f"地板档超宽 {tiers[-1]!r} ({_dw(tiers[-1])} 半角)"


def test_ops_fallbacks_normal_forms_unchanged():
    """现行四类 ops 注模板（34-40 半角恰安全）：降级链首档语义不回退。"""
    from core.alerter import _ops_fallbacks
    tiers = _ops_fallbacks("直挂标注缺失：qunar、ctrip、tongcheng")
    assert tiers, "正常形态应产出降级链"
    assert tiers[0].startswith("> ⚠️ 直挂标注缺失：qunar、ctrip")


# ---- GitHub 图库上传（ghimg） ----

class _CapturePut:
    """httpx.put 替身：按脚本逐次返回，捕获全部调用参数。"""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def __call__(self, url, **kw):
        self.calls.append({"url": url, **kw})
        return self.script.pop(0)


class _GhResp:
    def __init__(self, status, text=""):
        self.status_code = status
        self.text = text


def _ghimg(tmp_path):
    import os
    import report as rp
    p = os.path.join(tmp_path, "trend_urc_sha_2026-10-05.png")
    open(p, "wb").write(b"\x89PNG fake")
    return rp, p










# ---- merged from tests/test_v167_push.py ----

# ---- 中转文字面 AA ----------

def test_ct_transfer_tx_token():
    """中转文字面深橙令牌与图形本体分离（对浅橙底 4.95:1 过 AA）。"""
    assert _rep.C_TRANSFER_TX == (166, 84, 8)
    assert _rep.C_TRANSFER_TX != _rep.C_TRANSFER




# ---- 破线空心绿描边 ----------



# ---- 标注避让对档位环加罚 ----------



# ---- merged from tests/test_v178_push.py ----

class TestPushV178BlackCard:
    @staticmethod
    def _src():
        with open(report.__file__, encoding="utf-8") as f:
            return f.read()




# ---- merged from tests/test_v199_push.py ----

# ==================== P0: 日报明细表走 provider 感知上传 ====================

_ROUTE = {"from": "SHA", "to": "URC", "from_name": "上海",
          "to_name": "乌鲁木齐", "dates": ["2026-09-25"],
          "alert_direct": 2000, "alert_transfer": 1800,
          "transfer_arrival_max": "02:00"}
_FLIGHTS = [
    {"price": 2690, "transCity": "", "_platform": "qunar"},
    {"price": 2150, "transCity": "郑州", "depTime": "12:05",
     "arrTime": "00:35", "arrDate": "2026-09-26", "_platform": "ctrip"},
]


def _daily_cfg():
    return {"notifier": {"image_host": {"provider": "ghimg"}},
            "users": [{"name": "u", "routes": [_ROUTE],
                       "notifier": {"image_host": {"provider": "ghimg"}}}]}


def _patch_daily_commons(monkeypatch, rep):
    monkeypatch.setattr(rep, "prepare_round_charts",
                        lambda c, lg, *a, **k: {("SHA", "URC", "2026-09-25"):
                                       "http://x/t.png"})
    monkeypatch.setattr(rep, "_route_latest_flights",
                        lambda db, fc, tc, d, **kw: _FLIGHTS)
    monkeypatch.setattr(rep, "render_flights_table", lambda *a, **k: None)


class TestDailyTableProviderUpload:
    """P0：日报明细表上传必须走 upload_chart（cfg 感知 provider），
    硬编码 upload_freeimage 曾让明细表独走 freeimage→pixhost 死链。"""




# ==================== P1: pixhost 出局，失败交文本兜底 ====================

class TestPixhostOutOfChain:
    """pixhost 显示端直连不可达（v1.5.89 用户热修先例）：上传链
    失败必须返回 None 交图挂文本兜底，不得产出显示端死链 URL。"""





# ==================== P2-1: ops 降级链截断标记半角化 ====================

class TestOpsFallbacksBudget:
    """5 渠道缺失+飞猪(维护中)打头：k=1 档须入 40 预算（首渠道名
    保全，docstring 声称的语义落地），_fit_line 不塌裸地板。"""

    N = "乌上 10/05 无数据：飞猪(维护中)、去哪儿、携程、同程、途牛"

    def test_first_channel_tier_fits(self):
        from core.alerter import _disp_dw, _fit_line, _ops_fallbacks
        out = _fit_line("> ⚠️ " + self.N,
                        fallbacks=_ops_fallbacks(self.N))
        assert _disp_dw(out) <= 40, f"超宽：{_disp_dw(out)}"
        assert "飞猪(维护中)" in out, f"首渠道名未入预算：{out!r}"
        # r220 校准补让位档:(截) 标记与首渠道名争预算时渠道名优先,
        # 诚实性由「渠道全量对账循控制台」备案兜底
        assert ("(截)" in out) or (_disp_dw("> ⚠️ " + self.N) > 40), \
            f"截标记与渠道名双失:{out!r}"

    def test_floor_nonempty_after_prefix(self):
        from core.alerter import _ops_fallbacks
        floor = _ops_fallbacks(self.N)[-1]
        body = floor.replace("> ⚠️ ", "").removesuffix("(截)")
        assert body.strip(), f"地板档前缀后空（病句形态）：{floor!r}"

    def test_normal_form_unchanged(self):
        from core.alerter import _disp_dw, _fit_line, _ops_fallbacks
        n = "孤低价拦截×3：MU1234、MU5678、MU9012"
        out = _fit_line("> ⚠️ " + n, fallbacks=_ops_fallbacks(n))
        assert "孤低价拦截×3：" in out and _disp_dw(out) <= 40


# ==================== P2-2: 直飞组头线价下沉 ====================

def _mk_alerter():
    from core.alerter import Alerter
    return Alerter(logging.getLogger("t"), notifier=None,
                   base_url="http://127.0.0.1:8765")


class TestTop3DirectHeaderBudget:
    """5 位数阈值+多日期组头 41 半角：线价下沉引用行，渲染行恒 ≤40，
    线价信息不丢（信息守恒）。4 位数形态 r220 校准后同降（带日期组头
    「（线￥N）· MM/DD」数字计宽上浮破 40），与中转组头「> 线￥N」
    引用行形态两端统一。"""

    def _desp(self, alert_direct):
        from core.models import Route
        r = Route(from_code="SHA", from_name="上海", to_code="URC",
                  to_name="乌鲁木齐", dates=["2026-10-05", "2026-10-06"],
                  alert_direct=alert_direct, alert_transfer=1800)
        sections = [{"date": "2026-10-05", "top_direct": [],
                     "top_transfer": []},
                    {"date": "2026-10-06", "top_direct": [],
                     "top_transfer": []}]
        return _mk_alerter()._top3_blocks(r, sections)

    def test_wide_header_degrades_with_quote(self):
        from core.alerter import _disp_dw
        desp = self._desp(12345)
        assert "线￥12345" in desp, "线价信息丢失"
        for ln in desp.split("\n"):
            if ln.strip():
                assert _disp_dw(ln) <= 40, f"超宽行：{ln!r}"
        assert "#### ✈️ 直飞最优TOP5（线￥12345）" not in desp

    def test_narrow_header_unchanged(self):
        desp = self._desp(1234)
        # r220 校准:带日期组头「（线￥N） · MM/DD」超 40,线值降档到
        # 紧跟引用行(与 5 位数同形态,信息守恒)
        assert "#### ✈️ 直飞最优TOP5 · 10/05\n\n> 线￥1234" in desp
        assert "#### ✈️ 直飞最优TOP5 · 10/06\n\n> 线￥1234" in desp


# ==================== P2-3: 携程指引行词面收常量 ====================

class TestCtripLoginNoteWidth:
    """「（持续无数据请运行 --login ctrip 重新登录）」43 半角超宽
    ——词面缩短并收模块常量（内联字面是守卫失效温床）。"""

    def test_constant_within_budget(self):
        from core.alerter import _CTIP_LOGIN_NOTE, _disp_dw
        assert _disp_dw(_CTIP_LOGIN_NOTE) <= 40, \
            f"{_CTIP_LOGIN_NOTE!r} = {_disp_dw(_CTIP_LOGIN_NOTE)}"

    def test_old_long_form_absent(self):
        with open("core/alerter.py", encoding="utf-8") as f:
            src = f.read()
        assert "重新登录）" not in src, "43 半角长词面残留"


# ==================== P2-4: 风暴标题前缀计入预算 ====================

class TestStormTitleBudget:
    """前缀「📞 达标提醒 N/M 」计入 60 字符预算（notifier title[:60]
    同口径）——满额主推 title 直拼曾静默截尾丢「｜另监控」段。"""

    def test_full_title_truncated_to_60(self):
        from core.alerter import _storm_title
        t = _storm_title(2, 3, "达标！乌→上 10/05 直飞￥1500 " + "x" * 60)
        assert len(t) <= 60
        assert t.startswith("📞 达标提醒 2/3 达标！乌→上"), t
        assert "达标！乌→上 10/05 直飞￥1500" in t, "锚点段被截"

    def test_short_title_untouched(self):
        from core.alerter import _storm_title
        t = _storm_title(3, 3, "达标！乌→上 10/05 直飞￥1500")
        assert t == "📞 达标提醒 3/3 达标！乌→上 10/05 直飞￥1500"

    def test_storm_path_uses_helper(self):
        with open("core/alerter.py", encoding="utf-8") as f:
            src = f.read()
        assert "_storm_title(" in src
        i = src.index("def _storm(")
        assert "_storm_title(" in src[i:], "风暴路径未走 helper"
        assert 'f"📞 达标提醒' not in src[i:], "内联直拼残留"


# ---- merged from tests/test_v200_push.py ----

def _src():
    import report
    with open(report.__file__, encoding="utf-8") as f:
        return f.read()


def test_rest_seg_single_oversize_item_keeps_marker():
    from core.alerter import _rest_seg
    base = "❌ 全部未达标｜最近 上→乌 10/05 直飞差￥400"
    # 单条超长（装不下）：出「等1条」计数留痕，不再静默全丢
    out = _rest_seg(base, ["乌鲁木齐→上海 10/06 经北京中转 CZ8888/CZ3210 联程" * 3])
    assert out.startswith(base)
    assert "等1条" in out, "单条超长装不下应留「等1条」计数"
    assert len(out) <= 60


def test_rest_seg_marker_respects_budget():
    from core.alerter import _rest_seg
    # title 本身近满（len(title)+len(marker)>60）：维持裸 title，
    # 整行 60 字符预算是地板约束（marker「｜另监控 等1条」8 字符，
    # title>52 时挂不下）
    long_base = "题" * 53
    out = _rest_seg(long_base, ["超长条目" * 20])
    assert out == long_base




# ---- merged from tests/test_v201_push.py ----







# ---- merged from tests/test_v225_push.py ----

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ---- P1: 总表单元格文本统一过 _no_emoji ----



# ---- P3: 档位色词条前移 summary 盒尾 + 底部图例退役四档词条 ----

def _one_row(qual):
    f = {"name": "MU5137", "depTime": "08:00", "arrTime": "11:30",
         "price": 1200.0, "_platform": "qunar", "_qual": qual}
    return [("direct", [f])]


def _tbl_h(rows, summary):
    out = os.path.join("_scratch", "r225_t225_tbl_h.png")
    report.render_flights_table(rows, "测试", out, summary=summary)
    from PIL import Image
    return Image.open(out).size[1]




def test_tbl_tier_legend_constant():
    """前移词条行常量（TIER_FULL 投影单源，词面与旧底部图例首行逐字
    一致零漂移；r323 起描绿档带「未必可出手」购买性语义——r318 slim
    撤 💡 建议行后该动作语义在图内的唯一承载）。"""
    assert report._TBL_TIER_LEGEND == (
        "深绿=真达标 · 描绿=行情破线（未必可出手） · 琥珀=擦边 · 深蓝=超线")




# ---- P2: KPI 行1 百分比降级链单源 helper ----

def test_pct_fallback_forms_three_tiers():
    """降级链形态：全角括号态 → 间隔号态 → 裸态 → 剥线地板档
    （r309 E1 第四档：剥「　线￥N」参照段，保价格+差额恒达标）；
    pct 空（<1% 省略）前三档同形、地板档仍兜极限带超宽。主链
    _kpi_block 与心跳两分支同源。"""
    from core.alerter import _pct_fallback_forms
    b = "🟨直飞 ￥1760　线￥1900　低￥140"
    assert _pct_fallback_forms(b, "7%") == [
        b + "（7%）", b + "·7%", b, "🟨直飞 ￥1760　低￥140"]
    assert _pct_fallback_forms(b, "") == [
        b, b, b, "🟨直飞 ￥1760　低￥140"]


def test_pct_fallback_forms_call_sites():
    """源码钉锁调用点：helper 定义 1 处 + 消费 3 处（主链 else 分支、
    心跳直飞/中转两分支）——内联 fallback 列表残留即钉红。"""
    src = open("core/alerter.py", encoding="utf-8").read()
    assert src.count("_pct_fallback_forms(") == 4, src.count(
        "_pct_fallback_forms(")


def test_heartbeat_line1_reaches_middle_tier():
    """心跳行1 降级链真达中间档：全角括号态超宽、间隔号态恰达线时，
    实际落位必须是「·N%」形态而非直接跳地板档（40 半角守卫
    _fit_line 统一降级语义）。"""
    from core.alerter import _disp_dw, _fit_line, _pct_fallback_forms
    base = "🟨中转 ￥1750　线￥1700　高￥550"
    pct = "3%"
    full = base + f"（{pct}）"
    assert _disp_dw(full) > 40, "样本未触发降级，用例失真"
    mid = base + "·" + pct
    assert _disp_dw(mid) <= 40, "中间档样本须预算内恒达标"
    forms = _pct_fallback_forms(base, pct)
    assert _fit_line(forms[0], fallbacks=forms[1:]) == mid


# ---- P4 + P5: 注释正名 / _p7_note 单算 ----



def test_p7_note_evaluated_once_per_branch():
    """空小节补偿参照 _p7_note 回算收单算：独立引用行形态
    （r258-P2-1）下由 _p7_quote_line 单点封装，两空分支各调一次
    _p7_quote_line（每次内含 1 次 _p7_note()）；未设线档
    _p7_note(False) 既有调用维持（源码钉锁写点受控枚举）。"""
    src = open("report.py", encoding="utf-8").read()
    assert src.count("p7 = _p7_note()") == 1, src.count("p7 = _p7_note()")
    # 3 = def 行 1 + 两空分支调用 2（def _p7_quote_line(): 行含同串）
    assert src.count("_p7_quote_line()") == 3, src.count("_p7_quote_line()")
    # 3 = def 行 1 + _p7_quote_line 内赋值 1 + 未设线档 _p7_note(False) 1
    #     （r257-P3-3 紧凑档随同行拼接链一并退役）
    assert src.count("_p7_note(") == 3, src.count("_p7_note(")
