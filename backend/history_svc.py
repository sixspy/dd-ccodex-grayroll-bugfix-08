"""变更历史。"""
from __future__ import annotations

import time

from fastapi import APIRouter, Header

from auth import current_user
from db import connect
from flags_svc import remote_push_mutex_key, remote_push_seal_key

router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("")
def list_history(authorization: str | None = Header(default=None), limit: int = 100):
    current_user(authorization)
    with connect() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT h.*, f.key AS flag_key, e.code AS env_code
                FROM change_history h
                LEFT JOIN flags f ON f.id=h.flag_id
                LEFT JOIN environments e ON e.id=h.env_id
                ORDER BY h.id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        ]
    return {"items": rows}


@router.get("/remote-push")
def list_remote_push_history(
    authorization: str | None = Header(default=None), flag_id: int | None = None, limit: int = 40
):
    """远程推送留痕：正式写历史、当日封盘、互斥争用一屏可查。"""
    current_user(authorization)
    now = time.time()
    with connect() as conn:
        params: tuple = ()
        where = "WHERE h.action='remote_push'"
        if flag_id:
            where += " AND h.flag_id=?"
            params = (flag_id,)
        items = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT h.*, f.key AS flag_key, f.description AS official_note
                FROM change_history h
                LEFT JOIN flags f ON f.id=h.flag_id
                {where}
                ORDER BY h.id DESC
                LIMIT ?
                """,
                (*params, limit),
            ).fetchall()
        ]
        flag_ids = [r["flag_id"] for r in items if r["flag_id"]]
        seals = []
        if flag_ids:
            for fid in sorted(set(flag_ids)):
                row = conn.execute(
                    "SELECT * FROM row_locks WHERE lock_key=? AND expires_at > ?",
                    (remote_push_seal_key(fid), now),
                ).fetchone()
                seals.append({"flag_id": fid, "sealed": bool(row)})
        contention = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM contention_marks WHERE lock_key LIKE 'remote-push-rehearsal:%' "
                "ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        ]
    return {"items": items, "seals": seals, "contention": contention}


@router.get("/remote-push/state/{flag_id}")
def remote_push_state(flag_id: int, authorization: str | None = Header(default=None)):
    current_user(authorization)
    now = time.time()
    with connect() as conn:
        seal = conn.execute(
            "SELECT * FROM row_locks WHERE lock_key=? AND expires_at > ?",
            (remote_push_seal_key(flag_id), now),
        ).fetchone()
        mutex = conn.execute(
            "SELECT * FROM row_locks WHERE lock_key=? AND expires_at > ?",
            (remote_push_mutex_key(flag_id), now),
        ).fetchone()
        last = conn.execute(
            "SELECT * FROM change_history WHERE flag_id=? AND action='remote_push' ORDER BY id DESC LIMIT 1",
            (flag_id,),
        ).fetchone()
        losses = conn.execute(
            "SELECT COUNT(*) c FROM contention_marks WHERE lock_key=?",
            (remote_push_mutex_key(flag_id),),
        ).fetchone()["c"]
    return {
        "flag_id": flag_id,
        "sealed": bool(seal),
        "sealed_until": seal["expires_at"] if seal else None,
        "mutex_holder": mutex["holder"] if mutex else None,
        "last_push": dict(last) if last else None,
        "contention_count": losses,
    }
