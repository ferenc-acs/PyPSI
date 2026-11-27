"""Integration tests for the FastAPI REST endpoints and real-time WebSocket protocol."""

from __future__ import annotations

from fastapi.testclient import TestClient

from pypsi.web.app import create_app


def test_rest_endpoints_and_assets() -> None:
    app = create_app()
    with TestClient(app) as client:
        r_index = client.get("/")
        assert r_index.status_code == 200
        assert "PSI 4.9.1" in r_index.text

        r_cfg = client.get("/api/config")
        assert r_cfg.status_code == 200
        cfg = r_cfg.json()
        assert "InselIII" in cfg["realities"]
        assert len(cfg["face_geometry"]["points"]) if "points" in cfg["face_geometry"] else len(cfg["face_geometry"]["point_names"]) == 262

        # Sprite, EEG background, and Wave audio endpoints
        assert client.get("/assets/sprites/PsiNachRechts.png").status_code == 200
        assert client.get("/assets/eeg_bg.png").status_code == 200
        assert client.get("/assets/waves/Kiss.wav").status_code == 200

        # Reset to `Insel` reality
        r_reset = client.post(
            "/api/reset",
            json={"reality": "Insel", "personality": "Param", "seed": 7},
        )
        assert r_reset.status_code == 200
        assert r_reset.json()["state"]["reality"] == "Insel"

        # NetMon search & inspect
        r_search = client.get("/api/netmon/search?q=ShortTerm0")
        assert r_search.status_code == 200
        nodes = r_search.json()
        assert len(nodes) >= 1
        nid = nodes[0]["id"]

        r_node = client.get(f"/api/netmon/neuron/{nid}")
        assert r_node.status_code == 200
        assert r_node.json()["name"] == "ShortTerm0"


def test_websocket_stepping_fast_forward_and_valchange() -> None:
    app = create_app()
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            init_msg = ws.receive_json()
            assert init_msg["type"] == "init"
            assert init_msg["state"]["tick"] == 0

            ws.send_json({"cmd": "step"})
            tick1 = ws.receive_json()
            assert tick1["type"] == "tick"
            assert tick1["state"]["tick"] == 1

            ws.send_json({"cmd": "fast_forward", "ticks": 10})
            tick11 = ws.receive_json()
            assert tick11["state"]["tick"] == 11

            ws.send_json({"cmd": "set_param", "key": "weight_Hunger", "value": 1.75})
            upd = ws.receive_json()
            assert upd["state"]["motives"]["weights"]["Hunger"] == 1.75

        # Verify CSV export after stepping
        r_csv = client.get("/api/export/motive")
        assert r_csv.status_code == 200
        assert "Hunger" in r_csv.text
