from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import sqlite3
from time import monotonic, sleep

from .config import db_path
from .search.index import annotate_all, rebuild

MIGRATIONS = Path(__file__).with_name("migrations")
LOCK_TIMEOUT = 15


def enable_wal(conn: sqlite3.Connection) -> None:
    # SQLite can return BUSY immediately when competing connections first change journal mode.
    deadline = monotonic() + LOCK_TIMEOUT
    delay = 0.005
    while True:
        try:
            conn.execute("PRAGMA journal_mode = WAL").fetchone()
            return
        except sqlite3.OperationalError as error:
            code = error.sqlite_errorcode & 0xFF
            if code not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or monotonic() >= deadline:
                raise
            sleep(delay)
            delay = min(delay * 2, 0.05)


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    target = db_path() if path is None else path
    if str(target) != ":memory:":
        target = Path(target).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, isolation_level=None, timeout=LOCK_TIMEOUT, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        enable_wal(conn)
        return conn
    except BaseException:
        conn.close()
        raise


@contextmanager
def atomic(conn: sqlite3.Connection, *, write: bool = True) -> Iterator[None]:
    if conn.in_transaction:
        raise RuntimeError("The caller already owns a database transaction")
    conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        yield
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def migrate(conn: sqlite3.Connection) -> None:
    paths = sorted(MIGRATIONS.glob("*.sql"))
    latest = int(paths[-1].name.split("_", 1)[0])
    if conn.execute("PRAGMA user_version").fetchone()[0] == latest:
        return
    with atomic(conn):
        current = conn.execute("PRAGMA user_version").fetchone()[0]
        if current > latest:
            raise RuntimeError("This database requires a newer version of Bayāz")
        for path in paths:
            version = int(path.name.split("_", 1)[0])
            if version <= current:
                continue
            statement = ""
            for line in path.read_text(encoding="utf-8").splitlines(keepends=True):
                statement += line
                if sqlite3.complete_statement(statement):
                    conn.execute(statement)
                    statement = ""
            if statement.strip():
                raise RuntimeError(f"Incomplete SQL statement in {path.name}")
            conn.execute(f"PRAGMA user_version = {version}")
        if current < 7 <= latest:
            # Devanagari headwords now produce inline spans as well as Roman and Urdu ones.
            annotate_all(conn)
        if current < 4 <= latest:
            rebuild(conn)


@contextmanager
def database(path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = connect(path)
    try:
        migrate(conn)
        yield conn
    finally:
        conn.close()
