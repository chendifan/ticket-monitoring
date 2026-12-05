"""消息推送：Bark（iOS App，finb/bark）单通道。

其余服务端推送通道已删除，这里只留 Bark：
本地单机跑只需要 Bark 做达标强提醒，加上控制台自己的浏览器通知
（webui_assets/page.html 的 Notification API + 提示音）。连败只落 WARNING 日志，
控制台的推送记录面板有红色「连败 N」标记。"""
import json
import logging
import os
import re as _re
import sys
from datetime import datetime

import httpx

from .alerter import (_MKT_NOTE, _MKT_NOTE_PAREN, TIER_EMOJI, TIER_FULL,
                      TIER_TRANSCRIBE)


# 强提醒通道 emoji 档位点转词表（_alert_body 单源），勿再手抄；词面与 core.alerter.gap_txt
# （口径词=alert_threshold 命中），四档档位词「真达标」（档位词）——
# 语义不同轴有意并存，改档位词勿动标题口径词，反之亦然。
# 改挂 alerter._TIER_TABLE 投影（词面单源收编，别名保留同名
# 防 test_v1553_regress 断言破裂）：三档键序显式防 over/fall 空串
# 混入转写表；🔥=命中非价格档（语义不同轴）留字面
_EMOJI_TIER_WORDS = (tuple((TIER_EMOJI[k], TIER_TRANSCRIBE[k])
                           for k in ("qual", "mkt", "near"))
                     + (("🔥", "命中 "),))

# 「·行情」短注、行3 兜底注「行情价」、恰达线「行情破线」（收口
# 词面）与 🟩 转写词「行情价 」同句两名——转写前共用此表（_alert_body），勿再手抄（模块头「改词必漏」同病）。
# _MKT_NOTE_PAREN/_MKT_NOTE，词面改版日全仓只改 alerter 定义处）
_MKT_NOTE_DUPS = (_MKT_NOTE_PAREN, _MKT_NOTE,
                  TIER_TRANSCRIBE["mkt"].strip(), TIER_FULL["mkt"])


def _streak_due(n: int) -> bool:
    """连败告警检查点单源判定：≥8 且恰落 8 倍点（每 8 轮提醒一次）。"""
    return n >= 8 and n % 8 == 0


class _HeartbeatBackoff:
    """未达标心跳退避：每 15 分钟重推同语义心跳自身就是限流放大器，
    连败 ≥HB_BACKOFF_AFTER 轮后心跳跳过、每 HB_PROBE_EVERY 轮放行一次
    探测（≈ 每小时 1 探）。

    跳过轮必须计入连败，否则退避期不再调 send、streak 冻在阈值，连败
    告警永远到不了——「故障必须被看见」断档。

    入闸范围由调用方（alerter._heartbeat_gate）保证：达标轮与回落出线
    轮不入闸（必达不可吞）。状态存进程内存不持久化——重启后首轮心跳
    本身就是合法探测，陈旧退避态反而会吞掉已自愈通道的心跳。
    """

    HB_BACKOFF_AFTER = 6   # 连败 6 轮（15min/轮 ≈ 1.5h）起退避
    HB_PROBE_EVERY = 4     # 退避中每 4 个心跳轮放行 1 次探测

    def heartbeat_allow(self) -> bool:
        streak = getattr(self, "_fail_streak", 0)
        if streak < self.HB_BACKOFF_AFTER:
            self._hb_skip = 0
            return True
        self._hb_skip = getattr(self, "_hb_skip", 0) + 1
        if self._hb_skip % self.HB_PROBE_EVERY == 0:
            return True
        self._fail_streak = streak + 1
        # 跳过轮就地补查：检查若只挂 send 失败分支，退避稳态下 send
        # 落点序列（10+4k）与 8 倍点代数不相交，连败告警会永远够不到。
        self._streak_check_current()
        return False

    def _streak_check_current(self, code=None) -> None:
        """连败检查点：达阈值落日志。"""
        if _streak_due(getattr(self, "_fail_streak", 0)):
            self._streak_alert(getattr(self, "_fail_streak", 0), code)

    def _streak_alert(self, streak: int, code) -> None:
        """连败落点：本机没有通知通路，写 WARNING（控制台推送记录
        面板有红色「连败 N」标记）。"""
        _channel_streak_alert(getattr(self, "logger", None),
                              type(self).__name__,
                              f"{type(self).__name__} 推送已连续 {streak} 轮失败"
                              f"（code={code}），检查配置与网络")



