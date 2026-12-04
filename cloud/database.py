from contextlib import contextmanager
from datetime import UTC, datetime
import os

import pymysql
from pymysql.cursors import DictCursor

from protocol import Event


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
