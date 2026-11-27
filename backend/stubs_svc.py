"""远程推送空桩：演练零正式写，实推才写，双路互斥。

正确性口径取甲：dry_run 正式区零增、拒写备注；仅实推同事务写正式备注 +
变更历史 + 审计（跨表账实联查），成功当日封盘。不引入影子备注草案第三路。
"""
from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException

from auth import current_user, require_writer
from db import connect
from flags_svc import apply_remote_push_note, preview_remote_push
from validators import require_int, require_str

router = APIRouter(prefix="/api/stubs", tags=["stubs"])


@router.get("/remote-push")
def remote_push_status(authorization: str | None = Header(default=None)):
    current_user(authorization)
    return {
        "stub": "remote_push",
        "ready": True,
        "note": "远程配置推送已接通：演练零正式写，仅实推写正式备注并当日封盘",
    }


@router.post("/remote-push/run")
def remote_push_run(
    authorization: str | None = Header(default=None),
    dry_run: bool = True,
    flag_id: int = 1,
    note: str = "dry",
):
    """远程配置推送。

    dry_run=true：只读正式备注预览，正式区零增、拒写备注。
    dry_run=false：实推，同事务写正式备注并记账，当日封盘后拒写。
    """
    user = current_user(authorization)
    require_writer(user)
    fid = require_int(flag_id, "开关", 1)
    if dry_run:
        with connect() as conn:
            return preview_remote_push(conn, flag_id=fid, actor=user["username"])
    label = require_str(note, "推送备注", 1)
    with connect() as conn:
        return apply_remote_push_note(conn, flag_id=fid, note=label, actor=user["username"])


@router.get("/experiment-bridge")
def experiment_status(authorization: str | None = Header(default=None)):
    current_user(authorization)
    with connect() as conn:
        row = conn.execute("SELECT * FROM experiment_bridge_stub WHERE id=1").fetchone()
    return {"stub": "experiment_bridge", "ready": False, "note": dict(row)["note"] if row else "未初始化"}


@router.post("/experiment-bridge/link")
def experiment_link(authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    require_writer(user)
    raise HTTPException(501, detail="实验平台桥接空桩未接通")
