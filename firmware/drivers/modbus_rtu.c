#include "modbus_rtu.h"

#include <stddef.h>

#include "rs485.h"
#include "serial.h"

static uint16_t crc16(const uint8_t *data, size_t length)
{
    uint16_t crc = 0xffffu;
    for (size_t index = 0; index < length; ++index) {
        crc ^= data[index];
        for (unsigned bit = 0; bit < 8u; ++bit) {
            const bool carry = (crc & 1u) != 0u;
            crc >>= 1;
            if (carry) {
                crc ^= 0xa001u;
            }
        }
    }
    return crc;
}

ModbusResult modbus_read_registers(uint8_t slave, uint8_t function, uint16_t address,
                                  uint16_t count, uint16_t *registers)
{
    if (slave == 0u || slave > 247u || (function != 3u && function != 4u) ||
        count == 0u || count > 125u || (uint32_t)address + count > 65536u ||
        registers == NULL) {
        return MODBUS_INVALID_ARGUMENT;
    }

    uint8_t request[8] = {slave, function, address >> 8, (uint8_t)address,
                          count >> 8, (uint8_t)count, 0, 0};
    const uint16_t request_crc = crc16(request, 6);
    request[6] = (uint8_t)request_crc;
    request[7] = (uint8_t)(request_crc >> 8);
    if (!rs485_send(request, sizeof(request))) {
        return MODBUS_TX_FAILED;
    }

    uint8_t response[255];
    size_t received = 0;
    size_t expected = 3;
    const uint32_t start = serial_start_timeout();
    while (received < expected) {
        if (serial_timed_out(start, 500000u)) {
            return MODBUS_TIMEOUT;
        }
        if (!rs485_read_byte(&response[received])) {
            continue;
        }
        ++received;
        if (received == 3u) {
            if (response[0] != slave) {
                return MODBUS_BAD_RESPONSE;
            }
            if (response[1] == (uint8_t)(function | 0x80u)) {
                expected = 5;
            } else if (response[1] == function && response[2] == count * 2u) {
                expected = 5u + response[2];
            } else {
                return MODBUS_BAD_RESPONSE;
            }
        }
    }

    const uint16_t received_crc = (uint16_t)(response[expected - 2u] |
                                  ((uint16_t)response[expected - 1u] << 8));
    if (crc16(response, expected - 2u) != received_crc) {
        return MODBUS_BAD_RESPONSE;
    }
    if (response[1] == (uint8_t)(function | 0x80u)) {
        return MODBUS_EXCEPTION;
    }
    for (size_t index = 0; index < count; ++index) {
        registers[index] = (uint16_t)(((uint16_t)response[3u + 2u * index] << 8) |
                                     response[4u + 2u * index]);
    }
    return MODBUS_OK;
}
