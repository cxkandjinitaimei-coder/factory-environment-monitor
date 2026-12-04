from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query
import pymysql

from database import database_ready, find_events
from protocol import CODE, utc_datetime

app = FastAPI(title="Factory Environment Monitor API", version="0.1.0")


@app.get("/health")
def health():
    try:
        database_ready()
    except (pymysql.MySQLError, KeyError):
        raise HTTPException(503, "database unavailable") from None
    return {"status": "ok"}


@app.get("/api/v1/workshops/{workshop}/events")
def events(
    workshop: str,
    kind: Literal["environment", "smoke", "access"],
    start: str,
    end: str,
    limit: Annotated[int, Query(ge=1, le=1000)] = 500,
    device_id: str | None = None,
):
    if not CODE.fullmatch(workshop) or (device_id is not None and not CODE.fullmatch(device_id)):
        raise HTTPException(422, "invalid workshop or device identifier")
    try:
        start_time, end_time = utc_datetime(start), utc_datetime(end)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    if start_time >= end_time:
        raise HTTPException(422, "end must be after start")
    try:
        entries = find_events(workshop, kind, start_time, end_time, limit + 1, device_id)
    except (pymysql.MySQLError, KeyError):
        raise HTTPException(503, "database unavailable") from None
    return {"items": entries[:limit], "truncated": len(entries) > limit}
