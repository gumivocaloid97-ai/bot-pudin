"""Borra los mensajes viejos que deja el bot, sin tocar los canales importantes."""

from __future__ import annotations

import asyncio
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
    # registros: son la memoria del servidor, no se borran nunca
    "registro", "registros", "reportes", "reporte", "auditoria", "logs", "log",
    "sanciones", "warns", "edad", "verificacion",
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


DIAS_BULK = 14
PAUSA = 1.0  # borrar de a uno dispara 429: Discord deja ~5 cada 5 segundos por canal


async def _borrar(canal: discord.TextChannel, mensajes: list) -> int:
    """Borra en tandas de 100 lo que tiene menos de 14 dias, y de a uno el resto."""
    if not mensajes:
        return 0
    corte = time.time() - DIAS_BULK * 86400
    recientes = [m for m in mensajes if m.created_at.timestamp() > corte]
    viejos = [m for m in mensajes if m.created_at.timestamp() <= corte]

    total = 0
    for arranque in range(0, len(recientes), 100):
        lote = recientes[arranque:arranque + 100]
        try:
            await canal.delete_messages(lote)
            total += len(lote)
        except discord.HTTPException:
            for mensaje in lote:
                try:
                    await mensaje.delete()
                    total += 1
                except discord.HTTPException:
                    pass
                await asyncio.sleep(PAUSA)

    for mensaje in viejos:
        try:
            await mensaje.delete()
            total += 1
        except discord.HTTPException:
            pass
        await asyncio.sleep(PAUSA)
    return total


async def limpiar_canal(canal: discord.TextChannel, cantidad: int = 100) -> int:
    """Borra los mensajes del bot en un canal. Devuelve cuantos saco."""
    elegidos = []
    try:
        async for mensaje in canal.history(limit=max(1, min(cantidad, 500))):
            if mensaje.author.id != canal.guild.me.id or mensaje.pinned:
                continue
            if es_panel(mensaje):
                continue
            elegidos.append(mensaje)
    except discord.HTTPException as error:
        log.warning("No pude leer %s: %s", canal.name, error)
        return 0
    return await _borrar(canal, elegidos)


def es_panel(mensaje) -> bool:
    """Un mensaje con botones o menus es un panel: borrarlo deja el canal sin nada."""
    return bool(mensaje.components)


async def candidatos(gremio: discord.Guild, horas: int = 24, tope: int = 200):
    """Los mensajes del bot que el barrido sacaria, sin borrar nada."""
    limite = time.time() - horas * 3600
    for canal in gremio.text_channels:
        if protegido(canal):
            continue
        permisos = canal.permissions_for(gremio.me)
        if not (permisos.read_message_history and permisos.manage_messages):
            continue
        elegidos = []
        try:
            async for mensaje in canal.history(limit=tope):
                if mensaje.author.id != gremio.me.id or mensaje.pinned:
                    continue
                if es_panel(mensaje):
                    continue
                if mensaje.created_at.timestamp() > limite:
                    continue
                elegidos.append(mensaje)
        except discord.HTTPException as error:
            log.warning("No pude leer %s: %s", canal.name, error)
            continue
        if elegidos:
            yield canal, elegidos


async def barrer(gremio: discord.Guild, horas: int = 24, tope: int = 200) -> int:
    """Pasa por los canales comunes y borra los mensajes del bot con mas de X horas."""
    total = 0
    async for canal, elegidos in candidatos(gremio, horas, tope):
        total += await _borrar(canal, elegidos)
    if total:
        log.info("Barrido: %s mensajes viejos borrados", total)
    return total


async def revisar(gremio: discord.Guild, horas: int = 24, tope: int = 200) -> list[str]:
    """Lo mismo que barrer pero sin borrar: devuelve el detalle por canal."""
    detalle = []
    async for canal, elegidos in candidatos(gremio, horas, tope):
        detalle.append(f"{canal.mention}: {len(elegidos)}")
    return detalle
