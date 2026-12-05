"""装机自检（`python -m core.setup_check`）。

一条命令回答「还差什么才能跑」：Python 版本、依赖、Playwright 的 Chromium、
config.yaml、数据目录，以及本机在跑的实例是不是这份源码。

`--fix` 只做安全动作：建目录、复制示例配置、装依赖、装浏览器内核。
账号、登录、订阅渠道一律不碰。

    python -m core.setup_check
    python -m core.setup_check --fix

退出码：0 = 可以开跑，1 = 还差东西。
"""
from __future__ import annotations

import importlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time

MIN_PY = (3, 11)
OK, WARN, BAD = "ok", "warn", "bad"
SAFE_ACTIONS = ("install_deps", "install_browser", "create_config", "mkdir")
_SAFE_TEXT = ("pip install -r requirements.txt",
              "python -m playwright install chromium")


def _root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _row(level, name, detail, fix="", action=""):
    """一行结果。`action` 是机器可判的修复动作 id，`fix` 只给人看。"""
    return {"level": level, "name": name, "detail": detail, "fix": fix,
            "action": action}


def _is_retired(root, plat):
    """该渠道是否永久停服已退役（读它的停服记忆）。"""
    path = os.path.join(root, "user_data", str(plat), "service_closed.json")
    try:
        with io.open(path, encoding="utf-8") as f:
            rec = json.load(f) or {}
    except Exception:
        return False
    return bool(rec.get("permanent")) and float(rec.get("until") or 0) > time.time()


def check_python():
    v = sys.version_info
    if v[:2] >= MIN_PY:
        return _row(OK, "Python 版本", "%d.%d.%d" % v[:3])
    return _row(BAD, "Python 版本", "需要 %d.%d+，当前 %d.%d"
                % (MIN_PY[0], MIN_PY[1], v[0], v[1]),
                "装 Python %d.%d" % MIN_PY, action="manual")


def check_modules(names=("yaml", "httpx", "playwright")):
    miss = []
    for n in names:
        try:
            importlib.import_module(n)
        except Exception:
            miss.append(n)
    if not miss:
        return _row(OK, "Python 依赖", "已装：%s" % "、".join(names))
    return _row(BAD, "Python 依赖", "缺：%s" % "、".join(miss),
                "pip install -r requirements.txt", action="install_deps")


def check_captcha_backend():
    """验证码识别后端（ddddocr）在不在。

    它是可选项：不装也能采，装了才能自动过简单滑块、文字、算数这类通用验证，
    强人机验证不在这一类。
    """
    try:
        import ddddocr  # noqa: F401
        return _row(OK, "识别后端", "ddddocr 已装（简单验证可自动尝试）")
    except Exception:
        return _row(WARN, "识别后端", "未装 ddddocr：简单验证只能人工过",
                    "pip install ddddocr", action="install_deps")


def check_browser():
    """Playwright 的 Chromium 装好没有。

    判据走文件系统，不启动 Playwright：自检里启动一次会留下未回收的 asyncio
    任务，又慢又噪声。
    """
    try:
        import playwright  # noqa: F401
    except Exception:
        return _row(BAD, "浏览器内核", "playwright 没装，无法检查",
                    "pip install -r requirements.txt", action="install_deps")
    env = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    roots = [env] if env else []
    roots += [os.path.expanduser("~/Library/Caches/ms-playwright"),
              os.path.expanduser("~/.cache/ms-playwright")]
    for root in roots:
        try:
            names = os.listdir(root)
        except OSError:
            continue
        if any(n.startswith("chromium") for n in names):
            return _row(OK, "浏览器内核", "chromium 就绪（%s）" % root)
    return _row(BAD, "浏览器内核",
                "没找到 chromium（查过：%s）" % "、".join(roots),
                "python -m playwright install chromium", action="install_browser")


