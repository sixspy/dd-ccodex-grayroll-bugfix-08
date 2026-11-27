"""审计与变更历史写入。"""
from __future__ import annotations

import time

from fastapi import APIRouter, Header, HTTPException

from auth import current_user
from db import connect

router = APIRouter(prefix="/api/audit", tags=["audit"])


def write_audit(conn, actor: str, action: str, entity: str, entity_id: int | None, detail: str) -> None:
    conn.execute(
        "INSERT INTO audit_log(actor, action, entity, entity_id, detail, created_at) VALUES(?,?,?,?,?,?)",
        (actor, action, entity, entity_id, detail, time.time()),
    )


def write_history(conn, actor: str, action: str, detail: str, flag_id: int | None = None, env_id: int | None = None) -> None:
    conn.execute(
        "INSERT INTO change_history(flag_id, env_id, action, detail, actor, created_at) VALUES(?,?,?,?,?,?)",
        (flag_id, env_id, action, detail, actor, time.time()),
    )


def assert_remote_push_ledger(conn, flag_id: int, note: str, actor: str) -> None:
    """跨表账实联查：正式备注 / 变更历史 / 审计须同事务一致。

    任一表未落到本次实推，即视为账实不符，调用方回滚整笔事务。
    """
    fl = conn.execute("SELECT description FROM flags WHERE id=?", (flag_id,)).fetchone()
    if not fl or f"|push:{note}" not in (fl["description"] or ""):
        raise HTTPException(500, detail="远程推送账实不符：正式备注未落库")
    hist = conn.execute(
        "SELECT 1 FROM change_history WHERE flag_id=? AND action='remote_push' AND detail=? AND actor=?",
        (flag_id, f"note={note}", actor),
    ).fetchone()
    if not hist:
        raise HTTPException(500, detail="远程推送账实不符：变更历史未落库")
    aud = conn.execute(
        "SELECT 1 FROM audit_log WHERE entity='flag' AND entity_id=? AND action='remote_push' AND detail=? AND actor=?",
        (flag_id, f"note={note}", actor),
    ).fetchone()
    if not aud:
        raise HTTPException(500, detail="远程推送账实不符：审计未落库")


@router.get("")
def list_audit(authorization: str | None = Header(default=None), limit: int = 80):
    current_user(authorization)
    with connect() as conn:
        rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return {"items": [dict(r) for r in rows]}
