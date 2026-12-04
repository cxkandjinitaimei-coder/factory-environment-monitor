"""在本机模拟多车间、多测点，通过 MQTT 送入与实物相同的接收链路。"""

import argparse
from collections import defaultdict
from datetime import UTC, datetime, timedelta
import json
import logging
from math import sin
import os
from pathlib import Path
from random import Random
from threading import Condition, Event
from time import monotonic, sleep, time
from uuid import uuid4

import paho.mqtt.client as mqtt
import pymysql

from protocol import TOPIC_ROOT
from sim_control import active_scenario, write_json
from sim_layout import POINTS, WORKSHOPS

log = logging.getLogger("factory-simulator")
MQTT_HOST = "127.0.0.1"
MQTT_PORT = 1883
CYCLE_SECONDS = 240
SEED_STEP = 20


def runtime_dir() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "FactoryMonitorRuntime"


def register_devices(settings):
    """只新增仿真前缀的台账，不迁移现场设备或直接写入测量数据。"""
    connection = pymysql.connect(
        host=MQTT_HOST, port=settings["mysql_port"], user="root", password=settings["mysql_root_password"],
        database="factory_monitor", charset="utf8mb4", connect_timeout=5,
    )
    with connection, connection.cursor() as cursor:
        for shop in WORKSHOPS:
            cursor.execute(
                "INSERT INTO workshops (code, name) VALUES (%s, %s) ON DUPLICATE KEY UPDATE code=code",
                (shop.code, f"仿真 · {shop.name}"),
            )
            for point in (*[zone.code for zone in shop.zones], "gate"):
                cursor.execute(
                    """
                    INSERT INTO devices (device_code, workshop_id)
                    SELECT %s, id FROM workshops WHERE code=%s
                    ON DUPLICATE KEY UPDATE device_code=device_code
                    """,
                    (shop.device_id(point), shop.code),
                )
        connection.commit()
        cursor.execute(
            """
            SELECT e.id FROM device_events e JOIN devices d ON d.id = e.device_id
            WHERE d.device_code = %s AND e.event_type = 'environment'
              AND e.event_at >= UTC_TIMESTAMP() - INTERVAL 30 MINUTE
            LIMIT 1
            """,
            (WORKSHOPS[0].device_id(WORKSHOPS[0].zones[0].code),),
        )
        return cursor.fetchone() is not None


