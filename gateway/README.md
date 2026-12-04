# 网关烧录与上报

同一份 [FactoryGateway.ino](FactoryGateway/FactoryGateway.ino) 支持两个部署位置。它把终端 JSON 原样发布到 MQTT，只在云端返回入库确认后向 STM32 回写串口 ACK。

| 模式 | 数据路径 | 终端和网关间的设置 |
| --- | --- | --- |
| Wi-Fi | STM32 USART1 → ESP8266 → Wi-Fi → MQTT | ESP8266 与 USART1 对接，115200 8N1。 |
| LoRa | STM32 USART3 → LoRa 透传模块 → 对端 LoRa 模块 → 网关 → MQTT | 两端模块串口 9600 8N1，透传参数相同。对端可接 ESP8266 或电脑 USB 转串口。 |

## ESP8266

1. 安装 Arduino IDE 的 ESP8266 3.1.2 开发板包、ArduinoJson 7.4.3 和 MQTT（Joel Gaehwiler / 256dpi）2.5.2。
2. 把 `FactoryGateway/gateway_config.example.h` 复制成同目录的 `gateway_config.h`。填入 Wi-Fi 名称、密码、MQTT 主机、端口和 MQTT 用户密码。MQTT 密码来自主机上 `cloud/.env` 的 `MQTT_PASSWORD`。
3. 打开 `FactoryGateway.ino` 选择对应 ESP8266 开发板。默认 115200 用于 Wi-Fi 直连，LoRa 接收端把本地配置中的 `FACTORY_BRIDGE_BAUD` 设为 9600，再编译烧录。模块串口用 3.3 V 电平，TX 接 RX、RX 接 TX，GND 共地，模块独立供电满足发射峰值。
4. 配置完成后烧录本次源码。交付包带有两种波特率的编译验证产物，产物使用仓库示例配置。现场使用时需要填写配置并重新编译才能接入指定网络。

ESP8266 默认用 MQTT TCP 1883，适合可信局域网。跨公网时通过专用隧道或改用 MQTT TLS 与独立设备账号。

## 电脑作为 LoRa 网关

将对端 LoRa 模块通过 3.3 V USB 转串口接到电脑。在 `cloud/` 安装 `requirements.txt`，设置 `MQTT_HOST`、`MQTT_PORT`、`MQTT_USERNAME` 和 `MQTT_PASSWORD` 对应部署。使用 TLS 的 broker 还可设置 `MQTT_CA_FILE`。Windows 示例：

```powershell
python serial_gateway.py COM5 --baud 9600 --device factory-node-01
```

`COM5` 按设备管理器中实际端口替换。台架亦可用 USB 串口直接连接终端，Wi-Fi Target 改用 `--baud 115200`。详细 Topic 及回执见 [云端说明](../cloud/README.md)。
