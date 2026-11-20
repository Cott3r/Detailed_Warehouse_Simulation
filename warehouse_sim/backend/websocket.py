"""FastAPI WebSocket endpoint and throttled broadcaster for Digital Twin simulation."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status

from warehouse_sim.backend.runtime import ClientSession, ProfileRunner, RunnerRegistry
from warehouse_sim.backend.schemas import WSClientCommand

logger = logging.getLogger(__name__)

ws_router = APIRouter()


@ws_router.websocket("/ws/simulation/{profile_id}")
async def websocket_simulation_endpoint(
    websocket: WebSocket,
    profile_id: str,
    state_id: Optional[UUID] = None,
) -> None:
    """Bi-directional WebSocket connection for throttled state streaming and client commands."""
    registry: Optional[RunnerRegistry] = getattr(websocket.app.state, "registry", None)
    if registry is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    runner: Optional[ProfileRunner] = registry.get_runner(profile_id)
    if runner is None or runner.manager._active_state_id is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()

    session = ClientSession(ws=websocket, mode="LIVE")
    runner.add_session(session)

    try:
        # Immediately transmit current snapshot frame upon connection
        snapshot = runner.manager._cached_snapshot
        if snapshot is None:
            snapshot = await asyncio.to_thread(runner.manager.get_snapshot, mode="LIVE")
        runner.last_broadcast_state_id = snapshot.state_id
        runner.last_broadcast_sim_time = snapshot.sim_time
        runner.last_broadcast_status = snapshot.run_status
        runner.last_broadcast_speed = snapshot.speed_multiplier
        await websocket.send_text(snapshot.model_dump_json())

        while True:
            data = await websocket.receive_text()
            try:
                cmd_dict = json.loads(data)
                cmd = WSClientCommand.model_validate(cmd_dict)
            except Exception as exc:
                await websocket.send_text(
                    json.dumps({"type": "error", "message": f"Invalid command payload: {exc}"})
                )
                continue

            if cmd.action in ("set_speed", "pause", "resume", "start", "step"):
                session.mode = "LIVE"
                session.replay_sim_time = None
                try:
                    updated_snapshot = await runner.execute_control(
                        action=cmd.action,
                        speed=cmd.speed,
                        step_seconds=cmd.step_seconds,
                    )
                    await runner.broadcast_snapshot(updated_snapshot)
                except Exception as exc:
                    await websocket.send_text(
                        json.dumps({"type": "error", "message": f"Control error: {exc}"})
                    )

            elif cmd.action == "live":
                session.mode = "LIVE"
                session.replay_sim_time = None
                try:
                    live_snapshot = await asyncio.to_thread(runner.manager.get_snapshot, mode="LIVE")
                    await websocket.send_text(live_snapshot.model_dump_json())
                except Exception as exc:
                    await websocket.send_text(
                        json.dumps({"type": "error", "message": f"Live error: {exc}"})
                    )

            elif cmd.action == "scrub":
                if cmd.sim_time is None:
                    await websocket.send_text(
                        json.dumps({"type": "error", "message": "sim_time is required for scrub action."})
                    )
                    continue

                session.mode = "REPLAY"
                session.replay_sim_time = cmd.sim_time
                try:
                    scrub_snapshot = await asyncio.to_thread(
                        runner.manager.get_snapshot, sim_time=cmd.sim_time, mode="REPLAY"
                    )
                    await websocket.send_text(scrub_snapshot.model_dump_json())
                except Exception as exc:
                    await websocket.send_text(
                        json.dumps({"type": "error", "message": f"Scrub error: {exc}"})
                    )

    except WebSocketDisconnect:
        logger.debug("WebSocket client disconnected normally: %s", profile_id)
    except Exception as exc:
        logger.warning("WebSocket client encountered exception: %s", exc)
    finally:
        runner.remove_session(websocket)


__all__ = ["ws_router", "ClientSession"]
