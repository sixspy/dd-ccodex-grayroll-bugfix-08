"""测试库隔离：每个会话用临时 SQLite，避免红测脏数据落正式库并保证可重复。"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def pytest_configure(config):
    import db

    tmp = Path(tempfile.mkdtemp(prefix="grayroll-test-"))
    db.DATA = tmp
    db.DB_PATH = tmp / "app.db"
    db.init_db()
