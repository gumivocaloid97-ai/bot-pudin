"""Rol de los desconectados: en la lista de miembros se ven como 'Cocinado Pudines'.

Discord no deja renombrar el grupo "Desconectado". Lo que si se puede es darle un
rol con "mostrar por separado" a los que estan offline: aparecen bajo el nombre
del rol y el grupo "Desconectado" queda vacio.

Necesita el intent de presencias (Presence Intent) para saber quien esta
desconectado. Sin el, Discord informa a todos como offline y no hay que tocarlos.
"""

from __future__ import annotations

import logging

import discord

log = logging.getLogger("pudin")

NOMBRE = "🍮 Cocinado Pudines"
COLOR = 0xE67E22
MOTIVO = "Cocinado Pudines: rol de los desconectados"


def rol(gremio: discord.Guild) -> discord.Role | None:
    return discord.utils.get(gremio.roles, name=NOMBRE)


async def asegurar(gremio: discord.Guild) -> discord.Role | None:
    """Devuelve el rol, creandolo o acomodandolo si hace falta."""
    encontrado = rol(gremio)
    if encontrado is None:
        try:
            creado = await gremio.create_role(
                name=NOMBRE,
                colour=discord.Colour(COLOR),
                hoist=True,
                mentionable=False,
                permissions=discord.Permissions.none(),
                reason=MOTIVO,
            )
            log.info("Cree el rol %s", NOMBRE)
            return creado
        except Exception as error:  # noqa: BLE001
            log.warning("No pude crear el rol %s: %s", NOMBRE, error)
            return None

    cambios = {}
    if not encontrado.hoist:
        cambios["hoist"] = True
    if encontrado.mentionable:
        cambios["mentionable"] = False
    if cambios:
        try:
            await encontrado.edit(reason=MOTIVO, **cambios)
        except Exception as error:  # noqa: BLE001
            log.warning("No pude acomodar el rol %s: %s", NOMBRE, error)
    return encontrado


async def al_fondo(gremio: discord.Guild, cada: discord.Role) -> None:
    """Lo deja como ultima categoria, justo antes del grupo de desconectados."""
    if cada.position == 1:
        return
    try:
        await gremio.edit_role_positions(positions={cada: 1}, reason=MOTIVO)
    except Exception as error:  # noqa: BLE001
        log.warning("No pude bajar el rol %s: %s", NOMBRE, error)


async def actualizar_uno(miembro: discord.Member) -> str | None:
    """Pone o saca el rol segun el estado del miembro."""
    if miembro.bot:
        return None
    cada = rol(miembro.guild)
    if cada is None:
        return None
    desconectado = miembro.status == discord.Status.offline
    tiene = cada in miembro.roles
    if desconectado and not tiene:
        try:
            await miembro.add_roles(cada, reason="Se desconecto")
            return "puesto"
        except Exception as error:  # noqa: BLE001
            log.warning("No pude ponerle el rol a %s: %s", miembro, error)
    elif not desconectado and tiene:
        try:
            await miembro.remove_roles(cada, reason="Se conecto")
            return "sacado"
        except Exception as error:  # noqa: BLE001
            log.warning("No pude sacarle el rol a %s: %s", miembro, error)
    return None


async def pasar_lista(gremio: discord.Guild) -> dict[str, object]:
    """Recorre todo el servidor y deja el rol como corresponde."""
    cada = await asegurar(gremio)
    if cada is None:
        return {"error": "no pude crear el rol"}
    await al_fondo(gremio, cada)

    puestos = sacados = 0
    for miembro in gremio.members:
        hecho = await actualizar_uno(miembro)
        if hecho == "puesto":
            puestos += 1
        elif hecho == "sacado":
            sacados += 1
    log.info("Cocinado Pudines: %s puestos, %s sacados", puestos, sacados)
    return {"rol": cada.name, "puestos": puestos, "sacados": sacados}


async def borrar(gremio: discord.Guild) -> int:
    """Le saca el rol a todos y lo elimina del servidor."""
    cada = rol(gremio)
    if cada is None:
        return 0
    cuantos = await limpiar(gremio)
    try:
        await cada.delete(reason="Ya no se usa: Discord no deja renombrar Desconectado")
        log.info("Borre el rol %s", NOMBRE)
    except Exception as error:  # noqa: BLE001
        log.warning("No pude borrar el rol %s: %s", NOMBRE, error)
    return cuantos


async def limpiar(gremio: discord.Guild) -> int:
    """Le saca el rol a todos (para deshacer)."""
    cada = rol(gremio)
    if cada is None:
        return 0
    cuantos = 0
    for miembro in gremio.members:
        if cada in miembro.roles:
            try:
                await miembro.remove_roles(cada, reason="Se apago Cocinado Pudines")
                cuantos += 1
            except Exception as error:  # noqa: BLE001
                log.warning("No pude sacarle el rol a %s: %s", miembro, error)
    return cuantos
