#!/usr/bin/env bash
# 在宿主机（macOS 桌面）完成渠道登录。
#
# 背景：Docker 容器里没有图形界面，面板上的「登录」按钮弹不出 Chrome
# 窗口（no_gui）。登录必须在本机跑——会弹出真实 Chrome 窗口，登录完成
# 后回终端按一次 Enter，会话写入 user_data/。user_data 是 bind 挂载，
# 容器里的采集直接复用，无需再拷贝。
#
# 用法：
#   bash scripts/login.sh fliggy     # 登录飞猪
#   bash scripts/login.sh tuniu      # 登录途牛
#   bash scripts/login.sh --all      # 登录配置里勾选的全部渠道
set -euo pipefail
cd "$(dirname "$0")/.."

if [ "$#" -lt 1 ]; then
  echo "用法: bash scripts/login.sh <fliggy|tuniu|ctrip|tongcheng|--all>"
  exit 1
fi

PY="python3"
if [ -x ".venv/bin/python" ]; then PY=".venv/bin/python"; fi

if [ "$1" = "--all" ]; then
  exec "$PY" main.py --setup-login
fi
exec "$PY" main.py --login "$1"
