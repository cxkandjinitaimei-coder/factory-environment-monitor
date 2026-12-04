#include "display.h"

#include <stdio.h>

#include "lcd.h"

#define BACKGROUND LCD_RGB(12, 25, 34)
#define CARD LCD_RGB(28, 48, 61)
#define LABEL LCD_RGB(152, 179, 196)
#define ACCENT LCD_RGB(67, 206, 175)

static void text(uint16_t x, uint16_t y, const char *value, uint16_t color, uint16_t fill)
{
    LCD_ShowString(x, y, value, color, fill, LCD_FONT_16, LCD_MODE_NORMAL);
}

static void numeric(uint16_t y, bool valid, int32_t milli, const char *unit)
{
    char label[25];
    LCD_Fill(114, y, 303, y + 15u, CARD);
    if (!valid) {
        text(114, y, "--", LABEL, CARD);
        return;
    }
    const uint32_t magnitude = milli < 0 ? (uint32_t)(-(int64_t)milli) : (uint32_t)milli;
    (void)snprintf(label, sizeof(label), "%s%lu.%01lu %s", milli < 0 ? "-" : "",
                   (unsigned long)(magnitude / 1000u), (unsigned long)((magnitude / 100u) % 10u),
                   unit);
    text(114, y, label, LCD_WHITE, CARD);
}

void display_init(void)
{
    LCD_Init();
    LCD_SetOrientation(LCD_LANDSCAPE_90);
    LCD_Clear(BACKGROUND);
    text(10, 9, "FACTORY MONITOR", ACCENT, BACKGROUND);
    for (uint16_t y = 32; y <= 104; y += 36) {
        LCD_Fill(8, y, 311, y + 29, CARD);
    }
    text(17, 39, "TEMP", LABEL, CARD);
    text(17, 75, "HUMIDITY", LABEL, CARD);
    text(17, 111, "DUST", LABEL, CARD);
    const EnvironmentSample empty = {0};
    display_environment(&empty);
    display_smoke(false);
    text(12, 180, "CARD  --", LABEL, BACKGROUND);
}

void display_environment(const EnvironmentSample *sample)
{
    numeric(39, (sample->valid & ENV_VALID_TEMPERATURE) != 0, sample->temperature_milli_c, "C");
    numeric(75, (sample->valid & ENV_VALID_HUMIDITY) != 0, sample->humidity_milli_percent, "%RH");
    numeric(111, (sample->valid & ENV_VALID_DUST) != 0, sample->dust_milli_ug_m3, "ug/m3");
}

void display_smoke(bool active)
{
    const uint16_t color = active ? LCD_RGB(158, 38, 39) : CARD;
    LCD_Fill(8, 141, 311, 169, color);
    text(17, 148, active ? "SMOKE  ALARM" : "SMOKE  NORMAL", LCD_WHITE, color);
}

void display_access(const MonitorRecord *event)
{
    char line[32];
    (void)snprintf(line, sizeof(line), "%s  %s",
                   event->data.access.entering ? "IN " : "OUT", event->data.access.card);
    LCD_Fill(8, 178, 311, 200, BACKGROUND);
    text(12, 180, line, LCD_WHITE, BACKGROUND);
}

void display_link(bool seen_ack, bool boot_id_ready, uint32_t dropped)
{
    char line[38];
#if FACTORY_UPLINK == FACTORY_LINK_WIFI
    const char *link = "WI-FI";
#else
    const char *link = "LORA";
#endif
    const char *status = !boot_id_ready ? "BOOT ID ERROR" : seen_ack ? "ONLINE" : "WAIT ACK";
    (void)snprintf(line, sizeof(line), "%s %s   DROP %lu", link, status, (unsigned long)dropped);
    LCD_Fill(0, 207, 319, 239, CARD);
    text(10, 215, line, seen_ack ? ACCENT : LABEL, CARD);
}