def _prod_ledger_allowed() -> bool:
    """生产账本写入资格：打包 exe（sys.frozen）或 main.py/webui.py
    入口。旁路重放/调试脚本（python 直跑、-c、pytest 外的探针）不在
    conftest autouse 只拦 pytest 入口，本资格门在写入面根治收口。
    判定按入口文件名后缀，属设计边界：任意目录下碰巧命名为
    main.py/webui.py 的旁路脚本会被放行（fail-open 面仅此一处，
    现实风险=同名巧合，认边界不叠过度工程）。"""
    if getattr(sys, "frozen", False):
        return True
    a0 = str(sys.argv[0] if sys.argv else "").replace("\\", "/").lower()
    return a0.endswith("main.py") or a0.endswith("webui.py")


# 代码代际戳（模块导入时刻≈进程启动）：账本记录自证产出进程——同一
# boot=同一内存镜像（版本号可能同号异树，boot 戳无歧义；审校按戳
# 分组即定界「旧形态是哪代产出」）。模块常量零成本，不读 main 版本
# 防循环依赖。
_PROC_BOOT = datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _append_push_history(title: str, desp: str, ok: bool,
                         ch: str = "bark", errcode=None) -> None:
    """推送历史存档（JSONL 追加，控制台的「推送记录」面板读它）。
    errcode：通道错误码，仅失败时落账——账本层要能分清「幽灵送达」与
    「真断推」。账本路径可由 PUSH_HISTORY_FILE 重定向：压测/探针类脚本
    设该变量落独立账本（显式重定向永远放行）；未设变量且进程不是
    main.py / webui.py 入口时拒写，旁路脚本的合成记录不会混入主账本。"""
    try:
        path = os.environ.get("PUSH_HISTORY_FILE")
        if not path and not _prod_ledger_allowed():
            return
        if path:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        else:
            os.makedirs("logs", exist_ok=True)
            path = os.path.join("logs", "push_history.jsonl")
        rec = {"ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
               "ok": ok, "ch": ch, "title": title, "desp": desp,
               "boot": _PROC_BOOT}
        if errcode is not None:
            rec["errcode"] = errcode
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _truncate_note(no_link: bool = False) -> str:
    """发送端截断尾注（单源，预算预留与落尾两处同源消费）：按段落级
    拆行，每行 ≤40 半角（手机 20 全角行宽），词面不动仅重排。"""
    note = ("⚠️ 内容超长已截断（完整明细见控制台）\n\n"
            "尾部明细总表/@提醒/对账段未收入")
    if no_link:
        note += "\n\n本条已无跳转链接"
    return "\n\n" + note



def _channel_streak_alert(logger: logging.Logger, channel: str, body: str):
    """连败告警单源：告警系统自身的故障要能浮出水面，这里落 WARNING，
    零抛出——调用方不会因为告警本身失败再炸一次。"""
    try:
        logger = logger or logging.getLogger(__name__)
        logger.warning("[连败自监控] %s", body)
    except Exception:
        pass


def _is_legend_line(ln: str) -> bool:
    """图例行兜底识别（emoji 计数式）：剥引用块后档位 emoji 计数 ≥2 即判
    图例——正文任何行至多 1 个档位点；带「 ｜ 」双段结构的 mini_kpi 行除外
    （它天然含 2 个档位点，判图例会被整行剥除）。按 TIER_EMOJI 投影计数，
    不锚死措辞，图例降级丢段也能识别。"""
    t = ln.lstrip("> ").strip()
    if t.startswith("📍") and " ｜ " in t:
        return False
    # 档位点集合挂 TIER_EMOJI 投影（与 _EMOJI_TIER_WORDS 同源）：
    # 档位 emoji 改版时图例识别跟随，不锚死字面量
    return sum(t.count(TIER_EMOJI[k]) for k in ("qual", "mkt", "near")) >= 2


