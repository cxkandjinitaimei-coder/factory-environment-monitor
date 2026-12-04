#include "monitor.h"
#include "scheduler.h"

int main(void)
{
    static Monitor monitor;
    monitor_init(&monitor);
    scheduler_start(&monitor);
    return 0;
}
