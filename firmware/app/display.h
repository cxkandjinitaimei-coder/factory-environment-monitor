#ifndef FACTORY_DISPLAY_H
#define FACTORY_DISPLAY_H

#include "monitor.h"

void display_init(void);
void display_environment(const EnvironmentSample *sample);
void display_smoke(bool active);
void display_access(const MonitorRecord *event);
void display_link(bool seen_ack, bool boot_id_ready, uint32_t dropped);

#endif
