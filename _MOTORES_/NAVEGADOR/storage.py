"""Persistência SQLite isolada para favoritos, histórico e sessão web."""

from __future__ import annotations

import json
import shutil
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from _NUCLEO_.APP.browser_address import (
    DEFAULT_SEARCH_ENGINE,
    SEARCH_ENGINES,
    is_http_url,
)


def resolver_caminho_banco(caminho_dados: str | Path) -> Path:
    """Resolve o nome canônico e copia o banco legado sem remover a origem."""
    raiz = Path(caminho_dados)
    raiz.mkdir(parents=True, exist_ok=True)
    destino = raiz / "hen-nave.sqlite3"
    legado = raiz / "navegador.sqlite3"
    if not destino.exists() and legado.is_file():
        shutil.copy2(legado, destino)
    return destino


class NavegadorStorage:
    """Guarda dados normais do navegador; abas anônimas não gravam histórico."""

    def __init__(self, caminho_banco: str | Path):
        self.database_path = Path(caminho_banco)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(
            str(self.database_path), timeout=10, check_same_thread=False
        )
        self._connection.row_factory = sqlite3.Row
        with self._lock, self._connection:
            self._connection.execute(
                """
                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT '',
                    visited_at REAL NOT NULL
                )
                """
            )
            self._connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_browser_history_time "
                "ON history(visited_at DESC)"
            )
            self._connection.execute(
                """
                CREATE TABLE IF NOT EXISTS favorites (
                    url TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT '',
                    added_at REAL NOT NULL
                )
                """
            )
            self._connection.execute(
                """
                CREATE TABLE IF NOT EXISTS browser_session (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    urls_json TEXT NOT NULL
                )
                """
            )
            self._connection.execute(
                """
                CREATE TABLE IF NOT EXISTS browser_preferences (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )

    def get_default_search_engine(self) -> str:
        """Lê o buscador padrão salvo, validando valores legados ou inválidos."""
        with self._lock:
            row = self._connection.execute(
                "SELECT value FROM browser_preferences "
                "WHERE key = 'default_search_engine'"
            ).fetchone()
        engine = str(row["value"]) if row else DEFAULT_SEARCH_ENGINE
        return engine if engine in SEARCH_ENGINES else DEFAULT_SEARCH_ENGINE

    def set_default_search_engine(self, engine: str) -> bool:
        """Persiste apenas buscadores suportados."""
        if engine not in SEARCH_ENGINES:
            return False
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO browser_preferences(key, value)
                VALUES ('default_search_engine', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (engine,),
            )
        return True

    def record_visit(self, url: str, title: str = "") -> bool:
        if not is_http_url(url):
            return False
        with self._lock, self._connection:
            self._connection.execute(
                "INSERT INTO history(url, title, visited_at) VALUES (?, ?, ?)",
                (url, (title or "").strip() or url, time.time()),
            )
        return True

    def recent_unique(self, limit: int = 8) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT id, url, title, visited_at FROM history "
                "ORDER BY visited_at DESC, id DESC"
            ).fetchall()
        result: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row in rows:
            item = dict(row)
            if item["url"] in seen:
                continue
            seen.add(item["url"])
            result.append(item)
            if len(result) >= max(1, int(limit)):
                break
        return result

    def add_favorite(self, url: str, title: str = "") -> bool:
        if not is_http_url(url):
            return False
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO favorites(url, title, added_at) VALUES (?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET title = excluded.title
                """,
                (url, (title or "").strip() or url, time.time()),
            )
        return True

    def remove_favorite(self, url: str) -> bool:
        with self._lock, self._connection:
            cursor = self._connection.execute(
                "DELETE FROM favorites WHERE url = ?", (url,)
            )
        return cursor.rowcount > 0

    def is_favorite(self, url: str) -> bool:
        with self._lock:
            row = self._connection.execute(
                "SELECT 1 FROM favorites WHERE url = ?", (url,)
            ).fetchone()
        return row is not None

    def get_favorites(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT url, title, added_at FROM favorites "
                "ORDER BY title COLLATE NOCASE, url LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        return [dict(row) for row in rows]

    def save_session(self, urls: list[str]) -> None:
        clean_urls: list[str] = []
        seen: set[str] = set()
        for url in urls:
            if is_http_url(url) and url not in seen:
                clean_urls.append(url)
                seen.add(url)
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO browser_session(id, urls_json) VALUES (1, ?)
                ON CONFLICT(id) DO UPDATE SET urls_json = excluded.urls_json
                """,
                (json.dumps(clean_urls, ensure_ascii=False),),
            )

    def load_session(self) -> list[str]:
        with self._lock:
            row = self._connection.execute(
                "SELECT urls_json FROM browser_session WHERE id = 1"
            ).fetchone()
        if not row:
            return []
        try:
            decoded = json.loads(row["urls_json"])
        except (TypeError, json.JSONDecodeError):
            return []
        if not isinstance(decoded, list):
            return []
        return [
            url for url in decoded
            if isinstance(url, str) and is_http_url(url)
        ]

    def close(self) -> None:
        with self._lock:
            connection = getattr(self, "_connection", None)
            if connection is not None:
                self._connection = None
                connection.close()


def carregar_buscador_padrao(caminho_dados: str | Path | None = None) -> str:
    """Lê a preferência sem criar widgets ou iniciar o QtWebEngine."""
    if caminho_dados is None:
        from COMPARTILHADO_.APPDATA import appdata

        caminho_dados = appdata.navegador
    caminho_banco = resolver_caminho_banco(caminho_dados)
    try:
        with sqlite3.connect(str(caminho_banco), timeout=10) as connection:
            row = connection.execute(
                "SELECT value FROM browser_preferences "
                "WHERE key = 'default_search_engine'"
            ).fetchone()
    except sqlite3.Error:
        return DEFAULT_SEARCH_ENGINE
    engine = str(row[0]) if row else DEFAULT_SEARCH_ENGINE
    return engine if engine in SEARCH_ENGINES else DEFAULT_SEARCH_ENGINE

