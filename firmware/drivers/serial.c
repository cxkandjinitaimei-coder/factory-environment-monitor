#include "serial.h"

#include <string.h>

uint32_t serial_start_timeout(void)
{
    return DWT->CYCCNT;
}

bool serial_timed_out(uint32_t start_cycles, uint32_t timeout_us)
{
    const uint32_t elapsed_cycles = DWT->CYCCNT - start_cycles;
    return elapsed_cycles >= timeout_us * (SystemCoreClock / 1000000u);
}

bool serial_write(USART_TypeDef *uart, const uint8_t *data, size_t size, uint32_t timeout_us)
{
    if (size == 0u) {
        return true;
    }
    const uint32_t start = serial_start_timeout();
    for (size_t index = 0; index < size; ++index) {
        while (USART_GetFlagStatus(uart, USART_FLAG_TXE) == RESET) {
            if (serial_timed_out(start, timeout_us)) {
                return false;
            }
        }
        USART_SendData(uart, data[index]);
    }
    while (USART_GetFlagStatus(uart, USART_FLAG_TC) == RESET) {
        if (serial_timed_out(start, timeout_us)) {
            return false;
        }
    }
    return true;
}

bool serial_read_byte(USART_TypeDef *uart, uint8_t *data)
{
    const uint32_t status = uart->SR;
    if ((status & (USART_SR_PE | USART_SR_FE | USART_SR_NE | USART_SR_ORE)) != 0u) {
        (void)USART_ReceiveData(uart);
        return false;
    }
    if ((status & USART_SR_RXNE) == 0u) {
        return false;
    }
    *data = (uint8_t)USART_ReceiveData(uart);
    return true;
}

void serial_discard_input(USART_TypeDef *uart)
{
    (void)USART_GetFlagStatus(uart, USART_FLAG_RXNE);
    (void)USART_ReceiveData(uart);
}

enum { UPLINK_RX_CAPACITY = 64, UPLINK_TX_CAPACITY = 256 };

typedef struct {
    volatile uint8_t rx[UPLINK_RX_CAPACITY];
    volatile uint8_t rx_write;
    volatile uint8_t rx_read;
    uint8_t tx[UPLINK_TX_CAPACITY];
    volatile size_t tx_size;
    size_t tx_sent;
} InterruptSerial;

static InterruptSerial wifi_serial;
static InterruptSerial lora_serial;
static InterruptSerial entry_serial;
static InterruptSerial exit_serial;

static InterruptSerial *interrupt_serial(USART_TypeDef *uart)
{
    switch ((uintptr_t)uart) {
    case USART1_BASE: return &wifi_serial;
    case USART3_BASE: return &lora_serial;
    case UART4_BASE: return &entry_serial;
    case USART6_BASE: return &exit_serial;
    default: return NULL;
    }
}

void serial_enable_rx_irq(USART_TypeDef *uart)
{
    IRQn_Type irq;
    switch ((uintptr_t)uart) {
    case USART1_BASE: irq = USART1_IRQn; break;
    case USART3_BASE: irq = USART3_IRQn; break;
    case UART4_BASE: irq = UART4_IRQn; break;
    case USART6_BASE: irq = USART6_IRQn; break;
    default: return;
    }
    serial_discard_input(uart);
    NVIC_SetPriority(irq, 6);
    NVIC_EnableIRQ(irq);
    USART_ITConfig(uart, USART_IT_RXNE, ENABLE);
}

bool serial_queue_write(USART_TypeDef *uart, const uint8_t *data, size_t size)
{
    InterruptSerial *serial = interrupt_serial(uart);
    if (serial == NULL || serial->tx_size != 0u || size == 0u || size > sizeof(serial->tx)) {
        return false;
    }
    memcpy(serial->tx, data, size);
    serial->tx_sent = 0;
    serial->tx_size = size;
    __DMB();
    USART_ITConfig(uart, USART_IT_TXE, ENABLE);
    return true;
}

bool serial_read_queued_byte(USART_TypeDef *uart, uint8_t *data)
{
    InterruptSerial *serial = interrupt_serial(uart);
    if (serial == NULL) {
        return false;
    }
    const uint8_t read = serial->rx_read;
    if (read == serial->rx_write) {
        return false;
    }
    *data = serial->rx[read];
    serial->rx_read = (uint8_t)((read + 1u) % UPLINK_RX_CAPACITY);
    return true;
}

static void serial_irq(USART_TypeDef *uart)
{
    InterruptSerial *serial = interrupt_serial(uart);
    uint8_t byte;
    if (serial_read_byte(uart, &byte)) {
        const uint8_t write = serial->rx_write;
        const uint8_t next = (uint8_t)((write + 1u) % UPLINK_RX_CAPACITY);
        if (next != serial->rx_read) {
            serial->rx[write] = byte;
            serial->rx_write = next;
        }
    }

    if (USART_GetITStatus(uart, USART_IT_TXE) != RESET) {
        USART_SendData(uart, serial->tx[serial->tx_sent++]);
        if (serial->tx_sent == serial->tx_size) {
            USART_ITConfig(uart, USART_IT_TXE, DISABLE);
            serial->tx_size = 0;
        }
    }
}

void USART1_IRQHandler(void)
{
    serial_irq(USART1);
}

void USART3_IRQHandler(void)
{
    serial_irq(USART3);
}

void UART4_IRQHandler(void)
{
    serial_irq(UART4);
}

void USART6_IRQHandler(void)
{
    serial_irq(USART6);
}
