"""Exercise MQTT ingestion and all three database-backed queries."""
import json
import os
from datetime import UTC, datetime, timedelta
from queue import Empty, Queue
from threading import Event
from time import monotonic
from urllib.parse import urlencode
from urllib.request import urlopen
from uuid import uuid4

import paho.mqtt.client as mqtt

API = os.getenv("API_URL", "http://127.0.0.1:8080")
DEVICE = "factory-node-01"
EVENT = f"factory/v1/devices/{DEVICE}/events"
ACK = f"factory/v1/devices/{DEVICE}/acks"


def request(path):
    with urlopen(API + path, timeout=5) as response:
        return json.load(response)


def run():
    assert request("/health") == {"status": "ok"}
    boot, restarted = uuid4().hex, uuid4().hex
    subscribed = Event()
    acks = Queue()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"smoke-test-{boot}")
    if username := os.getenv("MQTT_USERNAME"):
        client.username_pw_set(username, os.getenv("MQTT_PASSWORD"))
    client.on_connect = lambda c, u, f, reason, p: c.subscribe(ACK, 1) if not reason.is_failure else None
    client.on_subscribe = lambda c, u, mid, reasons, p: subscribed.set()
    client.on_message = lambda c, u, m: acks.put(json.loads(m.payload))
    client.connect(os.getenv("MQTT_HOST", "127.0.0.1"), int(os.getenv("MQTT_PORT", "1883")))
    client.loop_start()
    now = datetime.now(UTC)
    sample_time = (now - timedelta(seconds=10)).isoformat()

    def payload(session, seq, kind, **fields):
        return {"device_id": DEVICE, "boot_id": session, "seq": seq,
                "uptime_ms": seq * 500, "type": kind, **fields}

    def publish(event):
        result = client.publish(EVENT, json.dumps(event), qos=1)
        result.wait_for_publish(5)
        assert result.is_published(), "broker did not acknowledge test publish"

    def wait_for(event, retries=1):
        for _ in range(retries):
            publish(event)
            deadline = monotonic() + 4
            while monotonic() < deadline:
                try:
                    ack = acks.get(timeout=max(0, deadline - monotonic()))
                except Empty:
                    break
                if (ack["boot_id"], ack["seq"]) == (event["boot_id"], event["seq"]):
                    return ack["status"]
        raise AssertionError(f"missing application ACK for seq {event['seq']}")

    def rows(kind):
        query = urlencode({"kind": kind, "start": (now - timedelta(minutes=1)).isoformat(),
                           "end": (now + timedelta(minutes=5)).isoformat(),
                           "device_id": DEVICE, "limit": 1000})
        entries = request(f"/api/v1/workshops/workshop-01/events?{query}")
        assert not entries["truncated"]
        return [row for row in entries["items"] if row["boot_id"] in (boot, restarted)]

    try:
        assert subscribed.wait(6), "ACK subscription not ready"
        env = payload(boot, 1, "environment", occurred_at=sample_time, valid=3,
                      temp_mc=23750, rh_mpercent=50300, dust_mug_m3=0)
        assert wait_for(env, retries=5) in ("stored", "duplicate")
        assert wait_for(env) == "duplicate"
        publish(dict(env, temp_mc=99999))  # Same key, different payload.
        publish(payload(boot, 4, "access", card="BAD-ID", direction="out"))
        assert wait_for(payload(boot, 2, "smoke", active=True)) == "stored"
        assert wait_for(payload(restarted, 1, "access", card="00ab1234",
                                direction="out", occurred_at=sample_time)) == "stored"

        env_rows, smoke_rows, access_rows = rows("environment"), rows("smoke"), rows("access")
        assert len(env_rows) == len(smoke_rows) == len(access_rows) == 1
        assert env_rows[0]["temp_mc"] == 23750 and env_rows[0]["dust_mug_m3"] is None
        assert env_rows[0]["time_source"] == "device"
        assert smoke_rows[0]["active"] is True and smoke_rows[0]["time_source"] == "received"
        assert access_rows[0]["card"] == "00AB1234" and access_rows[0]["direction"] == "out"
        assert access_rows[0]["boot_id"] != env_rows[0]["boot_id"] and access_rows[0]["seq"] == 1
        print("PASS: MQTT ACK, MySQL deduplication, restart sequence, validation and all three queries")
    finally:
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    run()
