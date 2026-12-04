#include "smoke.h"
#include "board.h"

enum { STABLE_SAMPLES = 3 };

void smoke_init(SmokeInput *input, bool active_low)
{
    *input = (SmokeInput){.active_low = active_low};
}

bool smoke_poll(SmokeInput *input, bool *active)
{
    const bool sample = board_smoke_level() != input->active_low;
    if (sample != input->last_sample) {
        input->last_sample = sample;
        input->stable_samples = 0;
    }
    if (input->stable_samples < STABLE_SAMPLES) {
        ++input->stable_samples;
    }
    if (input->stable_samples < STABLE_SAMPLES ||
        (input->initialized && sample == input->active)) {
        return false;
    }
    input->active = sample;
    input->initialized = true;
    *active = sample;
    return true;
}
