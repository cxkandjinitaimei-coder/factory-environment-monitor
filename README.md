# 厂房环境与人员出入监测系统

基于 STM32F407VET6、STM32F4 标准外设库（SPL）和 FreeRTOS 的终端固件，使用 Keil MDK 开发。温湿度与粉尘经 RS-485 / Modbus RTU 采集，烟感经开关量输入，出入口各留一路 RFID 读卡器接口。

云端雏形提供 MQTT 接收、MySQL 入库去重和车间历史查询。启动步骤、消息约定和联调方法见 [云端运行说明](cloud/README.md)。

## 三层结构

| 层 | 目录 | 首版内容 |
| --- | --- | --- |
| 驱动 | `firmware/drivers/` | 标准外设库板级初始化、串口与 RS-485 方向控制、Modbus RTU 读寄存器、环境量换算、烟感消抖、RFID 适配接口、ESP8266 和 LoRa 串口收发。 |
| 调度 | `firmware/rtos/` | FreeRTOS 配置、环境采集任务、事件任务、上报任务、紧急事件队列、遥测邮箱和上报重试。 |
| 应用 | `firmware/app/` | 终端启动、测点配置、进出方向映射、刷卡去重与消息编解码约定。 |

## Keil 构建

1. 使用 Keil µVision 打开 `FactoryMonitor.uvprojx`。工程使用 Arm Compiler 5.06（C99）及 STM32F4xx_DFP，器件为 STM32F407VETx。
2. 在 Target 下拉框选择 `WiFi` 或 `LoRa`，点击 **Rebuild**。两种 Target 共用源文件，输出分别位于 `build-wifi/objects/` 与 `build-lora/objects/`。
3. 烧录各 Target 目录内的 `factory_monitor.hex`。内部 Flash 起始地址是 `0x08000000`。

标准库 GPIO、RCC、USART 驱动及芯片启动文件随工程存放在 `firmware/drivers/vendor/`。FreeRTOS-Kernel V11.1.0 和 ARMCC Cortex-M4F 移植存放在 `firmware/rtos/kernel/`。两者均保留原版权与授权说明。

## 板端接口

| 功能 | F407 引脚 | 说明 |
| --- | --- | --- |
| 环境 RS-485 | USART2 PA2 / PA3（J3-25 / 26），PC0（J3-17） | 外接 3.3 V RS-485 模块，PC0 控制 DE 和 /RE。两台从站共享总线，站号各异。 |
| 烟感输入 | PC1（J3-18） | 台架候选引脚，默认上拉、低电平有效。按实际触点或接口电压配置，现场信号通过匹配的输入接口接入。 |
| ESP8266 串口 | USART1 PA9 / PA10（J6-1 / 2） | 115200 8N1，模块用满足发射峰值电流的 3.3 V 电源。J6-4 为 5 V。 |
| LoRa 串口 | USART3 PB10 / PB11（J3-44 / 43） | 台架候选，9600 8N1，适用于透明串口 LoRa 模块。频段和空速由模块选型确定。 |
| RFID | 双实例 `monitor_bind_reader()` | 选择读头后绑定读字节回调或适配读头协议。参考实现支持换行结束的十六进制工牌号。 |

### 接入设备

1. 在 `firmware/app/config.c` 填写传感器手册中的站号、功能码、零基寄存器地址、数据符号和倍率，再启用对应测点。Modbus 支持功能码 03 和 04，参考环境驱动按单个 16 位寄存器读取。若传感器用多寄存器或浮点格式，在环境驱动适配。
2. 在 `main.c` 中于调度器启动前绑定入口和出口读卡器。候选烟感输入及串口配置集中在 `board.c`。
3. 选择 Wi-Fi 或 LoRa 构建。Wi-Fi 模式把消息交给 ESP8266，LoRa 模式发给透传模块，由 LoRa 网关接收。网关按 [MQTT 接入约定](cloud/README.md#mqtt-网关接入) 转发，云端完成入库和查询。

### 串口联调

终端发送以 LF 结尾的一行 JSON，可先用 USB 转 3.3 V TTL 串口模拟桥接端。桥接端按约定的持久化或入库确认点回送 `ACK <seq>\n`，台架测试可直接回送对应序号。收到匹配确认后清掉待发项。环境数据每 5 秒采样、每 30 秒上报一组，启动时上报一组。上报中的环境数据可让位给烟感告警和刷卡，事件队列可缓存 16 条。

```json
{"device_id":"factory-node-01","seq":1,"uptime_ms":0,"type":"environment","valid":0,"temp_mc":0,"rh_mpercent":0,"dust_mug_m3":0}
```

环境 `valid` 的 bit 0、1、2 分别标记温度、湿度、粉尘有效。接收端只用有效的读数。数值按毫摄氏度、千分之一相对湿度百分比、千分之一 µg/m³ 表示。后续固定粉尘口径后补充对应字段。事件有 `smoke`（`active`）与 `access`（`card`、`direction`）。

当前时间使用上电后的刻度，事件和序号存在 RAM 中。下一步接入 RTC 校时、板载 Flash 离线缓存和跨重启的序号管理，再用真实传感器、读卡器和两条无线链路验收。
