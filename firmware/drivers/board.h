#ifndef FACTORY_BOARD_H
#define FACTORY_BOARD_H

#include <stdbool.h>
#include <stdint.h>

#include "stm32f4xx.h"

typedef enum {
    BOARD_PARITY_NONE,
    BOARD_PARITY_EVEN,
    BOARD_PARITY_ODD
} BoardParity;

typedef struct {
    uint32_t baud;
    BoardParity parity;
    uint8_t stop_bits;
} BoardSerialConfig;

void board_init(void);
void board_delay_us(uint32_t duration_us);
void board_modbus_init(BoardSerialConfig config);
void board_rs485_transmit(bool enabled);
bool board_smoke_level(void);
void board_halt(void);

#endif
