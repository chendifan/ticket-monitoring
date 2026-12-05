# 本机容器跑法（macOS / Docker Desktop）：本地构建，不推 registry。
#   docker compose up -d --build   # 首次：建镜像 + 起容器
#   docker compose logs -f         # 跟日志
#   docker compose restart         # 改完配置重启
#   docker compose down            # 停止；数据留在宿主 ./data 等目录
# 浏览器打开 http://127.0.0.1:8765

# 系统层补三样：CJK 字体（无头渲染中文页面缺字体即豆腐块）、
# libatomic1（playwright 自带 node 的硬依赖；缺它 node 起不来，
# --with-deps 也就跑不到）、libglib2.0-0/libgl1（opencv 的运行时依赖，
# 验证码预处理用到；缺它们 import cv2 直接失败）。
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       fonts-noto-cjk fontconfig \
       libatomic1 libglib2.0-0 libgl1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
# 依赖现装；chromium 预装进镜像（首启免下载，ensure_chromium 检测到在场即跳过）
RUN pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install --with-deps chromium

COPY . .

ENV PYTHONUNBUFFERED=1
# 容器语境服务必须绑 0.0.0.0 才可被 -p 端口映射触达（绑回环时映射不可达）；
# config.yaml 的 web.host 显式值仍最优先。
ENV TM_WEB_HOST=0.0.0.0
EXPOSE 8765

HEALTHCHECK --interval=60s --timeout=10s --start-period=90s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/state', timeout=8)"]

CMD ["python", "main.py"]
