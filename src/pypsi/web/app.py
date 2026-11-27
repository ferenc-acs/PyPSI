"""FastAPI + WebSocket simulation backend for PyPSI."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ..engine.session import PsiSession
from ..reality.bitmaps import BitmapLibrary
from ..reality.loader import PsiAssets

STATIC_DIR = Path(__file__).resolve().parent / "static"


class ResetRequest(BaseModel):
    reality: str = "InselIII"
    personality: str = "Param"
    seed: int = 2


class SimulationManager:
    """Thread-safe / async-coordinated manager around the active `PsiSession`."""

    def __init__(self, psi_code_dir: str | Path | None = None) -> None:
        self.assets = PsiAssets(psi_code_dir)
        self.bitmaps = BitmapLibrary(self.assets.bitmaps_dir)
        self.session = PsiSession(
            assets=self.assets,
            bitmaps=self.bitmaps,
            reality_name="InselIII",
            personality_name="Param",
            seed=2,
        )
        self.lock = asyncio.Lock()
        self.clients: set[WebSocket] = set()
        self.playing: bool = False
        self.tps: float = 2.5  # simulation ticks per second
        self._runner_task: asyncio.Task[None] | None = None

    def ensure_runner(self) -> None:
        if self._runner_task is None or self._runner_task.done():
            self._runner_task = asyncio.create_task(self._run_loop())

    async def stop_runner(self) -> None:
        self.playing = False
        if self._runner_task and not self._runner_task.done():
            self._runner_task.cancel()
            try:
                await self._runner_task
            except asyncio.CancelledError:
                pass

    async def _run_loop(self) -> None:
        while True:
            if not self.playing:
                await asyncio.sleep(0.08)
                continue
            delay = 1.0 / max(0.2, min(40.0, self.tps))
            async with self.lock:
                if self.playing:
                    snap = self.session.step()
                    await self.broadcast({"type": "tick", "playing": self.playing, "tps": self.tps, "state": snap})
            await asyncio.sleep(delay)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self.clients):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    def init_payload(self) -> dict[str, Any]:
        return {
            "type": "init",
            "playing": self.playing,
            "tps": self.tps,
            "realities": self.assets.list_realities(),
            "personalities": self.assets.list_personalities(),
            "world_map": self.session.world_map_payload(),
            "face_geometry": self.session.face.static_geometry_payload(),
            "options": {
                "saccades": self.session.record_saccades,
                "eeg": self.session.eeg_enabled,
                "prob_speak": self.session.prob_speak,
            },
            "state": self.session.snapshot(),
        }


def create_app(psi_code_dir: str | Path | None = None) -> FastAPI:
    manager = SimulationManager(psi_code_dir)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        manager.ensure_runner()
        try:
            yield
        finally:
            await manager.stop_runner()

    app = FastAPI(
        title="PyPSI — Dörner PSI Simulation (Psi 4.9.1.200 Web Port)",
        version="0.2.0",
        lifespan=lifespan,
    )
    app.state.manager = manager

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/config")
    async def get_config() -> dict[str, Any]:
        async with manager.lock:
            return manager.init_payload()

    @app.post("/api/reset")
    async def reset_session(req: ResetRequest) -> dict[str, Any]:
        async with manager.lock:
            was_playing = manager.playing
            manager.playing = False
            try:
                manager.session = PsiSession(
                    assets=manager.assets,
                    bitmaps=manager.bitmaps,
                    reality_name=req.reality,
                    personality_name=req.personality,
                    seed=req.seed,
                )
            except FileNotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            manager.playing = False
            payload = manager.init_payload()
            await manager.broadcast(payload)
            return payload

    @app.get("/api/netmon/neuron/{nid}")
    async def inspect_neuron(nid: int) -> dict[str, Any]:
        async with manager.lock:
            info = manager.session.graph.inspect_neuron(nid)
            if info is None:
                raise HTTPException(status_code=404, detail=f"Neuron {nid} not found")
            return info

    @app.get("/api/netmon/search")
    async def search_neurons(
        q: str = Query(default=""),
        limit: int = Query(default=40, ge=1, le=200),
    ) -> list[dict[str, Any]]:
        async with manager.lock:
            rows = manager.session.graph.search_neurons(q, limit)
            return [
                {"id": r[0], "name": r[1], "label": r[2], "category": r[3]}
                for r in rows
            ]

    @app.get("/api/export/{kind}")
    async def export_data(kind: str) -> PlainTextResponse:
        async with manager.lock:
            if kind in ("motive", "emotionen", "modulationen"):
                csv_text = manager.session.export_csv(kind)
                return PlainTextResponse(
                    csv_text,
                    media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{kind}.csv"'},
                )
            if kind == "protokoll":
                lines = [
                    f"[{row['tick']:04d} | age={row['age']}] {row['de']}"
                    for row in manager.session.memo_log
                ]
                return PlainTextResponse(
                    "\n".join(lines) + "\n",
                    headers={"Content-Disposition": 'attachment; filename="protokoll.txt"'},
                )
            raise HTTPException(status_code=404, detail=f"Unknown export kind: {kind}")

    @app.get("/assets/sprites/{name}.png")
    async def get_sprite_png(name: str) -> Response:
        sp = manager.bitmaps.get_sprite(name)
        return Response(content=sp.png_bytes, media_type="image/png")

    @app.get("/assets/eeg_bg.png")
    async def get_eeg_bg() -> Response:
        raw = manager.bitmaps.get_raw_png("EEGBitMap")
        if raw is None:
            raise HTTPException(status_code=404, detail="EEGBitMap.bmp not found")
        return Response(content=raw, media_type="image/png")

    @app.get("/assets/waves/{name}.wav")
    async def get_wave_audio(name: str) -> FileResponse:
        wf = manager.assets.resolve_wave(name)
        if wf is None:
            raise HTTPException(status_code=404, detail=f"Wave '{name}' not found")
        return FileResponse(wf, media_type="audio/wav")

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        await ws.accept()
        manager.clients.add(ws)
        manager.ensure_runner()
        try:
            async with manager.lock:
                await ws.send_json(manager.init_payload())

            while True:
                msg = await ws.receive_json()
                cmd = msg.get("cmd", "")

                async with manager.lock:
                    if cmd == "play":
                        manager.playing = True
                        await manager.broadcast(
                            {"type": "status", "playing": manager.playing, "tps": manager.tps}
                        )
                    elif cmd == "pause":
                        manager.playing = False
                        await manager.broadcast(
                            {"type": "status", "playing": manager.playing, "tps": manager.tps}
                        )
                    elif cmd == "toggle_play":
                        manager.playing = not manager.playing
                        await manager.broadcast(
                            {"type": "status", "playing": manager.playing, "tps": manager.tps}
                        )
                    elif cmd == "step":
                        manager.playing = False
                        snap = manager.session.step()
                        await manager.broadcast(
                            {"type": "tick", "playing": False, "tps": manager.tps, "state": snap}
                        )
                    elif cmd == "fast_forward":
                        was_playing = manager.playing
                        manager.playing = False
                        ticks = int(msg.get("ticks", 25))
                        snap = manager.session.fast_forward(ticks)
                        manager.playing = was_playing
                        await manager.broadcast(
                            {
                                "type": "tick",
                                "playing": manager.playing,
                                "tps": manager.tps,
                                "state": snap,
                            }
                        )
                    elif cmd == "set_speed":
                        manager.tps = max(0.2, min(40.0, float(msg.get("tps", 2.5))))
                        await manager.broadcast(
                            {"type": "status", "playing": manager.playing, "tps": manager.tps}
                        )
                    elif cmd == "set_options":
                        if "saccades" in msg:
                            manager.session.record_saccades = bool(msg["saccades"])
                        if "eeg" in msg:
                            manager.session.eeg_enabled = bool(msg["eeg"])
                            manager.session.graph.set_eeg_enabled(manager.session.eeg_enabled)
                        if "prob_speak" in msg:
                            manager.session.prob_speak = max(0.0, min(1.0, float(msg["prob_speak"])))
                    elif cmd == "set_param":
                        key = str(msg.get("key", ""))
                        val = float(msg.get("value", 0.0))
                        manager.session.update_live_parameter(key, val)
                        await manager.broadcast(
                            {
                                "type": "tick",
                                "playing": manager.playing,
                                "tps": manager.tps,
                                "state": manager.session.snapshot(),
                            }
                        )
                    elif cmd == "manual_move":
                        target = str(msg.get("target", ""))
                        ev = manager.session.world.move_to_situation_name(target)
                        if ev.success:
                            manager.session.new_oriented = False
                            manager.session.objekt_schema = None
                            snap = manager.session.step()
                            await manager.broadcast(
                                {
                                    "type": "tick",
                                    "playing": manager.playing,
                                    "tps": manager.tps,
                                    "state": snap,
                                }
                            )
                    elif cmd == "manual_move_dir":
                        direction = str(msg.get("direction", "N"))
                        loco_id = manager.session.graph.find_by_name(f"l{direction.upper()}")
                        if loco_id is not None:
                            manager.session.singular_locomot(loco_id)
                            await manager.broadcast(
                                {
                                    "type": "tick",
                                    "playing": manager.playing,
                                    "tps": manager.tps,
                                    "state": manager.session.snapshot(),
                                }
                            )
                    elif cmd == "manual_aggress":
                        if manager.session.world.is_near:
                            manager.session.regress()
                        else:
                            x = int(msg.get("x", 80))
                            y = int(msg.get("y", 80))
                            manager.session.world.aggression(x, y)
                            manager.session.objekt_schema = manager.session._perceive_zoomed_object(
                                "ManualAggress"
                            )
                        await manager.broadcast(
                            {
                                "type": "tick",
                                "playing": manager.playing,
                                "tps": manager.tps,
                                "state": manager.session.snapshot(),
                            }
                        )
        except WebSocketDisconnect:
            pass
        finally:
            manager.clients.discard(ws)

    return app


app = create_app()
