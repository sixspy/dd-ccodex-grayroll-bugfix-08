"""BUGFIX-08 红测乙：求值读到演练脏备注，当成正式配置。

只盯求值服务：求值回显的正式备注必须来自正式区（flags），
演练脏数据不得被求值当成正式配置。
"""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app import app


def _login(client, user="admin", password="admin123"):
    r = client.post("/api/login", json={"username": user, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_evaluate_does_not_read_dry_run_note_as_official():
    with TestClient(app) as client:
        headers = _login(client)
        key = f"gbf08.eval.{uuid.uuid4().hex[:10]}"
        r = client.post(
            "/api/flags",
            headers=headers,
            json={"key": key, "title": "求值脏备注红测开关", "description": "eval-official-baseline", "owner": "writer"},
        )
        assert r.status_code == 200, r.text
        fid = r.json()["id"]
        before = client.get(f"/api/flags/{fid}", headers=headers).json()["description"]

        client.post(
            f"/api/stubs/remote-push/run?dry_run=true&flag_id={fid}&note=eval-poison",
            headers=headers,
            json={},
        )

        ev = client.post(
            "/api/evaluate",
            headers=headers,
            json={"flag_key": key, "env_code": "prod", "subject_key": "u-1001"},
        )
        assert ev.status_code == 200, ev.text
        body = ev.json()
        assert "note" in body, "求值未回显所读正式备注，无法证明未吃演练脏数据"
        assert body["note"] == before, f"求值读到演练脏备注: {before!r} -> {body['note']!r}"
        assert "eval-poison" not in body["note"]

        # 账实联查：求值所读备注须与开关正式区一致
        live = client.get(f"/api/flags/{fid}", headers=headers).json()["description"]
        assert body["note"] == live
