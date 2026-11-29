"""Deja los roles con la misma estetica: emoji adelante y nombre con mayuscula.

La tabla ARREGLOS se busca por el nombre pelado del rol (sin emoji, sin acentos,
sin mayusculas). Asi "Mofin", "MOFIN" y "🧁 Mofin" caen todos en la misma entrada.
"""

from __future__ import annotations

import logging
import re
import unicodedata

import discord

log = logging.getLogger("pudin")

MOTIVO = "Estetica de roles"

# nombre pelado -> (nombre final, color)
ARREGLOS: dict[str, tuple[str, int]] = {
    "mofin": ("🧁 Mofin", 0xD9A05B),
}


def limpio(texto: str) -> str:
    """Nombre comparable: sin emoji, sin acentos, sin espacios, en minuscula."""
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(letra for letra in texto if not unicodedata.combining(letra))
    texto = re.sub(r"[^0-9a-zA-Z]+", "", texto)
    return texto.casefold()


async def arreglar(gremio: discord.Guild) -> list[str]:
    """Aplica la tabla y devuelve los nombres que quedo con."""
    cambiados = []
    for cada in gremio.roles:
        clave = limpio(cada.name)
        if clave not in ARREGLOS:
            continue
        nombre, color = ARREGLOS[clave]
        if cada.name == nombre and cada.colour.value == color:
            continue
        try:
            await cada.edit(
                name=nombre, colour=discord.Colour(color), reason=MOTIVO
            )
            cambiados.append(nombre)
            log.info("Rol %s quedo como %s", cada.name, nombre)
        except Exception as error:  # noqa: BLE001
            log.warning("No pude arreglar el rol %s: %s", cada.name, error)
    return cambiados
