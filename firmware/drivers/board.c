#include "board.h"

uint32_t SystemCoreClock = HSI_VALUE;

void SystemInit(void)
{
#if (__FPU_PRESENT == 1) && (__FPU_USED == 1)
    SCB->CPACR |= (3u << 20) | (3u << 22);
#endif
    SCB->VTOR = FLASH_BASE;
    __DSB();
    __ISB();
}

void SystemCoreClockUpdate(void)
{
    RCC_ClocksTypeDef clocks;
    RCC_GetClocksFreq(&clocks);
    SystemCoreClock = clocks.HCLK_Frequency;
}

static void uart_pins(GPIO_TypeDef *gpio, uint8_t tx, uint8_t rx, uint8_t alternate)
{
    GPIO_InitTypeDef pins;
    GPIO_StructInit(&pins);
    pins.GPIO_Pin = (uint16_t)((1u << tx) | (1u << rx));
    pins.GPIO_Mode = GPIO_Mode_AF;
    pins.GPIO_Speed = GPIO_Speed_25MHz;
    pins.GPIO_PuPd = GPIO_PuPd_UP;
    GPIO_PinAFConfig(gpio, tx, alternate);
    GPIO_PinAFConfig(gpio, rx, alternate);
    GPIO_Init(gpio, &pins);
}

static void uart_init(USART_TypeDef *uart, BoardSerialConfig config)
{
    USART_InitTypeDef serial;
    USART_StructInit(&serial);
    serial.USART_BaudRate = config.baud;
    serial.USART_StopBits = config.stop_bits == 2u ? USART_StopBits_2 : USART_StopBits_1;
    if (config.parity != BOARD_PARITY_NONE) {
        serial.USART_WordLength = USART_WordLength_9b; // 8 payload bits plus parity.
        serial.USART_Parity = config.parity == BOARD_PARITY_ODD ? USART_Parity_Odd : USART_Parity_Even;
    }

    USART_Init(uart, &serial);
    USART_Cmd(uart, ENABLE);
}

void board_init(void)
{
    SystemCoreClockUpdate();
    NVIC_SetPriorityGrouping(3u); // Four preemption priority bits.
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CYCCNT = 0;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
    RCC_AHB1PeriphClockCmd(RCC_AHB1Periph_GPIOA | RCC_AHB1Periph_GPIOB | RCC_AHB1Periph_GPIOC, ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_USART2 | RCC_APB1Periph_USART3, ENABLE);
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_USART1, ENABLE);

    // PC0 drives DE and /RE. Boot in receive mode.
    GPIO_ResetBits(GPIOC, GPIO_Pin_0);
    GPIO_InitTypeDef pins;
    GPIO_StructInit(&pins);
    pins.GPIO_Pin = GPIO_Pin_0;
    pins.GPIO_Mode = GPIO_Mode_OUT;
    GPIO_Init(GPIOC, &pins);

    // PC1 is a provisional active-low smoke input via a protected interface.
    pins.GPIO_Pin = GPIO_Pin_1;
    pins.GPIO_Mode = GPIO_Mode_IN;
    pins.GPIO_PuPd = GPIO_PuPd_UP;
    GPIO_Init(GPIOC, &pins);

    uart_pins(GPIOA, GPIO_PinSource9, GPIO_PinSource10, GPIO_AF_USART1);
    uart_init(USART1, (BoardSerialConfig){115200u, BOARD_PARITY_NONE, 1u});
    uart_pins(GPIOB, GPIO_PinSource10, GPIO_PinSource11, GPIO_AF_USART3);
    uart_init(USART3, (BoardSerialConfig){9600u, BOARD_PARITY_NONE, 1u});
}

void board_delay_us(uint32_t duration_us)
{
    const uint32_t start = DWT->CYCCNT;
    const uint32_t cycles = duration_us * (SystemCoreClock / 1000000u);
    while ((uint32_t)(DWT->CYCCNT - start) < cycles) {
        __NOP();
    }
}

bool board_read_boot_id(char id[BOARD_BOOT_ID_LENGTH + 1])
{
    static const char hex[] = "0123456789abcdef";
    id[0] = '\0';
    // HSI still clocks SYSCLK. Only the RNG uses the PLL's 48 MHz output.
    RCC_PLLConfig(RCC_PLLSource_HSI, 16, 192, 4, 4);
    RCC_PLLCmd(ENABLE);
    uint32_t start = DWT->CYCCNT;
    const uint32_t timeout = SystemCoreClock / 20u;
    while (RCC_GetFlagStatus(RCC_FLAG_PLLRDY) == RESET) {
        if ((uint32_t)(DWT->CYCCNT - start) >= timeout) {
            RCC_PLLCmd(DISABLE);
            return false;
        }
    }
    RCC_AHB2PeriphClockCmd(RCC_AHB2Periph_RNG, ENABLE);
    RNG_Cmd(ENABLE);
    bool ready = true;
    for (unsigned offset = 0; offset < BOARD_BOOT_ID_LENGTH; offset += 8u) {
        start = DWT->CYCCNT;
        do {
            ready = RNG_GetFlagStatus(RNG_FLAG_CECS) == RESET &&
                    RNG_GetFlagStatus(RNG_FLAG_SECS) == RESET &&
                    (uint32_t)(DWT->CYCCNT - start) < timeout;
        } while (ready && RNG_GetFlagStatus(RNG_FLAG_DRDY) == RESET);
        if (!ready) {
            break;
        }
        const uint32_t word = RNG_GetRandomNumber();
        for (unsigned nibble = 0; nibble < 8u; ++nibble) {
            id[offset + nibble] = hex[(word >> (4u * nibble)) & 15u];
        }
    }
    RNG_Cmd(DISABLE);
    RCC_AHB2PeriphClockCmd(RCC_AHB2Periph_RNG, DISABLE);
    RCC_PLLCmd(DISABLE);
    id[BOARD_BOOT_ID_LENGTH] = '\0';
    if (!ready) {
        id[0] = '\0';
    }
    return ready;
}

void board_init_readers(void)
{
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_UART4, ENABLE);
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_USART6, ENABLE);
    uart_pins(GPIOC, GPIO_PinSource10, GPIO_PinSource11, GPIO_AF_UART4);
    uart_pins(GPIOC, GPIO_PinSource6, GPIO_PinSource7, GPIO_AF_USART6);
    uart_init(UART4, (BoardSerialConfig){9600u, BOARD_PARITY_NONE, 1u});
    uart_init(USART6, (BoardSerialConfig){9600u, BOARD_PARITY_NONE, 1u});
}

void board_modbus_init(BoardSerialConfig config)
{
    uart_pins(GPIOA, GPIO_PinSource2, GPIO_PinSource3, GPIO_AF_USART2);
    uart_init(USART2, config);
}

void board_rs485_transmit(bool enabled)
{
    GPIO_WriteBit(GPIOC, GPIO_Pin_0, enabled ? Bit_SET : Bit_RESET);
}

bool board_smoke_level(void)
{
    return GPIO_ReadInputDataBit(GPIOC, GPIO_Pin_1) != Bit_RESET;
}

void board_halt(void)
{
    __disable_irq();
    for (;;) {
        __WFI();
    }
}
