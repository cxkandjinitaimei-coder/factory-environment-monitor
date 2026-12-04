"""Bridge a 3.3 V USB UART or a remote transparent LoRa module to MQTT."""
import argparse
import json
import logging
import os
import re
import secrets
from threading import Event

import paho.mqtt.client as mqtt
import serial

from protocol import CODE, TOPIC_ROOT, InvalidMessage, decode_event

BOOT_ID = re.compile(r"[0-9a-f]{32}")
log = logging.getLogger("serial-gateway")


def run(port: str, baud: int, device: str):
    events = f"{TOPIC_ROOT}/{device}/events"
    replies = f"{TOPIC_ROOT}/{device}/acks"
    ready = Event()
    with serial.Serial(port, baud, timeout=0.1, write_timeout=1) as link:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"factory-serial-{secrets.token_hex(6)}")
        username = os.getenv("MQTT_USERNAME")
        if username:
            client.username_pw_set(username, os.getenv("MQTT_PASSWORD"))
        if ca_file := os.getenv("MQTT_CA_FILE"):
            client.tls_set(ca_certs=ca_file)

        def connect(c, data, flags, reason, properties):
            if not reason.is_failure:
                c.subscribe(replies, qos=1)
            else:
                log.warning("MQTT connection refused: %s", reason)

        def subscribed(c, data, mid, reasons, properties):
            if all(not reason.is_failure for reason in reasons):
                ready.set()
                log.info("Subscribed to %s", replies)
            else:
                log.warning("MQTT ACK subscription rejected")

        def reply(c, data, message):
            try:
                ack = json.loads(message.payload)
                boot, seq = ack["boot_id"], ack["seq"]
                if ack["status"] not in ("stored", "duplicate") or not isinstance(boot, str):
                    return
                if not BOOT_ID.fullmatch(boot) or type(seq) is not int or not 0 < seq <= 0xffffffff:
                    return
                link.write(f"ACK {boot} {seq}\n".encode("ascii"))
            except (ValueError, TypeError, KeyError):
                log.debug("Ignored malformed application ACK")
            except serial.SerialException:
                log.warning("Could not return application ACK to serial port")

        client.on_connect = connect
        client.on_subscribe = subscribed
        client.on_message = reply
        client.on_disconnect = lambda *args: ready.clear()
        client.connect_async(os.getenv("MQTT_HOST", "127.0.0.1"), int(os.getenv("MQTT_PORT", "1883")))
        client.loop_start()
        print(f"{port} at {baud} baud → {events}", flush=True)
        frame = bytearray()
        discard = False
        try:
            while True:
                for byte in link.read(128):
                    if byte == 10:
                        if ready.is_set() and not discard and frame:
                            try:
                                event = decode_event(events, bytes(frame))
                                if BOOT_ID.fullmatch(event.boot_id):
                                    result = client.publish(events, bytes(frame), qos=1)
                                    log.debug("Submitted seq=%s, MQTT status=%s", event.seq, result.rc)
                            except InvalidMessage as error:
                                log.warning("Rejected serial frame: %s", error)
                        frame.clear()
                        discard = False
                    elif not discard:
                        if len(frame) == 248:
                            discard = True
                        else:
                            frame.append(byte)
        finally:
            client.disconnect()
            client.loop_stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", help="COM port or /dev/tty device")
    parser.add_argument("--baud", type=int, default=9600)
    parser.add_argument("--device", default="factory-node-01")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    if not CODE.fullmatch(args.device):
        parser.error("invalid --device")
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)
    try:
        run(args.port, args.baud, args.device)
    except KeyboardInterrupt:
        pass
