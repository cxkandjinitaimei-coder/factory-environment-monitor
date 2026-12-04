# 云端运行与联调

这套服务接收 Wi-Fi 或 LoRa 网关发布的同一种 MQTT 消息。接收程序校验消息并写入 MySQL，查询 API 用于查看环境、烟感和出入记录。

## 启动

### Windows 本机运行

已准备过本机运行环境时，双击本目录的 `start-windows.cmd` 即可启动服务并打开上位机。在本机使用的便携 MySQL、Mosquitto、日志和联调数据保存在 `%LOCALAPPDATA%\FactoryMonitorRuntime`。上位机使用 `127.0.0.1:8080`，MQTT 使用 `127.0.0.1:1883`，项目独立 MySQL 使用 `127.0.0.1:13306`。

新电脑可在安装 Python 3.12+ 并准备好 MySQL 8.4 和 Mosquitto 2 Windows 便携版后，在本目录运行。Mosquitto 目录需同时包含其 `mosquitto_passwd.exe`。

```powershell
python -m pip install -r requirements.txt
python start_windows.py --mysqld "C:\路径\bin\mysqld.exe" --mosquitto "C:\路径\mosquitto.exe"
```

启动器按用户目录中的项目配置初始化独立数据库，并写入同目录日志。再次运行会复用正在运行的同一套本机服务。Windows 本机模式默认只允许本机访问。需要连车间设备时，按下方 Compose 方式配置可达的 MQTT 主机和用户名、密码。

### Docker Compose

在准备好 Docker Desktop（或 Linux 上的 Docker Engine 与 Compose v2）后，从本目录启动。首次运行需要联网下载镜像和 Python 依赖。

Windows PowerShell：

```powershell
.\start-local.ps1
```

脚本首次运行自动生成本地数据库密码，保存在 `.env`。也可以复制 `.env.example` 为 `.env`，自行设置两个密码后执行 `docker compose up --build -d --wait`。首次初始化会运行 [建表脚本](sql/01-schema.sql)，并登记 `workshop-01` 与示例设备 `factory-node-01`。MySQL 数据保存在 `mysql-data` 卷中。停止时运行 `docker compose down`，即可保留数据库。

- 上位机：<http://127.0.0.1:8080/>
- API 文档和在线调试：<http://127.0.0.1:8080/docs>
- 数据库就绪检查：<http://127.0.0.1:8080/health>
- MQTT 本地监听：`127.0.0.1:1883`

设备向 **运行这套 Compose 的电脑或服务器上的 Mosquitto** 发布。默认回环地址供本机联调。局域网接入时，先在 `.env` 把 `MQTT_BIND_IP` 改为主机实际的局域网 IP，再执行 `docker compose up -d`。网关的 MQTT 主机也填这个 IP，端口默认 `1883`，默认用户名 `factory`，密码用 `.env` 中的 `MQTT_PASSWORD`。如有主机防火墙，只对可信局域网放行。查询 API 仍从主机本地访问。现场公网部署需配置 TLS、每设备权限及查询 API 访问控制。

## 验证

```sh
docker compose exec -T -e API_URL=http://api:8000 ingest python smoke_test.py
```

脚本发布三类演示数据，核对应用层 ACK、重复入库、重启后复用序号、无效消息和查询结果。每次运行使用新的演示启动标识。

## MQTT 网关接入

1. 网关订阅 `factory/v1/devices/<device_id>/acks`，以 QoS 1 发布到 `factory/v1/devices/<device_id>/events`，关闭 retain。
2. [网关](../gateway/README.md)原样转发终端 JSON。F407 每次上电生成一个由 32 个十六进制字符组成的 `boot_id`，同一待发事件的重试保持会话号、序号和内容。终端重启时启用新的会话号。
3. 收到同一设备的云端确认后，网关回发串口 `ACK <boot_id> <seq>\n`。状态 `stored` 表示已入库，`duplicate` 表示同一内容已入库。终端只接受匹配当前会话与待发序号的回执。MQTT 的 PUBACK 表示 broker 已收到消息。
4. 有已同步的 UTC 事件时间时附加带时区的 `occurred_at` 并在补传时保留原值。缺少同步时间时省略该字段，数据库使用首次收到消息的时间。

```json
{"device_id":"factory-node-01","boot_id":"0123456789abcdef0123456789abcdef","seq":1,"uptime_ms":500,"type":"environment","valid":3,"temp_mc":23750,"rh_mpercent":50300,"dust_mug_m3":0,"occurred_at":"2026-12-04T10:00:00Z"}
```

`valid` 的三个低位分别标记温度、湿度和粉尘。无效测点入库为 `NULL`。温度使用毫摄氏度，湿度使用千分之一相对湿度百分比，粉尘使用千分之一 µg/m³。烟感用 `type=smoke` 与布尔 `active`。刷卡用 `type=access`、十六进制 `card` 与 `direction=in|out`。

数据库唯一键为设备、启动会话和消息序号。同一键发送不同内容会被拒绝。三类查询共用接口：

```text
GET /api/v1/workshops/workshop-01/events?kind=environment&start=2026-12-04T00:00:00Z&end=2026-12-05T00:00:00Z
```

`kind` 可选 `environment`、`smoke` 或 `access`。可加 `device_id` 和 `limit`。查询时间窗口含起点、不含终点，结果按事件时间升序排列，并用 `time_source` 标记设备时间或接收时间。结果超出条数限制时，缩小时间窗口继续查询。

## Windows 整厂仿真

双击 `start-simulator.cmd` 启动本机服务和模拟器，并打开上位机。工厂总览含 4 个仿真车间、12 个环境测点与 4 处门禁。每个环境测点生成独立的温湿度、粉尘和烟感，门禁按车间记录人员进入和离开。仿真台账使用 `sim-` 前缀，名字标注为「仿真」。数据按实物相同 Topic 和 JSON 格式，通过本机 MQTT 送到 MySQL。

运行过程包含交接班、生产升温、颗粒物波动、排风降尘、局部烟感告警及恢复。每 8 秒上报一轮环境，浏览器默认每 5 秒刷新。点击车间卡片看所有测点，点击测点卡片看单点趋势。环境的「全部测点」按 10 秒分桶计算有效测点均值。默认运行 120 分钟，运行窗口内按 Ctrl+C 或执行 `start-simulator.cmd --stop` 可结束。

命令行可使用 `start-simulator.cmd --interval 5 --minutes 30` 修改采样间隔与时长。`--minutes 0` 持续运行。首次启动默认生成 12 分钟历史，已有近期仿真记录时跳过历史回放。`sim_layout.py` 定义车间与测点，`simulator.py` 定义工况。仿真事件留在本机数据库，可在停止后查询历史。

在上位机选仿真车间，可使用 **本机情景演练**。选定测点后点击「模拟烟感」约 35 秒自动恢复工况，或点击「模拟断线」停止该点上报约 60 秒。采样间隔较长时，断线时间至少为四轮。「结束演练」在下一轮恢复自动工况。烟感的发生与恢复继续走 MQTT 和 MySQL。

车间卡片显示近期正常上报的测点数。仿真点超过三个采样周期无环境数据会标为数据超时，常规终端暂按 90 秒判断。门禁在场数依据本轮每张卡最后一次进入或离开推算。演练面板仅在 Windows 本机启动模式中开放。
