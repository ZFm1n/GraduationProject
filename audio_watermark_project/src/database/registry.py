"""本地版权登记。每次操作独立开启事务，重复编号由 SQLite 原子拒绝。"""
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from src.watermark.copyright_id import copyright_id_to_code


class DuplicateRegistration(ValueError):
    """编号已存在，登记内容未被覆盖。"""


def canonical_id(value):
    return f"MUSIC{copyright_id_to_code(value):03d}"


class Registry:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS works (
                copyright_id TEXT NOT NULL PRIMARY KEY,
                title TEXT NOT NULL, holder TEXT NOT NULL, source_name TEXT NOT NULL,
                algorithm TEXT NOT NULL, notes TEXT NOT NULL,
                registered_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.row_factory = sqlite3.Row
            yield conn

    def register(self, copyright_id, title, holder, source_name, algorithm, notes=""):
        identifier = canonical_id(copyright_id)
        fields = [value.strip() for value in (title, holder, source_name, algorithm)]
        if not all(fields):
            raise ValueError("作品名、登记持有人、源文件名和算法版本均为必填项")
        with self.connection() as conn:
            inserted = conn.execute("""INSERT INTO works
                (copyright_id,title,holder,source_name,algorithm,notes)
                VALUES (?,?,?,?,?,?) ON CONFLICT(copyright_id) DO NOTHING""",
                (identifier, *fields, notes))
            if inserted.rowcount == 0:
                raise DuplicateRegistration(f"{identifier} 已登记")
            return dict(conn.execute("SELECT * FROM works WHERE copyright_id=?",
                                     (identifier,)).fetchone())

    def lookup(self, copyright_id):
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM works WHERE copyright_id=?",
                               (canonical_id(copyright_id),)).fetchone()
            return dict(row) if row is not None else None

    def list_works(self):
        with self.connection() as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM works ORDER BY copyright_id")]
