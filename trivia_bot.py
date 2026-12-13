"""Segundo bot: solo trivia, con su propio token y su propia conexion de voz.

Existe porque Discord no deja que un mismo bot este en dos canales de voz a la
vez. Con este cliente aparte, la musica suena en un canal con Bot Pudin y la
trivia habla en otro con este.

Arranca solo si hay token en token_trivia.txt (o en DISCORD_TRIVIA_TOKEN).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import discord
from discord import app_commands

import trivia

CARPETA = Path(__file__).resolve().parent
GUILD_ID = 1575699459680112721
# ID de Bot Pudin v2. Si este cliente arranca con ese mismo token, Discord
# tira abajo la sesion del bot principal.
BOT_PUDIN_ID = 1575717933043286088

log = logging.getLogger("pudin.trivia")


def leer_token() -> str:
    token = os.environ.get("DISCORD_TRIVIA_TOKEN", "").strip()
    if token:
        return token
    for ruta in (CARPETA / "token_trivia.txt", Path.home() / ".discord_trivia_token"):
        if ruta.exists():
            return ruta.read_text(encoding="utf-8").strip()
    raise SystemExit(
        "Falta el token del bot de trivia: guardalo en token_trivia.txt "
        "junto a este archivo."
    )


# Sin members ni presences: son privilegiados y hay que habilitarlos a mano en
# el portal de cada aplicacion. La trivia no los necesita (no mira roles).
intents = discord.Intents.none()
intents.guilds = True
intents.voice_states = True

client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)
_partidas: dict[int, object] = {}

TEMARIOS = [
    app_commands.Choice(name="Mezcla", value="mezcla"),
    app_commands.Choice(name="Musica", value="musica"),
    app_commands.Choice(name="Anime", value="anime"),
    app_commands.Choice(name="Deporte", value="deporte"),
    app_commands.Choice(name="Argentina", value="argentina"),
    app_commands.Choice(name="General", value="general"),
]


def _canal_de_voz_de(guild: discord.Guild, usuario_id: int):
    """Sin Server Members Intent, Member.voice puede venir vacio.

    El cache de estados de voz si llega con el intent voice_states, asi que lo
    consulto directo.
    """
    estado = getattr(guild, "_voice_states", {}).get(usuario_id)
    if estado is not None and getattr(estado, "channel", None) is not None:
        return estado.channel
    miembro = guild.get_member(usuario_id)
    if miembro is not None and getattr(miembro, "voice", None) is not None:
        return miembro.voice.channel
    return None


def _canal_con_gente(guild: discord.Guild):
    candidatos = [c for c in guild.voice_channels if any(not m.bot for m in c.members)]
    if candidatos:
        return max(candidatos, key=lambda c: len(c.members))
    for canal in guild.voice_channels:
        if "radio" in canal.name.lower():
            return canal
    return None


@tree.command(name="trivia", description="Arranca una trivia en el canal de voz")
@app_commands.describe(
    preguntas="Cuantas preguntas (1 a 20)",
    temario="De que son las preguntas",
    borrar="Borrar los mensajes al terminar",
    sala="En que sala de voz jugar (si no, la tuya)",
)
@app_commands.choices(temario=TEMARIOS)
async def comando_trivia(
    interaction: discord.Interaction,
    preguntas: int = 10,
    temario: str = "mezcla",
    borrar: bool = True,
    sala: discord.VoiceChannel | None = None,
) -> None:
    guild = interaction.guild
    if guild is None or guild.id != GUILD_ID:
        await interaction.response.send_message("La trivia no esta habilitada aca.", ephemeral=True)
        return
    if guild.id in _partidas:
        await interaction.response.send_message("Ya hay una trivia andando.", ephemeral=True)
        return

    await interaction.response.defer()

    voz = guild.voice_client
    destino = sala or _canal_de_voz_de(guild, interaction.user.id)
    entre_solo = False

    if voz is not None and destino is not None and voz.channel is not None and voz.channel.id != destino.id:
        try:
            await voz.move_to(destino)
            entre_solo = True
        except Exception as error:  # noqa: BLE001
            log.error("No pude moverme a %s: %s", destino, error)
            await interaction.followup.send(
                f"No pude entrar a {destino.name}. Revisa mis permisos ahi.", ephemeral=True
            )
            return
    elif voz is None:
        if destino is None:
            destino = _canal_con_gente(guild)
        if destino is None:
            await interaction.followup.send(
                "No encontre donde jugar. Elegi una sala con el campo sala, "
                "o entra vos a un canal de voz.",
                ephemeral=True,
            )
            return
        try:
            voz = await destino.connect(self_deaf=True, timeout=30.0)
            entre_solo = True
        except Exception as error:  # noqa: BLE001
            log.error("No pude entrar al canal de voz %s: %s", destino, error)
            await interaction.followup.send(
                f"No pude entrar a {destino.name}. Revisa que tenga permiso de Conectar y Hablar.",
                ephemeral=True,
            )
            return

    preguntas = max(1, min(preguntas, 20))
    partida = trivia.Partida(
        interaction.channel, voz, trivia.armar(preguntas, temario), borrar=borrar
    )
    nombre_temario = {
        "mezcla": "temas mezclados",
        "musica": "música",
        "anime": "anime",
        "deporte": "deporte",
        "argentina": "Argentina",
        "general": "cultura general",
    }.get(temario, "temas mezclados")
    _partidas[guild.id] = partida

    donde = f" Escucha en {voz.channel.name}." if voz.channel is not None else ""
    arranque = await interaction.followup.send(
        f"Arranca la trivia: {preguntas} preguntas de {nombre_temario}.{donde}"
    )
    if borrar:
        partida.mensajes.append(arranque)

    try:
        await partida.correr()
    except Exception as error:  # noqa: BLE001
        log.error("La trivia se corto: %s", error)
        try:
            await interaction.followup.send(
                f"La trivia se corto: {error}", ephemeral=True
            )
        except Exception:  # noqa: BLE001
            pass
    finally:
        _partidas.pop(guild.id, None)
        if entre_solo and voz.is_connected() and not voz.is_playing():
            try:
                await voz.disconnect(force=True)
            except Exception:  # noqa: BLE001
                pass


@tree.command(
    name="trivia-estado",
    description="Muestra como esta configurado el bot de trivia",
)
async def comando_estado(interaction: discord.Interaction) -> None:
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message("Solo en un servidor.", ephemeral=True)
        return
    voz = guild.voice_client
    detectado = _canal_de_voz_de(guild, interaction.user.id)
    lineas = [
        f"**Bot:** {client.user}",
        f"**Servidores:** {', '.join(g.name for g in client.guilds) or 'ninguno'}",
        f"**Comandos en el menu:** {len(tree.get_commands())}",
        f"**Conectado a voz:** {voz.channel.name if voz and voz.channel else 'no'}",
        f"**Tu canal detectado:** {detectado.name if detectado else 'no lo veo'}",
        f"**Partida en curso:** {'si' if guild.id in _partidas else 'no'}",
    ]
    await interaction.response.send_message("\n".join(lineas), ephemeral=True)


@client.event
async def on_ready() -> None:
    if client.user.id == BOT_PUDIN_ID:
        log.error(
            "Este token es el de Bot Pudin v2, no el de Trivia Pudin. Me apago "
            "para no tirarle la sesion al bot principal."
        )
        await client.close()
        return
    log.info("Trivia conectada como %s (%s)", client.user, client.user.id)
    servidores = [g.name for g in client.guilds]
    if GUILD_ID not in {g.id for g in client.guilds}:
        log.warning(
            "No estoy en el servidor Pudines: nadie va a ver /trivia. "
            "Hay que invitarme con el boton Invitar del panel."
        )
    try:
        (CARPETA / "trivia_estado.txt").write_text(
            f"bot={client.user} ({client.user.id})\n"
            f"servidores={', '.join(servidores) or 'NINGUNO'}\n"
            f"comandos={len(tree.get_commands())}\n",
            encoding="utf-8",
        )
    except OSError as error:  # noqa: BLE001
        log.warning("No pude escribir trivia_estado.txt: %s", error)
    for gremio in client.guilds:
        try:
            tree.copy_global_to(guild=gremio)
            await tree.sync(guild=gremio)
        except Exception as error:  # noqa: BLE001
            log.warning("No pude sincronizar en %s: %s", gremio.name, error)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    client.run(leer_token())
