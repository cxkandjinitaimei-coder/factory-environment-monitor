#ifndef FACTORY_RS485_H
#define FACTORY_RS485_H

#include "board.h"

#include <stddef.h>

void rs485_init(BoardSerialConfig config);
bool rs485_send(const uint8_t *data, size_t size);
bool rs485_read_byte(uint8_t *byte);

#endif
