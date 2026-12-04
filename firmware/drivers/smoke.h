#ifndef FACTORY_SMOKE_H
#define FACTORY_SMOKE_H

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    bool active_low;
    bool last_sample;
    bool active;
    bool initialized;
    uint8_t stable_samples;
} SmokeInput;

void smoke_init(SmokeInput *input, bool active_low);
// Returns true after a debounced transition and writes the new state.
bool smoke_poll(SmokeInput *input, bool *active);

#endif
