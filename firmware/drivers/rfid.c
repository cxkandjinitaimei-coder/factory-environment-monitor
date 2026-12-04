#include "rfid.h"

#include <stddef.h>
#include <string.h>

static bool hex_digit(uint8_t byte)
{
    return (byte >= '0' && byte <= '9') ||
           (byte >= 'A' && byte <= 'F') ||
           (byte >= 'a' && byte <= 'f');
}

bool rfid_poll(RfidReader *reader, char card[RFID_ID_MAX + 1])
{
    if (reader->read_byte == NULL) {
        return false;
    }

    uint8_t byte;
    for (unsigned budget = 0; budget < 32 && reader->read_byte(reader->context, &byte); ++budget) {
        if (byte == '\n' || byte == '\r') {
            const bool ready = reader->length != 0 && !reader->discard;
            if (ready) {
                reader->line[reader->length] = '\0';
                memcpy(card, reader->line, (size_t)reader->length + 1u);
            }
            reader->length = 0;
            reader->discard = false;
            if (ready) {
                return true;
            }
        } else if (!hex_digit(byte) || reader->length == RFID_ID_MAX) {
            reader->discard = true;
        } else if (!reader->discard) {
            if (byte >= 'a' && byte <= 'f') {
                byte -= 'a' - 'A';
            }
            reader->line[reader->length++] = (char)byte;
        }
    }
    return false;
}
