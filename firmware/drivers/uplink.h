#ifndef FACTORY_UPLINK_H
#define FACTORY_UPLINK_H

#include "serial.h"

typedef struct {
    USART_TypeDef *uart;
    char reply[56];
    uint8_t reply_length;
    bool discard_reply;
} UplinkPort;

void esp8266_init(UplinkPort *port);
void lora_uart_init(UplinkPort *port);
bool uplink_write(UplinkPort *port, const char *line, size_t length);
bool uplink_poll_ack(UplinkPort *port, const char *boot_id, uint32_t sequence);

#endif
