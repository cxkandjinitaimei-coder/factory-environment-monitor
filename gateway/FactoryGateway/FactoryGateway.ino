#include <ArduinoJson.h>
#include <ESP8266WiFi.h>
#include <MQTT.h>

#if __has_include("gateway_config.h")
#include "gateway_config.h"
#else
#include "gateway_config.example.h"
#endif

static WiFiClient network;
static MQTTClient mqtt(512);
static const char eventsTopic[] = "factory/v1/devices/" FACTORY_GATEWAY_DEVICE "/events";
static const char acksTopic[] = "factory/v1/devices/" FACTORY_GATEWAY_DEVICE "/acks";
static char input[248];
static size_t used;
static bool discard;
static uint32_t retryAt;

static bool validBootId(const char *id)
{
    if (id == nullptr || strlen(id) != 32) return false;
    for (size_t i = 0; i < 32; ++i) {
        char digit = id[i];
        if (!((digit >= '0' && digit <= '9') || (digit >= 'a' && digit <= 'f'))) return false;
    }
    return true;
}

static void onAck(String &topic, String &payload)
{
    if (topic != acksTopic || payload.length() > 180) return;
    JsonDocument document;
    if (deserializeJson(document, payload)) return;
    const char *status = document["status"] | "";
    const char *boot = document["boot_id"] | "";
    if ((strcmp(status, "stored") != 0 && strcmp(status, "duplicate") != 0) ||
        !validBootId(boot) || !document["seq"].is<uint32_t>()) return;
    const uint32_t sequence = document["seq"].as<uint32_t>();
    if (sequence == 0u) return;
    Serial.printf("ACK %s %lu\n", boot, (unsigned long)sequence);
}

static void forwardLine()
{
    if (!mqtt.connected()) return;
    JsonDocument document;
    if (deserializeJson(document, static_cast<const char *>(input), used)) return;
    if (strcmp(document["device_id"] | "", FACTORY_GATEWAY_DEVICE) != 0 ||
        !validBootId(document["boot_id"] | "") || !document["seq"].is<uint32_t>() ||
        document["seq"].as<uint32_t>() == 0u) return;
    // Keep the original bytes for retry and let the server validate the event.
    mqtt.publish(eventsTopic, input, static_cast<int>(used), false, 1);
}

static void receiveSerial()
{
    for (unsigned budget = 0; budget < 384 && Serial.available() > 0; ++budget) {
        const char byte = static_cast<char>(Serial.read());
        if (byte == '\r') continue;
        if (byte == '\n') {
            if (!discard && used != 0u) forwardLine();
            used = 0u;
            discard = false;
        } else if (!discard && used < sizeof(input)) {
            input[used++] = byte;
        } else {
            discard = true;
        }
    }
}

void setup()
{
    Serial.setRxBufferSize(512);
    Serial.begin(FACTORY_BRIDGE_BAUD);
    Serial.setDebugOutput(false);
    WiFi.persistent(false);
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    WiFi.begin(FACTORY_WIFI_SSID, FACTORY_WIFI_PASSWORD);
    mqtt.begin(FACTORY_MQTT_HOST, FACTORY_MQTT_PORT, network);
    mqtt.setTimeout(800);
    mqtt.onMessage(onAck);
}

void loop()
{
    const uint32_t now = millis();
    if (WiFi.status() == WL_CONNECTED && !mqtt.connected() &&
        static_cast<int32_t>(now - retryAt) >= 0) {
        retryAt = now + 3000u;
        char clientId[25];
        snprintf(clientId, sizeof(clientId), "factory-esp-%06lx", (unsigned long)ESP.getChipId());
        if (mqtt.connect(clientId, FACTORY_MQTT_USERNAME, FACTORY_MQTT_PASSWORD)) {
            if (!mqtt.subscribe(acksTopic, 1)) mqtt.disconnect();
        }
    }
    if (mqtt.connected()) mqtt.loop();
    receiveSerial();
    delay(1);
}
