"""WebSocket autoplay: paced stepping with backpressure and clean cancellation."""

from __future__ import annotations

import asyncio
import math
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from backend.api.converters import step_response_out
from backend.engine.registry import SessionEntry, SessionRegistry

router = APIRouter()

FRAME_INTERVAL_S = 1.0 / 30.0
MAX_BARS_PER_STEP = 5_000
MAX_VIEW_BUCKETS_PER_STEP = 500

SendCallback = Callable[[dict[str, Any]], Awaitable[None]]


@router.websocket("/ws/sessions/{session_id}")
async def replay_socket(websocket: WebSocket, session_id: str) -> None:
    registry: SessionRegistry = websocket.app.state.registry
    try:
        entry = registry.entry(session_id)
    except KeyError:
        await websocket.close(code=4404)
        return
    await websocket.accept()
    control: dict[str, Any] = {"playing": False, "bars_per_sec": 10.0, "unit": "base"}
    send_lock = asyncio.Lock()

    async def send(payload: dict[str, Any]) -> None:
        async with send_lock:
            await websocket.send_json(payload)

    reader_task = asyncio.create_task(_reader(websocket, control, send))
    player_task = asyncio.create_task(_player(entry, control, send))
    try:
        await asyncio.wait(
            {reader_task, player_task}, return_when=asyncio.FIRST_COMPLETED
        )
    finally:
        reader_task.cancel()
        player_task.cancel()
        await asyncio.gather(reader_task, player_task, return_exceptions=True)


async def _reader(
    websocket: WebSocket, control: dict[str, Any], send: SendCallback
) -> None:
    while True:
        try:
            message = await websocket.receive_json()
        except WebSocketDisconnect:
            return
        except ValueError:
            await send({"type": "error", "detail": "invalid JSON message"})
            continue
        if not isinstance(message, dict):
            await send({"type": "error", "detail": "message must be an object"})
            continue
        await _handle_control(message, control, send)


async def _handle_control(
    message: dict[str, Any], control: dict[str, Any], send: SendCallback
) -> None:
    action = message.get("action")
    if action == "play":
        unit = message.get("unit", "base")
        if unit not in ("base", "view"):
            await send({"type": "error", "detail": "unit must be 'base' or 'view'"})
            return
        speed = _positive_float(message.get("bars_per_sec", control["bars_per_sec"]))
        if speed is None:
            await send({"type": "error", "detail": "bars_per_sec must be positive"})
            return
        control["unit"] = unit
        control["bars_per_sec"] = speed
        control["playing"] = True
    elif action == "pause":
        control["playing"] = False
        await send({"type": "paused"})
    elif action == "set_speed":
        speed = _positive_float(message.get("bars_per_sec"))
        if speed is None:
            await send({"type": "error", "detail": "bars_per_sec must be positive"})
            return
        control["bars_per_sec"] = speed
    else:
        await send({"type": "error", "detail": f"unknown action: {action!r}"})


async def _player(
    entry: SessionEntry, control: dict[str, Any], send: SendCallback
) -> None:
    loop = asyncio.get_running_loop()
    debt = 0.0
    last = loop.time()
    while True:
        await asyncio.sleep(FRAME_INTERVAL_S)
        now = loop.time()
        elapsed = now - last
        last = now
        if not control["playing"]:
            debt = 0.0
            continue
        debt += float(control["bars_per_sec"]) * elapsed
        batch = int(debt)
        if batch <= 0:
            continue
        debt -= batch
        unit = str(control["unit"])
        cap = MAX_BARS_PER_STEP if unit == "base" else MAX_VIEW_BUCKETS_PER_STEP
        batch = min(batch, cap)
        try:
            async with entry.lock:
                result = await run_in_threadpool(entry.session.step, batch, unit)
        except Exception as exc:  # surface engine failures to the client
            control["playing"] = False
            await send({"type": "error", "detail": str(exc)})
            continue
        payload = step_response_out(result).model_dump(mode="json")
        await send({"type": "step", **payload})
        if result.finished:
            control["playing"] = False
            await send({"type": "finished"})


def _positive_float(value: object) -> float | None:
    try:
        parsed = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed) or parsed <= 0:
        return None
    return parsed
