"""Borra los mensajes viejos que deja el bot, sin tocar los canales importantes."""

from __future__ import annotations

import logging
import re
import time
import unicodedata
from pathlib import Path

import discord

log = logging.getLogger("pudin")

ESTADO = Path(__file__).resolve().parent / "barrido.txt"

# Canales donde el bot publica cosas que tienen que quedar.
PROTEGIDOS = {
    "comandos", "comando", "guia", "guias", "guia comandos", "guia de comandos",
    "staff", "equipo", "moderacion", "reglas", "regla", "normas",
    "anuncios", "anuncio", "avisos", "info", "informacion",
    "bienvenida", "presentaciones", "donaciones", "niveles", "panel",
    "tickets", "ticket", "sorteos",
}


def normalizar(texto: str) -> str:
    """Nombre comparable: sin emoji, sin acentos, sin simbolos, en minuscula.

    Los canales suelen llamarse "📜・comandos", asi que hay que sacar el emoji y
    el separador o el nombre nunca coincide con la lista de protegidos.
    """
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(letra for letra in texto if not unicodedata.combining(letra))
    texto = re.sub(r"[^0-9a-z]+", " ", texto.casefold())
    return " ".join(texto.split())


def protegido(canal: discord.abc.GuildChannel) -> bool:
    return normalizar(canal.name) in PROTEGIDOS


def activo() -> bool:
    try:
        return ESTADO.read_text(encoding="utf-8").strip().lower() != "off"
    except OSError:
        return True


def prender(encendido: bool) -> None:
    try:
        ESTADO.write_text("on" if encendido else "off", encoding="utf-8")
    except OSError as error:  # noqa: BLE001
        log.warning("No pude guardar el estado del barrido: %s", error)


async def limpiar_canal(canal: discord.TextChannel, cantidad: int = 100) -> int:
    """Borra los mensajes del bot en un canal. Devuelve cuantos saco."""
    cuantos = 0
    try:
        async for mensaje in canal.history(limit=max(1, min(cantidad, 500))):
            if mensaje.author.id != canal.guild.me.id:
                continue
            if mensaje.pinned:
                continue
            try:
                await mensaje.delete()
                cuantos += 1
            except discord.HTTPException:
                continue
    except discord.HTTPException as error:
        log.warning("No pude leer %s: %s", canal.name, error)
    return cuantos


async def barrer(gremio: discord.Guild, horas: int = 24, tope: int = 200) -> int:
    """Pasa por los canales comunes y borra los mensajes del bot con mas de X horas."""
    limite = time.time() - horas * 3600
    total = 0
    for canal in gremio.text_channels:
        if protegido(canal):
            continue
        permisos = canal.permissions_for(gremio.me)
        if not (permisos.read_message_history and permisos.manage_messages):
            continue
        try:
            async for mensaje in canal.history(limit=tope):
                if mensaje.author.id != gremio.me.id or mensaje.pinned:
                    continue
                if mensaje.created_at.timestamp() > limite:
                    continue
                try:
                    await mensaje.delete()
                    total += 1
                except discord.HTTPException:
                    continue
        except discord.HTTPException as error:
            log.warning("No pude barrer %s: %s", canal.name, error)
    if total:
        log.info("Barrido: %s mensajes viejos borrados", total)
    return total
