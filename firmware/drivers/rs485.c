#include "rs485.h"

#include "serial.h"

static uint32_t inter_frame_us;

void rs485_init(BoardSerialConfig config)
{
    board_modbus_init(config);
    if (config.baud > 19200u) {
        inter_frame_us = 1750u;
    } else {
        const uint32_t frame_bits = 9u + config.stop_bits + (config.parity != BOARD_PARITY_NONE);
        inter_frame_us = (3500000u * frame_bits + config.baud - 1u) / config.baud;
    }
}

bool rs485_send(const uint8_t *data, size_t size)
{
    board_delay_us(inter_frame_us);
    serial_discard_input(USART2);
    board_rs485_transmit(true);
    const bool sent = serial_write(USART2, data, size, 100000u);
    board_rs485_transmit(false);
    return sent;
}

bool rs485_read_byte(uint8_t *byte)
{
    return serial_read_byte(USART2, byte);
}
