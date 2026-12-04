#include "uplink.h"

void esp8266_init(UplinkPort *port)
{
    // UART bridge firmware on the ESP8266 will handle Wi-Fi and MQTT.
    *port = (UplinkPort){.uart = USART1};
    serial_enable_rx_irq(port->uart);
}
