import os
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import pymysql

from database import database_ready, factory_overview, find_events, workshops_with_devices
from protocol import CODE, utc_datetime
from pydantic import BaseModel
from sim_control import queue_scenario, simulator_status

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
        runtime = os.getenv("FACTORY_SIM_RUNTIME")
        if not runtime:
            return {"items": factory_overview(), "simulation": {"available": False}}
        state = simulator_status(Path(runtime))
        return {"items": factory_overview(state.get("boot_id") if state["running"] else None),
                "simulation": {"available": True, "running": state["running"],
                               "interval": state.get("interval", 8)}}
    except (pymysql.MySQLError, KeyError):
        raise HTTPException(503, "database unavailable") from None


class ScenarioRequest(BaseModel):
    device_id: str
    scenario: Literal["smoke", "offline", "clear"]


@app.post("/api/v1/simulation/scenario", status_code=202)
def set_scenario(command: ScenarioRequest, simulation_header: Annotated[str | None, Header(alias="X-Factory-Simulation")] = None):
    """本机 Windows 实例才创建演练指令，浏览器用自定义头限制跨站表单写入。"""
    runtime = os.getenv("FACTORY_SIM_RUNTIME")
    if not runtime:
        raise HTTPException(404, "local simulation unavailable")
    if simulation_header != "local":
        raise HTTPException(403, "local simulation header required")
    try:
        result = queue_scenario(Path(runtime), command.device_id, command.scenario)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    except RuntimeError as error:
        raise HTTPException(409, str(error)) from None
    return {"duration": result["duration"]}
