"""BUGFIX-08 红测甲：dry_run 演练后正式备注仍被改写。

只盯空桩服务 dry_run 分支：演练必须短路正式写，flags.description 零改。
"""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app import app


def _login(client, user="admin", password="admin123"):
    r = client.post("/api/login", json={"username": user, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _fresh_flag(client, headers, description: str) -> dict:
    key = f"gbf08.note.{uuid.uuid4().hex[:10]}"
    r = client.post(
        "/api/flags",
        headers=headers,
        json={"key": key, "title": "演练备注红测开关", "description": description, "owner": "writer"},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_dry_run_does_not_rewrite_official_note():
    with TestClient(app) as client:
        headers = _login(client)
        flag = _fresh_flag(client, headers, "note-official-baseline")
        fid = flag["id"]

        before = client.get(f"/api/flags/{fid}", headers=headers).json()["description"]
        r = client.post(
            f"/api/stubs/remote-push/run?dry_run=true&flag_id={fid}&note=rehearsal-red",
            headers=headers,
            json={},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        # 甲路径：演练正式区零增，拒写备注
        assert body["dry_run"] is True
        assert body["wrote_official"] is False

        after = client.get(f"/api/flags/{fid}", headers=headers).json()["description"]
        assert after == before, f"dry_run 改写了正式备注: {before!r} -> {after!r}"
        assert "rehearsal-red" not in after

        # 拒写备注：空桩备注同样不得落演练内容
        stub = client.get("/api/stubs/remote-push", headers=headers).json()["note"]
        assert "rehearsal-red" not in stub
