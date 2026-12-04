#ifndef FACTORY_APP_CONFIG_H
#define FACTORY_APP_CONFIG_H

#include "board.h"
#include "environment.h"

#define FACTORY_LINK_WIFI 1
#define FACTORY_LINK_LORA 2

#ifndef FACTORY_UPLINK
#define FACTORY_UPLINK FACTORY_LINK_WIFI
#endif

#define FACTORY_DEVICE_ID "factory-node-01"

extern const BoardSerialConfig factory_modbus_serial;
extern const EnvironmentMap factory_sensors;

#endif
