"""Chequeos de seguridad que se corren al arrancar y desde la consola del panel."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Nada de esto tiene que viajar en la actualizacion ni subirse al repo.
PRIVADOS = ("cookies.txt", "bots-permitidos.txt", "token.txt")


def _permisos_amplios(ruta: Path) -> bool:
    """En Linux/Mac: True si lo puede leer cualquiera del sistema."""
    if sys.platform == "win32":
        return False
    try:
        return bool(ruta.stat().st_mode & 0o044)
    except OSError:
        return False


def revisar(carpeta: Path) -> list[str]:
    """Lista de cosas para arreglar. Vacia = todo bien."""
    avisos: list[str] = []

    for nombre in PRIVADOS:
        ruta = carpeta / nombre
        if not ruta.is_file():
            continue
        if _permisos_amplios(ruta):
            avisos.append(
                f"{nombre}: cualquiera del sistema lo puede leer. "
                f"Se arregla con: chmod 600 {nombre}"
            )

    token = carpeta / "token.txt"
    if token.is_file() and not os.environ.get("DISCORD_BOT_TOKEN"):
        avisos.append(
            "token.txt: el token esta en un archivo de la carpeta. "
            "Si alguien copia la carpeta, se lleva el bot. Mejor variable de entorno."
        )

    manifiesto = carpeta / "archivos.txt"
    try:
        publicados = {
            linea.strip() for linea in manifiesto.read_text(encoding="utf-8").splitlines()
            if linea.strip() and not linea.strip().startswith("#")
        }
    except OSError:
        publicados = set()
    filtrados = sorted(publicados & set(PRIVADOS))
    if filtrados:
        avisos.append(
            "estos archivos privados estan en la lista de actualizacion y se subirian "
            f"a GitHub: {', '.join(filtrados)}"
        )

    for nombre in ("bot.log",):
        ruta = carpeta / nombre
        try:
            if ruta.is_file() and ruta.stat().st_size > 5 * 1024 * 1024:
                avisos.append(f"{nombre}: pesa mas de 5 MB, conviene limpiarlo")
        except OSError:
            pass

    return avisos


def resumen(carpeta: Path) -> str:
    avisos = revisar(carpeta)
    if not avisos:
        return "Seguridad: sin problemas a la vista."
    return "Seguridad, para revisar:\n" + "\n".join(f"- {aviso}" for aviso in avisos)
