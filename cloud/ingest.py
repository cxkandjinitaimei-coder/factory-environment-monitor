import json
import logging
import os
import signal
from threading import Event

import paho.mqtt.client as mqtt
import pymysql

from database import SequenceConflict, UnknownDevice, store_event
from protocol import EVENTS_TOPIC, TOPIC_ROOT, InvalidMessage, decode_event

log = logging.getLogger("ingest")


def on_connect(client, userdata, flags, reason, properties):
    if reason.is_failure:
        log.error("MQTT refused connection: %s", reason)
        return
    client.subscribe(EVENTS_TOPIC, qos=1)
    log.info("Subscribed to %s", EVENTS_TOPIC)


def on_message(client, userdata, packet):
    try:
        if packet.retain:
            raise InvalidMessage("retained events are unsupported")
        event = decode_event(packet.topic, packet.payload)
        status = store_event(event)
    except (InvalidMessage, UnknownDevice, SequenceConflict) as error:
        log.warning("Rejected MQTT event (%s): %s", type(error).__name__, error)
    except pymysql.MySQLError as error:
        # The broker can redeliver the unacknowledged QoS 1 packet.
        log.error("MySQL operation failed (%s); reconnecting", error.args[0])
        client.disconnect()
        return
    else:
        reply = json.dumps({"boot_id": event.boot_id, "seq": event.seq, "status": status})
        result = client.publish(f"{TOPIC_ROOT}/{event.device_code}/acks", reply, qos=1)
        if result.rc != mqtt.MQTT_ERR_SUCCESS:
            client.disconnect()
            return
    if packet.qos != 0:
        client.ack(packet.mid, packet.qos)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not os.getenv("MYSQL_PASSWORD"):
        raise SystemExit("MYSQL_PASSWORD must be set")

    stopping = Event()
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=os.getenv("MQTT_CLIENT_ID", "factory-mysql-ingest"),
        clean_session=False,
        manual_ack=True,
    )
    username = os.getenv("MQTT_USERNAME")
    if username:
        client.username_pw_set(username, os.getenv("MQTT_PASSWORD"))
    ca_file = os.getenv("MQTT_CA_FILE")
    if ca_file:
        client.tls_set(ca_certs=ca_file)
    client.on_connect = on_connect
    client.on_message = on_message
    client.reconnect_delay_set(min_delay=1, max_delay=15)

    def stop(signum, frame):
        stopping.set()
        client.disconnect()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    host = os.getenv("MQTT_HOST", "127.0.0.1")
    port = int(os.getenv("MQTT_PORT", "1883"))
    while not stopping.is_set():
        try:
            client.connect(host, port, keepalive=30)
            client.loop_forever()
        except OSError:
            log.warning("MQTT connection unavailable; retrying")
        stopping.wait(2)


if __name__ == "__main__":
    main()
