#ifndef FACTORY_MODBUS_RTU_H
#define FACTORY_MODBUS_RTU_H

#include <stdint.h>

typedef enum {
    MODBUS_OK,
    MODBUS_INVALID_ARGUMENT,
    MODBUS_TX_FAILED,
    MODBUS_TIMEOUT,
    MODBUS_BAD_RESPONSE,
    MODBUS_EXCEPTION
} ModbusResult;

ModbusResult modbus_read_registers(uint8_t slave, uint8_t function, uint16_t address,
                                  uint16_t count, uint16_t *registers);

#endif