class Factory:
    """共享产线工况与测点局部偏差，模拟同车间相关但不相同的读数。"""

    def __init__(self, started, seed):
        self.started = started
        self.boot = uuid4().hex
        self.random = Random(seed)
        self.sequences = defaultdict(int)
        self.smoke = {}
        self.present = [set() for _ in WORKSHOPS]
        self.next_access = [float("-inf") for _ in WORKSHOPS]

    def message(self, device, elapsed, kind, **fields):
        self.sequences[device] += 1
        stamp = self.started + timedelta(seconds=elapsed)
        return {
            "type": kind, "device_id": device, "boot_id": self.boot,
            "seq": self.sequences[device], "uptime_ms": round(elapsed * 1000) & 0xffffffff,
            "occurred_at": stamp.isoformat(timespec="milliseconds"), **fields,
        }

    def access(self, index, shop, elapsed, phase):
        """按在场集合生成刷卡，连续两次进入或离开的工牌不进入模拟数据。"""
        if elapsed < self.next_access[index]:
            return []
        present = self.present[index]
        group = set(range(1, 13 + index * 3))
        if phase < 42:
            entering, cadence = True, (3, 6)
        elif phase >= 180:
            entering, cadence = False, (3, 6)
        else:
            entering, cadence = self.random.random() < 0.48, (17, 32)
        candidates = group - present if entering else present
        self.next_access[index] = elapsed + self.random.uniform(*cadence)
        if not candidates:
            return []
        worker = self.random.choice(sorted(candidates))
        if entering:
            present.add(worker)
        else:
            present.remove(worker)
        return [self.message(shop.device_id("gate"), elapsed, "access",
                             card=f"{index + 0xA1:02X}{worker:06X}",
                             direction="in" if entering else "out")]

    def tick(self, elapsed, scenarios=None):
        result = []
        scenarios = scenarios or {}
        weather = sin(elapsed / 78)
        for index, shop in enumerate(WORKSHOPS):
            phase = (elapsed + index * 17 + 52) % CYCLE_SECONDS
            # 预热、加工及排风三个阶段共享负荷曲线，位置系数只影响单点。
            load = max(0.0, min((phase - 25) / 58, 1.0, (190 - phase) / 58))
            ventilation = max(0.0, 1.0 - abs(phase - 157) / 26)
            for zone_index, zone in enumerate(shop.zones):
                zone_id = shop.device_id(zone.code)
                scenario = scenarios.get(zone_id)
                if scenario == "offline":
                    continue
                ripple = sin(elapsed / (13 + zone_index * 4) + zone_index)
                alarm = scenario == "smoke" or (index == 0 and zone.code == "grind" and 110 <= phase < 143)
                temp = shop.temperature + zone.heat + 2.9 * load + 0.4 * weather + 0.19 * ripple
                humid = shop.humidity - 3.2 * load + 1.8 * weather + 1.4 * ripple
                dust = zone.dust_factor * shop.dust * (1 + 1.25 * load - 0.42 * ventilation)
                dust += (25.0 if alarm else 0.0) + 2.5 * ripple
                # 模拟一次短时测点失读。缺测位清零，云端显示缺测而非 0。
                valid_mask = 3 if index == 2 and zone.code == "buffer" and 80 <= phase < 91 else 7
                result.append(self.message(
                    zone_id, elapsed, "environment", valid=valid_mask,
                    temp_mc=round(temp * 1000), rh_mpercent=round(humid * 1000),
                    dust_mug_m3=round(max(0, dust) * 1000) if valid_mask & 4 else 0,
                ))
                if self.smoke.get(zone_id) != alarm:
                    self.smoke[zone_id] = alarm
                    result.append(self.message(zone_id, elapsed, "smoke", active=alarm))
            result.extend(self.access(index, shop, elapsed, phase))
        return result


class Publisher:
    """以入库回执为准批量发送，超时重发同一序号而不制造重复数据。"""

    def __init__(self, password):
        self.ready = Event()
        self.condition = Condition()
        self.waiting = set()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"factory-sim-{uuid4().hex[:10]}")
        self.client.username_pw_set("factory", password)
        self.client.on_connect = self.on_connect
        self.client.on_subscribe = self.on_subscribe
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.warning("MQTT 认证或连接失败：%s", reason_code)
            return
        client.subscribe(f"{TOPIC_ROOT}/+/acks", qos=1)

    def on_subscribe(self, client, userdata, mid, reasons, properties):
        if reasons and all(not code.is_failure for code in reasons):
            self.ready.set()

    def on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.ready.clear()

    def on_message(self, client, userdata, msg):
        try:
            ack = json.loads(msg.payload)
            key = (msg.topic.split("/")[-2], ack["boot_id"], ack["seq"])
            if ack["status"] in ("stored", "duplicate"):
                with self.condition:
                    self.waiting.discard(key)
                    if not self.waiting:
                        self.condition.notify_all()
        except (ValueError, TypeError, KeyError, IndexError):
            pass  # 本机 broker 的其它应用消息不影响当前批次。

    def __enter__(self):
        self.client.connect(MQTT_HOST, MQTT_PORT, keepalive=30)
        self.client.loop_start()
        if not self.ready.wait(10):
            self.__exit__(None, None, None)
            raise RuntimeError("本机 MQTT 连接超时")
        return self

    def __exit__(self, *_):
        self.client.disconnect()
        self.client.loop_stop()

    def send(self, messages) -> int:
        def identity(message):
            return message["device_id"], message["boot_id"], message["seq"]

        indexed = {identity(message): message for message in messages}
        with self.condition:
            self.waiting = set(indexed)
        for _ in range(2):
            if self.ready.wait(4):
                with self.condition:
                    pending = tuple(self.waiting)
                for key in pending:
                    topic = f"{TOPIC_ROOT}/{key[0]}/events"
                    self.client.publish(topic, json.dumps(indexed[key], separators=(",", ":")), qos=1)
                with self.condition:
                    if self.condition.wait_for(lambda: not self.waiting, timeout=6):
                        return len(indexed)
        with self.condition:
            return len(indexed) - len(self.waiting)