def _alert_body(desp: str) -> str:
    """强提醒正文瘦身：一闪而过的通知里，「图例/时刻」说明行是噪音——
    聚合头行、纯仪表条行、@ 手机号行一律滤除，首屏只留航线价格与操作建议。
    输出仍含 markdown 记号，Bark 消费端自己补剥图片、链接壳与装饰符。"""
    def _skip(ln: str) -> bool:
        # 结构化前缀判定先剥引用块 `>`（旧 lstrip 不剥 `>`，头行
        # 「> ⏱ …」恒漏网，靠措辞子串兜底——图例超宽降级丢词条
        # 时子串双词识别失效、图例直进强提醒）；⏳ 空窗/⚠️ 运维
        # 对账行同属强提醒噪音（收口）
        t = ln.lstrip("> ").strip()
        if t.startswith(("⏱", "⏳", "⚠️", "⚠")):
            return True
        # @手机号行：@ 高亮载体在强提醒正文里是纯噪音（读作 12 位数字）；
        # 追加点在 _digest_payload
        # 内早于本分发点，过滤清单在此收口）
        if t.startswith("@"):
            return True
        if ("距达标" in ln or "进度条 =" in ln or "数据截至" in ln):
            return True
        # 图例行兜底（emoji 计数式）：图例措辞再变/降级丢段
        # 均可识别（≥2 档位点=图例），不再耦合「破线+超线」字面
        if _is_legend_line(ln):
            return True
        # 纯仪表条行（只由五格方块/分隔符组成）：电话播报读不出颜色
        if any(c in t for c in "🟩🟨🟦⬜🟥") and not _re.sub(
                r"[🟩🟨🟦⬜🟥\s|]", "", t):
            return True
        return False

    lines = [ln for ln in (desp or "").splitlines() if not _skip(ln)]
    body = chr(10).join(lines)
    # 🟩 转写词「行情价 」与 KPI 行1 尾注「（行情价）/·行情」、行3
    # 剥注——剥前不剥后，转写前缀此刻尚未拼入，零信息损失。
    # 「行情破线」同律（推送审校 P2）：恰达线（diff==0 非达标）
    # gap_txt 出「行情破线」、🟩 点转写「行情价 」——不剥则同句读出
    for _dup in _MKT_NOTE_DUPS:
        body = body.replace(_dup, "")
    # 残留单档位点转词：图例/纯符号行已剥，KPI 行内的
    # 🎯🟩🟨 点会读成「绿方块直飞…」——
    # 强提醒/电话一闪而过场景 emoji 无解码，按四档语义转可读词
    for _e, _w in _EMOJI_TIER_WORDS:
        body = body.replace(_e, _w)
    # 装饰符剥离（推送审校）：❌✈️📋📈📉🚨↩️📍🗓💡 等标题/
    # 结构装饰 emoji 是噪音（读作「叉号/飞机/剪贴板」）而信息已由
    # 文字承载；↑/↓ 趋势箭头转「涨/跌」（读屏读作「上箭头」不可懂）。
    # 勿动已转写的 🎯🟩🟨🔥（档位语义，上方单源承担）。
    # （完整详情直达）/👉（单航线详情直达）/💰⚖️（图挂兜底）/⚠️
    # （比价离群头·行中形态——行首 ⚠️ 行已被 _skip 整行滤除，VS16
    # 剥除后裸 ⚠ 会漏进正文）——清单机制无自愈，新装饰 emoji
    # 入 desp 须记着在此补
    for _d in ("❌", "✈️", "✈", "📋", "📈", "📉", "🚨",
               "↩️", "↩", "📍", "🗓️", "🗓", "💡",
               "🔔", "📲", "👉", "💰", "⚖️", "⚠️", "⚠"):
        body = body.replace(_d, "")
    # BMP 区 pictograph（↩⚠⏱ 等）仍靠上方清单——档位/箭头已由上方
    # 转写承担，此处只清残留噪音，通知场景任何 emoji 均为噪音
    body = _re.sub("[\U0001F000-\U0001FFFF\uFE0F]", "", body)
    body = body.replace("↓", "跌").replace("↑", "涨")
    # 单空格、行首半角空格剥除；全角空格　是日期分隔排版语义，保留
    body = _re.sub(r" {2,}", " ", body)
    body = "\n".join(ln.lstrip(" ") for ln in body.split("\n"))
    # 作用——字数额度里空行是纯浪费
    body = _re.sub(r"\n{2,}", "\n", body)
    return body





