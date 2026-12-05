# ✈️ ticket-monitoring 机票价格监控

自托管的机票价格监控：网页渠道采集航班明细 → 落 SQLite → 按阈值判定达标 → Bark / 浏览器通知。
数据留在本机，配置在网页控制台改（保存即热生效），开源免费。

单机跑，macOS。

## 装

需要 Python 3.11+ 和 Chromium 内核。

```bash
git clone https://github.com/chendifan/ticket-monitoring.git
cd ticket-monitoring
bash setup.sh              # 建 .venv、装依赖、装内核、跑自检
source .venv/bin/activate
python -m core.setup_check # 体检：缺什么会说清楚
```

## 跑

```bash
cp config.example.yaml config.yaml   # 或直接在网页配置页填
python main.py                       # 跑一轮扫描 + 常驻调度
bash start.sh                        # 后台跑（停止：bash stop.sh）
python webui.py                      # 控制台：http://127.0.0.1:8765
```

`main.py` 负责采集与判定，控制台读同一份 `config.yaml` 与 `data/prices.db`。
常驻用 `start.sh`，控制台由 `main.py` 自带（`web.port`）。

看门狗（进程卡死或退出后自动拉起）：

```bash
python tools/watchdog.py --stale 240 --once   # 单次检查，适合 LaunchAgent
python tools/watchdog.py                      # 前台守护
```

## 通知

- **Bark**（iOS）：达标强提醒，`config.yaml` 里填 `bark.key`，可选自托管 server。
- **浏览器通知**：控制台页面的 Notification API + 提示音，达标时响。
- 连败告警只写 WARNING 日志；控制台推送记录面板有红色「连败 N」标记。

服务端推送通道（群机器人 / Server酱 / 邮件 / ntfy / 阿里云）与自更新、在线演示都已删除，
日报是纯文本。

## 渠道

| 渠道 | 状态 |
| --- | --- |
| 携程 ctrip | 现役（PC + H5） |
| 同程 tongcheng | 现役（PC + H5） |
| 途牛 tuniu | 现役（H5；PC 被滑块拦） |
| 飞猪 fliggy | 现役（PC；H5 受风控限流） |
| 去哪儿 qunar | 网页版已停服，矩阵记 n |

维度（单程 / 国际 / 日历 / 明细 / 往返 / 多程 / 低价）逐渠道声明在 `core/channels.py`，
控制台「渠道能力矩阵」页读同一份。

## 容器跑法

Docker Desktop 上跑同一份源码，数据落在宿主目录里。

```bash
cp config.example.yaml config.yaml   # 配置要先建出来再 up
docker compose up -d --build         # 本地构建镜像并起容器
docker compose logs -f               # 跟日志
docker compose restart               # 改完配置重启
docker compose down                  # 停止（数据留在 ./data 等目录，down 不删）
```

界面 http://127.0.0.1:8765。容器里 web.host 留空走镜像的 0.0.0.0，
绑回环会让端口映射不可达。

单实例锁 data/.instance.lock 不跨 Docker 边界：容器跑着时别再
bash start.sh，会出现两个实例共用同一份 data/。二选一。

## 控制台

`http://127.0.0.1:8765`：实时检索、配置、来源与通路、推送记录、特价雷达、健康卡、策略面板。
数据只读本机，不上传。

## 测试

```bash
pip install pytest
python -m pytest tests/            # 全程离线：不外呼、不碰生产 data/
```

没有 CI：本地跑就是唯一的门禁。

## 目录

```text
main.py             采集 + 判定 + 调度入口
webui.py            控制台（HTTP + 页面）
report.py           每日文本日报
config.example.yaml 配置样例
core/               渠道矩阵、判定、去抖、推送、健康、通路账本
crawlers/           五家网页渠道 + 登录会话 + 风控处理
tools/watchdog.py   进程看门狗
tests/              离线测试
```

## License

Apache-2.0
