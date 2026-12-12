from __future__ import annotations

import socket
from pathlib import Path
from typing import Any, Generator
from urllib.parse import urlparse

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    pass


def normalize_database_url(db_url: str) -> str:
    if db_url.startswith("postgres://"):
        return db_url.replace("postgres://", "postgresql+psycopg2://", 1)
    if db_url.startswith("postgresql://"):
        return db_url.replace("postgresql://", "postgresql+psycopg2://", 1)
    return db_url


def _resolve_ipv4_connect_args(db_url: str) -> dict[str, Any]:
    args: dict[str, Any] = {"connect_timeout": 15}
    try:
        parsed = urlparse(db_url)
        if parsed.hostname:
            port = parsed.port or 5432
            infos = socket.getaddrinfo(parsed.hostname, port, socket.AF_INET, socket.SOCK_STREAM)
            ips = list(dict.fromkeys(info[4][0] for info in infos))
            # Pick the first IPv4 address that completes a TCP handshake cleanly
            for ip in ips:
                try:
                    with socket.create_connection((ip, port), timeout=3):
                        args["hostaddr"] = ip
                        return args
                except OSError:
                    continue
            if ips:
                args["hostaddr"] = ips[0]
    except OSError:
        pass
    return args


def _ensure_sqlite_dir(db_url: str) -> None:
    if db_url.startswith("sqlite:///"):
        raw_path = db_url.replace("sqlite:///", "", 1)
        if raw_path and raw_path != ":memory:":
            Path(raw_path).parent.mkdir(parents=True, exist_ok=True)


def create_db_engine(db_url: str | None = None):
    url = normalize_database_url(db_url or settings.DATABASE_URL)
    _ensure_sqlite_dir(url)
    is_sqlite = url.startswith("sqlite")
    connect_args = {"check_same_thread": False} if is_sqlite else _resolve_ipv4_connect_args(url)
    pool_kwargs = {} if is_sqlite else {"pool_pre_ping": True, "pool_recycle": 300}
    eng = create_engine(url, connect_args=connect_args, future=True, **pool_kwargs)

    if is_sqlite:
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.close()

    return eng


engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
