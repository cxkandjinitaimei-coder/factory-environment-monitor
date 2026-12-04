#include "monitor.h"

#include <inttypes.h>
#include <stdio.h>
#include <string.h>

#include "rs485.h"

void monitor_init(Monitor *monitor)
{
    *monitor = (Monitor){0};
    board_init();
    (void)board_read_boot_id(monitor->boot_id);
    rs485_init(factory_modbus_serial);
    smoke_init(&monitor->smoke, true);
#if FACTORY_UPLINK == FACTORY_LINK_WIFI
    esp8266_init(&monitor->uplink);
#elif FACTORY_UPLINK == FACTORY_LINK_LORA
    lora_uart_init(&monitor->uplink);
#else
#error Unsupported FACTORY_UPLINK
#endif
}

void monitor_bind_reader(Monitor *monitor, bool entering, RfidReadByte read_byte, void *context)
{
    const size_t reader = entering ? 0u : 1u;
    monitor->readers[reader] = (RfidReader){.read_byte = read_byte, .context = context};
    monitor->last_card[reader][0] = '\0';
}

MonitorRecord monitor_sample_environment(uint32_t now_ms)
{
    return (MonitorRecord){
        .kind = RECORD_ENVIRONMENT,
        .uptime_ms = now_ms,
        .data.environment = environment_read(&factory_sensors)
    };
}

size_t monitor_poll_events(Monitor *monitor, uint32_t now_ms, MonitorRecord events[3])
{
    size_t count = 0;
    bool active;
    if (smoke_poll(&monitor->smoke, &active)) {
        events[count++] = (MonitorRecord){
            .kind = RECORD_SMOKE, .uptime_ms = now_ms, .data.smoke_active = active
        };
    }

    for (size_t reader = 0; reader < 2u; ++reader) {
        char card[RFID_ID_MAX + 1];
        if (!rfid_poll(&monitor->readers[reader], card)) {
            continue;
        }
        if (strcmp(card, monitor->last_card[reader]) == 0 &&
            (uint32_t)(now_ms - monitor->last_scan_ms[reader]) < 1000u) {
            continue;
        }
        strcpy(monitor->last_card[reader], card);
        monitor->last_scan_ms[reader] = now_ms;

        MonitorRecord *record = &events[count++];
        *record = (MonitorRecord){.kind = RECORD_ACCESS, .uptime_ms = now_ms};
        strcpy(record->data.access.card, card);
        record->data.access.entering = reader == 0u;
    }
    return count;
}

size_t monitor_encode(const MonitorRecord *record, const char *boot_id, uint32_t sequence,
                      char *line, size_t capacity)
{
    const int prefix = snprintf(line, capacity,
        "{\"device_id\":\"%s\",\"boot_id\":\"%s\",\"seq\":%" PRIu32
        ",\"uptime_ms\":%" PRIu32 ",", FACTORY_DEVICE_ID, boot_id, sequence, record->uptime_ms);
    if (prefix < 0 || (size_t)prefix >= capacity) {
        return 0;
    }

    char *tail = line + prefix;
    const size_t space = capacity - (size_t)prefix;
    int written;
    switch (record->kind) {
    case RECORD_ENVIRONMENT: {
        const EnvironmentSample *sample = &record->data.environment;
        written = snprintf(tail, space, "\"type\":\"environment\",\"valid\":%u,"
            "\"temp_mc\":%" PRId32 ",\"rh_mpercent\":%" PRId32 ",\"dust_mug_m3\":%" PRId32 "}\n",
            (unsigned)sample->valid, sample->temperature_milli_c,
            sample->humidity_milli_percent, sample->dust_milli_ug_m3);
        break;
    }
    case RECORD_SMOKE:
        written = snprintf(tail, space, "\"type\":\"smoke\",\"active\":%s}\n",
                           record->data.smoke_active ? "true" : "false");
        break;
    case RECORD_ACCESS:
        written = snprintf(tail, space, "\"type\":\"access\",\"card\":\"%s\",\"direction\":\"%s\"}\n",
                           record->data.access.card, record->data.access.entering ? "in" : "out");
        break;
    default:
        return 0;
    }
    return written >= 0 && (size_t)written < space ? (size_t)prefix + (size_t)written : 0u;
}
