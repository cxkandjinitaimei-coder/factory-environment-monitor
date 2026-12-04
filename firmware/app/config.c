#include "config.h"

// Set the line format from the selected sensors' manuals.
const BoardSerialConfig factory_modbus_serial = {
    .baud = 9600u,
    .parity = BOARD_PARITY_EVEN,
    .stop_bits = 1
};

// Enable each field after verifying its zero-based register address and scale.
// For a register in 0.1 degrees C/count, milli_per_count is 100.
const EnvironmentMap factory_sensors = {
    .temperature = {.enabled = false, .slave = 1, .function = 3, .signed_word = true},
    .humidity = {.enabled = false, .slave = 1, .function = 3},
    .dust = {.enabled = false, .slave = 2, .function = 3}
};
