"""Advertencias (warns) por usuario, con historial en SQLite.

Tres warns y el bot silencia solo. El historial queda aunque el usuario se vaya
y vuelva, y se puede mirar o limpiar desde el staff.
"""

from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

RUTA_DB = Path(__file__).resolve().parent / "moderacion.db"

LIMITE_SILENCIO = 3
MINUTOS_SILENCIO = 60


def conectar() -> sqlite3.Connection:
    conexion = sqlite3.connect(RUTA_DB, check_same_thread=False)
    conexion.row_factory = sqlite3.Row
    conexion.execute(
        "CREATE TABLE IF NOT EXISTS warns ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " guild INTEGER NOT NULL,"
        " usuario INTEGER NOT NULL,"
        " por INTEGER NOT NULL,"
        " motivo TEXT NOT NULL,"
        " cuando REAL NOT NULL)"
    )
    conexion.execute(
        "CREATE INDEX IF NOT EXISTS warns_usuario ON warns (guild, usuario)"
    )
    conexion.commit()
    return conexion


@contextmanager
def _con():
    conexion = conectar()
    try:
        yield conexion
        conexion.commit()
    finally:
        conexion.close()


def agregar(guild: int, usuario: int, por: int, motivo: str) -> int:
    """Guarda un warn y devuelve cuantos tiene en total."""
    with _con() as conexion:
        conexion.execute(
            "INSERT INTO warns (guild, usuario, por, motivo, cuando) VALUES (?, ?, ?, ?, ?)",
            (guild, usuario, por, motivo.strip()[:300] or "sin motivo", time.time()),
        )
        return conexion.execute(
            "SELECT COUNT(*) FROM warns WHERE guild = ? AND usuario = ?", (guild, usuario)
        ).fetchone()[0]


def listar(guild: int, usuario: int) -> list[sqlite3.Row]:
    with _con() as conexion:
        return list(
            conexion.execute(
                "SELECT id, por, motivo, cuando FROM warns"
                " WHERE guild = ? AND usuario = ? ORDER BY id",
                (guild, usuario),
            ).fetchall()
        )


def total(guild: int, usuario: int) -> int:
    with _con() as conexion:
        return conexion.execute(
            "SELECT COUNT(*) FROM warns WHERE guild = ? AND usuario = ?", (guild, usuario)
        ).fetchone()[0]


def quitar(guild: int, usuario: int, numero: int | None = None) -> int:
    """Saca un warn (por su numero en la lista) o todos. Devuelve cuantos saco."""
    filas = listar(guild, usuario)
    if numero is None:
        elegidos = [fila["id"] for fila in filas]
    else:
        if not 1 <= numero <= len(filas):
            return 0
        elegidos = [filas[numero - 1]["id"]]
    if not elegidos:
        return 0
    with _con() as conexion:
        for ident in elegidos:
            conexion.execute("DELETE FROM warns WHERE id = ?", (ident,))
    return len(elegidos)


def toca_silenciar(total_actual: int) -> bool:
    """Cada LIMITE_SILENCIO warns, un silencio."""
    return total_actual > 0 and total_actual % LIMITE_SILENCIO == 0
