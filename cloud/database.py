from contextlib import contextmanager
from datetime import UTC, datetime
import os

import pymysql
from pymysql.cursors import DictCursor

from protocol import Event
from sim_layout import POINTS, WORKSHOP_LABELS


class UnknownDevice(Exception):
    pass


class SequenceConflict(Exception):
    pass


@contextmanager
def connection():
    db = pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "factory"),
        password=os.environ["MYSQL_PASSWORD"],
        database=os.getenv("MYSQL_DATABASE", "factory_monitor"),
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=True,
        init_command="SET time_zone = '+00:00'",
        connect_timeout=5,
        read_timeout=5,
        write_timeout=5,
    )
    try:
        yield db
    finally:
        db.close()


def store_event(event: Event) -> str:
    occurred = event.occurred_at.replace(tzinfo=None) if event.occurred_at else None
    fingerprint = event.fingerprint()
    with connection() as db, db.cursor() as cursor:
        try:
            cursor.execute(
                """
                INSERT INTO device_events (
                    device_id, workshop_id, boot_id, seq, uptime_ms, event_type,
                    occurred_at, event_at, valid_mask, temp_mc, rh_mpercent,
                    dust_mug_m3, smoke_active, card_id, direction, payload_hash
                )
                SELECT id, workshop_id, %s, %s, %s, %s, %s, COALESCE(%s, UTC_TIMESTAMP(3)),
                       %s, %s, %s, %s, %s, %s, %s, %s
                FROM devices WHERE device_code = %s
                """,
                (
                    event.boot_id, event.seq, event.uptime_ms, event.kind,
                    occurred, occurred, event.valid_mask, event.temp_mc,
                    event.rh_mpercent, event.dust_mug_m3, event.smoke_active,
                    event.card_id, event.direction, fingerprint, event.device_code,
                ),
            )
            if cursor.rowcount == 0:
                raise UnknownDevice
            return "stored"
        except pymysql.err.IntegrityError as error:
            if error.args[0] != 1062:
                raise
            cursor.execute(
                """
                SELECT e.payload_hash
                FROM device_events e JOIN devices d ON d.id = e.device_id
                WHERE d.device_code = %s AND e.boot_id = %s AND e.seq = %s
                """,
                (event.device_code, event.boot_id, event.seq),
            )
            existing = cursor.fetchone()
            if existing is None or existing["payload_hash"] != fingerprint:
                raise SequenceConflict from None
            return "duplicate"


def database_ready() -> bool:
    with connection() as db, db.cursor() as cursor:
        cursor.execute("SELECT id FROM device_events LIMIT 0")
    return True


