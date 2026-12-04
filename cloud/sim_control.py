"""本机演练控制。运行状态和指令写入 AppData，由模拟器在下一轮读取。"""

import json
import os
from pathlib import Path
from time import time
from uuid import uuid4

from sim_layout import POINTS

SCENARIO_SECONDS = {"smoke": 35, "offline": 60, "clear": 0}


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def write_json(path: Path, data: dict) -> None:
    """同目录原子替换，让并发读取方始终读到一份完整记录。"""
    temp = path.with_name(f"{path.name}.{uuid4().hex}.tmp")
    try:
        temp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def simulator_status(runtime: Path) -> dict:
    state = read_json(runtime / "simulator-status.json")
    state["running"] = bool(state.get("boot_id") and state.get("expires_at", 0) > time())
    return state


def queue_scenario(runtime: Path, device: str, scenario: str) -> dict:
    """仅给已定义的仿真测点写入指令，并绑定当前运行会话。"""
    if POINTS.get(device, ("", ""))[1] != "sensor" or scenario not in SCENARIO_SECONDS:
        raise ValueError("无效的仿真测点或情景")
    state = simulator_status(runtime)
    if not state["running"]:
        raise RuntimeError("模拟器未运行，请先启动整厂仿真")
    duration = SCENARIO_SECONDS[scenario]
    if scenario == "offline":
        # 至少跨过三轮采样，使较慢的仿真间隔也能在页面显示超时。
        duration = max(duration, state["interval"] * 4)
    command = {"boot_id": state["boot_id"], "scenario": scenario, "duration": duration,
               "requested_at": time()}
    write_json(runtime / f"scenario-{device}.json", command)
    return command


def active_scenario(runtime: Path, device: str, boot_id: str, now: float) -> str | None:
    command = read_json(runtime / f"scenario-{device}.json")
    if command.get("boot_id") == boot_id and now < command["requested_at"] + command["duration"]:
        return command["scenario"]
    return None
