#ifndef FACTORY_MONITOR_H
#define FACTORY_MONITOR_H

#include <stddef.h>

#include "config.h"
#include "rfid.h"
#include "smoke.h"
#include "uplink.h"

typedef enum {
    RECORD_ENVIRONMENT,
    RECORD_SMOKE,
    RECORD_ACCESS
} RecordKind;

typedef struct {
    RecordKind kind;
    uint32_t uptime_ms;
    union {
        EnvironmentSample environment;
        bool smoke_active;
        struct {
            char card[RFID_ID_MAX + 1];
            bool entering;
        } access;
    } data;
} MonitorRecord;

typedef struct {
    char boot_id[BOARD_BOOT_ID_LENGTH + 1];
    SmokeInput smoke;
    RfidReader readers[2];
    char last_card[2][RFID_ID_MAX + 1];
    uint32_t last_scan_ms[2];
    UplinkPort uplink;
} Monitor;

void monitor_init(Monitor *monitor);
void monitor_bind_reader(Monitor *monitor, bool entering, RfidReadByte read_byte, void *context);
MonitorRecord monitor_sample_environment(uint32_t now_ms);
size_t monitor_poll_events(Monitor *monitor, uint32_t now_ms, MonitorRecord events[3]);
size_t monitor_encode(const MonitorRecord *record, const char *boot_id, uint32_t sequence,
                      char *line, size_t capacity);

#endif
