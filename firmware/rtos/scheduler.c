#include "scheduler.h"

#include "FreeRTOS.h"
#include "queue.h"
#include "task.h"

enum {
    ENV_SAMPLE_MS = 5000,
    ENV_PUBLISH_MS = 30000,
    EVENTS_POLL_MS = 20,
    UPLINK_POLL_MS = 10,
    UPLINK_RETRY_MS = 1500,
    EVENT_CAPACITY = 16
};

static QueueHandle_t events_queue;
static QueueHandle_t environment_queue;
static volatile uint32_t dropped_events;

static uint32_t uptime_ms(void)
{
    // The 1 kHz FreeRTOS tick is used as a boot-relative timebase.
    return (uint32_t)xTaskGetTickCount();
}

static void environment_task(void *argument)
{
    (void)argument;
    TickType_t wake = xTaskGetTickCount();
    uint32_t last_publish = uptime_ms() - ENV_PUBLISH_MS;

    for (;;) {
        const uint32_t now = uptime_ms();
        MonitorRecord record = monitor_sample_environment(now);
        if ((uint32_t)(now - last_publish) >= ENV_PUBLISH_MS) {
            xQueueOverwrite(environment_queue, &record);
            last_publish = now;
        }
        xTaskDelayUntil(&wake, pdMS_TO_TICKS(ENV_SAMPLE_MS));
    }
}

static void events_task(void *argument)
{
    Monitor *monitor = argument;
    TickType_t wake = xTaskGetTickCount();
    for (;;) {
        MonitorRecord events[3];
        const size_t count = monitor_poll_events(monitor, uptime_ms(), events);
        for (size_t index = 0; index < count; ++index) {
            if (xQueueSend(events_queue, &events[index], 0) != pdPASS) {
                ++dropped_events;
            }
        }
        xTaskDelayUntil(&wake, pdMS_TO_TICKS(EVENTS_POLL_MS));
    }
}

typedef struct {
    bool active;
    bool transmitted;
    uint32_t sequence;
    uint32_t last_send_ms;
    MonitorRecord record;
} Pending;

static void select_pending(Pending *pending, const MonitorRecord *record, uint32_t *sequence)
{
    ++*sequence;
    if (*sequence == 0u) {
        ++*sequence;
    }
    *pending = (Pending){.active = true, .sequence = *sequence, .record = *record};
}

static void uplink_task(void *argument)
{
    Monitor *monitor = argument;
    Pending event = {0};
    Pending environment = {0};
    uint32_t sequence = 0;
    for (;;) {
        MonitorRecord record;
        if (!event.active && xQueuePeek(events_queue, &record, 0) == pdPASS) {
            select_pending(&event, &record, &sequence);
        }
        if (!environment.active && !event.active &&
            xQueueReceive(environment_queue, &record, 0) == pdPASS) {
            select_pending(&environment, &record, &sequence);
        }

        Pending *pending = event.active ? &event : &environment;
        if (pending->active) {
            const uint32_t now = uptime_ms();
            if (pending->transmitted && uplink_poll_ack(&monitor->uplink, pending->sequence)) {
                if (pending == &event) {
                    (void)xQueueReceive(events_queue, &record, 0);
                }
                pending->active = false;
            } else if (!pending->transmitted || (uint32_t)(now - pending->last_send_ms) >= UPLINK_RETRY_MS) {
                char line[224];
                const size_t length = monitor_encode(&pending->record, pending->sequence, line, sizeof(line));
                configASSERT(length != 0u);
                if (uplink_write(&monitor->uplink, line, length)) {
                    pending->transmitted = true;
                    pending->last_send_ms = now;
                }
            }
        }
        vTaskDelay(pdMS_TO_TICKS(UPLINK_POLL_MS));
    }
}

void scheduler_start(Monitor *monitor)
{
    events_queue = xQueueCreate(EVENT_CAPACITY, sizeof(MonitorRecord));
    environment_queue = xQueueCreate(1, sizeof(MonitorRecord));
    configASSERT(events_queue != NULL && environment_queue != NULL);

    const BaseType_t created_environment = xTaskCreate(environment_task, "environment", 384, NULL, 1, NULL);
    const BaseType_t created_uplink = xTaskCreate(uplink_task, "uplink", 768, monitor, 2, NULL);
    const BaseType_t created_events = xTaskCreate(events_task, "events", 384, monitor, 3, NULL);
    configASSERT(created_environment == pdPASS && created_uplink == pdPASS && created_events == pdPASS);
    vTaskStartScheduler();
    board_halt();
}

uint32_t scheduler_dropped_events(void)
{
    return dropped_events;
}

void vApplicationMallocFailedHook(void)
{
    board_halt();
}

void vApplicationStackOverflowHook(TaskHandle_t task, char *name)
{
    (void)task;
    (void)name;
    board_halt();
}
