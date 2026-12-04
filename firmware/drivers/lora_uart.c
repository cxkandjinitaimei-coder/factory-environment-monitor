#include "uplink.h"

void lora_uart_init(UplinkPort *port)
{
    // Reference port for a transparent LoRa UART module. Radio settings are
    // provisioned separately after the module and operating band are chosen.
    *port = (UplinkPort){.uart = USART3};
    serial_enable_rx_irq(port->uart);
}