def check_config():
    root = _root()
    cfg = os.path.join(root, "config.yaml")
    example = os.path.join(root, "config.example.yaml")
    if not os.path.exists(cfg):
        if os.path.exists(example):
            return _row(BAD, "配置", "没有 config.yaml（有示例）",
                        "cp config.example.yaml config.yaml 然后填渠道",
                        action="create_config")
        return _row(BAD, "配置", "config.yaml 与示例都缺失", "重新拉取仓库",
                    action="manual")
    try:
        import yaml
        with io.open(cfg, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        users = data.get("users") or []
        plats = (users[0].get("platforms") if users else []) or []
    except Exception as e:
        return _row(BAD, "配置", "config.yaml 读不动：%s" % str(e)[:80],
                    "检查 YAML 缩进/编码（必须是 UTF-8）")
    if not plats:
        return _row(WARN, "配置", "config.yaml 里还没有订阅渠道",
                    "在 users[].platforms 里填渠道名")
    from core.channels import BROWSER_CHANNELS
    retired = [p for p in BROWSER_CHANNELS if p not in plats and _is_retired(root, p)]
    rest = [p for p in BROWSER_CHANNELS if p not in plats and p not in retired]
    if retired:
        head = _row(OK, "配置", "%d 个用户，订阅 %d 个渠道；已退役 %d 个：%s（永久停服）"
                    % (len(users), len(plats), len(retired), "、".join(retired)))
        if rest:
            head["detail"] += "；未订阅 %d 个：%s" % (len(rest), "、".join(rest))
        return head
    if rest:
        return _row(WARN, "配置", "%d 个用户，订阅 %d 个渠道；未订阅 %d 个：%s"
                    % (len(users), len(plats), len(rest), "、".join(rest)))
    return _row(OK, "配置", "%d 个用户，订阅 %d 个渠道（全集已覆盖）"
                % (len(users), len(plats)))


def check_dirs():
    root = _root()
    need = ("data", "user_data")
    miss = [d for d in need if not os.path.isdir(os.path.join(root, d))]
    if not miss:
        return _row(OK, "数据目录", "data/ 与 user_data/ 都在")
    return _row(WARN, "数据目录", "缺：%s" % "、".join(miss),
                "首次启动会自建，也可以手动 mkdir", action="mkdir")


def _source_version():
    """源码版本（`main.py` 的 `__version__`）。读不到返回空串。"""
    try:
        txt = io.open(os.path.join(_root(), "main.py"),
                      encoding="utf-8", errors="replace").read()
        m = re.search(r'__version__\s*=\s*"([^"]+)"', txt)
        return m.group(1) if m else ""
    except Exception:
        return ""


def check_running_instance(port_hint: int = 0):
    """本机是否有实例在跑，以及它跑的是不是这份源码。

    版本不一致时界面一切正常，但这份源码里的改进一项都没生效。
    """
    src = _source_version() or "未知"
    ports = [port_hint] if port_hint else [8765, 8000, 5000]
    for port in ports:
        try:
            import urllib.request
            with urllib.request.urlopen(
                    "http://127.0.0.1:%d/api/state" % port, timeout=2.0) as r:
                st = json.loads(r.read().decode("utf-8") or "{}")
        except Exception:
            continue
        run = str(st.get("version") or "?")
        if run and src and run != src and run != "?":
            return _row(WARN, "运行实例",
                        "本机在跑 v%s（端口 %d），这份源码是 v%s —— 改动还没生效"
                        % (run, port, src),
                        fix="停掉旧实例，从这份源码跑：python main.py")
        return _row(OK, "运行实例", "v%s（端口 %d），与源码一致" % (run, port))
    return _row(OK, "运行实例", "本机没有正在跑的实例（端口 8765/8000/5000）")


def run_checks():
    return [
        check_python(),
        check_modules(),
        check_browser(),
        check_captcha_backend(),
        check_config(),
        check_dirs(),
        check_running_instance(),
    ]


def fixable(rows):
    """只有安全动作允许自动做，按 `action` 判，不按文案。"""
    out = []
    for r in rows:
        if r["level"] not in (BAD, WARN):
            continue
        act = str(r.get("action") or "")
        if act in SAFE_ACTIONS or (not act and r.get("fix") in _SAFE_TEXT):
            out.append(r)
    return out


def apply_fix(row, echo=print):
    """执行一条安全修复；返回是否成功。不碰账号、登录、策略。"""
    root = _root()
    cmd = row["fix"]
    action = row.get("action")
    if action == "install_deps":
        target = cmd[len("pip install"):].strip()
        if target.startswith("-r"):
            args = [sys.executable, "-m", "pip", "install", "-r",
                    os.path.join(root, "requirements.txt")]
        else:
            pkgs = [x for x in target.split() if x and not x.startswith("-")]
            if not pkgs:
                return False
            args = [sys.executable, "-m", "pip", "install"] + pkgs
        echo("→ %s（可能需要几分钟）" % cmd)
        return subprocess.run(args).returncode == 0
    if action == "install_browser":
        echo("→ 安装浏览器内核：%s（下载约 100MB）" % cmd)
        return subprocess.run([sys.executable, "-m", "playwright", "install",
                               "chromium"]).returncode == 0
    if action == "create_config":
        cfg = os.path.join(root, "config.yaml")
        example = os.path.join(root, "config.example.yaml")
        if os.path.exists(cfg):
            echo("→ config.yaml 已存在，不覆盖")
            return True
        if not os.path.exists(example):
            return False
        shutil.copy2(example, cfg)
        echo("→ 已从示例生成 config.yaml（按需改 users[].platforms）")
        return True
    if action == "mkdir":
        ok = True
        for d in ("data", "user_data"):
            try:
                os.makedirs(os.path.join(root, d), exist_ok=True)
            except OSError:
                ok = False
        echo("→ 已建 data/ user_data/" if ok else "→ 建目录失败")
        return ok
    return False


def main(argv=None):                                   # pragma: no cover
    argv = list(sys.argv[1:] if argv is None else argv)
    do_fix = "--fix" in argv
    rows = run_checks()
    icon = {OK: "✅", WARN: "⚠ ", BAD: "❌"}
    print("=== 装机自检 ===")
    for r in rows:
        print("%s %-14s %s" % (icon.get(r["level"], "?"), r["name"], r["detail"]))
        if r["level"] != OK and r["fix"]:
            print("    → %s" % r["fix"])
    bad = [r for r in rows if r["level"] == BAD]
    if do_fix and bad:
        todo = fixable(bad)
        if not todo:
            print("\n没有可自动补齐的项，剩下的必须人来做。")
        for r in todo:
            ok = apply_fix(r)
            print("   %s %s" % ("已处理" if ok else "失败", r["name"]))
        if todo:
            rows = run_checks()
            bad = [r for r in rows if r["level"] == BAD]
    print("\n结论：%s" % ("还差 %d 项，见上面的 → 提示" % len(bad)
                         if bad else "可以开跑：python main.py"))
    return 0 if not bad else 1


if __name__ == "__main__":                             # pragma: no cover
    raise SystemExit(main())
