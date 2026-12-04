#include "monitor.h"
#include "scheduler.h"

static bool reader_byte(void *context, uint8_t *byte)
{
    return serial_read_queued_byte(context, byte);
}

int main(void)
{
    static Monitor monitor;
    monitor_init(&monitor);
    board_init_readers();
    serial_enable_rx_irq(UART4);
    serial_enable_rx_irq(USART6);
    monitor_bind_reader(&monitor, true, reader_byte, UART4);
    monitor_bind_reader(&monitor, false, reader_byte, USART6);
    scheduler_start(&monitor);
    return 0;
}
