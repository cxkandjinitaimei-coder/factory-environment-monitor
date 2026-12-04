#include "environment.h"
#include "modbus_rtu.h"

static bool read_field(const EnvironmentRegister *field, int32_t *milli)
{
    if (!field->enabled) {
        return false;
    }

    uint16_t raw;
    if (modbus_read_registers(field->slave, field->function, field->address, 1, &raw) != MODBUS_OK) {
        return false;
    }

    int32_t count = raw;
    if (field->signed_word && raw >= 0x8000u) {
        count -= 0x10000L;
    }
    const int64_t scaled = (int64_t)count * field->milli_per_count;
    if (scaled < INT32_MIN || scaled > INT32_MAX) {
        return false;
    }
    *milli = (int32_t)scaled;
    return true;
}

EnvironmentSample environment_read(const EnvironmentMap *map)
{
    EnvironmentSample sample = {0};
    if (read_field(&map->temperature, &sample.temperature_milli_c)) {
        sample.valid |= ENV_VALID_TEMPERATURE;
    }
    if (read_field(&map->humidity, &sample.humidity_milli_percent)) {
        sample.valid |= ENV_VALID_HUMIDITY;
    }
    if (read_field(&map->dust, &sample.dust_milli_ug_m3)) {
        sample.valid |= ENV_VALID_DUST;
    }
    return sample;
}
