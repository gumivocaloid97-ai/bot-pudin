"""Lista blanca de bots: el que no esta anotado, se va apenas entra."""

from __future__ import annotations

import logging
from pathlib import Path

import discord

log = logging.getLogger("pudin.antibot")

ARCHIVO = Path(__file__).resolve().parent / "bots-permitidos.txt"
CABECERA = (
    "# Bots que pueden estar en los servidores (un ID por linea).\n"
    "# Cualquier otro bot se expulsa apenas entra.\n"
    "# Para permitir uno: en el panel, consola -> bots permitir <id>\n"
)


def _leer() -> set[int]:
    if not ARCHIVO.exists():
        return set()
    ids: set[int] = set()
    for linea in ARCHIVO.read_text(encoding="utf-8", errors="replace").splitlines():
        limpia = linea.split("#")[0].strip()
        if limpia.isdigit():
            ids.add(int(limpia))
    return ids


def permitidos() -> set[int]:
    return _leer()


def puede(bot_id: int) -> bool:
    return int(bot_id) in _leer()


def permitir(bot_id: int, nombre: str = "") -> bool:
    """Anota un bot. Devuelve False si ya estaba."""
    bot_id = int(bot_id)
    if bot_id in _leer():
        return False
    if not ARCHIVO.exists():
        ARCHIVO.write_text(CABECERA, encoding="utf-8")
    with ARCHIVO.open("a", encoding="utf-8") as archivo:
        archivo.write(f"{bot_id}  # {nombre}".rstrip() + "\n")
    log.info("Bot permitido: %s %s", bot_id, nombre)
    return True


def olvidar(bot_id: int) -> bool:
    """Saca un bot de la lista. Devuelve False si no estaba."""
    bot_id = int(bot_id)
    if not ARCHIVO.exists():
        return False
    lineas = ARCHIVO.read_text(encoding="utf-8", errors="replace").splitlines()
    quedan: list[str] = []
    sacado = False
    for linea in lineas:
        limpia = linea.split("#")[0].strip()
        if limpia.isdigit() and int(limpia) == bot_id:
            sacado = True
            continue
        quedan.append(linea)
    if not sacado:
        return False
    ARCHIVO.write_text("\n".join(quedan) + "\n", encoding="utf-8")
    log.info("Bot sacado de la lista: %s", bot_id)
    return True


def sembrar(propio_id: int, nombre: str) -> None:
    """La primera vez deja anotado al propio bot."""
    if ARCHIVO.exists():
        return
    ARCHIVO.write_text(CABECERA, encoding="utf-8")
    permitir(propio_id, nombre)


async def quien_lo_agrego(
    guild: discord.Guild, bot_id: int, minutos: int = 10
) -> discord.abc.User | None:
    """Busca en la auditoria quien invito al bot (necesita ver el registro)."""
    try:
        async for entrada in guild.audit_logs(
            limit=10, action=discord.AuditLogAction.bot_add
        ):
            objetivo = entrada.target
            if objetivo is None or objetivo.id != bot_id:
                continue
            edad = (discord.utils.utcnow() - entrada.created_at).total_seconds()
            return entrada.user if edad <= minutos * 60 else None
    except discord.Forbidden:
        log.warning("No puedo ver la auditoria de %s para saber quien agrego el bot", guild)
    except discord.HTTPException as error:
        log.warning("Fallo la auditoria de %s: %s", guild, error)
    return None


def intrusos(guilds) -> list[discord.Member]:
    """Bots que estan en los servidores y no figuran en la lista."""
    ids = _leer()
    return [
        miembro
        for guild in guilds
        for miembro in guild.members
        if miembro.bot and miembro.id not in ids
    ]
