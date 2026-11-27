"""功能开关登记。"""
from __future__ import annotations

import time

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from audit_svc import assert_remote_push_ledger, write_audit, write_history
from auth import current_user, require_writer
from db import connect
from locks import release
from models import FLAG_STATUS_LABEL
from validators import require_flag_key, require_str

router = APIRouter(prefix="/api/flags", tags=["flags"])

# 远程推送互斥锁的存活窗口（仅覆盖一次请求，不跨日）。
REMOTE_PUSH_MUTEX_TTL = 20.0


def _day_stamp() -> str:
    return time.strftime("%Y-%m-%d")


def _next_midnight() -> float:
    lt = time.localtime()
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 1, 0, 0, 0, 0, 0, -1))


def remote_push_mutex_key(flag_id: int) -> str:
    """「远程推送演练互斥」锁键：同一开关同一天只有一路能进入写路径。"""
    return f"remote-push-rehearsal:{flag_id}:{_day_stamp()}"


def remote_push_seal_key(flag_id: int) -> str:
    """当日封盘键：实推成功后封盘，当日再写一律拒。"""
    return f"remote-push-seal:{flag_id}:{_day_stamp()}"


def acquire_remote_push_mutex(conn, flag_id: int, holder: str) -> str:
    """原子占用「远程推送演练互斥」。

    争用（取舍）：用单条 UPSERT ... WHERE 判断是否过期，避免 SELECT 后再
    INSERT 造成的双双成功。败方只落 contention_marks 痕迹并 409，不触正式区。
    """
    key = remote_push_mutex_key(flag_id)
    now = time.time()
    cur = conn.execute(
        "INSERT INTO row_locks(lock_key, holder, expires_at) VALUES(?,?,?) "
        "ON CONFLICT(lock_key) DO UPDATE SET holder=excluded.holder, expires_at=excluded.expires_at "
        "WHERE row_locks.expires_at <= ?",
        (key, holder, now + REMOTE_PUSH_MUTEX_TTL, now),
    )
    if cur.rowcount == 0:
        row = conn.execute("SELECT holder FROM row_locks WHERE lock_key=?", (key,)).fetchone()
        conn.execute(
            "INSERT INTO contention_marks(lock_key, loser, winner, created_at) VALUES(?,?,?,?)",
            (key, holder, row["holder"] if row else "unknown", now),
        )
        conn.commit()
        raise HTTPException(409, detail="远程推送演练互斥：并发争用，败方不写正式区")
    conn.commit()
    return key


def assert_remote_push_day_open(conn, flag_id: int) -> None:
    """当日封盘后拒写：仅约束实推写路径，演练（零写）不受影响。"""
    row = conn.execute(
        "SELECT 1 FROM row_locks WHERE lock_key=? AND expires_at > ?",
        (remote_push_seal_key(flag_id), time.time()),
    ).fetchone()
    if row:
        raise HTTPException(409, detail="当日远程推送已封盘，拒写正式备注")


def _seal_remote_push_day(conn, flag_id: int, holder: str) -> None:
    conn.execute(
        "INSERT INTO row_locks(lock_key, holder, expires_at) VALUES(?,?,?) "
        "ON CONFLICT(lock_key) DO UPDATE SET holder=excluded.holder, expires_at=excluded.expires_at",
        (remote_push_seal_key(flag_id), holder, _next_midnight()),
    )


def _load_push_target(conn, flag_id: int):
    fl = conn.execute("SELECT * FROM flags WHERE id=?", (flag_id,)).fetchone()
    if not fl:
        raise HTTPException(404, detail="开关不存在")
    if fl["status"] == "archived":
        raise HTTPException(400, detail="已归档开关不可远程推送")
    return fl


def preview_remote_push(conn, *, flag_id: int, actor: str) -> dict:
    """甲：演练只持互斥锁读正式备注，正式区零增、拒写备注。"""
    key = acquire_remote_push_mutex(conn, flag_id, actor)
    try:
        fl = _load_push_target(conn, flag_id)
        return {
            "ok": True,
            "dry_run": True,
            "wrote_official": False,
            "path": "official_untouched",
            "note": fl["description"] or "",
            "lock_key": key,
        }
    finally:
        release(conn, key, actor)
        conn.commit()


