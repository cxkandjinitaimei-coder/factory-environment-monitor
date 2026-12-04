#ifndef FACTORY_SCHEDULER_H
#define FACTORY_SCHEDULER_H

#include "monitor.h"

void scheduler_start(Monitor *monitor);
// Count of urgent events rejected because the RAM queue was full.
uint32_t scheduler_dropped_events(void);

#endif
