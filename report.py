# -*- coding: utf-8 -*-
"""每日价格日报：prices.db 回算分类最低价序列 → 文本日报 → Bark 推送

用法:
    python main.py --report # 立即生成并推送
    每日 report_hour 定时推送（main job 末尾调用 maybe_daily_report）
"""

import json

import math
import os
import re
import sqlite3



from datetime import datetime


from core.alerter import (Alerter, _TBL_HEAD_TIER, _qual_price, FLIGGY_TAX_PAD,
                          _fit_line, _dw as _dw_line, _dw_raw, _dw_bold, xchan_phantom_idx,
                          NEAR_RATIO, gap_txt, kpi_tier_txt,
                          dep_win_txt,
                          TIER_FULL, TIER_EMOJI, tier_dot, _stale_txt, _dedup_tie,
                          _cnt_cn,
                          _tie_grp_flagged, _ensure_jump_link, _MKT_NOTE_PAREN,
                          _trend_block, _trend_line_str, _TREND_MISSING_NOTE,
                          sanitize_desp,
                          _pct_fallback_forms, _kpi_pct_suffix,
                          _ops_fallbacks, _clip_dw)
from core.models import price_band_ok
from core.flightnorm import normalize, dep_mismatch

# 日报数据池时效口径词面单源（数据窗=_route_latest_flights 默认参
# max_age_min=150，二者同改）：消费点=日报 ⏱ 口径行/图内 stamp 小注/
# 无数据降级档，散写曾是「改词必漏」家族形态（LESSONS 十六§3b 词面
# 域单源律）；裸字面量全文残留计数钉锁==1
_POOL_NOTE = "近2.5时"

# 仓库根锚定（CWD 漂移免疫家族）：config 相对路径与状态文件的
# 兜底值曾按进程 CWD 解析——计划任务/手动启动 CWD 不同=另起新库/日报
# 防重发状态失效同文重推
_ROOT = os.path.dirname(os.path.abspath(__file__))


def _anchored_db(cfg):
    """cfg.output.db_path 锚定仓库根（相对值兜底 data/prices.db）。"""
    p = str((cfg.get("output") or {}).get("db_path")
            or "data/prices.db").strip()
    return p if os.path.isabs(p) else os.path.join(_ROOT, p)


def _pad_hhmm(t) -> str:
    """渠道时刻补零（"9:30"→"09:30"），供窗口判定用；解析失败原样。"""
    m = re.match(r"^(\d{1,2}):(\d{2})", str(t or "").strip())
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else str(t or "").strip()

# ---- 画图 ----
# 色板与 webui PAGE :root 同值（跨端同一色系：推送图与控制台同源质感）
W, H = 936, 460
PAD_L, PAD_R, PAD_T, PAD_B = 80, 30, 64, 60
C_DIRECT = (11, 98, 214)      # 直飞 蓝（--blue #0b62d6）
C_TRANSFER = (201, 106, 16)   # 中转 橙（--orange #c96a10）
C_TRANSFER_TX = (166, 84, 8)  # 中转 文字 深橙（#a65408，push P2-1）：
                              # C_TRANSFER 对浅橙胶囊底 3.47:1 欠 AA、全图
                              # 最低文本对——文字面换深橙 4.95:1；色条/描边
                              # 等图形消费保持 C_TRANSFER 本体（图形 3.78:1
                              # 合格，且与 webui --orange 同值纪律不破）
C_TH = (194, 42, 46)          # 直飞达标线 红（--red #c22a2e）
C_TH_T = (138, 109, 31)       # 中转达标线 棕金（--thline #8a6d1f 同值）：
                              # 两线同红曾只能靠右缘文字区分（webui 侧
                              # 红金双色早已分档，对齐同语言）
C_GRID = (225, 228, 232)


def _nice_ticks(lo: float, hi: float):
    """走势图 Y 轴整价锚刻度：返回 (步长, 首刻度序号, 末刻度序号)。

    阶梯 1/2/5×10^n，门槛 ≥(hi-lo)/4*0.5（≥raw 档在 raw∈(100,200]
    带步长突翻倍、48h 窗常态仅 2 条网格线，放宽到 raw*0.5 得 4-8
    条带；webui chart() 同律同改，标签恒 ×00/×50 收尾）。"""
    step = (hi - lo) / 4
    _mag = 1.0
    while _mag * 10 <= step:
        _mag *= 10
    nice = next(m * _mag for m in (1, 2, 5, 10) if m * _mag >= step * 0.5)
    return nice, int(math.ceil(lo / nice - 1e-9)), \
        int(math.floor(hi / nice + 1e-9))
C_TEXT = (60, 64, 70)

# 擦边带宽 NEAR_RATIO 已收口 core.alerter 单源（本文件本地
# 定义曾与 alerter/webui 各写一份）。webui 前端 JS ×1.1 无法 import，
# 靠 webui TIER/fl 两处同步律注释。











