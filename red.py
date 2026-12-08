"""Mide cuanto tarda de verdad la conexion al servidor de Discord.

`cliente.latency` de discord.py no es un ping: es el tiempo entre mandar el
latido y procesar la respuesta, y por eso suma el atraso del bucle del bot.
Esto mide otra cosa: un connect TCP limpio contra la misma IP a la que el bot
esta conectado. Es el numero que la gente espera cuando lee "latencia".
"""

from __future__ import annotations

import asyncio
import logging
import socket
import time

log = logging.getLogger("pudin")

_ultimo: float | None = None
_donde = ""


def ultimo() -> float | None:
    """Milisegundos del ultimo connect, o None si todavia no midio."""
    return _ultimo


def donde() -> str:
    """IP contra la que se midio."""
    return _donde


def medir(host: str, puerto: int = 443, espera: float = 2.0) -> float | None:
    arranque = time.perf_counter()
    try:
        with socket.create_connection((host, puerto), timeout=espera):
            return (time.perf_counter() - arranque) * 1000
    except OSError as error:
        log.debug("no pude medir la red a %s: %s", host, error)
        return None


def servidor(cliente) -> tuple[str, int]:
    """IP y puerto del WebSocket que el bot tiene abierto ahora mismo."""
    try:
        transporte = cliente.ws._response.connection.transport
        par = transporte.get_extra_info("peername")
        if par:
            return par[0], int(par[1])
    except Exception:
        pass
    return "gateway.discord.gg", 443


async def vigilar(cliente, cada: float = 15.0) -> None:
    global _ultimo, _donde
    bucle = asyncio.get_running_loop()
    while True:
        host, puerto = servidor(cliente)
        medida = await bucle.run_in_executor(None, medir, host, puerto)
        if medida is not None:
            _ultimo = medida
            _donde = host
        await asyncio.sleep(cada)