def run(args, stop):
    settings = json.loads((runtime_dir() / "local-settings.json").read_text(encoding="utf-8"))
    has_recent_data = register_devices(settings)
    history_seconds = 0 if has_recent_data else args.history * 60
    factory = Factory(datetime.now(UTC) - timedelta(seconds=history_seconds), args.seed)
    largest_cycle = args.minutes * 60
    with Publisher(settings["mqtt_password"]) as publisher:
        if history_seconds:
            committed = 0
            for elapsed in range(0, history_seconds, SEED_STEP):
                if stop.exists():
                    return
                committed += publisher.send(factory.tick(elapsed))
            log.info("历史回放已完成，确认入库 %d 条", committed)
        start = monotonic()
        last_log = start - 30
        status_path = stop.with_name("simulator-status.json")
        while not stop.exists():
            now = monotonic()
            if largest_cycle and now - start >= largest_cycle:
                break
            wall_time = time()
            write_json(status_path, {"boot_id": factory.boot, "interval": args.interval,
                                     "expires_at": wall_time + max(35, args.interval * 3)})
            scenarios = {device: active_scenario(stop.parent, device, factory.boot, wall_time)
                         for device, (_, role) in POINTS.items() if role == "sensor"}
            messages = factory.tick(history_seconds + now - start, scenarios)
            committed = publisher.send(messages)
            if committed != len(messages):
                log.warning("当前批次确认 %d/%d 条", committed, len(messages))
            elif now - last_log >= 30:
                log.info("整厂运行中，当前批次确认 %d 条", committed)
                last_log = now
            # 合作式停止，避免在用户停止仿真时终止任意后台进程。
            wake = now + args.interval
            while monotonic() < wake and not stop.exists():
                sleep(min(0.25, max(0.0, wake - monotonic())))
    log.info("仿真已停止")


def main():
    import msvcrt

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval", type=int, default=8, help="采样间隔秒，2–120")
    parser.add_argument("--history", type=int, default=12, help="启动时生成的历史分钟数，0–30")
    parser.add_argument("--minutes", type=int, default=120, help="持续分钟数，0 为持续运行")
    parser.add_argument("--seed", type=int, default=None, help="固定随机种子，便于复核")
    parser.add_argument("--stop", action="store_true", help="通知正在运行的本机模拟器停止")
    args = parser.parse_args()
    if not (2 <= args.interval <= 120 and 0 <= args.history <= 30 and args.minutes >= 0):
        parser.error("模拟时长或采样间隔超出范围")

    runtime = runtime_dir()
    runtime.mkdir(exist_ok=True)
    stop = runtime / "simulator.stop"
    if args.stop:
        stop.touch()
        print("已申请停止本机仿真。")
        return
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with (runtime / "simulator.lock").open("a+b") as lock:
        if lock.tell() == 0:
            lock.write(b"\0")
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            print("本机仿真已经运行。")
            return
        stop.unlink(missing_ok=True)
        try:
            run(args, stop)
        except KeyboardInterrupt:
            log.info("已手动结束仿真")
        except (OSError, ValueError, KeyError, RuntimeError, pymysql.MySQLError) as error:
            parser.exit(1, f"仿真启动失败：{error}\n")
        finally:
            (runtime / "simulator-status.json").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