def _rounds(db_path, from_city, to_city, date, arrival_max, hours=48,
            layover_min=0, dep_win=None, rc=None, th_d=0.0, th_t=0.0):
    """按轮次聚类（平台时间戳相近算同一轮），回算 直飞/达标中转 最低价序列。

    仅取最近 hours 小时，防止长期运行后图表过密。layover_min：中转衔接
    时长下限。extra 是爬虫原始输出（layover/transitServiceLabel 未归一化），
    必须先 normalize 再按与达标推送同口径过滤，否则 layoverM 恒缺、
    中转序列恒空（根治「中转走势线消失」）。行李直挂约束不参与
    曲线取值：transferBaggage 标签渠道覆盖极低且历史数据查不到，会画出
    长段空窗——直挂仅用于达标推送与明细表。

    dep_win=(dmin,dmax)：出发时刻窗口——列表/达标链已整体剔除窗口外
    班次，曲线不同窗则图上最低点可来自已剔除班次（曲线与列表含义
    不一致的最大实例），必须与 alerter._dep_in_window 同参同过滤。

    返回 (ts, d, t, qd, qt)：qd/qt 为该轮最低价的达标口径旗标
    （价 ≤ 阈值 且 飞猪税垫修正 且 中转 _transfer_ok 全口径；并列
    最低价集合任一成员全口径通过即挂旗）——走势绿环据此只标
    「真达标」点，行情破线未达标点画描绿环区分（与明细表「价格
    绿=达标」同一语义，口径收口）。
    th_d/th_t 未传时旗标恒 False（仅旧式取值方使用，无环渲染）。"""
    def _rc_get(k, d=None):
        if rc is None:
            return d
        if isinstance(rc, dict):
            return rc.get(k, d)
        return getattr(rc, k, d)

    direct_only = bool(_rc_get("direct_only"))
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT platform, extra, fetched_at, price FROM flight_prices "
            "WHERE from_city=? AND to_city=? AND depart_date=? AND extra != '' "
            "AND fetched_at >= datetime('now', 'localtime', ?) "
            "ORDER BY fetched_at",
            (from_city, to_city, date, f"-{int(hours)} hours")).fetchall()
    finally:
        # 查询异常同样关连接：未关连接会锁住 DB 文件，
        # 上层临时目录清理连带失败
        conn.close()
    # 桶结构：[ts, directs[(price, platform, row_id)],
    #          transfers_raw[(row, price, platform, row_id)],
    #          rows[(行价, platform)]]——row_id 供行级幻影守卫整行剔除
    # （与列表/告警链同一可信口径，见桶收口处注释）
    buckets = []
    for r in rows:
        try:
            ts = datetime.strptime(r["fetched_at"], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        try:
            obj = json.loads(r["extra"])
        except Exception:
            continue
        if not isinstance(obj, list):
            continue
        if buckets and (ts - buckets[-1][0]).total_seconds() <= 420:
            b = buckets[-1]
        else:
            b = [ts, [], [], []]
            buckets.append(b)
        # 行级守卫的判定输入=行价（与列表/告警池同源口径：价带内+
        # 非滚动行）——渠道滚动行（行内真实日期≠查询日期）整行不入桶
        # 也不入锚池：滚动行价（常为别日更低价）混入中位锚会拉低阈值
        # 放过边界毒价（Soldier r248 P2-1）。整行无有效元素则整行跳过
        # （无锚价值亦无元素可入桶）。
        _alive = False
        for f in obj:
            if not isinstance(f, dict) or "price" not in f:
                continue
            # 日历薄行（起降时刻双空）不是可出手机票：曲线/日历若把渠道
            # 日历最低价当直飞真达标，会与检索台结论相反。只按“时刻双空”
            # 判定——保留“有起降时刻但无航班号”的真实/历史行（测试夹具与
            # 部分渠道本态即有此类行）。
            if not (str(f.get("depTime") or "").strip()
                    or str(f.get("arrTime") or "").strip()):
                continue
            try:
                if not price_band_ok(round(float(f["price"])), el=f):
                    continue
            except (TypeError, ValueError):
                continue
            if dep_mismatch(f, date):
                continue
            # 航线适用条件必须与列表/告警同源：旧曲线只吃到达/衔接，
            # 父航线配了只要直飞/排除经停/航司名单/价格上限时，图上仍
            # 画被列表剔除的班次（同对象两套结论）。先归一化再筛，
            # 否则 lcc/crossDayN 等键在原始元素上缺席导致门形同虚设。
            if f.get("transCity"):
                normalize(f, date)
            try:
                if rc is not None and not Alerter._route_filters([f], rc):
                    continue
            except Exception:
                pass
            if direct_only and f.get("transCity"):
                continue
            _alive = True
            break
        if not _alive:
            continue
        _rid = len(b[3])
        b[3].append((round(float(r["price"] or 0)), r["platform"]))
        for f in obj:
            if not isinstance(f, dict) or "price" not in f:
                continue
            # 日历薄行（起降时刻双空）不是可出手机票：曲线/日历若把渠道
            # 日历最低价当直飞真达标，会与检索台结论相反。只按“时刻双空”
            # 判定——保留“有起降时刻但无航班号”的真实/历史行（测试夹具与
            # 部分渠道本态即有此类行）。
            if not (str(f.get("depTime") or "").strip()
                    or str(f.get("arrTime") or "").strip()):
                continue
            try:
                p = round(float(f["price"]))
            except (TypeError, ValueError):
                continue
            # 价格带与爬虫端同带（core.models 单源，r325 走
            # price_band_ok scope-aware——国际行元素 intl 键即国际带，
            # 勿被国内窄带丢行）：曲线侧曾独用 300 下界而列表无下界，
            # 100–299 真实低价「列表可见、图上不可见」恰是曲线-列表
            # 含义一致的破口：单靠爬虫端过滤不够，任何漏网毒行
            # （0 价/异常值）直入曲线/日历口径
            if not price_band_ok(p, el=f):
                continue
            if dep_win and not Alerter._dep_in_window(
                    _pad_hhmm(f.get("depTime")), dep_win[0], dep_win[1]):
                continue
            if dep_mismatch(f, date):
                continue
            try:
                if rc is not None and not Alerter._route_filters([f], rc):
                    continue
            except Exception:
                pass
            if direct_only and f.get("transCity"):
                continue
            if f.get("transCity"):
                normalize(f, date)
                # 到达约束不在此滤（与列表链同序）：幻影锚池判定
                # 必须先于到达/衔接过滤——先滤后判曾让同一毒行列表侧拉低
                # 锚中位、曲线侧反被排除抬锚多判（两端同轮两价两档）
                b[2].append((f, p, r["platform"], _rid))
            else:
                b[1].append((p, r["platform"], _rid))
    rc_full = {
        "transfer_arrival_max": arrival_max,
        "transfer_layover_min": layover_min,
        "transfer_baggage": (rc or {}).get("transfer_baggage", ""),
    }
    series = []
    for ts, ds_raw, tsf_raw, rows_ent in buckets:
        d = t = None
        qd = qt = False
        # 行级幻影守卫先行（与列表/告警链同一可信口径）：行价 vs 其他
        # 渠道行价中位——观测实证元素级池与行级池的渠道构成不同（中转
        # 明细恒 0 的渠道不入元素池），双渠道同轮污染时元素级锚被拖歪、
        # 毒价 1034 逃过 0.5× 上图挂「行情破线」旗标，健康元素随毒行
        # 「图有列无」。行级判幻影的行整行出局后，元素级守卫保留作
        # 第二层（对已可信行的元素池再判，防渠道内解析窗口毒元素）。
        _drop = xchan_phantom_idx(
            [(v + (FLIGGY_TAX_PAD if pl == "fliggy" else 0), pl)
             for v, pl in rows_ent])
        ds = [x for x in ds_raw if x[2] not in _drop]
        tsf = [x for x in tsf_raw if x[3] not in _drop]
        # 跨渠道孤低价守卫（与告警池同一 xchan_phantom_idx）：
        # 幻影轮最低点曾把 y 轴压到地板（￥700 vs 群 2500+）全线失真，
        # 且曲线点永被日历/日报 KPI 复用——曲线与列表必须同一可信口径
        # 守卫结果必须先接到局部变量：写在列表推导的**条件表达式**里
        # 会对每个元素重新求值（O(n) 判定退化成 O(n²)，内层
        # [... for p, pl in ds] 还每次重建整个列表）——生产实测 2823 行
        # 实测 xchan_phantom_idx 被调 45098 次、吃掉 _rounds 41s 中的
        # 27s（cProfile 88%），是 /api/state 冷构建 222s 的主因。
        _ds_ph = xchan_phantom_idx(
            [(p + (FLIGGY_TAX_PAD if pl == "fliggy" else 0), pl)
             for p, pl, _rid in ds])
        ds = [x for i, x in enumerate(ds) if i not in _ds_ph]
        if ds:
            drow = min(ds, key=lambda x: x[0])
            d = drow[0]
            # 直飞旗与 min 择一解耦（Soldier r258 P2-1，与中转 qt 同
            # 构）：fliggy 税垫旋钮 reopen 后，fliggy/qunar 并列价全等
            # 而税垫入判时 min 取序（DB fetched_at 序敏感）决定达标
            # 结果——并列价集合任一元素全口径（价门槛随成员税垫逐个
            # 判）通过即挂旗；非并列形态旗仍跟随最低价行
            qd = bool(th_d and any(
                x[0] + (FLIGGY_TAX_PAD if x[1] == "fliggy" else 0) <= th_d
                for x in ds if x[0] == d))
        if tsf:
            # 同指纹衔接补全先于一切过滤（桶内就地）：与明细表/
            # 推送池同预处理——qunar 中转行 90% 缺停留时长，不补全则被
            # layover_min 整行剔除、曲线比列表偏高（实锤同轮 2164 vs
            # 2190 两价的曲线侧残留病灶）
            Alerter._propagate_layover([f for f, _p, _pl, _rid in tsf])
            # 幻影锚池判定先于到达/衔接过滤（与列表链 alerter
            # 「先 _mark_xchan 后过滤」同序）：曾对过滤后残池判幻影，
            # 同一毒行列表侧拉低锚中位、曲线侧反被排除抬锚多判
            # 同上：守卫结果 hoist 到局部变量（条件表达式逐元素重算
            # = O(n²)；中转池在生产数据里可达 ~300 元素/桶）
            _tsf_ph = xchan_phantom_idx(
                [(p + (FLIGGY_TAX_PAD if pl == "fliggy" else 0), pl)
                 for _f, p, pl, _rid in tsf])
            _no_x = [x for i, x in enumerate(tsf) if i not in _tsf_ph]
            # 到达 + 衔接过滤（与列表 top_transfers 同参同序）
            ok_t = [(f, p, pl) for f, p, pl, _rid in _no_x
                    if Alerter._arrival_ok(f, arrival_max)
                    and (layover_min <= 0
                         or (isinstance(f.get("layoverM"), int)
                             and f["layoverM"] >= layover_min))]
            if ok_t:
                trow = min(ok_t, key=lambda x: x[1])
                t = trow[1]
                # 达标旗与 min 择一解耦：同一物理班并列双渠道、价全等
                # 而 transferBaggage 标注不均时，min 平列的取序（DB
                # fetched_at 序敏感）曾决定 _transfer_ok 结果，走势环随
                # 取序漂移且与列表端恒相反（SC2186 实录 4/39 桶漏挂；
                # 推送端 _tie_any_ok 组 OR 同族先收口）——并列价集合
                # 任一元素全口径（价门槛随成员税垫逐个判 + transfer_ok）
                # 通过即挂旗；非并列形态旗仍跟随最低价行
                qt = bool(th_t and any(
                    x[1] + (FLIGGY_TAX_PAD if x[2] == "fliggy" else 0) <= th_t
                    and Alerter._transfer_ok(x[0], rc_full)
                    for x in ok_t if x[1] == t))
        if d is not None or t is not None:
            series.append((ts, d, t, qd, qt))
    return series


def _daily_minima(db_path, from_city, to_city, date, arrival_max, days=14,
                  layover_min=0, dep_win=None, th_d=0.0):
    """价格日历：近 days 天逐日直飞最低价 [("MM-DD", 价, 档), ...]（升序）。

    档位与 webui _pts/renderCal 解码同语言：2=真达标（价 ≤ 阈值 且
    飞猪税垫修正，与明细 🔥/推送 🎯 同口径）、1=行情破线未达标、
    -1=擦边（线 < 价 ≤ 线×(1+NEAR_RATIO)，补档——与走势环/表格图三档
    同语言，日历必须有擦边档）、0=线外。只发 {0,1} 布尔旗标而
    消费端按三档解码会让日历上「真达标」永不出现、达标日反被标
    「行情破线，未必可出手」——三档必须齐发。数据窗口受存储清理限制（14 天）。
    纯展示函数，任何坏数据都只导致少点不导致异常。"""
    out = {}
    try:
        hist = _rounds(db_path, from_city, to_city, date, arrival_max,
                       hours=days * 24, layover_min=layover_min,
                       dep_win=dep_win, th_d=th_d)
    except Exception:
        return []
    for t, d, _x, qd, *_r in hist:
        if not d:
            continue
        k = t.strftime("%m-%d")
        cur = out.get(k)
        if cur is None or d < cur[0]:
            out[k] = (d, _tier_of(d, th_d, qd))
    return sorted((k, round(v), int(q)) for k, (v, q) in out.items())


def _tier_of(price: float, th: float, qual: bool) -> int:
    """档位结构单源（Python 侧）：2=真达标 / 1=行情破线 / -1=擦边 /
    0=超线。日历(_daily_minima)/价格色(_price_color)/破线空心
    (_price_hollow) 曾各自重演同一结构，加档必漏其一——擦边下界
    严格 >th（与 webui near 同式）。webui TIER JS 为第 3 份（前端
    侧，有同步律注释管着）。"""
    if qual:
        return 2
    if th and price <= th:
        return 1
    if th and th < price <= th * (1 + NEAR_RATIO):
        return -1
    return 0


# ---- 明细表（推送 markdown 不支持表格，渲染 PNG 直推） ----
# 列和 912 + 24 内边距 = TBL_W 936，与走势图 W=936 对齐（两图同宽不跳变；
# 航班列加宽 16 后表格 936、走势仍 920 曾破同宽不变量，
# 走势侧跟齐）。：全程列 78→88——「13时40分」5 字形态在 78px
# 列实测 66px 超 64px 可用宽、几乎每行触发降号（15→14/13px 与同行
# 微差），航班列让 10px 找平
TBL_COLS = [("类别", 62), ("航班", 238), ("出发", 60), ("到达", 100),
            ("中转", 124), ("全程", 88), ("渠道", 120), ("价格", 120)]
TBL_W = sum(w for _, w in TBL_COLS) + 24
# C_HEAD_BG/C_ROW_ALT 死令牌已删（收敛）：值是 色值对齐
# 前漂移的旧值（与 DESIGN.HEAD_BG/ROW_ALT 各差一档），引用处统一 DESIGN.*
# ——与 webui --headbg/--rowalt 同源，令牌单一事实
C_QUAL = (14, 131, 69)         # 达标=可出手 绿（与网页 --green 同值；红会
                               # 与达标行浅绿底语义打架，故网页侧定绿）
C_OK_TXT = (11, 110, 57)       # 达标行类别胶囊文字专档 绿（与网页
                               # --ok-txt #0b6e39 同值同注释，双端律）：
                               # C_QUAL 对直飞/中转胶囊浅底 4.28/4.43 欠
                               # AA 正文档，专档 5.63/5.84 过线；描边仍走
                               # C_QUAL（图形档 3:1 线，网页同制）
C_NEAR = (138, 108, 0)         # 擦边=价距线≤10% 琥珀（走势环/表格图价格/日历
                               # 三媒质同值同义；与衔接警示分色 ——原
                               # 与 LAY_SHORT 同值两义，同图琥珀只表擦边）。
                               # 加深 (176,137,0)→(154,120,0)：
                               # 白底对比 3.3:1→4.2:1；再加深
                               # →(138,108,0)：白卡 4.97:1、斑马行 4.65:1
                               # 过 AA（webui --warn #8a6c00 成对改值，
                               # 暗色 #d9b34a 不动）
C_CMP = (194, 42, 46)          # 比价「差」=跨渠道价差警示 红（--red 同值）
C_SAVE = C_QUAL                # 比价「可省」=正向 绿（省=好事，与达标绿同族；
                               # 曾随组头沿用警示红——红=警示、绿=正向，
                               # 语义分档互斥，收口）

# 总表档位色词条（summary 盒尾行）：词面挂 TIER_FULL 投影单源
# （与推送文字/走势环小注/webui 明细档四方同语言）；底部图例只留
# 衔接警示色——同词面不二处消费（单源律）。描绿档带「未必可出手」
# 购买性语义：行情破线=价破线但未必可购（幻影达标防线），r318 slim
# 撤 💡 建议行后该动作语义在图内的唯一承载
_TBL_TIER_LEGEND = (f"深绿={TIER_FULL['qual']} · 描绿={TIER_FULL['mkt']}（未必可出手）"
                    f" · 琥珀={TIER_FULL['near']} · 深蓝={TIER_FULL['over']}")

class DESIGN:
    """设计令牌（单一事实源）：与 webui PAGE 的 CSS 变量同值同注释。
    改设计两处同步——report.py 本文件 + webui.py 的 <style> 变量。
     起色值实测对齐 :root（同值以实测对齐为准、不得只做声称：
    BG/蓝/红/橙/MUTED 四处是偏差风险点）。"""
    BG = (236, 239, 244)            # 画布底（--bg #eceff4）
    CARD = (255, 255, 255)          # 白卡
    CARD_LINE = (203, 212, 222)     # 卡片描边（--line2 #cbd4de）
    HEAD_BG = (238, 242, 247)       # 表头底（--headbg #eef2f7）
    HEAD_TX = (44, 56, 72)          # 表头字
    HEAD_LINE = (196, 206, 220)     # 表头底线
    ROW_ALT = (245, 248, 251)       # 斑马纹（--rowalt #f5f8fb）
    HAIRLINE = (238, 241, 245)      # 行分隔
    SUMMARY_BG = (247, 248, 250)    # 摘要条底
    SUMMARY_LINE = (232, 236, 241)  # 摘要条描边
    SUMMARY_TX = (70, 78, 90)       # 摘要/次级正文
    MUTED = (97, 115, 132)          # 弱化（--mut #617384）——白卡上 4.5:1
    CAP_DIRECT_BG = (234, 242, 252) # 直飞胶囊浅底
    CAP_TRANSFER_BG = (253, 244, 232)  # 中转胶囊浅底
    PRICE_PLAIN = (20, 70, 160)     # 非达标价格深蓝
    LAY_SHORT = (168, 76, 21)       # 衔接偏短警示 暗橙红（与擦边琥珀 C_NEAR
                                    # 同图两义分色勿回退；webui --stl 同值
                                    # 同步律——改必双端同步，对卡底 5.66 过 AA）
    CHAIN_TX = (64, 76, 92)         # 比价渠道链
    TIP_LINE = (214, 222, 232)
                                    # 3 处裸值两套灰 (226,230,235)/
                                    # (214,222,232) 各自散落）






{'qunar': (26, 115, 232), 'fliggy': (230, 126, 34), 'ctrip': (46, 164, 79), 'tongcheng': (130, 80, 223), 'tuniu': (210, 153, 34)}
# 箭头区（←-⇿ U+2190-21FF、⬀-⯿ U+2B00-2BFF）不剥：箭头是正文字符非
# emoji（msyh 有字形），组名「上→乌」/时刻「08:30→13:50」的航线语义依赖
# ——曾整段入类被剥成「上乌」「08:3013:50」（修正）
_EMJI = re.compile(
    "[🀀-🫿☀-➿🇦-🇿"
    "️]+")


def _no_emoji(t):
    """PNG 字体无 emoji 字形（渲染成方块）：图内文本统一剥离。"""
    return _EMJI.sub("", str(t or "")).strip()


def _plat_tag(f, plat_cn):
    """渠道格角标。段序=档序：同价×N 是决策信息殿前，补位时长是次要
    信号殿后——92px 固定预算超宽时省略号只吃 stale 尾段（N 计数恒
    保）。与文本版 plat_full 同词面同序。"""
    tag = plat_cn.get(f.get("_platform", ""), f.get("_platform", ""))
    n = f.get("_tie_n", 1)
    if n > 1:
        tag += f"·同价×{n}"
    if f.get("_stale_h"):
        tag += f"·{_stale_txt(f['_stale_h'])}"
    return tag


def it_has_transfer(rows):
    return any(it[0] == "transfer" and it[1] for it in rows)


def _price_color(f: dict, qual: bool, price: float):
    """价格四档色：达标实心绿 / 行情破线空心绿 / 擦边琥珀（线 < 价 ≤
    线×(1+NEAR_RATIO)）/ 超线深蓝——与走势环同档同色（表格图不得缺
    擦边档，否则同一次推送两种分档语言）。擦边区间下界严格 >th（收窄，与 webui near 同式）。阈值由调用方写 f["_th"]，缺省退
    两档兼容旧调用。
    破线未达标（价≤线但口径不符：飞猪税前/中转衔接欠）曾落入超线同款
    深蓝——同表「更便宜反默认色」梯度倒挂；归 C_QUAL 空心
    （_price_hollow），与走势环「实心=达标/○描绿=行情破线」同构：
    同色系、空心=行情口径未必可出手。 档位结构收 _tier_of 单源。"""
    t = _tier_of(price, f.get("_th") or 0, qual)
    if t >= 1:            # 2=真达标 1=行情破线（空心由 _price_hollow 表达）
        return C_QUAL
    return C_NEAR if t == -1 else DESIGN.PRICE_PLAIN


def _price_hollow(f: dict, qual: bool, price: float) -> bool:
    """行情破线未达标 → 价格空心绿字。档位与 _price_color 同出
    _tier_of（色归 _price_color、空心归本函数，消费端只此一处渲染）。"""
    return _tier_of(price, f.get("_th") or 0, qual) == 1


def _summary_join(measure, bits, budget):
    """summary 宽度预算逐条取：调用端 [:4] 静态截断曾把
    第 5+ 条 KPI 丢出图外（两航线×两日期=8 bits 时后日期档位图上无从
    可见）——按 base14 字尺度量能放几条放几条，至少 1 条（单条超宽
    仍交 _fit_text 降号兜底）。measure(t)=像素宽回调；bits 为空返回空串。
    本函数恒纯：返回段只含数据位，禁加任何标记段——调用端按
    「分隔符计数+1」切片消费返回段，标记混入会冒充数据位多跳一条
    （r244 Soldier P0 判例）；「等N条」留痕归 _summary_lines 尾注。"""
    out = []
    for _b in bits or []:
        _cand = " ｜ ".join(out + [str(_b)])
        if not out or measure(_cand) <= budget:
            out.append(str(_b))
        else:
            break
    return " ｜ ".join(out)


def _summary_lines(measure, items, budget, max_lines=3):
    """summary/运维注共用的「预算循环+尾注留痕」单源：预算内逐条取行
    （至多 max_lines 行），余量以「等N条」尾注留痕——静默丢曾让
    「图脱离消息上下文判档」对未入位航线缺失（r244 P3-1）。尾注在
    全部切片之后追加：装得下并回尾行（_summary_join 度量）、装不下
    独立成行（任何预算下尾注都有落点，P2-1 不可达分支收口）；
    图高按行数参数化天然支持额外行。"""
    lines_ = []
    rest = [str(_b) for _b in items]
    for _ in range(max_lines):
        if not rest:
            break
        _ln = _summary_join(measure, rest, budget)
        if not _ln:
            break
        lines_.append(_ln)
        rest = rest[_ln.count(" ｜ ") + 1:]
    if rest and lines_:
        _tail = f"等{len(rest)}条"
        _merged = _summary_join(
            measure, lines_[-1].split(" ｜ ") + [_tail], budget)
        if _tail in _merged:
            lines_[-1] = _merged
        else:
            lines_.append(_tail)
    return lines_






def _transfer_layover_line(f):
    """中转衔接第二行 token 链（单源）：停{时长}[·二段{时刻}]。
    二段出发日期双载（跨天中转「二段哪天起飞」辨识信息，webui 明细
    「二段 MM-DD HH:MM」同款；无日期行维持「二段 HH:MM」旧词面零
    漂移）。跨航站楼 token 不在此链——挂到达列第二行（见渲染处
    注），挤进本链会随列宽截断面常态被吃（目检实录）。"""
    parts = []
    lay = str(f.get("layoverT") or "").strip()
    if lay:
        parts.append(f"停{lay}")
        l2 = str(f.get("lay2dep") or "").strip()
        _tgd = str(f.get("transGoDate") or "").strip()
        if _tgd and l2:
            l2 = f"{_tgd[5:]} {l2}"
        if l2:
            parts.append(f"二段{l2}")
    return "·".join(parts)










# freeimage.host 官方文档公开的匿名上传 key（免注册、永久保存、直链 iili.io）
FREEIMAGE_KEY = "6d207e02198a847aa98d0a2a901485a5"

# freeimage 上传端点已封禁（全量 400/111），
# 每轮先打注定失败的请求再降级=每轮多一次失败请求+日志噪音。连败 ≥3
# 跳过主床，此后每 10 次上传重探一次（恢复即自动回归）。原 pixhost
# 降级档已撤出（显示端不可达死链，见 upload_chart 注），失败一律
# 返回 None 交调用方图挂文本兜底
_FREEIMG_STATE = {"n": 0, "probe": 0}











# ---- 近期明细合并（供告警/控制台补位被限流平台） ----
def recent_platform_flights(db_path, from_city, to_city, date, hours=6):
    """返回 {platform: (age_hours, flights)}——各平台最近一次成功航班明细。

    当轮某平台被限流无明细时，用其近 N 小时最后成功明细补位展示
    （航班班期/时刻日内不变，价格可能滞后，调用方须标注并只用于展示）。"""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    # 时间窗下推到 SQL（与下方 `age > hours: continue` 同界）：原实现
    # 先取全部历史行再逐条 json.loads，只为丢掉窗口外——生产实测 2823 行
    # × 28KB extra 白解析 ~8s/航线-日期。fetched_at 为
    # '%Y-%m-%d %H:%M:%S' 定长格式，字符串比较即时间比较。
    _has_prov = any(r[1] == "prov" for r in conn.execute(
        "PRAGMA table_info(flight_prices)").fetchall())
    _cols = ("id AS _row_id, platform, extra, fetched_at"
             + (", prov" if _has_prov else ""))
    rows = conn.execute(
        "SELECT " + _cols + " "
        "FROM flight_prices "
        "WHERE from_city=? AND to_city=? AND depart_date=? AND extra != '' "
        "AND fetched_at >= datetime('now', 'localtime', ?) "
        "ORDER BY id DESC",
        (from_city, to_city, date, f"-{int(hours)} hours")).fetchall()
    conn.close()
    now = datetime.now()
    out = {}
    for r in rows:
        p = r["platform"]
        if p in out:
            continue
        try:
            ts = datetime.strptime(r["fetched_at"], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        age = (now - ts).total_seconds() / 3600
        if age > hours:
            continue
        try:
            obj = json.loads(r["extra"])
        except Exception:
            continue
        if isinstance(obj, list) and obj:
            # 补位行必须保留该次成功采集的真实时刻：旧实现只回 age，
            # 下游写不出 fetchedAt，<0.5h 的补位还会被四舍五入成 0h
            # 冒充本轮。这里把 DB 的 fetched_at 随行挂回，展示/导出
            # 均按“补位 N.Nh”如实标注。
            for _ix, _it in enumerate(obj):
                if isinstance(_it, dict):
                    _it["_fetched_at"] = r["fetched_at"]
                    # 双重对齐溯源：补位行也必须带 DB id + extra 下标，
                    # 否则详情/CSV 把“有 raw”误标未采（生产 1432 行
                    # rowId=null 实锤）
                    _it["_row_id"] = r["_row_id"]
                    _it["_raw_idx"] = _ix
                    # 补位行也必须带该次采集的入口/路径溯源；原先 SQL 没取
                    # prov，整条链路落到 UI 都是 {}（用户实报「补位数据看着
                    # 奇怪、无法核对来源」）。NULL/空串原样透传，不臆造。
                    if _has_prov:
                        _it["_prov"] = r["prov"] or ""
            out[p] = (age, obj)
    return out


# ---- 组合出口 ----
def _user_scope(cfg, user=""):
    """返回 (notifier配置, 原始routes列表)：按用户名定位，兼容旧单用户格式。"""
    for u in (cfg.get("users") or []):
        if str(u.get("name")) == user:
            return (u.get("notifier") or {}), u.get("routes") or []
    return (cfg.get("notifier") or {}), cfg.get("routes") or []


def _enabled_routes(routes):
    """启用航线过滤（「enabled is not False」口径单源）：出图遍历、日报
    查价入口与 build_and_push 空图归因共用——停用态判定禁改一处漂一处。"""
    return [r for r in (routes or []) if r.get("enabled") is not False]


def _transfer_empty_note(lay_min, arrival_max):
    """中转空组归因词面，按真实生效的约束成分拼装：衔接下限未配置
    （lay_min=0）时不出「衔接≥0 分钟」负信息段（0 下限=无约束，读者
    会对着词面找不存在的约束）；到达约束恒生效（_rounds 链 02:00 兜
    底），缺省形态保持「次日 02:00」兜底词面；双约束皆缺省归因渠道
    未回数。"""
    if lay_min <= 0 and not arrival_max:
        return "暂无数据（该轮渠道未回中转班次，下轮自动补上）"
    parts = []
    if lay_min > 0:
        parts.append("衔接≥%d 分钟" % lay_min)
    parts.append("%s 前到达" % (arrival_max or "次日 02:00"))
    return "暂无满足约束的班次（%s）" % "·".join(parts)


def _group_empty_note(kind, lay_min, arrival_max):
    """明细总表组空态词面（kind 分派单源）：direct 组说「未回直飞
    班次」且不拼衔接/到达约束段——那是中转判据，直飞组（含带 meta
    形态）复用中转词面曾印出「未回中转班次」「衔接≥N 分钟」的组头
    错位词面；transfer 组三档原样透传 _transfer_empty_note。"""
    if kind == "direct":
        return "暂无数据（该轮渠道未回直飞班次，下轮自动补上）"
    return _transfer_empty_note(lay_min, arrival_max)


def _route_latest_flights(db_path, fc, tc, date, max_age_min=150,
                          dep_win=None, seen_out: set = None,
                          xphans_out: list = None):
    """该航线各平台最近一次有明细的 extra 合并池（仅新鲜数据，不带补位）。

    dep_win=(dmin,dmax)：出发窗口与列表链同参过滤——日报 KPI/🎯 若不
    同窗，会与当轮推送各说各话（窗口外班次上「达标」）。
    seen_out：可选出参回传「池内平台集合」（stats 出参先例）——日报
    运维对账注需要「配置平台 − 池内平台」差集，本函数是唯一知情点。
    xphans_out：可选出参回传孤低价守卫拦截行 (platform, price)——
    剔除静默曾让日报读者无法区分「没有便宜班次」与「有班被守卫剔除」。"""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT platform, extra, fetched_at FROM flight_prices "
        "WHERE extra != '' AND from_city=? AND to_city=? AND depart_date=? "
        "ORDER BY id DESC", (fc, tc, date)).fetchall()
    conn.close()
    out, got = [], set()
    for r in rows:
        p = r["platform"]
        if p in got:
            continue
        try:
            ts = datetime.strptime(r["fetched_at"][:19], "%Y-%m-%d %H:%M:%S")
            age_h = (datetime.now() - ts).total_seconds() / 3600
            if age_h * 60 > max_age_min:
                continue
        except Exception:
            continue
        got.add(p)
        try:
            obj = json.loads(r["extra"])
        except Exception:
            continue
        if isinstance(obj, list):
            from core.flightnorm import normalize as _fnorm
            _mm_n = _ok_n = 0
            for f in obj:
                if isinstance(f, dict) and "price" in f:
                    g = dict(f)
                    g["_platform"] = p
                    # 时效角标（_plat_tag 自动渲染「·Nh前」）：日报池是
                    # 数据池口径（_POOL_NOTE）每平台最新一份，最旧行与
                    # 刚抓价图上无区分
                    # 曾是信息密度短板——告警池补位行同款角标对齐；
                    # ≥1h 才标（0.5h 渲染成「0h前」是负信息）
                    g["_stale_h"] = round(age_h, 1) if age_h >= 1 else 0
                    _fnorm(g, date)
                    if g.get("_dep_mismatch"):
                        _mm_n += 1
                        continue  # 渠道滚动行不入日报池（三端同一可信口径）
                    if dep_win and not Alerter._dep_in_window(
                            _pad_hhmm(g.get("depTime")),
                            dep_win[0], dep_win[1]):
                        continue
                    try:
                        g["price"] = round(float(g["price"]))
                    except (TypeError, ValueError):
                        pass
                    out.append(g)
                    _ok_n += 1
            # 平台最新一份整行是渠道滚动行（元素全被日期滚动门滤空）：
            # 释放平台槽回退到上一份真实行——滚动行不含该日期任何真航班，
            # 顶槽空转=白丢该平台（跳采上线过渡窗内已落库的滚动行）；
            # 非滚动原因的空池维持「最新一份占槽」原语义不动
            if _ok_n == 0 and _mm_n:
                got.discard(p)
    # 同指纹衔接补全：qunar 列表页无停留时长，缺 layoverM 的链在配置了
    # 衔接下限时会被 _split_market_pool 滤掉——日报「中转最低」因此比
    # 同轮心跳/控制台偏高（实锤 2164 vs 2190 同轮两价）
    try:
        Alerter._propagate_layover(out)
        # 决策字段同步补全（cabin/meal/prate/plane）：日报
        # 明细次行信息密度与告警池对齐
        Alerter._propagate_fields(out)
    except Exception:
        pass
    # 跨渠道孤低价守卫（第五消费端）：日报 KPI/明细表/查现价
    # 选台同一防线——防幻影窗口内的异源低价推进
    # KPI 与明细（池各平台「最新行」可错峰 ≤2.5h，锚语义弱于同轮，
    # 但「单渠道整行异源」的幻影场景仍成立）
    _dgrp = {}
    for f in out:
        _dgrp.setdefault(bool(f.get("transCity")), []).append(f)
    for _g in _dgrp.values():
        Alerter._mark_xchan(_g)
    # 第二层混合池守卫（与告警链同序同函数：分类标后、收集剔除前，
    # 分类标记行仍在场参与混合锚）：分类池锚=「其他渠道同类最低中位」，
    # 双渠道同轮毒价互抬锚可穿透——混合池直飞行价进池把中位抬过比率线
    # （互抬对的解救机理=锚供给变宽，单遍定版勿迭代；健康锚 <2 供给
    # 时互抬属纯统计无解数学边界，宁漏勿假守卫）。拦截行随 xphans_out
    # 进日报对账注（「孤低价拦截×N」词面与告警侧同语言）
    Alerter._mark_xchan(out)
    if xphans_out is not None:
        xphans_out.extend((f.get("_platform") or "?", f.get("price"))
                          for f in out if f.get("_xphan"))
    out = [f for f in out if not f.get("_xphan")]
    if seen_out is not None:
        seen_out.clear()
        seen_out.update(got)
    return out


def _daily_ops_notes(user_platforms, seen, names, date, mkt_t=None,
                     xphans=None, transfer_baggage="", codes=None):
    """日报运维对账注（E-P2-1：渠道部分缺勤时每日日报曾静默——
    告警链 _ops_notes 有「当轮无数据」注，日报是每日唯一综合视图
    反而无）。词面与告警链同族：「{航线} {短日期} 当轮无数据：渠道、
    渠道」（「当轮」限定与同图近 6h 补位行不再读感矛盾，两路同改）。
    WD-P2-5 能力对称收编：补「直挂标注缺失」「孤低价拦截」两族（与
    告警侧同语言）——曾读者无法区分「没有便宜班次」与「有班被守卫/
    判据剔除」。落点=明细表 PNG 小注（文本直出占首屏曾是反模式）。
    全勤且无拦截返空。
    codes=(from_code, to_code) 供国际域判定：国际段豁免零供给面
    渠道（Alerter.PLATFORM_INTL_ZERO_SUPPLY 单源，与告警侧同律）；
    缺省不豁免（保守——调用点无码的旧形态零回归）。"""
    notes = []
    ds = date[5:].replace("-", "/") if date else ""
    # 航线短名单源（Alerter._route_short，与告警侧 _ops_notes 同语言
    # 同宽度口径）：全名形态恰超 0.5 半角逼入降级链病句「当轮无数据：
    # (截)」（渠道名全灭，r289 P2-A 干跑实录）——缩写形态恒达标，
    # 全链降级档自然可达，图内小注与告警图小注同词
    from types import SimpleNamespace
    rs = Alerter._route_short(SimpleNamespace(from_name=names[0],
                                              to_name=names[1]))
    _intl = False
    if codes:
        try:
            from core.intl import is_intl_route as _iir
            _intl = _iir(codes[0], codes[1])
        except Exception:
            _intl = False
    _zero_sup = (Alerter.PLATFORM_INTL_ZERO_SUPPLY if _intl else frozenset())
    missing = [p for p in (user_platforms or [])
               if p not in (seen or set()) and p not in _zero_sup]
    if missing:
        notes.append("%s %s 当轮无数据：%s" % (
            rs, ds,
            "、".join(Alerter.plat_cn(p) for p in missing)))
    if (str(transfer_baggage or "") == "direct" and (mkt_t or [])
            and not any(_tie_grp_flagged(f) for f in (mkt_t or []))):
        notes.append(f"{rs} {ds} "
                     f"中转直挂标注缺失·按未标注判不达标")
    if xphans:
        byp = {}
        for p, v in xphans:
            byp[p] = min(byp.get(p, 9e9), v if v else 9e9)
        xnames = "、".join(
            f"{Alerter.plat_cn(p)}￥{v:.0f}"
            for p, v in sorted(byp.items(), key=lambda kv: kv[1]))
        notes.append(f"{rs} {ds} "
                     f"孤低价拦截×{len(xphans)}：{xnames}")
    return notes


def _daily_ops_fallback(ops_notes):
    """明细表图挂兜底的运维对账注段（推送审校 P3-1，能力对称——
    告警路径同场景 ops 注随兜底在场，日报曾只回退 KPI+TOP：对账注
    随图沉没，图挂日恰是渠道故障高发日，读者无法区分「没有便宜班次」
    与「班次被守卫剔除」）。降级链与行宽守卫复用告警侧单源
    （_ops_fallbacks + _fit_line，渠道名优先入预算），空注零占位。"""
    out = ""
    for n in (ops_notes or []):
        out += _fit_line("> ⚠️ " + n,
                         fallbacks=_ops_fallbacks(n)) + "\n\n"
    return out


def _daily_top_fallback(directs, mkt_t, lay_min=0, arrival_max=""):
    """明细表图挂的文本兜底（WD-P2-4，与告警路径 _top3_blocks/
    _channel_market_lines 能力对称）：两池各最低 5 行（与告警侧
    _top3_blocks[:5] 同量，r257 备案③ 收口 [:3] 漂移）——日报是
    每日唯一综合视图，图挂曾只剩 KPI 三行整段蒸发明细。行走
    _fmt_flight_line（价格核心判据恒在；无链接合规——图挂兜底区
    定律豁免）。🔥 档随池行 _qual 预打旗标（_split_market_pool 按
    _qual_price 口径预打，与告警路径 _tie_any_ok 同口径）——同班
    达标行在兜底文本不亮 🔥 曾是档位语言缺失（r235 推送 P2-3，
    能力对称家族）。空池出组头+归因行（审校 P2-1 能力对称：图内
    空态与告警兜底都有归因行，日报兜底独缺=窗口/衔接滤除型空池
    零解释位；词面复用 _group_empty_note/_transfer_empty_note
    单源，勿手抄第二份）。"""
    out = ""
    for label, pool, kind in (("✈️ 直飞最优", directs, "direct"),
                              ("🔁 中转最优", mkt_t, "transfer")):
        # 容量 5 与告警路径 _top3_blocks[:5] 对齐（r257 备案③：v15133
        # 立项语义=TOP5、实现曾 [:3] 漂移——日报是每日唯一综合视图，
        # 兜底容量反低于告警总表=能力不对称）
        top5 = sorted((f for f in (pool or [])
                       if isinstance(f.get("price"), (int, float))),
                      key=lambda f: f["price"])[:5]
        if not top5:
            # 文本兜底区行宽守卫同律（r286 钉语义）：归因词面全形
            # ≈35-50 半角，短约束形态可达、超限落主体档——主体档从
            # note 剥括注派生（「暂无满足约束的班次」/「暂无数据」
            # 随归因形态单源走，硬编码第二词面会让缺省档〔渠道未回
            # 数〕错落约束词误导读者）。主体档全集 ≤20 半角恒合规，
            # 更深地板档数学不可达（死档判据十六§16）不设
            note = _group_empty_note(kind, lay_min, arrival_max)
            head = note.split("（")[0].strip() or "暂无数据"
            line = _fit_line(note, fallbacks=[head])
            out += (f"#### {label}（图未出，文本兜底）\n\n" + line + "\n\n")
            continue
        # 标题减一字（r286 P3-1）：原「明细图未出」恰满 40/40 零缓冲
        # （纯 CJK 无校准膨胀项），基座任何变化即窄屏折行断点失控
        # （URGENT_FAIL_NOTE 同病先例）——36/40 留缓冲
        out += f"#### {label}（图未出，文本兜底）\n\n"
        for i, fl in enumerate(top5, 1):
            fire = "🔥 " if bool(fl.get("_qual")) else ""
            try:
                # keep_cross=True（Soldier M-1）：日报文本兜底区无
                # hits 段，跨天括注零第二承载位——保码档不启用，
                # 跨天恒保到地板（误判当日达防线不动）
                out += (Alerter._fmt_flight_line(
                    fl, i, fire, keep_cross=True) + "\n\n")
            except Exception:
                out += f"{i}. ￥{fl['price']:.0f}\n\n"
    return out


def _daily_compare_fallback(directs, mkt_t, date, logger=None):
    """日报图挂兜底的「同班比价」段（r289 P2-B，三十§3 能力对称
    第五案：告警兜底经 _top3_blocks 尾部 _cross_compare 保有比价
    文本，日报兜底无比价消费点——比价离群警示随图沉没）。单源复用
    Alerter._cross_compare（指纹分组/两行制/离群标注/守卫链全同源）；
    空候选返空串零占位（与图内 _comp 组装同判据），组装异常降级无段
    （不阻塞兜底其余段）。logger 由 build_and_push 透传（推送审校
    P3-1：本函数是模块级，logger 是 build_and_push 形参不在本作用域
    ——旧码保险丝自身 NameError 二次上抛、日报整轮崩）。"""
    try:
        return Alerter._cross_compare(
            [{"date": date,
              "pool": list(directs or []) + list(mkt_t or [])}])
    except Exception as e:
        if logger:
            logger.debug("[日报] 比价兜底组装失败: %s", e)
        return ""


def _daily_market_fallback(pmins, best_rows=None):
    """日报图挂兜底的「各渠道最低」段（审校 P3-2 能力对称，三十§3）：
    告警兜底有 _channel_market_lines，日报兜底曾只有 KPI+TOP5+对账注
    ——图一挂，日报文本侧渠道维度整层消失。吃 _plat_mins 产物
    ({plat: (价, has_dtl)}) 纯数据无链接（合定律）；渠道名进前缀预算
    （_channel_market_lines 同律：病理长平台键曾让前缀自身超预算整行
    恒破 40），行尾地板档「￥价格」恒落位。五渠道同价（近实发轮
    常态）合并单行「N渠道 最低 …」——合并判据与告警链同构（r289
    P3-A）：_fmt_brief 逐字相等才合并（P3-D 收口：纯价格相等曾把
    不同班并成一行丢航班身份，身份随 brief 在行；价格相等而班次不同
    维持逐渠道行如实分列）；行缺席（best_rows 缺席/渠道无行）回退
    逐渠道价格行，不产出无身份合并行。"""
    vals = [(pl, v) for pl, (v, _dtl) in (pmins or {}).items()
            if isinstance(v, (int, float))]
    if len(vals) >= 2 and len({v for _pl, v in vals}) == 1:
        _mpre = f"- {_cnt_cn(len(vals))}渠道 最低 "
        # 地板下限随合并行价格词面（6 位国际价词面 9 半角，标定值
        # 非常量律；逐渠道行分支同律）
        _floor = max((Alerter._brief_floor(v) for _pl, v in vals),
                     default=8)
        _budget = max(_floor, 40 - _dw_line(_mpre))
        _briefs = []
        for pl, _v in vals:
            row = (best_rows or {}).get(pl)
            if row is None:
                _briefs = []
                break
            try:
                _briefs.append(Alerter._fmt_brief(row, budget=_budget))
            except Exception:
                _briefs = []
                break
        if _briefs and len(set(_briefs)) == 1:
            return f"{_mpre}{_briefs[0]}\n\n"
    out = ""
    for pl, (v, _dtl) in (pmins or {}).items():
        if not isinstance(v, (int, float)):
            continue
        cn = Alerter.plat_cn(pl)
        # 截断补 (截) 留痕（与告警兜底/运维对账行同纪律）：截痕自身
        # 进预算量宽，静默截尾=读者不知有截。截断基准=40−地板（地板
        # 随价格词面 _brief_floor：国内 5 位价=32，6 位国际价词面 9
        # 半角时 31——pre 装满会让 brief 档整行越界，前缀自身进预算
        # ——守卫链尾恒达标律的取数侧）
        _lim = 40 - Alerter._brief_floor(v)
        if _dw_line(f"- {cn} 最低 ") > _lim:
            while cn and _dw_line(f"- {cn}(截) 最低 ") > _lim:
                cn = cn[:-1]
            cn = (cn or "?") + "(截)"
        row = (best_rows or {}).get(pl)
        if row is not None:
            # 逐渠道行带航班身份（与告警链 _channel_market_lines 同构：
            # pre + _fmt_brief，pre 进预算扣减——价格判据随行，班次
            # 可核对）。行字段残缺回落纯价格行（兜底段必须是全链最
            # 坚韧组件：normalize 只改写不创建 name，缺键行生产可达，
            # 且本函数在日报 except 分支无遮罩调用）
            pre = f"- {cn} 最低 "
            try:
                out += pre + Alerter._fmt_brief(
                    row,
                    budget=max(Alerter._brief_floor(v),
                               40 - _dw_line(pre))) + "\n\n"
            except Exception:
                out += f"- {cn or '?'} 最低 ￥{v:.0f}\n\n"
        else:
            out += f"- {cn or '?'} 最低 ￥{v:.0f}\n\n"
    return out


def _plat_mins(pool):
    """「各渠道最低」子节组装（告警路径 _plat_mins_for 同构，
    (价, has_dtl) 元组按价升序）：去重后池的合并行只保留池序首渠道
    _platform——按行展开曾把并行同价渠道挤掉（tuniu 真实最低被抬成
    独有行的更高价、仅一条同价行时整渠道消失）；合并行随行携带
    _tie_plats（_dedup_tie 累计的并行渠道集合），按集合展开每渠道
    真实最低价。无集合的行按自身 _platform（原口径零漂移）。"""
    out = {}
    for f in pool:
        plats = f.get("_tie_plats") or [f.get("_platform") or "?"]
        v = f.get("price")
        if not price_band_ok(v, el=f):
            continue
        for pl in plats:
            if pl not in out or v < out[pl][0]:
                out[pl] = (v, True)
    return dict(sorted(out.items(), key=lambda kv: kv[1][0]))


def _plat_best_rows(pool):
    """各渠道最低价代表行（_plat_mins 的行维度伴生，同展开同序）：
    同价合并判据需要航班身份（P3-D）——纯价格把不同班并成一行曾丢
    身份；_tie_plats 合并行对全部并行渠道共享同一代表行（同班实锤）。"""
    out = {}
    for f in pool:
        plats = f.get("_tie_plats") or [f.get("_platform") or "?"]
        v = f.get("price")
        if not price_band_ok(v, el=f):
            continue
        for pl in plats:
            if pl not in out or v < out[pl].get("price", 9e9):
                out[pl] = f
    return out


def _split_market_pool(fs, rc):
    """日报表格行池拆分（与走势 _rounds 同参同口径）：
    directs=直飞行情池；mkt_t=中转行情池——到达约束+衔接下限过滤，
    不限直挂（直挂仅达标判定参与，否则历史数据长段空窗）。
    中转行就地打绿旗 _qual=价格≤阈值 且 全口径 _transfer_ok（含直挂），
    行情与达标两层语义各自表达、互不混池。返回前两池各过 _dedup_tie：
    与告警路径同价合并对称（日报 TOP5 曾被同班多渠道复读占槽——
    5 槽仅载 3 班，每日唯一综合视图容量反而更低）；_tie_n 随行，
    _plat_tag「·同价×N」角标自动渲染。_qual 在 dedup 前逐成员预打，
    合并行组 OR（任一成员合规即绿）由 _dedup_tie 内聚合收口。"""
    # 脏价守卫：非数值/越界价行不入池——曾穿透到 min(key=
    # price) 抛 TypeError、￥{:.0f} 抛 ValueError，整张日报明细表图被
    # 外层 try 跳过只剩「生成失败」文本（查现价池第五消费端已守，此处漏）
    fs = [f for f in fs if price_band_ok(f.get("price"), el=f)]
    am = rc.get("transfer_arrival_max", "02:00") or "02:00"
    lay_min = int(rc.get("transfer_layover_min", 0) or 0)
    at_ = float(rc.get("alert_transfer", 0) or 0)
    ad = float(rc.get("alert_direct", 0) or 0)
    directs = [f for f in fs if not f.get("transCity")]
    for f in directs:   # 直飞行同打绿旗：全表「价格绿=达标」同一语义
        f["_th"] = ad   # 琥珀擦边档判定（_price_color）——曾从不写，
        f["_qual"] = bool(ad > 0 and _qual_price(f) <= ad)   # 日报表
        # 恒两档色、与同日报走势环/KPI 两套分档语言（修复）
    mkt_t = []
    for f in fs:
        if not f.get("transCity") or not Alerter._arrival_ok(f, am):
            continue
        lm = f.get("layoverM")
        if not (lay_min <= 0 or (isinstance(lm, int) and lm >= lay_min)):
            continue
        f["_th"] = at_
        f["_qual"] = bool(at_ > 0 and _qual_price(f) <= at_
                          and Alerter._transfer_ok(f, rc))
        mkt_t.append(f)
    return _dedup_tie(directs), _dedup_tie(mkt_t)


_DAILY_BYTE_BUDGET = 16000
_BUDGET_NOTE = ("> ⚠️ 内容超长已精简\n\n"
                "> 部分小节明细从略（价格与入口保留）\n\n")


def _daily_byte_budget(head, blocks, tail, budget=_DAILY_BYTE_BUDGET):
    """日报构建端字节预算（P3-B，地板档总额预留制·二十五§2）：消费端
    发送端 18000B 硬顶截断保头部——尾部恰是小节明细，发送端截断只留
    泛化尾注不说明丢了什么。构建端预算 16000B（留出发送端尾注与通道
    差异余量）：各节地板档（标题+KPI 价格行+查现价链接）总额先扣，
    全量档在剩余空间按序竞争，装不下的全量档降级为其地板档——任何
    一节的核心判据不随载体陪葬；留痕行说明精简面（防「推送数据缺失」
    观感）。全量档预算内逐字节不变（生效域门控：门判据=产物变短，
    非截断轮零变形，三十§10）。地板总额自身超预算的病理配置域（数十
    航线）按序落盘不裁切：每节核心判据仍完整，总量越界由发送端尾注
    兜底（恒达标律约束「现实可达的最坏输入」，十九§15）。"""
    def _b(x):
        return len(x.encode("utf-8"))

    fulls = [_b(f) for f, _fl in blocks]
    floors = [_b(fl) for _f, fl in blocks]
    if _b(head) + sum(fulls) + _b(tail) <= budget:
        return head + "".join(f for f, _fl in blocks) + tail
    used = _b(head) + _b(tail) + sum(floors)
    take = []
    deg = 0
    for i, (full, floor) in enumerate(blocks):
        if used - floors[i] + fulls[i] <= budget:
            take.append(full)
            used += fulls[i] - floors[i]
        else:
            take.append(floor)
            deg += 1
    note = _BUDGET_NOTE if deg else ""
    return head + "".join(take) + note + tail


def _rc_of(routes_cfg, fc, tc, date):
    """日报小节的航线配置匹配：日期精确匹配优先（同一城市对多日期
    各自配阈值/窗口是明示场景，按城市对取首条曾让第 2+ 日期小节的
    KPI 阈值/明细 meta 用错配置——同屏走势图对、KPI 错），无精确
    匹配再回退城市对。"""
    return next((r for r in routes_cfg
                 if r.get("from") == fc and r.get("to") == tc
                 and date in (r.get("dates") or [])),
                next((r for r in routes_cfg
                      if r.get("from") == fc and r.get("to") == tc), {}))


def _daily_route_key(routes_cfg):
    """日报小节行程时间序排序键工厂（主推送 _digest_payload 同律）：
    键首=航线配置最早日期，去程日期在前返程在后；上游 charts 键序按
    (from,to,date) 字典序（H<S），返程城市对曾整体排到去程前（主推
    送侧同病灶用户实报「应该优先展示去程」已修，日报侧遗留）。城市
    对字典序只在同日作次级；无配置匹配（病理形态）退自身 date。"""
    def key(k):
        fc, tc, date = k
        ds = [d for d in (_rc_of(routes_cfg, *k).get("dates") or []) if d]
        return (min(ds) if ds else date, fc, tc, date)
    return key


def build_and_push(cfg, logger, notifier, user=""):
    """为该用户的航线生成文本日报并推送；返回是否成功。"""
    # 入口清陈旧 errcode：提前 return（无可读数据）时 notifier 仍带着
    # 上一条告警轮的 -1 留痕，maybe_daily_report 的「-1 幽灵按已推落账」
    # 守卫会误命中把当日日报静默吞掉——本轮尚未发送，任何残留皆陈旧
    # （发送路径随后重新留痕，不受影响）
    if hasattr(notifier, "last_errcode"):
        notifier.last_errcode = None
    ncfg, routes_cfg = _user_scope(cfg, user)
    # 对账注基准=该用户的渠道清单（与 routes 同构：命名用户取用户级，
    # 旧单用户格式回全局，均未配回默认四渠道——与告警链 build_users
    # 物化同构，回退 [] 曾=永不告缺）。渠道部分缺勤时日报不再静默
    _user_plats = next((u.get("platforms") for u in (cfg.get("users") or [])
                        if str(u.get("name")) == user), None) \
        or (cfg.get("platforms") or ["qunar", "fliggy", "tongcheng", "tuniu"])
    db_path = _anchored_db(cfg)
    # 有扫描数据的航线出小节；「全窗零数据」走尾部单行对账（词面不变）。
    # has 判据与主循环同参（am/layover/dep_win/阈值全同源），预计算后
    # 尾部对账不再重复查库。
    _withdata = []
    _zero_notes = []
    _seen_keys = set()
    for r in routes_cfg:
        if r.get("enabled") is False:
            continue
        am = r.get("transfer_arrival_max", "02:00") or "02:00"
        _dmin = (r.get("dep_time_min") or "").strip()
        _dmax = (r.get("dep_time_max") or "").strip()
        _dw = (_dmin, _dmax) if (_dmin or _dmax) else None
        nm = (f"{r.get('from_name') or r['from']}"
              f"→{r.get('to_name') or r['to']}")
        for date in r.get("dates") or []:
            key = (r["from"], r["to"], date)
            if key in _seen_keys:
                # 配置直迭代不去重会双渲染小节（同键两条 route）
                continue
            _seen_keys.add(key)
            try:
                has = _rounds(db_path, r["from"], r["to"], date, am,
                              layover_min=int(r.get("transfer_layover_min", 0) or 0),
                              dep_win=_dw, rc=r,
                              th_d=float(r.get("alert_direct", 0) or 0),
                              th_t=float(r.get("alert_transfer", 0) or 0))
            except Exception:
                has = []
            if has:
                _withdata.append(key)
            else:
                _zero_notes.append(
                    _zero_data_line(nm, date, note="近48时无数据",
                                     reason="") + "\n\n")
    if not _withdata:
        # 零启用航线=配置面预期（停用态空转轮 INFO 归静默，防 WARNING
        # 每轮刷屏）；有启用航线而零数据才是真异常，保留告警词面
        if not _enabled_routes(routes_cfg):
            logger.info("[日报] 航线全部停用或未配置，跳过")
        else:
            logger.warning("[日报] 近 48 小时无可读数据，本报告未发")
        return False
    head = "#### 📈 每日价格日报\n\n"
    # 图例行撤入走势图（图内点环分档小注与本行同款四档，双份
    # 冗余；无链接信息一律入图的定律）——文本只留口径时间戳。短式
    # 原行 47 半角无守卫手机必折行；「档位图例见图内」
    # 与图内小注双份冗余删
    head += f"> ⏱{datetime.now().strftime('%m/%d %H:%M')} · {_POOL_NOTE}口径\n\n"
    blocks = []
    for (fc, tc, date) in sorted(_withdata,
                                 key=_daily_route_key(routes_cfg)):
        rc = _rc_of(routes_cfg, fc, tc, date)
        # 双保险：前置循环已按 enabled 过滤，这里再挡一次热载中途停用
        if rc.get("enabled") is False:
            continue
        names = (rc.get("from_name") or fc, rc.get("to_name") or tc)
        sec = []
        # （标题引用行）同源一处配置——窗词面 dep_win_txt 单源（告警
        # 小节标题同用）。日报读者对「为何只见晚间班」此前无解释
        dmin = (rc.get("dep_time_min") or "").strip()
        dmax = (rc.get("dep_time_max") or "").strip()
        dep_win = (dmin, dmax) if (dmin or dmax) else None
        # 短日期 MM/DD 与主推送 _date_short 同式；H2 曾渲染成大标题。
        # 行宽守卫与主链路同法（长城市对 #### 直落 >20 全角
        # 窄屏折行断点不受控——日期下沉独立引用行）
        _sec_title = _route_section_title(names, date,
                                          dep_win=dep_win_txt(dmin, dmax))
        sec.append(_sec_title)
        _seen_plats = set()
        _xphans = []
        fs = _route_latest_flights(db_path, fc, tc, date, dep_win=dep_win,
                                   seen_out=_seen_plats,
                                   xphans_out=_xphans)

        def _p7_note(long=True):
            """近 7 天直飞最低参照（空小节补偿/未设线 KPI 共用）。
            独立引用行形态（r258-P2-1）：长形「近7天直飞最低 ￥N
            （MM/DD HH:MM）」去前导分隔符后独立成行走 _fit_line 守卫，
            4 位价 39/40、5 位价 40/40 全价位带恒落位——旧「同行拼接
            +紧凑档」形态产「无渠道明细7天最低￥N」连读病句、参照时刻
            被裁，已退役。
            fallbacks 列表急切求值：空池小节长形回算一次
            （_rounds 本地库，量级可忽略）。"""
            try:
                _h7 = _rounds(db_path, fc, tc, date,
                              rc.get("transfer_arrival_max", "02:00") or "02:00",
                              hours=168,
                              layover_min=int(rc.get("transfer_layover_min", 0) or 0),
                              dep_win=dep_win, rc=rc,
                              th_d=float(rc.get("alert_direct", 0) or 0),
                              th_t=float(rc.get("alert_transfer", 0) or 0))
                _p7 = [(r[1], r[0]) for r in _h7 if r[1]]
                if _p7:
                    _v, _t = min(_p7)
                    # 独立行长形按整数词面（DB price=round(float) 整值，
                    # f"{_v}" 直插出「￥576.0」尾巴且 5 位价 42/40 超宽）
                    return (f" · 近7天直飞最低 ￥{_v:.0f}（{_t:%m/%d %H:%M}）"
                            if long else f"　近7天最低 ￥{_v:.0f}")
            except Exception:
                pass
            return ""

        def _p7_quote_line():
            """p7 → 独立引用行（「\\n\\n> 词面\\n\\n」含两侧空行；无值
            返回空串零占位）。词面去前导「 · 」后过 _fit_line 守卫，
            长形自身即地板档（价位带内恒 ≤40）。"""
            p7 = _p7_note()
            if not p7:
                return ""
            # 长形自身即地板档（价位带内恒 ≤40，Soldier r258 Minor-3：
            # 全超时 _fit_line 原样返回末档，fallbacks 与单参等价）
            return "\n\n> " + _fit_line(p7.lstrip(" ·")) + "\n\n"

        if not fs:
            # 空明细不再静默：整节只剩一张裸图曾让用户以为日报坏了一半；
            # 补近 7 天直飞最低做参照（数据现成，仅空小节时多一次回算）。
            # 参照独立引用行（r258-P2-1）：与补偿行分行走各自守卫，
            # 粘连病句与参照时刻被裁问题一并消除
            _full = (_fit_line(
                f"> 该日期{_POOL_NOTE}无渠道明细，KPI 与明细总表省略",
                fallbacks=[f"> 该日期{_POOL_NOTE}无渠道明细"])
                # or 表达式（r269 观察级翻身）：p7 非空=「\n\n> 词面\n\n」
                # 补偿行与引用行间单空段（旧恒拼 "\n\n" 曾产四连换行）；
                # p7 空=单空段，双分支零回归
                + (_p7_quote_line() or "\n\n")
                )
            sec.append(_full)
            blocks.append((_full, _full))   # 自最简小节：地板=全量
            continue
        directs, mkt_t = _split_market_pool(fs, rc)
        if not directs and not mkt_t:
            # 明细在但全被到达/衔接约束滤掉：同款补偿行，与空明细小节对称。
            # 补偿行降级链：长形 51 宽超 40 门（r258-P2-1 去 fallbacks
            # 曾漏 restores 此档），裸档 33 宽恒落位地板
            _full = (_fit_line(
                "> 该日期明细均不满足到达/衔接约束，KPI 与明细总表省略",
                fallbacks=["> 该日期明细均不满足到达/衔接约束"])
                + (_p7_quote_line() or "\n\n")
                )
            sec.append(_full)
            blocks.append((_full, _full))   # 自最简小节：地板=全量
            continue
        # KPI：档位词与告警主链四档同义：真达标/行情破线/擦边/差￥N
        # （统一词序「行情破线」=环标小注同词；diff==0 曾不问
        # 口径直读「达线」，同价时文本兜底 🟩（行情价）而图内已读达标）
        ad = float(rc.get("alert_direct", 0) or 0)
        at_ = float(rc.get("alert_transfer", 0) or 0)

        def _kpi_txt(label, price, th, qual_hit):
            """KPI 摘要（文字档位词，小节地板档用）——
             单源 core.alerter.kpi_tier_txt（multi 总表图内
            summary 同语言）；恰达线/擦边词面随单源收口。"""
            return kpi_tier_txt(label, price, th, qual_hit)

        def _kpi_summary():
            out = []
            if directs:
                d_low = min(directs, key=lambda f: f["price"])
                out.append(_kpi_txt("直飞", d_low["price"], ad,
                                    bool(d_low.get("_qual"))))
            if mkt_t:
                m_low = min(mkt_t, key=lambda f: f["price"])
                out.append(_kpi_txt("中转", m_low["price"], at_,
                                    bool(m_low.get("_qual"))))
            return " · ".join(out)

        def _kpi_fallback():
            """KPI 文本行（emoji 档位，与告警主推送同语言）"""
            t = ""
            if directs:
                d_low = min(directs, key=lambda f: f["price"])
                t += _kpi("直飞", d_low["price"], ad,
                          bool(d_low.get("_qual"))) + "\n\n"
            if mkt_t:
                m_low = min(mkt_t, key=lambda f: f["price"])
                t += _kpi("中转", m_low["price"], at_,
                          bool(m_low.get("_qual"))) + "\n\n"
            return t

        def _kpi(label, price, th, qual_hit):
            """千分位去掉；差额「低/差￥N」；幅度尾注走主链单源
            （_kpi_pct_suffix：擦边带挂「擦边N%」四语言同源）；行情价
            破线但达标口径未破（非直挂/衔接不达标）附「（行情价）」
            短注——与主推送「低价却没强提醒」同款解释、同措辞；行宽
            守卫与主链路同款（>40 半角依次丢注→百分比→裸价，降级
            链单源 _pct_fallback_forms）。"""
            mark, gap, tail = "", "", ""
            if th:
                diff = price - th
                # 差额词单源：恰达线非达标读「行情破线」
                gap = gap_txt(price, th, qual_hit)   # 与主推送 KPI 同式
                # 点位单源 tier_dot（P3-5 收口：与主链路四处同源投影）
                mark = tier_dot(qual_hit, diff, th)
                # 尾注仅严格破线挂（与主链路 mkt_note 同律）：
                # 恰达线 diff==0 时 gap 已是完整词面「行情破线」，
                # 再叠「（行情价）」同屏双行情标
                tail = _MKT_NOTE_PAREN if (price < th and not qual_hit) else ""
            # 加粗=「该出手」扫读梯度（推送审校 P1-3 收口）：档位核整体
            # （emoji+label+价）粗——旧「仅价粗」与主链路 _kpi_block 同律
            # 两种实现（mini_kpi 单档粗为准），消费端粗体分段语义统一
            core = f"{mark}{label} ￥{price:.0f}"
            base = (f"**{core}**" if mark == TIER_EMOJI["qual"] + " "
                    else core)
            # 加粗行守卫判定走粗字模投影（E-P2-1，主链路 _kpi_block
            # 同律同轮）：恰卡 40 常规字模的达标行真实渲染 41+ 超红线
            _bold = base.startswith("**")
            if not th:
                # 未设线也给参照值（裸「（未设线）」无从判断贵贱）；
                # 降级序：全形→保参照丢标注→保标注丢参照——5 位价
                # 全形超宽时旧单档链把参照静默丢掉无留痕（r271 P3-2
                # 翻身：中档「￥13576　近7天最低 ￥13576」量测 33/40
                # 可落位）。参照词分支内绑一次（v225 计数钉语义：
                # _p7_note 每分支求值一次，fallback 复用变量）
                _p7n = _p7_note(False)
                return _fit_line(base + "（未设线）" + _p7n,
                                 fallbacks=[base + _p7n, base + "（未设线）"],
                                 bold=_bold)
            mid = base + f"　线￥{th:.0f}　{gap}"
            # pct 三档链尾接旧链深档 [mid, base]（丢行情注→裸价）：
            # 只接 forms[1:] 时 pct 空三档同形=零降级超宽直出、pct
            # 非空链尾=mid+tail 档序颠倒（行情注反留）
            forms = _pct_fallback_forms(mid + tail,
                                        _kpi_pct_suffix(price, th))
            return _fit_line(forms[0], fallbacks=forms[1:] + [mid, base],
                             bold=_bold)

        # 近 7 天走势行在前（与 title「价格走势与明细」同序）。
        # 近7天趋势行居图前（推送审校 P2-3 能力对称三十§3：告警路径常驻
        # 「> 📉 近7天 …」（168h 窗超出 48h 图承载、图内无同源信息），日报
        # 曾无同构消费点——每日唯一综合视图信息容量反低于告警。词面单源
        # core.alerter（与告警 _trend_line 同式同判向）；查询异常补对账注
        # （与告警路径同场景同词面，能力对称），无数据空串仍静默省略
        # （异常才提示，常态零噪音），行宽由 _trend_block 产出的段落级
        # \n\n 与词面 ~24 半角形态自守
        try:
            sec.append(_trend_block(_trend_line_str(
                db_path, fc, tc, date,
                rc.get("transfer_arrival_max", "02:00") or "02:00",
                int(rc.get("transfer_layover_min", 0) or 0), dep_win)))
        except Exception:
            sec.append(_TREND_MISSING_NOTE)
            # 「各渠道最低」分解与文本明细段（明细以文本直出）
            _pmins = _plat_mins(directs + mkt_t)
            _pbest = _plat_best_rows(directs + mkt_t)
            _meta = {"layover_min": int(rc.get("transfer_layover_min", 0) or 0),
                     "arrival_max": rc.get("transfer_arrival_max",
                                           "02:00") or "02:00",
                     "plat_mins": _pmins}
            # 日报补同班比价组：实时总表已有 compare，日报
            # 缺席=比价离群警示在日报不可见。与实时同源：同一指纹分组
            # + _compare_rows 同一行组装 + 渲染端 compare 分支零改动
            _comp = []
            try:
                _cands = Alerter._fp_cands(
                    [{"date": date, "pool": directs + mkt_t}], top_n=4)
                if _cands:
                    _comp = Alerter._compare_rows(_cands)
            except Exception as _e:
                logger.debug("[日报] 比价组组装失败（不阻塞明细表）: %s", _e)
            _rows = [("direct", directs), ("transfer", mkt_t, None, _meta)]
            if _comp:
                _rows.append(("compare", _comp))
            # 对账注单源求值（try 外）：图内小注与图挂文本兜底同源，
            # 异常分支也拿得到（内联在 render 调用处求值时，注组装
            # 自身抛异常会让兜底分支引用未赋值名）。微 try 保住旧
            # 内联形态的遏制面（注组装异常降级为无注兜底，不炸日报）
            try:
                _ops_notes_fb = _daily_ops_notes(
                    _user_plats, _seen_plats, names, date,
                    mkt_t=mkt_t, xphans=_xphans,
                    transfer_baggage=rc.get("transfer_baggage", ""),
                    codes=(fc, tc))
            except Exception as _e:
                logger.debug("[日报] 对账注组装失败（降级无注兜底）: %s", _e)
                _ops_notes_fb = []
            sec.append(f"#### 📋 明细总表 {_TBL_HEAD_TIER}\n\n")
            sec.append(Alerter._legend_line() + "\n\n")
            sec.append(_kpi_fallback()
                       + _daily_top_fallback(
                           directs, mkt_t,
                           int(rc.get("transfer_layover_min", 0) or 0),
                           rc.get("transfer_arrival_max",
                                  "02:00") or "02:00")
                       + _daily_compare_fallback(directs, mkt_t, date, logger)
                       + _daily_market_fallback(_pmins, _pbest)
                       + _daily_ops_fallback(_ops_notes_fb))
        # 小节尾「打开渠道查现价」：日报整篇零可点链接时，用户想看
        # 某航线只能回翻聊天记录——可点链接必须随小节给出。渠道与主推送同规则（同价指纹优选
        # 去哪儿/携程，无则最低价所在渠道），链接与爬虫主路径同源
        _link = ""
        try:
            from types import SimpleNamespace
            _pool = directs + mkt_t
            # 选台基带价合法守卫：price=0/异常行曾被 min 选为
            # 「最低价所在渠道」（同函数 _pmins 有 0<v≤50000 守卫，此处漏）
            _pool = [f for f in _pool if price_band_ok(f.get("price"), el=f)]
            _plat = (Alerter._pref_platform(
                min(_pool, key=lambda f: f["price"]), _pool)
                if _pool else "")
            # 无合法行不再兜底 qunar（拔除 清理漏网：
            # 用户未启用去哪儿仍给去哪儿入口=挂羊头；_build_view_url
            # 对空平台返回 ""，下方 if _vu 自然跳过——宁缺勿错）
            _vs = SimpleNamespace(from_code=fc, to_code=tc,
                                  from_name=names[0], to_name=names[1])
            # None 占 self（方法体不消费 self；webui._view_url 同范式在
            # 案）—— P1 修复：原 3 参调用恒 TypeError，被下方
            # except 吞成静默，🔍 链接自引入从未产出过（72 条日报 0 次）
            _vu = Alerter._build_view_url(None, _vs, date, _plat)
            if _vu:   # 空 URL 剥壳出纯文本曾产出死链 [文字]()，直接跳过
                _pcn = Alerter.plat_cn(_plat)
                _link = f"[🔍 打开{_pcn}查现价]({_vu})\n\n"
                sec.append(_link)
        except Exception as _vu_exc:
            logger.debug("日报「查现价」链接构建失败: %s", _vu_exc)
        # 地板档（P3-B 字节预算制，二十五§2 预留制）：标题+KPI 价格行
        # +查现价链接=核心判据恒落位——全量档超预算时以此降级，任何
        # 一节的价格与入口不随载体陪葬
        _floor = _sec_title
        for _p in (_kpi_summary() or "").split(" · "):
            if _p:
                _floor += "> " + _clip_dw(_p, 34) + "\n\n"
        _floor += _link
        blocks.append(("".join(sec), _floor))
    # 缺图对账（R1 后只余「全窗零数据」族：「有数据图缺」族已升级
    # 为走势缺席小节承载——标题+留痕行+表图/文本兜底，有数据却只剩
    # 一行对账曾是整节蒸发的伴随形态）。零数据注已在前置循环预计算
    # （与原循环同参同词面，_zero_notes 保序）——作尾部常量进预算
    # 装配（P3-B：构建端字节预算，地板档总额预留制）
    desp = _daily_byte_budget(head, blocks, "".join(_zero_notes))
    # r257-P3-2 能力对称：全消息无可点链接时兜底查价入口（告警链
    # _ensure_jump_link 同一单源；日报 🔍 链接只在池非空分支，空池/
    # 剥图轮曾整篇零可点链接）。section 只带 date（无 best 即走用户
    # 启用平台首位）；异常不阻断日报发送（查价入口是补偿件）
    try:
        _fr = next((r for r in _enabled_routes(routes_cfg)
                    if r.get("dates")), None)
        if _fr and _fr.get("dates"):
            from types import SimpleNamespace as _NS
            desp = _ensure_jump_link(
                desp,
                _NS(from_code=_fr["from"], to_code=_fr["to"],
                    from_name=_fr.get("from_name") or _fr["from"],
                    to_name=_fr.get("to_name") or _fr["to"]),
                {"date": _fr["dates"][0]},
                platforms=_user_plats)
    except Exception as _jl_exc:
        logger.debug("日报跳转兜底链接构建失败: %s", _jl_exc)
    # 单发零重试：任何补推/重试都会产出重复消息；失败可见性=控制台推送
    # 记录面板。heartbeat 轮的退避/探测不适用日报（一天一次非关键警报）
    return notifier.send(f"📈 价格走势与明细｜{datetime.now().strftime('%m/%d %H:%M')}",
                         sanitize_desp(desp))


def _zero_data_line(nm: str, date: str, note: str = "本期无图",
                     reason: str = "走势图缺失") -> str:
    """日报缺图对账行（推送审校 P2-1）：降级链末档曾丢日期段——多日期
    航线读不出哪期无图，无法对账。日期是缺图辨识信息（跨天辨识信息
    不可丢同律），末档「保日期截城市名」：城市名按 _section_title
    末档同律**双侧均分预算逐字截**（无省略号）——整串截曾把到达侧
    整侧吞掉，同日双向航线的缺图行方向不可辨；截后短侧恒在、箭头
    位置即方向，地板档恒达标 ≤40 半角（守卫链尾地板档纪律）。
    note/reason：r257-P3-1 零数据航线对账行同构复用（reason="" 时
    基档即「日期+无数据词面」，中档「缺失」形态对零数据不可达、
    地板档承载全部截名职责）。"""
    d = date[5:].replace("-", "/")
    tail = f" {d} {note}"
    pre = "> ⚠️ "
    mid = f" {reason}，" if reason else " "
    _a, _sep, _b = nm.partition("→")
    if _sep:
        room = max(4, (40 - _dw_line(pre) - _dw_line(tail)
                       - _dw_line(_sep)) // 2)

        def _trim(s):
            out, w = [], 0
            for ch in s:
                cw = _dw_raw(ch)
                if w + cw > room:
                    break
                out.append(ch)
                w += cw
            # 剥未配对「（」（推送审校 P2-1）：截断停在括号对中间产
            # 「（地窝」半截括号——剥档判据计数式（开>闭即从末个开
            # 括号连残段剥，r250 P2-1r）：else:break 在双层开括号名跨
            # 「内闭外开」窗早停悬垂外层括号；单层平衡形态零回归
            while out.count("（") > out.count("）"):
                del out[len(out) - 1 - out[::-1].index("（"):]
            return "".join(out)

        floor_nm = f"{_trim(_a)}→{_trim(_b)}"
    else:
        room = max(6, 40 - _dw_line(pre) - _dw_line(tail) - 1)
        floor_nm = ""
        w = 0
        for ch in nm:
            cw = _dw_raw(ch)
            if w + cw > room:
                break
            floor_nm += ch
            w += cw
    return _fit_line(
        f"{pre}{nm} {d}{mid}{note}",
        fallbacks=[
            f"{pre}{nm} {d} 缺失，{note}",
            f"{pre}{floor_nm}{tail}"])


def _route_section_title(names, date: str, dep_win: str = "") -> str:
    """日报航线小节标题（单源）：短形态「#### A→B MM/DD[（窗）]」带
    日期。四档降级（降档判定用加粗投影宽 _dw_bold 直接对真实 40 预算
    判——#### 标题字模加粗，ASCII advance 按实测因子膨胀、CJK 方块字
    不膨胀；「模型 38=40 减 2 半角缓冲」一刀切代理对纯 CJK 标题白降
    档、对数字密集标题的膨胀覆盖靠运气，与告警侧 _section_title 同批
    字模入模型）：①标题+窗全内联；②窗下沉引用行（日期在标题）
    ——时段窗词面 dep_win_txt 产物，告警侧同构（日报读者对「为何
    只见晚间班」无解释的对称收编）；③日期下沉引用行（旧档：双侧
    自定义城市对 51/40 曾在下沉后直出，窄屏折行断点不受控），窗与
    日期合并同一条引用行（告警侧 sub=d_span+dep_win 同律：窗是过滤
    解释，独占一行徒增段数）；④标题本体仍超宽——双侧均分预算逐字
    截保箭头（_zero_data_line 同款），日期窗在引用行不受扰。地板
    恒 ≤40（加粗投影口径）。"""
    _d_md = date[5:].replace("-", "/")
    pre = "#### "
    nm = f"{names[0]}→{names[1]}"
    if math.ceil(_dw_bold(f"{pre}{nm} {_d_md}{dep_win}")) <= 40:
        return f"{pre}{nm} {_d_md}{dep_win}\n\n"
    if math.ceil(_dw_bold(f"{pre}{nm} {_d_md}")) <= 40:
        sec = f"{pre}{nm} {_d_md}\n\n"
        if dep_win:
            sec += f"> {dep_win}\n\n"
        return sec
    if math.ceil(_dw_bold(pre + nm)) <= 40:
        return f"{pre}{nm}\n\n> {_d_md}{dep_win}\n\n"
    _a, _sep, _b = nm.partition("→")
    if _sep:
        # 预算扣箭头宽（_zero_data_line 同款：漏扣则双侧饱和地板
        # 越界——守卫链尾恒达标律）；裁剪房按加粗投影扣（产出同过
        # 投影预算）
        room = max(4, int((40 - _dw_bold(pre) - _dw_bold(_sep)) // 2))

        def _trim(s):
            out, w = [], 0
            for ch in s:
                cw = _dw_bold(ch)
                if w + cw > room:
                    break
                out.append(ch)
                w += cw
            # 剥未配对「（」（推送审校 P2-1）：截断停在括号对中间产
            # 「（地窝」半截括号——剥档判据计数式（开>闭即从末个开
            # 括号连残段剥，r250 P2-1r）：else:break 在双层开括号名跨
            # 「内闭外开」窗早停悬垂外层括号；单层平衡形态零回归
            while out.count("（") > out.count("）"):
                del out[len(out) - 1 - out[::-1].index("（"):]
            return "".join(out)

        floor_nm = f"{_trim(_a)}→{_trim(_b)}"
    else:
        # 防御性保留（nm 恒含字面 →，此分支现实不可达；与
        # _zero_data_line 的无箭头入参形态同构对称）
        room = max(6, int(40 - _dw_bold(pre) - 1))
        floor_nm = ""
        w = 0
        for ch in nm:
            cw = _dw_bold(ch)
            if w + cw > room:
                break
            floor_nm += ch
            w += cw
    return f"{pre}{floor_nm}\n\n> {_d_md}{dep_win}\n\n"

    """日报防重发状态路径：环境变量锚（与 PUSH_HISTORY_FILE 同构，
    r317 P2-1 第三件）——压测/探针类脚本与测试设 REPORT_STATE_FILE
    落独立文件；未设时锚定仓库根（CWD 家族漂移=防重发失效同文重推）。"""
    p = os.environ.get("REPORT_STATE_FILE")
    if p:
        return p
    return os.path.join(_ROOT, "data", "report_state.json")


def _report_state_path():
    """日报防重发状态路径：环境变量锚（测试设 REPORT_STATE_FILE 落独立
    文件）；未设时锚定仓库根，防 CWD 漂移让防重发失效。"""
    p = os.environ.get("REPORT_STATE_FILE")
    if p:
        return p
    return os.path.join(_ROOT, "data", "report_state.json")

def _load_report_states(state_path):
    """读防重发状态 dict；缺文件/坏 JSON/异形一律空 dict（既有语义）。"""
    try:
        with open(state_path, encoding="utf-8") as f:
            states = json.load(f)
    except Exception:
        return {}
    return states if isinstance(states, dict) else {}


def _save_report_states(state_path, states):
    """防重发状态原子写（r317 P2-1 第一件）：先写同目录 tmp 再
    os.replace——直接 open("w") 在写中崩溃（序列化异常/进程终止）会
    留半截 JSON 或空文件，state 键丢失即同文重推（10-13 实锤两份）；
    replace 单系统调用原子生效，任何时刻读到的是完整旧态或完整新态。"""
    os.makedirs(os.path.dirname(state_path) or ".", exist_ok=True)
    tmp = state_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(states, f, ensure_ascii=False)
    os.replace(tmp, state_path)


def _ledger_has_today_report(today):
    """账本交叉校验：今日是否已有日报「已推两态」账本行。判定与
    maybe_daily_report 的 state 落账语义精确同构——成功（ok=True）与
    消费端 -1 幽灵（ok=False+errcode=-1，按已推落账）算已推；网络异常
    （ok=False 无 errcode）不算，下轮重试语义保留。账本缺/坏/读失败
    一律 False（校验跳过，回退 state 单源，不放大故障面）。"""
    path = os.environ.get("PUSH_HISTORY_FILE")
    if not path:
        path = os.path.join("logs", "push_history.jsonl")
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or "价格走势与明细" not in line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                if not str(rec.get("ts") or "").startswith(today):
                    continue
                if rec.get("ok") is True:
                    return True
                if rec.get("ok") is False and rec.get("errcode") == -1:
                    return True
    except Exception:
        return False
    return False


def maybe_daily_report(cfg, logger, notifier, user=""):
    """sweep 末尾调用：过了每日 report_hour 给该用户补推一次（当天已推则跳过）。

    判据用 hour ≥ report_hour 的当次扫描即补推，禁用
    now.hour != report_hour 的等值比较——服务整点未运行（宕机/重启/
    挂起恢复）时等值比较会静默丢掉当天日报。当天是否已推记在 data/report_state.json（按 user 分 key，值=
    已推日期 YYYY-MM-DD），推送成功后才写入——失败下次扫描自动重试。"""
    if notifier is None:
        # 配置面预期静默（推送通道未启用）打 INFO：NoneType 异常栈词面
        # 会把「没配通道」误诊成「日报故障」（预期与异常共用告警词面家族）
        logger.info("[%s] 推送通道未启用，日报跳过", user or "default")
        return
    ncfg, routes_cfg = _user_scope(cfg, user)
    hour = ncfg.get("report_hour")
    if hour is None or hour == "" or not ncfg.get("digest"):
        return
    now = datetime.now()
    if now.hour < int(hour):
        return
    today = now.strftime("%Y-%m-%d")
    key = user or "default"
    state_path = _report_state_path()
    states = _load_report_states(state_path)
    if states.get(key) == today:
        return
    # 账本交叉校验（r317 P2-1 第二件）：state 键丢失但账本已有今日
    # 日报「已推两态」（成功 ok=True / 幽灵 ok=False+errcode=-1，
    # 与下方 state 落账语义精确同构）→ 补写 state 不重推。10-13
    # 实发同文日报两份的形态：state 被外部进程截断/覆盖后键丢失，
    # 读-改-写窗口与单点 state 无从审计——append-only 账本是第二
    # 事实源。网络异常行（ok=False 无 errcode）不算已推，下轮重试
    # 语义保留（防丢失由下轮自然补）。
    # 排序在 state 短路之后（稳态命中零账本扫描，Soldier m1）；
    # 仅单用户配置启用——账本行无 user 维度（title/desp 渠道共用），
    # ≥2 用户时首用户落账后其余用户会被误吞（Soldier M1），诚实
    # 边界=多用户回退 state 单源语义（多用户部署本身极少数）
    if len(cfg.get("users") or []) <= 1 and _ledger_has_today_report(today):
        try:
            states[key] = today
            _save_report_states(state_path, states)
            logger.info("[%s] 账本已有今日日报，补写防重发状态跳过重推",
                        user or "default")
        except Exception as e:
            logger.warning("[日报] 防重发状态补写失败: %s", e)
        return
    if not build_and_push(cfg, logger, notifier, user=user):
        # 消费端 -1「系统繁忙」是幽灵送达（报错但消息已入群）：日报内容
        # 固定，失败重试=同文重复推送（09-18 实锤 -1 日均 ghost 重推
        # 12+ 份、且重推风暴放大限流）——按已推落账防重发，真丢失由
        # 次日日报自然补；网络异常等其他失败仍走下轮重试。
        # 残留面备案（两害相权既有裁决）：网络异常若实为「响应未读
        # 到的幽灵送达」（POST 已入群但读响应前断），下轮重推同文
        # 日报一条——窗口窄×每日一次，与「防丢失由下轮自然补」的
        # 字面张力在此边角接受；errcode 落账后可回放对账
        if getattr(notifier, "last_errcode", None) == -1:
            logger.warning("[%s] 消费端 -1 疑似幽灵送达，日报按已推落账防重发",
                           user or "default")
        else:
            return
    states[key] = today
    try:
        _save_report_states(state_path, states)
        logger.info("[%s] 每日图文走势已推送", user or "default")
    except Exception as e:
        logger.warning("[日报] report_state.json 写入失败: %s", e)
