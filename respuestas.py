"""Las respuestas de los comandos no quedan pegadas en el canal.

Por defecto toda respuesta a un comando es efimera: la ve solo quien lo uso y
desaparece sola. Los comandos que publican algo que tiene que quedar a la vista
(sorteos, paneles, guias) estan en PUBLICOS y siguen saliendo en el canal.
"""

from __future__ import annotations

import logging

import discord

log = logging.getLogger("pudin")

PUBLICOS = {
    "sorteo",
    "encuesta",
    "ticket-panel",
    "controles",
    "comandos",
    "colores",
    "edad-panel",
}

_original = discord.InteractionResponse.send_message


async def _send_efimero(self, *args, **kwargs):
    if "ephemeral" not in kwargs:
        interaccion = getattr(self, "_parent", None)
        comando = getattr(interaccion, "command", None)
        nombre = getattr(comando, "name", "")
        kwargs["ephemeral"] = nombre not in PUBLICOS
    return await _original(self, *args, **kwargs)


def instalar() -> None:
    """Engancha el parche una sola vez."""
    if getattr(discord.InteractionResponse.send_message, "_pudin_efimero", False):
        return
    _send_efimero._pudin_efimero = True
    discord.InteractionResponse.send_message = _send_efimero
    log.info("Respuestas de comandos: efimeras salvo %s", ", ".join(sorted(PUBLICOS)))