def find_events(workshop: str, kind: str, start: datetime, end: datetime,
                limit: int, device: str | None, newest_first: bool = False) -> list[dict]:
    clauses = ["w.code = %s", "e.event_type = %s", "e.event_at >= %s", "e.event_at < %s"]
    values = [workshop, kind, start.replace(tzinfo=None), end.replace(tzinfo=None)]
    if device is not None:
        clauses.append("d.device_code = %s")
        values.append(device)
    values.append(limit)
    order = "DESC" if newest_first else "ASC"
    with connection() as db, db.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT e.id, w.code AS workshop, d.device_code AS device_id,
                   e.boot_id, e.seq, e.uptime_ms, e.event_type AS type,
                   e.event_at, e.occurred_at, e.received_at, e.valid_mask,
                   e.temp_mc, e.rh_mpercent, e.dust_mug_m3,
                   e.smoke_active AS active, e.card_id AS card, e.direction
            FROM device_events e
            JOIN devices d ON d.id = e.device_id
            JOIN workshops w ON w.id = e.workshop_id
            WHERE {" AND ".join(clauses)}
            ORDER BY e.event_at {order}, e.id {order} LIMIT %s
            """,
            values,
        )
        entries = cursor.fetchall()
    for entry in entries:
        entry["time_source"] = "device" if entry["occurred_at"] else "received"
        for field in ("event_at", "occurred_at", "received_at"):
            if entry[field] is not None:
                entry[field] = entry[field].replace(tzinfo=UTC)
        if entry["active"] is not None:
            entry["active"] = bool(entry["active"])
    return entries


def workshops_with_devices() -> list[dict]:
    with connection() as db, db.cursor() as cursor:
        cursor.execute(
            """
            SELECT w.code, w.name, d.device_code
            FROM workshops w LEFT JOIN devices d ON d.workshop_id = w.id
            ORDER BY w.code, d.device_code
            """
        )
        rows = cursor.fetchall()
    workshops = {}
    for row in rows:
        workshop = workshops.setdefault(row["code"], {"code": row["code"], "name": row["name"], "devices": []})
        if row["device_code"] is not None:
            workshop["devices"].append(row["device_code"])
    return list(workshops.values())


def factory_overview(sim_boot: str | None = None) -> list[dict]:
    """按设备取各类最新记录，保留尚未上报的测点，供实时总览使用。"""
    with connection() as db, db.cursor() as cursor:
        cursor.execute(
            """
            SELECT w.code, w.name, d.device_code,
                   e.event_at AS sample_at, e.temp_mc, e.rh_mpercent, e.dust_mug_m3,
                   s.event_at AS smoke_at, s.smoke_active,
                   a.event_at AS access_at, a.card_id, a.direction,
                   a.boot_id AS access_boot, d.id AS numeric_id
            FROM workshops w
            LEFT JOIN devices d ON d.workshop_id = w.id
            LEFT JOIN device_events e ON e.id = (
                SELECT id FROM device_events
                WHERE workshop_id = w.id AND device_id = d.id AND event_type = 'environment'
                ORDER BY event_at DESC, id DESC LIMIT 1
            )
            LEFT JOIN device_events s ON s.id = (
                SELECT id FROM device_events
                WHERE workshop_id = w.id AND device_id = d.id AND event_type = 'smoke'
                ORDER BY event_at DESC, id DESC LIMIT 1
            )
            LEFT JOIN device_events a ON a.id = (
                SELECT id FROM device_events
                WHERE workshop_id = w.id AND device_id = d.id AND event_type = 'access'
                ORDER BY event_at DESC, id DESC LIMIT 1
            )
            ORDER BY w.code, d.device_code
            """
        )
        rows = cursor.fetchall()
        for row in rows:
            device = row["device_code"]
            if POINTS.get(device, ("", ""))[1] != "gate" or not row["access_boot"]:
                row["present_count"] = None
                continue
            # 单轮仿真开始时人员集合为空。按最新刷卡方向去重，不累计各轮人数。
            cursor.execute(
                """
                SELECT COUNT(*) AS total FROM (
                    SELECT direction, ROW_NUMBER() OVER (
                        PARTITION BY card_id ORDER BY event_at DESC, id DESC
                    ) AS row_rank
                    FROM device_events
                    WHERE device_id = %s AND boot_id = %s AND event_type = 'access'
                ) ranked WHERE row_rank = 1 AND direction = 'in'
                """,
                (row["numeric_id"], sim_boot or row["access_boot"]),
            )
            row["present_count"] = cursor.fetchone()["total"]

    workshops = {}
    for row in rows:
        code = row.pop("code")
        name = row.pop("name")
        workshop = workshops.setdefault(code, {
            "code": code, "name": name, "simulated": code in WORKSHOP_LABELS, "points": [],
        })
        device = row.pop("device_code")
        row.pop("access_boot")
        row.pop("numeric_id")
        if device is None:
            continue
        label, role = POINTS.get(device, (device, "device"))
        for field in ("sample_at", "smoke_at", "access_at"):
            if row[field] is not None:
                row[field] = row[field].replace(tzinfo=UTC)
        if row["smoke_active"] is not None:
            row["smoke_active"] = bool(row["smoke_active"])
        workshop["points"].append({"device_id": device, "name": label, "role": role, **row})
    return list(workshops.values())
