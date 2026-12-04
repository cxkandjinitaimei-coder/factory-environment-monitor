#include "scheduler.h"

#include "FreeRTOS.h"
#include "queue.h"
#include "task.h"
#include "display.h"

enum {
    ENV_SAMPLE_MS = 5000,
    ENV_PUBLISH_MS = 30000,
    EVENTS_POLL_MS = 20,
    UPLINK_POLL_MS = 10,
    UPLINK_RETRY_MS = 1500,
    DISPLAY_POLL_MS = 200,
    LINK_STALE_MS = 65000,
    EVENT_CAPACITY = 16
};

static QueueHandle_t events_queue;
static QueueHandle_t environment_queue;
static QueueHandle_t display_sample_queue;
static QueueHandle_t display_smoke_queue;
static QueueHandle_t display_access_queue;
static volatile uint32_t dropped_events;
static volatile uint32_t last_cloud_ack_ms;
static volatile bool received_cloud_ack;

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
        xQueueOverwrite(display_sample_queue, &record.data.environment);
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
            if (events[index].kind == RECORD_SMOKE) {
                xQueueOverwrite(display_smoke_queue, &events[index].data.smoke_active);
            } else {
                xQueueOverwrite(display_access_queue, &events[index]);
            }
            if (xQueueSend(events_queue, &events[index], 0) != pdPASS) {
                ++dropped_events;
            }
        }
        xTaskDelayUntil(&wake, pdMS_TO_TICKS(EVENTS_POLL_MS));
    }
}

static void display_task(void *argument)
{
    const Monitor *monitor = argument;
    const bool boot_ready = monitor->boot_id[0] != '\0';
    display_init();
    display_link(false, boot_ready, 0);
    bool shown_online = false;
    uint32_t shown_dropped = 0;
    for (;;) {
        EnvironmentSample sample;
        bool smoke;
        MonitorRecord access;
        if (xQueueReceive(display_sample_queue, &sample, 0) == pdPASS) {
            display_environment(&sample);
        }
        if (xQueueReceive(display_smoke_queue, &smoke, 0) == pdPASS) {
            display_smoke(smoke);
        }
        if (xQueueReceive(display_access_queue, &access, 0) == pdPASS) {
            display_access(&access);
        }
        const bool online = received_cloud_ack && (uint32_t)(uptime_ms() - last_cloud_ack_ms) < LINK_STALE_MS;
        const uint32_t dropped = dropped_events;
        if (online != shown_online || dropped != shown_dropped) {
            display_link(online, boot_ready, dropped);
            shown_online = online;
            shown_dropped = dropped;
        }
        vTaskDelay(pdMS_TO_TICKS(DISPLAY_POLL_MS));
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
    if (monitor->boot_id[0] == '\0') {
        vTaskDelete(NULL);
        return;
    }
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
            if (pending->transmitted && uplink_poll_ack(&monitor->uplink, monitor->boot_id, pending->sequence)) {
                last_cloud_ack_ms = now;
                received_cloud_ack = true;
                if (pending == &event) {
                    (void)xQueueReceive(events_queue, &record, 0);
                }
                pending->active = false;
            } else if (!pending->transmitted || (uint32_t)(now - pending->last_send_ms) >= UPLINK_RETRY_MS) {
                char line[248];
                const size_t length = monitor_encode(&pending->record, monitor->boot_id, pending->sequence,
                                                     line, sizeof(line));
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
    display_sample_queue = xQueueCreate(1, sizeof(EnvironmentSample));
    display_smoke_queue = xQueueCreate(1, sizeof(bool));
    display_access_queue = xQueueCreate(1, sizeof(MonitorRecord));
    configASSERT(events_queue && environment_queue && display_sample_queue &&
                 display_smoke_queue && display_access_queue);

    const BaseType_t created_display = xTaskCreate(display_task, "display", 512, monitor, 1, NULL);
    const BaseType_t created_environment = xTaskCreate(environment_task, "environment", 384, NULL, 2, NULL);
    const BaseType_t created_uplink = xTaskCreate(uplink_task, "uplink", 768, monitor, 3, NULL);
    const BaseType_t created_events = xTaskCreate(events_task, "events", 384, monitor, 4, NULL);
    configASSERT(created_display == pdPASS && created_environment == pdPASS &&
                 created_uplink == pdPASS && created_events == pdPASS);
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
