#ifndef FACTORY_RFID_H
#define FACTORY_RFID_H

#include <stdbool.h>
#include <stdint.h>

enum { RFID_ID_MAX = 20 };

typedef bool (*RfidReadByte)(void *context, uint8_t *byte);

typedef struct {
    RfidReadByte read_byte; // Nonblocking. NULL until the reader is selected.
    void *context;
    char line[RFID_ID_MAX + 1];
    uint8_t length;
    bool discard;
} RfidReader;

// Reference adapter for newline-terminated ASCII hexadecimal IDs. The selected
// reader supplies read_byte or replaces the frame parser.
bool rfid_poll(RfidReader *reader, char card[RFID_ID_MAX + 1]);

#endif
