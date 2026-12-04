#include "uplink.h"

#include <string.h>

bool uplink_write(UplinkPort *port, const char *line, size_t length)
{
    return serial_queue_write(port->uart, (const uint8_t *)line, length);
}

static bool expected_ack(const char *line, uint32_t sequence)
{
    if (strncmp(line, "ACK ", 4) != 0 || line[4] == '\0') {
        return false;
    }

    uint32_t value = 0;
    for (const char *digit = line + 4; *digit != '\0'; ++digit) {
        if (*digit < '0' || *digit > '9') {
            return false;
        }
        const uint32_t number = (uint32_t)(*digit - '0');
        if (value > (UINT32_MAX - number) / 10u) {
            return false;
        }
        value = value * 10u + number;
    }
    return value == sequence;
}

bool uplink_poll_ack(UplinkPort *port, uint32_t sequence)
{
    uint8_t byte;
    while (serial_read_queued_byte(port->uart, &byte)) {
        if (byte == '\r' || byte == '\n') {
            port->reply[port->reply_length] = '\0';
            const bool acknowledged = !port->discard_reply && expected_ack(port->reply, sequence);
            port->reply_length = 0;
            port->discard_reply = false;
            if (acknowledged) {
                return true;
            }
        } else if (port->reply_length == sizeof(port->reply) - 1u || byte < 32u || byte > 126u) {
            port->discard_reply = true;
        } else if (!port->discard_reply) {
            port->reply[port->reply_length++] = (char)byte;
        }
    }
    return false;
}
