# 厂房环境与人员出入监测系统

基于 STM32F407VET6、STM32F4 标准外设库（SPL）和 FreeRTOS 的终端固件，使用 Keil MDK 开发。温湿度与粉尘经 RS-485 / Modbus RTU 采集，烟感经开关量输入，出入口各留一路 RFID 读卡器接口。

32 针 ILI9341 屏显示终端实时状态。项目同时提供 ESP8266 网关、LoRa 接收端串口网关、Mosquitto、MySQL 和浏览器上位机。启动和联调见 [云端说明](cloud/README.md)与[网关说明](gateway/README.md)。

Windows 本机还可运行 [整厂仿真](cloud/README.md#windows-整厂仿真)，通过 MQTT 模拟多个车间的环境测点、烟感和门禁出入。

## 三层结构

| 层 | 目录 | 首版内容 |
| --- | --- | --- |
| 驱动 | `firmware/drivers/` | SPL 板级初始化、RS-485 / Modbus RTU、烟感消抖、双读卡器、ESP8266 和 LoRa 串口以及 ILI9341 FSMC 驱动。 |
| 调度 | `firmware/rtos/` | FreeRTOS 环境采集、事件、上报和显示任务，事件优先队列及重试。 |
| 应用 | `firmware/app/` | 终端启动、测点配置、进出方向映射、刷卡去重与消息编解码约定。 |

## Keil 构建

1. 使用 Keil µVision 打开 `FactoryMonitor.uvprojx`。工程使用 Arm Compiler 5.06（C99）及 STM32F4xx_DFP，器件为 STM32F407VETx。
2. 在 Target 下拉框选择 `WiFi` 或 `LoRa`，点击 **Rebuild**。两种 Target 共用源文件，输出分别位于 `build-wifi/objects/` 与 `build-lora/objects/`。
3. 烧录各 Target 目录内的 `factory_monitor.hex`。内部 Flash 起始地址是 `0x08000000`。

标准库 GPIO、RCC、USART 驱动及芯片启动文件随工程存放在 `firmware/drivers/vendor/`。FreeRTOS-Kernel V11.1.0 和 ARMCC Cortex-M4F 移植存放在 `firmware/rtos/kernel/`。两者均保留原版权与授权说明。

## 板端接口

完整针号、J1 逐针定义、模块清单和供电接法见 [硬件接线与模块选型](docs/硬件接线与模块选型.md)。

| 功能 | F407 引脚 | 说明 |
| --- | --- | --- |
| 环境 RS-485 | USART2 PA2 / PA3（J3-25 / 26），PC0（J3-17） | 外接 3.3 V RS-485 模块，PC0 控制 DE 和 /RE。两台从站共享总线，站号各异。 |
| 烟感输入 | PC1（J3-18） | 台架候选引脚，默认上拉、低电平有效。按实际触点或接口电压配置，现场信号通过匹配的输入接口接入。 |
| ESP8266 串口 | USART1 PA9 / PA10（J6-1 / 2） | 115200 8N1，模块用满足发射峰值电流的 3.3 V 电源。J6-4 为 5 V。 |
| LoRa 串口 | USART3 PB10 / PB11（J3-44 / 43） | 台架候选，9600 8N1，适用于透明串口 LoRa 模块。频段和空速由模块选型确定。 |
| RFID 入口与出口 | UART4 RX PC11（J2-28），USART6 RX PC7（J2-38） | 3.3 V UART，9600 8N1，换行结束的十六进制工牌号。PC10/11 与 SD 复用，本固件使用 UART4。 |
| 32 针 TFT | J1，FSMC NE1，PB1 背光 | 沿用智能语音终端的 240×320 ILI9341 和 16 位并口驱动，默认横屏 320×240。按 J1-1 脚 NRST 定向直插，J1-31/32 为 3.3 V。 |

### 接入设备

1. 在 `firmware/app/config.c` 填写传感器手册中的站号、功能码、零基寄存器地址、数据符号和倍率，再启用对应测点。Modbus 支持功能码 03 和 04，参考环境驱动按单个 16 位寄存器读取。若传感器用多寄存器或浮点格式，在环境驱动适配。
2. 入口、出口串口已在 `main.c` 绑定。其它读头格式可在 `rfid.c` 适配。烟感输入及串口配置集中在 `board.c`。
3. 选择 Wi-Fi 或 LoRa 构建。Wi-Fi 模式把消息交给 ESP8266，LoRa 模式发给透传模块，由 LoRa 网关接收。网关按 [MQTT 接入约定](cloud/README.md#mqtt-网关接入) 转发，云端完成入库和查询。

### 串口联调

终端发送以 LF 结尾的一行 JSON。网关在 MySQL 入库确认后回送 `ACK <boot_id> <seq>\n`。环境每 5 秒采样并刷新屏幕，每 30 秒上报，烟感和刷卡优先上报。事件队列可缓存 16 条。

```json
{"device_id":"factory-node-01","boot_id":"0123456789abcdef0123456789abcdef","seq":1,"uptime_ms":0,"type":"environment","valid":0,"temp_mc":0,"rh_mpercent":0,"dust_mug_m3":0}
```

环境 `valid` 的 bit 0、1、2 分别标记温度、湿度、粉尘有效。接收端只用有效的读数。数值按毫摄氏度、千分之一相对湿度百分比、千分之一 µg/m³ 表示。后续固定粉尘口径后补充对应字段。事件有 `smoke`（`active`）与 `access`（`card`、`direction`）。

每次上电使用 F407 硬件 RNG 生成会话号，与序号共同用于去重。板端以启动后的刻度记录数据，云端在缺少同步时间时使用入库接收时间。掉电前尚未确认的事件存在 RAM，台架联调需核对实际传感器寄存器、读卡器格式、屏幕点亮和 LoRa 无线参数。
