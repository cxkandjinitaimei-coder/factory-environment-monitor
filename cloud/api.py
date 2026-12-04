from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import pymysql

from database import database_ready, factory_overview, find_events, workshops_with_devices
from protocol import CODE, utc_datetime

app = FastAPI(title="Factory Environment Monitor API", version="0.1.0")
dashboard = Path(__file__).resolve().with_name("dashboard")
app.mount("/assets", StaticFiles(directory=dashboard), name="assets")


@app.get("/", include_in_schema=False)
def dashboard_page():
    return FileResponse(dashboard / "index.html")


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
    order: Literal["asc", "desc"] = "asc",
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
        entries = find_events(workshop, kind, start_time, end_time, limit + 1, device_id, order == "desc")
    except (pymysql.MySQLError, KeyError):
        raise HTTPException(503, "database unavailable") from None
    return {"items": entries[:limit], "truncated": len(entries) > limit}


@app.get("/api/v1/workshops")
def workshops():
    try:
        return {"items": workshops_with_devices()}
    except (pymysql.MySQLError, KeyError):
        raise HTTPException(503, "database unavailable") from None


@app.get("/api/v1/overview")
def overview():
    try:
        return {"items": factory_overview()}
    except (pymysql.MySQLError, KeyError):
        raise HTTPException(503, "database unavailable") from None
