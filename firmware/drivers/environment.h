#ifndef FACTORY_ENVIRONMENT_H
#define FACTORY_ENVIRONMENT_H

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    bool enabled;
    uint8_t slave;
    uint8_t function;
    uint16_t address; // Zero-based register address from the sensor manual.
    bool signed_word;
    int32_t milli_per_count;
} EnvironmentRegister;

typedef struct {
    EnvironmentRegister temperature;
    EnvironmentRegister humidity;
    EnvironmentRegister dust;
} EnvironmentMap;

enum {
    ENV_VALID_TEMPERATURE = 1u << 0,
    ENV_VALID_HUMIDITY = 1u << 1,
    ENV_VALID_DUST = 1u << 2
};

typedef struct {
    int32_t temperature_milli_c;
    int32_t humidity_milli_percent;
    int32_t dust_milli_ug_m3;
    uint8_t valid;
} EnvironmentSample;

EnvironmentSample environment_read(const EnvironmentMap *map);

#endif
