"""Exercise the real serial-to-MQTT bridge through a Linux pseudo-terminal."""
import json
import os
import pty
import select
import subprocess
import sys
import time
import tty
from uuid import uuid4


def run():
    master, slave = pty.openpty()
    tty.setraw(slave)
    bridge = subprocess.Popen([sys.executable, "serial_gateway.py", os.ttyname(slave), "--baud", "9600", "--verbose"])
    boot = uuid4().hex
    frame = json.dumps({"device_id": "factory-node-01", "boot_id": boot, "seq": 1,
                        "uptime_ms": 450, "type": "smoke", "active": False}).encode()
    expected = f"ACK {boot} 1".encode()
    received = bytearray()
    try:
        for _ in range(10):
            assert bridge.poll() is None, "serial gateway terminated"
            os.write(master, b"\n" + frame + b"\n")
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                remaining = max(0, deadline - time.monotonic())
                if not select.select([master], [], [], remaining)[0]:
                    break
                received.extend(os.read(master, 1024))
                if expected in received.splitlines():
                    print("PASS: serial frame → LoRa gateway → MQTT → MySQL → serial ACK")
                    return
        raise AssertionError(f"gateway did not return the session-specific ACK; read {len(received)} bytes")
    finally:
        bridge.terminate()
        bridge.wait(timeout=5)
        os.close(slave)
        os.close(master)


if __name__ == "__main__":
    run()
