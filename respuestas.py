"""Las respuestas de los comandos no quedan pegadas en el canal.

Por defecto toda respuesta a un comando es efimera: la ve solo quien lo uso y
desaparece sola. Los comandos que publican algo que tiene que quedar a la vista
(sorteos, paneles, guias) estan en PUBLICOS y siguen saliendo en el canal.

Tambien se limita a quien se puede mencionar: un apodo o un motivo escrito por
cualquiera pueden traer "@everyone" y el bot lo repetiria tal cual, sonando el
ping en todo el servidor.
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

# Personas sueltas si (los registros quedan legibles), pero ni @everyone, ni
# @here, ni roles: eso lo dispara cualquiera desde su apodo.
MENCIONES_SEGURAS = discord.AllowedMentions(everyone=False, roles=False, users=True)

_original = discord.InteractionResponse.send_message


async def _send_efimero(self, *args, **kwargs):
    if "ephemeral" not in kwargs:
        interaccion = getattr(self, "_parent", None)
        comando = getattr(interaccion, "command", None)
        nombre = getattr(comando, "name", "")
        kwargs["ephemeral"] = nombre not in PUBLICOS
    kwargs.setdefault("allowed_mentions", MENCIONES_SEGURAS)
    return await _original(self, *args, **kwargs)


def _sin_pings_masivos(original):
    async def envuelto(self, *args, **kwargs):
        kwargs.setdefault("allowed_mentions", MENCIONES_SEGURAS)
        return await original(self, *args, **kwargs)

    envuelto._pudin_sin_pings = True
    return envuelto


def instalar() -> None:
    """Engancha los parches una sola vez."""
    if not getattr(discord.InteractionResponse.send_message, "_pudin_efimero", False):
        _send_efimero._pudin_efimero = True
        discord.InteractionResponse.send_message = _send_efimero
        log.info("Respuestas de comandos: efimeras salvo %s", ", ".join(sorted(PUBLICOS)))

    for clase, atributo in ((discord.Webhook, "send"), (discord.abc.Messageable, "send")):
        actual = getattr(clase, atributo)
        if getattr(actual, "_pudin_sin_pings", False):
            continue
        setattr(clase, atributo, _sin_pings_masivos(actual))
