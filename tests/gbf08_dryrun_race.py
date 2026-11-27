"""BUGFIX-08 红测争用：两路「远程推送演练互斥」无锁双成。

双会话并发写备注，同一 flag 的锁必须只放一方；败方零正式改，只留争用痕。
"""
from __future__ import annotations

import threading
import time
import uuid

from fastapi.testclient import TestClient

import flags_svc
from app import app


def _login(client, user="admin", password="admin123"):
    r = client.post("/api/login", json={"username": user, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _marks_for(client, headers, flag_id: int) -> int:
    """争用留痕：按「远程推送演练互斥」锁键族统计。"""
    items = client.get("/api/locks/contention?limit=200", headers=headers).json()["items"]
    return sum(
        1 for it in items if it["lock_key"].startswith("remote-push-rehearsal:") and f":{flag_id}:" in it["lock_key"]
    )


def duel_dry_run_write_note(client, h1, h2, fid: int) -> list[tuple[int, dict | None]]:
    """并发双请求 duel_dry_run_write_note：两路同时实推同一开关。

    返回两路 (状态码, 响应体)；调用方断言只放一方、败方零正式改。
    """
    results: list[tuple[int, dict | None]] = []
    barrier = threading.Barrier(2)

    def worker(headers, note):
        barrier.wait()
        resp = client.post(
            f"/api/stubs/remote-push/run?dry_run=false&flag_id={fid}&note={note}",
            headers=headers,
            json={},
        )
        try:
            payload = resp.json()
        except Exception:
            payload = None
        results.append((resp.status_code, payload))

    t1 = threading.Thread(target=worker, args=(h1, "race-a"))
    t2 = threading.Thread(target=worker, args=(h2, "race-b"))
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)
    return results


def test_duel_dry_run_write_note(monkeypatch):
    with TestClient(app) as client:
        h1 = _login(client, "admin", "admin123")
        h2 = _login(client, "writer", "writer123")  # 第二会话：独立 token、独立身份
        key = f"gbf08.race.{uuid.uuid4().hex[:10]}"
        r = client.post(
            "/api/flags",
            headers=h1,
            json={"key": key, "title": "演练争用红测开关", "description": "race-official-baseline", "owner": "writer"},
        )
        assert r.status_code == 200, r.text
        fid = r.json()["id"]
        before = client.get(f"/api/flags/{fid}", headers=h1).json()["description"]
        marks_before = _marks_for(client, h1, fid)

        # 让胜方在持有互斥锁后、尚未开启写事务前停顿，制造真实重叠窗口：
        # 败方此刻抢占同一锁键应被 409 挡住，只落争用痕，不触正式区。
        orig_target = flags_svc._load_push_target

        def slow_target(conn, flag_id):
            time.sleep(0.4)
            return orig_target(conn, flag_id)

        monkeypatch.setattr(flags_svc, "_load_push_target", slow_target)

        results = duel_dry_run_write_note(client, h1, h2, fid)
        assert len(results) == 2

        codes = sorted(code for code, _ in results)
        assert codes == [200, 409], f"双路未互斥，实际状态: {codes} / {results}"

        winner = next(payload for code, payload in results if code == 200 and payload)
        assert winner["wrote_official"] is True
        winner_note = winner["note"]

        after = client.get(f"/api/flags/{fid}", headers=h1).json()["description"]
        assert after.count("|push:") == before.count("|push:") + 1
        assert f"|push:{winner_note}" in after
        # 败方零正式改
        loser_note = "race-b" if winner_note == "race-a" else "race-a"
        assert f"|push:{loser_note}" not in after

        # 败方只留痕：争用痕按 flag 锁键落一条
        assert _marks_for(client, h1, fid) == marks_before + 1

        # 当日封盘：胜方已封盘，同日再实推一律拒写
        again = client.post(
            f"/api/stubs/remote-push/run?dry_run=false&flag_id={fid}&note=race-c",
            headers=h1,
            json={},
        )
        assert again.status_code == 409, again.text
        final_note = client.get(f"/api/flags/{fid}", headers=h1).json()["description"]
        assert final_note == after
        assert "|push:race-c" not in final_note
