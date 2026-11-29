"""Declaracion de edad: mayor o menor de 18."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import discord

log = logging.getLogger("pudin")

ROL_ADULTO = "🔞 +18"
ROL_MENOR = "🧒 -18"
GRUPOS = (ROL_ADULTO, ROL_MENOR)

# lo conecta bot.py para dejar constancia en el canal de registro
al_cambiar = None

AVISOS = Path(__file__).with_name("edad_avisos.json")
ESPERA_MINUTOS = 60
MAX_AVISOS = 3
CANAL_EDAD = "✅・edad"


def rol(guild: discord.Guild, nombre: str) -> discord.Role | None:
    return discord.utils.get(guild.roles, name=nombre)


async def acomodar(gremio: discord.Guild, motivo: str = "Rol de edad como secundario") -> list[str]:
    """Deja los roles de edad sin grupo propio y al fondo de la jerarquia.

    Un rol "secundario" no aparece como categoria en la lista de miembros, no se
    puede mencionar y queda debajo de todos los demas.
    """
    hechos: list[str] = []
    encontrados = [encontrado for encontrado in (rol(gremio, nombre) for nombre in GRUPOS)
                   if encontrado is not None]
    if not encontrados:
        return hechos

    for cada in encontrados:
        cambios = {}
        if cada.hoist:
            cambios["hoist"] = False
        if cada.mentionable:
            cambios["mentionable"] = False
        if not cambios:
            continue
        try:
            await cada.edit(reason=motivo, **cambios)
            hechos.append(f"{cada.name}: sin grupo propio ni mencion")
        except Exception as error:  # noqa: BLE001
            log.warning("No pude acomodar el rol %s: %s", cada.name, error)

    # las posiciones mas bajas posibles: 1 es justo arriba de @everyone
    ordenados = sorted(encontrados, key=lambda cada: cada.position)
    deseadas = {cada: indice + 1 for indice, cada in enumerate(ordenados)}
    if any(cada.position != deseadas[cada] for cada in ordenados):
        try:
            await gremio.edit_role_positions(positions=deseadas, reason=motivo)
            hechos.append("al fondo de la jerarquia")
        except Exception as error:  # noqa: BLE001
            log.warning("No pude bajar los roles de edad: %s", error)
    return hechos


def grupo_de(miembro: discord.Member) -> str | None:
    for nombre in GRUPOS:
        if any(rol.name == nombre for rol in miembro.roles):
            return nombre
    return None


def embed_panel() -> discord.Embed:
    lineas = [
        "Para cuidar a todos, necesitamos saber quién es mayor y quién es menor.",
        "Elegí tu grupo. Es un clic y queda marcado en tu perfil.",
        "",
        "**🔞 Soy mayor de 18**",
        "Quedás marcado como adulto. Se ve en la lista de miembros.",
        "",
        "**🧒 Soy menor de 18**",
        "Quedás marcado como menor. Se ve en la lista de miembros.",
        "",
        "**Sean honestos con la edad.**",
        "Si mentís y se descubre, hay sanción o ban directo.",
        "",
        "Si te equivocaste, avisale al staff y te lo cambian.",
        "No se guarda ningún dato: solo queda el rol.",
    ]
    return discord.Embed(
        title="✅ Tu edad",
        description="\n".join(lineas),
        color=0x3498DB,
    )


class PanelEdad(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    async def _poner(
        self, interaction: discord.Interaction, nuevo: str, etiqueta: str
    ) -> None:
        guild = interaction.guild
        destino = rol(guild, nuevo)
        if destino is None:
            await interaction.response.send_message(
                "Falta el rol en el servidor. Avisale al staff.", ephemeral=True
            )
            return
        await interaction.response.defer(ephemeral=True)
        antes = grupo_de(interaction.user)
        actuales = [r for r in interaction.user.roles if r.name in GRUPOS]
        try:
            if actuales:
                await interaction.user.remove_roles(*actuales, reason="Cambio de grupo de edad")
            await interaction.user.add_roles(destino, reason="Declaracion de edad")
        except discord.Forbidden:
            await interaction.followup.send(
                "No pude darte el rol. Avisale al staff.", ephemeral=True
            )
            return

        if nuevo == ROL_ADULTO:
            await interaction.followup.send(
                "Listo, quedaste como **mayor de 18**. Ya podés entrar al canal de adultos.",
                ephemeral=True,
            )
        else:
            await interaction.followup.send(
                "Listo, quedaste como **menor de 18**. Gracias por avisar.",
                ephemeral=True,
            )
        if al_cambiar is not None:
            try:
                await al_cambiar(interaction.user, antes, etiqueta)
            except Exception as error:
                log.warning("No pude registrar el cambio de edad: %s", error)

    @discord.ui.button(
        label="Soy mayor de 18",
        emoji="🔞",
        style=discord.ButtonStyle.danger,
        custom_id="pudin_edad_adulto",
    )
    async def adulto(self, interaction: discord.Interaction, boton: discord.ui.Button) -> None:
        await self._poner(interaction, ROL_ADULTO, "mayor de 18")

    @discord.ui.button(
        label="Soy menor de 18",
        emoji="🧒",
        style=discord.ButtonStyle.primary,
        custom_id="pudin_edad_menor",
    )
    async def menor(self, interaction: discord.Interaction, boton: discord.ui.Button) -> None:
        await self._poner(interaction, ROL_MENOR, "menor de 18")


def _leer_avisos() -> dict:
    try:
        return json.loads(AVISOS.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _clave(guild_id: int, user_id: int) -> str:
    return f"{guild_id}-{user_id}"


def veces_avisado(guild_id: int, user_id: int) -> int:
    valor = _leer_avisos().get(_clave(guild_id, user_id))
    if isinstance(valor, dict):
        return int(valor.get("veces", 0))
    return 1 if valor else 0


def ya_avisado(guild_id: int, user_id: int) -> bool:
    return veces_avisado(guild_id, user_id) >= MAX_AVISOS


def marcar_avisado(guild_id: int, user_id: int, entregado: bool = False) -> None:
    """Si el privado llego, queda hecho. Si no, se reintenta hasta MAX_AVISOS."""
    datos = _leer_avisos()
    clave = _clave(guild_id, user_id)
    veces = MAX_AVISOS if entregado else veces_avisado(guild_id, user_id) + 1
    datos[clave] = {
        "veces": veces,
        "ultima": datetime.now(timezone.utc).isoformat(),
    }
    try:
        AVISOS.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    except OSError as error:
        log.warning("No pude guardar el aviso de edad: %s", error)


def falta_elegir(miembro: discord.Member, ahora: datetime | None = None) -> bool:
    """True si es humano, entro hace rato y todavia no tiene grupo."""
    if miembro.bot or grupo_de(miembro) is not None:
        return False
    ahora = ahora or datetime.now(timezone.utc)
    entro = miembro.joined_at
    if entro is not None and (ahora - entro) < timedelta(minutes=ESPERA_MINUTOS):
        return False
    return True


def faltantes(guild: discord.Guild) -> list[discord.Member]:
    return [m for m in guild.members if falta_elegir(m)]


def _mensaje(guild: discord.Guild) -> discord.Embed:
    canal = discord.utils.get(guild.text_channels, name=CANAL_EDAD)
    donde = canal.mention if canal is not None else "el canal de edad"
    return discord.Embed(
        title=f"Falta un paso en {guild.name}",
        description=(
            f"Todavía no elegiste tu grupo de edad.\n\n"
            f"Entrá a {donde} y tocá el botón: **mayor de 18** o **menor de 18**.\n"
            "Es un clic. No se guarda ningún dato, solo queda el rol.\n\n"
            "**Sean honestos con la edad.** Si mentís y se descubre, hay sanción o ban directo."
        ),
        color=0x3498DB,
    )


async def avisar_faltantes(
    guild: discord.Guild, repetir: bool = False
) -> tuple[list[str], list[str]]:
    """Manda privado a quien no eligio. Devuelve (a quienes llego, a quienes no)."""
    llegaron: list[str] = []
    cerrados: list[str] = []
    embed = _mensaje(guild)
    for miembro in faltantes(guild):
        if not repetir and ya_avisado(guild.id, miembro.id):
            continue
        try:
            await miembro.send(embed=embed)
            llegaron.append(miembro.display_name)
            marcar_avisado(guild.id, miembro.id, entregado=True)
        except discord.HTTPException:
            cerrados.append(miembro.display_name)
            marcar_avisado(guild.id, miembro.id)
    return llegaron, cerrados
