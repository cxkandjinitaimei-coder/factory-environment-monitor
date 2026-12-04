#ifndef FACTORY_SERIAL_H
#define FACTORY_SERIAL_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "stm32f4xx.h"

bool serial_write(USART_TypeDef *uart, const uint8_t *data, size_t size, uint32_t timeout_us);
bool serial_read_byte(USART_TypeDef *uart, uint8_t *data);
void serial_discard_input(USART_TypeDef *uart);
uint32_t serial_start_timeout(void);
bool serial_timed_out(uint32_t start_cycles, uint32_t timeout_us);

void serial_enable_rx_irq(USART_TypeDef *uart);
bool serial_queue_write(USART_TypeDef *uart, const uint8_t *data, size_t size);
bool serial_read_queued_byte(USART_TypeDef *uart, uint8_t *data);

#endif