def launch_is_public(base_url: str) -> bool:
    """base_url 是否公网可点（从 alerter._launch_public 收编
    单源）：127.0.0.1/localhost/::1 回环仅本机可点，通知里的链接以这里过滤。
    防回潮。"""
    if not (base_url or "").strip():
        return False
    try:
        from urllib.parse import urlparse as _up
        h = (_up(base_url).hostname or "").lower()
        return bool(h) and h not in ("127.0.0.1", "localhost", "::1")
    except ValueError:
        return False



class BarkNotifier(_HeartbeatBackoff):
    """Bark iOS 推送通道（finb/bark）：POST {server}/push 的 JSON 形态——
    GET 路径有 URL 长度上限，装不下 600 字符截断语义。server 可自托管
    （默认官方 api.day.app）。单发零重试，trust_env=False 直连律。
    level/sound 等渠道参数不透传，官方默认档够用。"""

    def __init__(self, key: str, logger: logging.Logger,
                 server: str = "https://api.day.app",
                 group: str = "机票监控", base_url: str = ""):
        self.key = (key or "").strip().rstrip("/")
        self.server = (server or "https://api.day.app").rstrip("/")
        self.group = (group or "机票监控").strip()
        self.base_url = base_url
        self.logger = logger
        self.last_errcode = None
        self._fail_streak = 0
        self._hb_skip = 0

    def send(self, title: str, desp: str = "", launch: str = "") -> bool:
        if not self.key:
            return False
        # 正文纪律：_alert_body 先滤图例/仪表条/时刻行并转写档位
        # emoji，输出仍含 markdown 记号，本通道补剥图片与链接壳、装饰符，
        # 再走截断留痕 + URL 截点避让 + 悬垂冒号剥。
        body = _alert_body(desp or title)
        body = _re.sub(r"!\[[^\]]*\]\([^)]*\)", "[图]", body)
        body = _re.sub(r"\[([^\]]*)\]\(([^)]*)\)", r"\1: \2", body)
        body = _re.sub(r"[#>*`]", "", body)
        body = "\n".join(ln.lstrip(" ") for ln in body.split("\n")).strip()
        _NOTE = "（已截断，完整明细见控制台）"
        _cut = body[:600 - len(_NOTE) - 2]
        for _m in _re.finditer(r"https?://\S+", body):
            if _m.start() >= len(_cut):
                break
            if len(_cut) < _m.end():
                _cut = body[:_m.start()].rstrip()
                break
        # 悬垂冒号剥：URL 避让让位后「￥2650:」残行
        _cut = _cut.rstrip(" ：:").rstrip()
        if len(body) > 600 - len(_NOTE) - 2:
            _cut += _NOTE
        payload = {"device_key": self.key, "title": title[:200] or "机票监控",
                   "body": _cut, "group": self.group}
        if launch:
            payload["url"] = launch   # 点通知跳转，回环地址在手机上点开必死
        try:
            r = httpx.post(f"{self.server}/push", json=payload,
                           timeout=15, trust_env=False)
            self.last_errcode = r.status_code
            ok = (r.status_code == 200 and
                  (r.json() or {}).get("code") == 200)
            if not ok:
                self.logger.warning("[Bark] 推送被拒 status=%s body=%s",
                                    r.status_code, r.text[:120])
        except Exception as e:
            self.last_errcode = -1
            self.logger.warning("[Bark] 推送异常: %s", e)
            ok = False
        _append_push_history(title, desp, ok, ch="bark",
                             errcode=None if ok else self.last_errcode)
        self._fail_streak = 0 if ok else self._fail_streak + 1
        if not ok and _streak_due(self._fail_streak):
            _channel_streak_alert(self.logger, "Bark",
                                  f"Bark 推送已连续 {self._fail_streak} 轮失败"
                                  f"（status={self.last_errcode}），检查 device_key")
        return ok


def build_notifier(cfg: dict, logger: logging.Logger,
                   base_url: str = ""):
    """按 notifier 配置块构造推送器；未配 Bark 返回 None。"""
    bk = (cfg or {}).get("bark") or {}
    if not bk.get("enabled") or not (bk.get("key") or "").strip():
        return None
    return BarkNotifier(key=bk["key"], logger=logger,
                        server=bk.get("server") or "https://api.day.app",
                        base_url=base_url)
