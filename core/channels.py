"""渠道与能力矩阵的单一事实源（只放常量，不 import 项目内模块）。

三态取值：y=已验证支持，n=明确不支持，""=未验证（不得当成支持）。
新增渠道或维度只改这里。
"""
from __future__ import annotations

BROWSER_CHANNELS = ("ctrip", "fliggy", "qunar", "tongcheng", "tuniu")

CHANNEL_CN = {
    "ctrip": "携程", "qunar": "去哪儿", "fliggy": "飞猪",
    "tongcheng": "同程", "tuniu": "途牛",
}


def plat_cn(p: str) -> str:
    """渠道 id → 显示名；未知渠道原样返回。"""
    return CHANNEL_CN.get(p) or p


DIMENSIONS = ("domestic", "intl", "calendar", "detail", "round_trip",
              "multi_city", "low_fare")

CHANNEL_DIMENSIONS = {
    "ctrip":     {"domestic": "y", "intl": "y", "calendar": "y", "detail": "y",
                  "round_trip": "y", "multi_city": "y", "low_fare": "y"},
    # 去哪儿网页版（PC + H5）2026-11 起停服，矩阵显示「停」。
    "qunar":     {"domestic": "n", "intl": "n", "calendar": "n", "detail": "n",
                  "round_trip": "n", "multi_city": "n", "low_fare": "n"},
    "fliggy":    {"domestic": "y", "intl": "y", "calendar": "y", "detail": "y",
                  "round_trip": "y", "multi_city": "", "low_fare": "y"},
    "tongcheng": {"domestic": "y", "intl": "y", "calendar": "y", "detail": "y",
                  "round_trip": "y", "multi_city": "", "low_fare": "y"},
    "tuniu":     {"domestic": "y", "intl": "y", "calendar": "y", "detail": "y",
                  "round_trip": "y", "multi_city": "", "low_fare": "y"},
}

SURFACES = ("pc", "h5")

CHANNEL_SURFACES = {
    "ctrip":     {"pc": "y", "h5": "y"},
    "qunar":     {"pc": "n", "h5": "n"},
    "fliggy":    {"pc": "y", "h5": ""},
    "tongcheng": {"pc": "y", "h5": "y"},
    "tuniu":     {"pc": "",  "h5": "y"},
}

# 已实现但当前账本没有 ok 的端面（风控/账号限制）：矩阵显示
# 「已实现·当前受限」，不与「未实现」共用问号。
SURFACE_IMPLEMENTED = {
    ("fliggy", "h5"): True,
    ("tuniu", "pc"): True,
}

SURFACE_NOTES = {
    ("ctrip", "pc"): "H5 页的 XHR 拦截，桌面试口",
    ("ctrip", "h5"): "H5 页的 XHR 拦截，移动视口",
    ("qunar", "pc"): "PC 版单程列表已停服，只留显式复活探测",
    ("qunar", "h5"): "H5 机票查询服务已停服",
    ("fliggy", "pc"): "sjipiao.fliggy.com SSR 直读",
}

DIMENSION_NOTES = {
    ("ctrip", "multi_city"): "站点有多程入口；2 段已生产验证，3+ 段无组合卡",
    ("fliggy", "round_trip"): "仅国际：cheapestCalendar 收 tripType=1+backDate，"
                              "返回行自带回程日；国内列表页只有单程",
    ("tongcheng", "round_trip"): "国际登录后 book1 RT 页直出含税总价；"
                                 "国际未登录会跳登录页，如实记 login",
    ("tuniu", "calendar"): "官方 H5 单航线日历接口，与页面点日期控件同一 XHR；"
                           "国际该接口无日历",
    "multi_city": "浏览器站点都有多程入口，是采集端未接（逐段出价→合并口径）",
}

DIMENSION_SCOPE = {
    ("ctrip", "multi_city"): "仅 2 段",
    ("fliggy", "round_trip"): "仅国际",
    ("tuniu", "calendar"): "仅国内",
}


def dim_state(plat: str, dim: str) -> str:
    """渠道在某维度上的声明；未声明的渠道返回 ""。"""
    return (CHANNEL_DIMENSIONS.get(plat) or {}).get(dim, "")


def surface_state(plat: str, surface: str) -> str:
    return ((CHANNEL_SURFACES.get(plat) or {}).get(surface) or "")


def has_surface(plat: str) -> bool:
    return plat in CHANNEL_SURFACES


def unsupported_dims(plat: str) -> tuple:
    return tuple(d for d in DIMENSIONS if dim_state(plat, d) == "n")


def browser_supported(dim: str) -> bool:
    """任一浏览器渠道已具备该维度。"""
    return any(dim_state(p, dim) == "y" for p in BROWSER_CHANNELS)


# 采集通路（fetch_paths.entry_path）→ 显示名。新增通路时这里不同步，
# 界面就退回裸 id。
PATH_CN = {
    "H5": "H5",
    "PC": "PC",
    "H5/API": "H5 · API",
    "日历": "日历",
    "窗历": "窗历",
    "往返": "往返",
    "多程": "多程",
    "航班明细": "航班明细",
    "PC可见": "PC 可见",
    "PC·国际": "PC·国际（国际列表页）",
    "PC·周历": "PC·周历（跨日期低价条 · 票面价）",
    "H5列表": "H5 列表",
    "API": "API 直连",
    "QUERY": "查询请求",
    "TRIP": "往返查询",
    "web-silent": "网页静默无记录",
}


def path_cn(p: str) -> str:
    """通路 id → 显示名；未知通路原样返回（宁缺勿错，不编造名字）。"""
    return PATH_CN.get(p) or p


def channel_dims_payload() -> dict:
    """/api/channel-dims 的矩阵载荷。"""
    return {
        "ok": True, "dims": list(DIMENSIONS), "surfaces": list(SURFACES),
        "channels": [
            {"plat": p, "name": CHANNEL_CN.get(p, p),
             "cells": {d: dim_state(p, d) for d in DIMENSIONS},
             "dim_notes": {d: DIMENSION_NOTES.get((p, d), "") for d in DIMENSIONS},
             "dim_scopes": {d: DIMENSION_SCOPE.get((p, d), "") for d in DIMENSIONS},
             "surface_cells": {s: surface_state(p, s) for s in SURFACES},
             "surface_notes": {s: SURFACE_NOTES.get((p, s), "") for s in SURFACES},
             "surface_blocked": {
                 s: (surface_state(p, s) == "" and SURFACE_IMPLEMENTED.get((p, s), False))
                 for s in SURFACES},
             "stopped": (p == "qunar")}
            for p in CHANNEL_DIMENSIONS],
    }
