from dataclasses import asdict, dataclass
from datetime import UTC, datetime
import hashlib
import json
import re

TOPIC_ROOT = "factory/v1/devices"
EVENTS_TOPIC = f"{TOPIC_ROOT}/+/events"
KINDS = ("environment", "smoke", "access")
CODE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}")
CARD_ID = re.compile(r"[a-fA-F0-9]{1,20}")


class InvalidMessage(ValueError):
    pass


def utc_datetime(value: str) -> datetime:
    """Parse an explicit offset, normalize to UTC, and match MySQL precision."""
    if not isinstance(value, str) or "T" not in value or len(value) > 40:
        raise ValueError("expected an ISO 8601 time with an offset")
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.utcoffset() is None:
            raise ValueError
        utc = parsed.astimezone(UTC)
        if utc.year < 1000:
            raise ValueError
        return utc.replace(microsecond=utc.microsecond // 1000 * 1000)
    except (ValueError, OverflowError):
        raise ValueError("expected an ISO 8601 time with an offset") from None


@dataclass(frozen=True)
class Event:
    device_code: str
    boot_id: str
    seq: int
    uptime_ms: int
    kind: str
    occurred_at: datetime | None
    valid_mask: int | None = None
    temp_mc: int | None = None
    rh_mpercent: int | None = None
    dust_mug_m3: int | None = None
    smoke_active: bool | None = None
    card_id: str | None = None
    direction: str | None = None

    def fingerprint(self) -> bytes:
        canon = asdict(self)
        if self.occurred_at is not None:
            canon["occurred_at"] = self.occurred_at.isoformat()
        encoded = json.dumps(canon, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(encoded).digest()


def code(data: dict, name: str) -> str:
    value = data.get(name)
    if not isinstance(value, str) or CODE.fullmatch(value) is None:
        raise InvalidMessage(f"invalid {name}")
    return value


def integer(data: dict, name: str, minimum: int, maximum: int) -> int:
    value = data.get(name)
    if type(value) is not int or not minimum <= value <= maximum:
        raise InvalidMessage(f"invalid {name}")
    return value


def decode_event(topic: str, payload: bytes) -> Event:
    if not payload or len(payload) > 2048:
        raise InvalidMessage("unexpected payload length")
    try:
        data = json.loads(payload.decode("utf-8"))
    except (ValueError, RecursionError):
        raise InvalidMessage("invalid JSON") from None
    if not isinstance(data, dict):
        raise InvalidMessage("expected a JSON object")

    device = code(data, "device_id")
    if topic != f"{TOPIC_ROOT}/{device}/events":
        raise InvalidMessage("device_id does not match the MQTT topic")
    boot_id = code(data, "boot_id")
    seq = integer(data, "seq", 1, 0xffffffff)
    uptime_ms = integer(data, "uptime_ms", 0, 0xffffffff)
    kind = data.get("type")
    if kind not in KINDS:
        raise InvalidMessage("unsupported event type")

    occurred_at = data.get("occurred_at")
    if occurred_at is not None:
        try:
            occurred_at = utc_datetime(occurred_at)
        except ValueError as error:
            raise InvalidMessage(str(error)) from None

    values = {}
    if kind == "environment":
        mask = integer(data, "valid", 0, 7)
        values["valid_mask"] = mask
        for bit, name in enumerate(("temp_mc", "rh_mpercent", "dust_mug_m3")):
            if mask & (1 << bit):
                values[name] = integer(data, name, -0x80000000, 0x7fffffff)
    elif kind == "smoke":
        active = data.get("active")
        if type(active) is not bool:
            raise InvalidMessage("invalid active")
        values["smoke_active"] = active
    else:
        card = data.get("card")
        direction = data.get("direction")
        if not isinstance(card, str) or CARD_ID.fullmatch(card) is None:
            raise InvalidMessage("invalid card")
        if direction not in ("in", "out"):
            raise InvalidMessage("invalid direction")
        values.update(card_id=card.upper(), direction=direction)

    return Event(device, boot_id, seq, uptime_ms, kind, occurred_at, **values)