def apply_remote_push_note(conn, *, flag_id: int, note: str, actor: str) -> dict:
    """甲：仅实推写正式备注。

    正式备注 / 变更历史 / 审计三处同一事务落库，并在提交前跨表联查账实；
    任一处不一致即回滚并释放互斥。成功后同事务写入当日封盘。
    """
    key = acquire_remote_push_mutex(conn, flag_id, actor)
    try:
        assert_remote_push_day_open(conn, flag_id)
        fl = _load_push_target(conn, flag_id)
        try:
            current = fl["description"] or ""
            official_note = f"{current}|push:{note}"
            conn.execute("UPDATE flags SET description=? WHERE id=?", (official_note, flag_id))
            write_history(conn, actor, "remote_push", f"note={note}", flag_id=flag_id)
            write_audit(conn, actor, "remote_push", "flag", flag_id, f"note={note}")
            assert_remote_push_ledger(conn, flag_id, note, actor)
            _seal_remote_push_day(conn, flag_id, actor)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return {
            "ok": True,
            "dry_run": False,
            "wrote_official": True,
            "path": "official_write",
            "note": note,
            "official_note": official_note,
            "lock_key": key,
        }
    finally:
        release(conn, key, actor)
        conn.commit()


class FlagIn(BaseModel):
    key: str
    title: str
    description: str = ""
    owner: str = "writer"


@router.get("")
def list_flags(authorization: str | None = Header(default=None)):
    current_user(authorization)
    with connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM flags ORDER BY id").fetchall()]
    for r in rows:
        r["status_label"] = FLAG_STATUS_LABEL.get(r["status"], r["status"])
    return {"items": rows}


@router.get("/{flag_id}")
def get_flag(flag_id: int, authorization: str | None = Header(default=None)):
    current_user(authorization)
    with connect() as conn:
        row = conn.execute("SELECT * FROM flags WHERE id=?", (flag_id,)).fetchone()
    if not row:
        raise HTTPException(404, detail="开关不存在")
    d = dict(row)
    d["status_label"] = FLAG_STATUS_LABEL.get(d["status"], d["status"])
    return d


@router.post("")
def create_flag(body: FlagIn, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    require_writer(user)
    key = require_flag_key(body.key)
    title = require_str(body.title, "标题", 2)
    desc = (body.description or "").strip()
    owner = require_str(body.owner or user["username"], "负责人", 2)
    with connect() as conn:
        if conn.execute("SELECT 1 FROM flags WHERE key=?", (key,)).fetchone():
            raise HTTPException(400, detail="开关键已存在")
        now = time.time()
        cur = conn.execute(
            "INSERT INTO flags(key, title, description, owner, status, created_at) VALUES(?,?,?,?,?,?)",
            (key, title, desc, owner, "draft", now),
        )
        fid = cur.lastrowid
        write_audit(conn, user["username"], "create_flag", "flag", fid, key)
        write_history(conn, user["username"], "create_flag", f"登记开关 {key}", flag_id=fid)
        conn.commit()
    return {"id": fid, "key": key, "status": "draft"}


@router.post("/{flag_id}/archive")
def archive_flag(flag_id: int, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    require_writer(user)
    with connect() as conn:
        row = conn.execute("SELECT * FROM flags WHERE id=?", (flag_id,)).fetchone()
        if not row:
            raise HTTPException(404, detail="开关不存在")
        if row["status"] == "archived":
            raise HTTPException(400, detail="已归档")
        conn.execute("UPDATE flags SET status='archived' WHERE id=?", (flag_id,))
        write_history(conn, user["username"], "archive", f"归档 {row['key']}", flag_id=flag_id)
        write_audit(conn, user["username"], "archive", "flag", flag_id, row["key"])
        conn.commit()
    return {"id": flag_id, "status": "archived"}
