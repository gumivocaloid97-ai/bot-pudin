"""Bot de la Comunidad Oficial de los Pudines.

- Asigna "Los pudins" a cada miembro nuevo y lo saluda en #bienvenida.
- Da XP por actividad (mensajes y voz), con niveles y recompensas de rol.
- Comandos: /nivel y /top.
"""

import asyncio
import importlib
from datetime import date
import datetime
import json
import logging
import subprocess
import threading
import sys
import unicodedata
import time
import os
import random
import re
from pathlib import Path

try:
    import trivia
except Exception:  # noqa: BLE001
    trivia = None

try:
    import estado
except Exception:  # noqa: BLE001
    estado = None

def _tomar_candado(puerto: int = 47777):
    """Una sola copia por PC, tomado ANTES de importar discord.

    Asi un reinicio no deja la ventana donde el supervisor crea que no hay
    nadie y lanza otra copia.
    """
    import socket

    for _ in range(5):
        try:
            tomado = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            tomado.bind(("127.0.0.1", puerto))
            tomado.listen(1)
            return tomado
        except OSError:
            time.sleep(1)
    return None


CANDADO = _tomar_candado() if __name__ == "__main__" else None

if __name__ == "__main__" and CANDADO is None:
    print("  Ya hay otro Bot Pudin corriendo en esta PC.")
    print("  No arranco una segunda copia (codigo 9 para el supervisor).")
    raise SystemExit(9)

import discord
from discord import app_commands
from discord.ext import tasks

# Los anuncios publicos son solo para Pudines. La Secta del Vicio no se toca
# hasta que se pida expresamente.
GUILD_PUDINES = 1575699459680112721

_BANDEJA_LISTA = False
_PANEL_LISTO = False
_PANEL_REINTENTANDO = False
_ARRANQUE = time.time()
_VERSION: str | None = None
_PANEL_ESPERA = 10
_ENTORNO_PLUGINS = None
_SINCRONIZADO = False
_LATENCIA_LISTA = False


def es_pudines(guild: discord.abc.Snowflake | None) -> bool:
    return getattr(guild, "id", None) == GUILD_PUDINES

import actualizar
import musica
import niveles
import salud

try:
    import bandeja
except ModuleNotFoundError:
    bandeja = None

try:
    import panel
except ModuleNotFoundError:
    panel = None

SERVIDOR_PRINCIPAL = 1575699459680112721
ICONO_SERVIDOR = Path(__file__).resolve().parent / "icono-servidor.png"
MARCA_AVATAR = Path(__file__).resolve().parent / "avatar.txt"

try:
    import latencia
except ModuleNotFoundError:
    latencia = None

try:
    import ia
except ModuleNotFoundError:
    ia = None

try:
    import vigilancia
except ModuleNotFoundError:  # falta el archivo: el bot arranca igual y se actualiza
    vigilancia = None

try:
    import donaciones
except ModuleNotFoundError:
    donaciones = None

try:
    import comunidad
    import tickets
except ModuleNotFoundError:
    comunidad = None
    tickets = None

try:
    import moderacion
except ModuleNotFoundError:
    moderacion = None

try:
    import ajustes
except ModuleNotFoundError:
    ajustes = None

try:
    import plugins
except ModuleNotFoundError:
    plugins = None

try:
    import antibot
except ModuleNotFoundError:
    antibot = None

try:
    import cuentas
except ModuleNotFoundError:
    cuentas = None

try:
    import seguridad
except ModuleNotFoundError:
    seguridad = None

try:
    import permisos
except ModuleNotFoundError:
    permisos = None

try:
    import guia
except ModuleNotFoundError:
    guia = None

try:
    import colores
except ModuleNotFoundError:
    colores = None

try:
    import edad
except ModuleNotFoundError:
    edad = None

try:
    import cocinado
except ModuleNotFoundError:
    cocinado = None

try:
    import estilo
except ModuleNotFoundError:
    estilo = None

try:
    import respuestas
except ModuleNotFoundError:
    respuestas = None

try:
    import barrido
except ModuleNotFoundError:
    barrido = None

try:
    import radio
except ModuleNotFoundError:
    radio = None

GUILD_ID = 1575699459680112721
GUILD_SECTA = 776821377800994826
SERVIDORES_ANUNCIOS = {GUILD_ID, GUILD_SECTA}
SECTA_ID = 776821377800994826

# (circulo, nivel de XP minimo, dias minimos en el servidor)
CIRCULOS = [
    ("Ⅰ・Limbo", 1, 3),
    ("Ⅱ・Lujuria", 3, 7),
    ("Ⅲ・Gula", 5, 14),
    ("Ⅳ・Avaricia", 7, 21),
    ("Ⅴ・Ira", 9, 30),
    ("Ⅵ・Herejía", 12, 45),
    ("Ⅶ・Violencia", 15, 60),
    ("Ⅷ・Fraude", 18, 90),
    ("Ⅸ・Traición", 22, 120),
]
ROL_ENTRADA = 1575699459680112723  # Los pudins
CANAL_BIENVENIDA = 1575724591811399690
CANAL_GENERAL = 1575699461777260645
CANAL_REGISTRO = 1575850818802810961  # 📋・registro (staff)

ANTISPAM = vigilancia.AntiSpam() if vigilancia else None
RAID = vigilancia.AntiRaid() if vigilancia else None

ROL_DONADOR = 1575724468574224395  # 💎 Donador (Pudines)
ROL_HABITUAL = 1575724469954027682  # ⭐ Pudin Fiel
db_donadores = donaciones.conectar() if donaciones else None

XP_MENSAJE_MIN = 15
XP_MENSAJE_MAX = 25
ENFRIAMIENTO_MENSAJE = 60  # segundos entre mensajes que dan XP
XP_VOZ_POR_MINUTO = 10
MINIMO_EN_VOZ = 2  # no dar XP por estar solo en un canal

RECOMPENSAS = {5: 1575724469954027682}  # nivel -> rol (Pudin Fiel)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")

# Copia en bot.log: cuando corre en segundo plano no hay consola donde mirar.
try:
    from logging.handlers import RotatingFileHandler

    _archivo = RotatingFileHandler(
        Path(__file__).with_name("bot.log"),
        maxBytes=2_000_000,
        backupCount=2,
        encoding="utf-8",
    )
    _archivo.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    )
    logging.getLogger().addHandler(_archivo)
except OSError:
    pass
log = logging.getLogger("pudin")


def leer_token_trivia() -> str:
    """Token del segundo bot. Vacio si no hay: ahi la trivia corre en este."""
    ruta = Path(__file__).resolve().parent / "token_trivia.txt"
    if ruta.exists():
        valor = ruta.read_text(encoding="utf-8").strip()
        if valor:
            return valor
    return os.environ.get("DISCORD_TRIVIA_TOKEN", "").strip()


_proceso_trivia: subprocess.Popen | None = None


def _lanzar_bot_trivia() -> None:
    """Arranca la trivia en un proceso aparte. Si falla, este bot no se entera."""
    global _proceso_trivia
    token_trivia = leer_token_trivia()
    if not token_trivia:
        return
    if token_trivia == leer_token():
        log.error(
            "token_trivia.txt tiene el MISMO token que Bot Pudin. Con un token "
            "repetido Discord cierra la sesion anterior y se cae el bot de "
            "musica. No lanzo la trivia: usa el token de la otra aplicacion."
        )
        return
    guion = Path(__file__).resolve().parent / "trivia_bot.py"
    if not guion.exists():
        log.warning("Hay token de trivia pero falta trivia_bot.py")
        return
    _matar_trivias_viejas()
    try:
        salida = open(guion.parent / "trivia_log.txt", "w", encoding="utf-8")
        _proceso_trivia = subprocess.Popen(
            [sys.executable, "-u", str(guion)],
            cwd=str(guion.parent),
            stdout=salida,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        log.info("Bot de trivia lanzado aparte (pid %s)", _proceso_trivia.pid)
        threading.Timer(15.0, _revisar_trivia).start()
    except Exception as error:  # noqa: BLE001
        log.error("No pude lanzar el bot de trivia: %s", error)


def _revisar_trivia() -> None:
    """A los 15s avisa si la trivia vive, y si no, pega su log en el principal."""
    proceso = _proceso_trivia
    if proceso is None:
        return
    codigo = proceso.poll()
    if codigo is None:
        try:
            estado_txt = (
                Path(__file__).resolve().parent / "trivia_estado.txt"
            ).read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            estado_txt = "(todavia no escribio su estado)"
        log.info("Bot de trivia andando bien (pid %s)\n%s", proceso.pid, estado_txt)
        return
    try:
        texto = (Path(__file__).resolve().parent / "trivia_log.txt").read_text(
            encoding="utf-8", errors="replace"
        ).strip()
    except OSError:
        texto = "(no pude leer trivia_log.txt)"
    log.error(
        "El bot de trivia se cerro (codigo %s). Lo que dijo:\n%s",
        codigo,
        texto[-2500:] or "(vacio)",
    )


def _matar_trivias_viejas() -> None:
    """Sin esto, un reinicio deja el trivia anterior vivo y se pelean."""
    if sys.platform != "win32":
        return
    try:
        _ps(
            "Get-CimInstance Win32_Process | Where-Object {"
            "   $_.Name -like 'python*' -and $_.CommandLine -and"
            "   $_.CommandLine -like '*trivia_bot.py*' } |"
            " ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
        )
    except Exception as error:  # noqa: BLE001
        log.warning("No pude cerrar trivias viejas: %s", error)


def _parar_bot_trivia() -> None:
    if _proceso_trivia is not None and _proceso_trivia.poll() is None:
        try:
            _proceso_trivia.terminate()
        except Exception:  # noqa: BLE001
            pass


def leer_token() -> str:
    token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    if token:
        return token
    for ruta in (Path(__file__).with_name("token.txt"), Path.home() / ".discord_token"):
        if ruta.exists():
            return ruta.read_text(encoding="utf-8").strip()
    raise SystemExit("Falta el token: escribilo en token.txt junto a este archivo")


intents = discord.Intents.none()
intents.guilds = True
intents.members = True
intents.messages = True
intents.message_content = True
intents.voice_states = True
intents.bans = True
# Sin Presence Intent Discord informa a todos como desconectados y el rol de
# "Cocinado Pudines" terminaria puesto en todo el servidor. Cuando el portal lo
# rechaza se deja una marca con fecha: vence sola, asi el proximo arranque vuelve
# a intentar en vez de quedarse apagado para siempre.
MARCA_SIN_PRESENCIAS = Path(__file__).resolve().parent / "sin_presencias.txt"
VIGENCIA_MARCA = 600


def _portal_sin_presencias() -> bool:
    try:
        edad = time.time() - MARCA_SIN_PRESENCIAS.stat().st_mtime
    except OSError:
        return False
    return edad < VIGENCIA_MARCA


# El rol de desconectados se borro: sin ese rol no hay nada que hacer con las
# presencias, y Discord manda cientos de eventos por hora al pepe.
intents.presences = False
_HAY_PRESENCIAS = bool(intents.presences)

if respuestas is not None:
    respuestas.instalar()

client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)


async def _mandar_a_canal(canal_id: int, texto: str):
    canal = client.get_channel(canal_id)
    if canal is None:
        raise LookupError(f"no encuentro el canal {canal_id}")
    return await canal.send(texto, allowed_mentions=discord.AllowedMentions.none())


def _armar_entorno_plugins():
    """Lo que ven los plugins de la carpeta comandos/."""
    return plugins.Entorno(
        cliente=client,
        tree=tree,
        avisar=registrar,
        mandar=_mandar_a_canal,
        es_staff=lambda interaction: tiene(interaction, moderate_members=True),
        ajustes=ajustes,
    )


async def recargar_plugins() -> list[dict]:
    """Vuelve a leer la carpeta comandos/ y sincroniza lo nuevo con Discord."""
    if plugins is None:
        raise RuntimeError("falta plugins.py")
    global _ENTORNO_PLUGINS
    if _ENTORNO_PLUGINS is None:
        _ENTORNO_PLUGINS = _armar_entorno_plugins()
    resultados = plugins.recargar(_ENTORNO_PLUGINS)
    for gremio in client.guilds:
        try:
            tree.copy_global_to(guild=gremio)
            await tree.sync(guild=gremio)
        except Exception as error:  # noqa: BLE001
            log.warning("No pude sincronizar despues de recargar plugins: %s", error)
    return resultados


@tree.interaction_check
async def _puerta(interaction: discord.Interaction) -> bool:
    """Mantenimiento y comandos apagados: se controla desde el panel."""
    if ajustes is None or interaction.command is None:
        return True
    nombre = interaction.command.name
    if ajustes.comando_apagado(nombre):
        await interaction.response.send_message(
            f"El comando `/{nombre}` esta apagado por ahora.", ephemeral=True
        )
        return False
    if ajustes.en_mantenimiento():
        perms = getattr(interaction.user, "guild_permissions", None)
        if not (perms and perms.administrator):
            await interaction.response.send_message(
                "El bot esta en mantenimiento. En un rato vuelve. 🛠️", ephemeral=True
            )
            return False
    if permisos is not None:
        permitido, motivo = permisos.puede(interaction.user, nombre)
        if not permitido:
            await interaction.response.send_message(motivo, ephemeral=True)
            return False
    return True


@tree.error
async def _error_de_comando(
    interaction: discord.Interaction, error: app_commands.AppCommandError
) -> None:
    """Un solo renglon en el registro, salvo que sea un problema de verdad."""
    original = error.original if isinstance(error, app_commands.CommandInvokeError) else error
    nombre = interaction.command.name if interaction.command else "?"

    if isinstance(original, app_commands.CommandNotFound):
        log.warning("/%s: no lo tengo en el arbol, recargo los plugins", nombre)
        asyncio.create_task(_reparar_comandos())
        try:
            await interaction.response.send_message(
                "Ese comando se esta poniendo al dia. Proba de nuevo en unos segundos.",
                ephemeral=True,
            )
        except Exception:  # noqa: BLE001
            pass
        return

    if isinstance(original, discord.NotFound) and original.code == 10062:
        log.warning("/%s: la interaccion vencio antes de responder (10062)", nombre)
        return

    log.error("/%s fallo: %s", nombre, original)
    try:
        if interaction.response.is_done():
            await interaction.followup.send("Algo fallo. Mira bot.log.", ephemeral=True)
        else:
            await interaction.response.send_message("Algo fallo. Mira bot.log.", ephemeral=True)
    except discord.HTTPException:
        pass
db = niveles.conectar()


async def registrar(guild: discord.Guild, titulo: str, detalle: str, color: int = 0x95A5A6) -> None:
    canal = guild.get_channel(CANAL_REGISTRO)
    if canal is None:
        return
    embed = discord.Embed(
        title=titulo,
        description=detalle[:2000],
        color=color,
        timestamp=datetime.datetime.now(datetime.timezone.utc),
    )
    try:
        await canal.send(embed=embed)
    except discord.HTTPException:
        pass


async def vigilar(message: discord.Message) -> bool:
    """Borra el mensaje si rompe las reglas. Devuelve True si lo borro."""
    if vigilancia is None:
        return False
    if vigilancia.es_staff(message.author):
        return False
    if vigilancia.canal_sin_filtro(getattr(message.channel, "name", "")):
        return False
    texto = message.content or ""
    motivo = vigilancia.motivo_bloqueo(texto)
    if motivo is None and ANTISPAM.es_spam(message.author.id):
        motivo = "muchos mensajes seguidos"
    if motivo is None:
        return False
    try:
        await message.delete()
    except discord.HTTPException:
        pass
    try:
        await message.channel.send(
            f"{message.author.mention}, te borre el mensaje: {motivo}.", delete_after=8
        )
    except discord.HTTPException:
        pass
    await registrar(
        message.guild,
        "Auto-moderacion",
        f"**{message.author}** en {message.channel.mention}: {motivo}\n>>> {(texto or '(sin texto)')[:400]}",
        0xE74C3C,
    )
    await _banear_si_es_estafa(message, motivo)
    return True


async def _banear_si_es_estafa(message: discord.Message, motivo: str) -> None:
    """Cuenta recien creada que manda estafa o invitacion: no vuelve."""
    if cuentas is None or message.guild is None or message.guild.id != GUILD_ID:
        return
    if "estafa" not in motivo and "invitacion" not in motivo:
        return
    if not cuentas.es_nueva(message.author):
        return
    try:
        await message.author.ban(
            reason=f"Estafa o spam recien llegada: {motivo}",
            delete_message_seconds=600,
        )
    except discord.HTTPException as error:
        log.warning("No pude banear a %s: %s", message.author, error)
        return
    log.warning("Cuenta nueva baneada por estafa: %s (%s)", message.author, message.author.id)
    await registrar(
        message.guild,
        "Cuenta baneada",
        f"{message.author.mention} `{message.author}` `{message.author.id}`\n"
        f"Se creo {discord.utils.format_dt(message.author.created_at, 'R')} y ya mando "
        f"{motivo}. Queda baneada.",
        0xE74C3C,
    )


async def aplicar_recompensas(member: discord.Member, nivel_anterior: int, nivel_nuevo: int) -> None:
    for nivel_requerido, rol_id in sorted(RECOMPENSAS.items()):
        if not (nivel_anterior < nivel_requerido <= nivel_nuevo):
            continue
        rol = member.guild.get_role(rol_id)
        if rol is None or rol in member.roles:
            continue
        try:
            await member.add_roles(rol, reason=f"Recompensa por nivel {nivel_requerido}")
        except discord.Forbidden:
            log.error("Sin permisos para dar %s a %s", rol.name, member)
            continue
        log.info("Recompensa %s entregada a %s (nivel %s)", rol.name, member, nivel_requerido)
        canal = member.guild.get_channel(CANAL_GENERAL)
        if canal:
            await canal.send(
                f"{member.mention} llego al nivel **{nivel_requerido}** y desbloqueo el rol **{rol.name}**.",
                allowed_mentions=discord.AllowedMentions(users=True),
            )


@tasks.loop(hours=6)
async def tarea_barrido() -> None:
    """Saca los mensajes viejos del bot de los canales comunes."""
    if barrido is None or not barrido.activo():
        return
    gremio = _gremio_principal()
    if gremio is None:
        return
    try:
        await barrido.barrer(gremio)
    except Exception as error:  # noqa: BLE001
        log.warning("Fallo el barrido: %s", error)


@tarea_barrido.before_loop
async def antes_del_barrido() -> None:
    await client.wait_until_ready()
    await asyncio.sleep(180)


@tasks.loop(minutes=10)
async def tarea_donadores() -> None:
    if db_donadores is None:
        return
    for guild in client.guilds:
        await _revisar_donadores(guild)


@tarea_donadores.before_loop
async def antes_de_donadores() -> None:
    await client.wait_until_ready()


async def _registrar_edad(miembro: discord.Member, antes: str | None, despues: str) -> None:
    await registrar(
        miembro.guild,
        "Grupo de edad",
        f"{miembro.mention} `{miembro}`: {antes or 'sin grupo'} -> **{despues}**",
        0x3498DB,
    )


async def _revisar_boost(miembro: discord.Member) -> None:
    """Da o saca el rol Donador segun si la persona mejora el servidor."""
    guild = miembro.guild
    rol = guild.get_role(ROL_DONADOR)
    if rol is None:
        return
    mejora = miembro.premium_since is not None
    tiene = rol in miembro.roles

    if mejora and not tiene:
        try:
            await miembro.add_roles(rol, reason="Mejora el servidor")
        except discord.Forbidden:
            log.error("No pude dar Donador por mejora a %s", miembro)
            return
        await registrar(
            guild,
            "Mejora del servidor",
            f"{miembro.mention} empezo a mejorar y recibio {rol.mention}",
            0xF47FFF,
        )
        try:
            await miembro.send(
                "Gracias por mejorar **" + guild.name + "** 🍮\n"
                "Te di 💎 Donador automatico mientras dure tu mejora. "
                "Ya tenes los canales privados y la radio."
            )
        except discord.HTTPException:
            pass
        return

    if not mejora and tiene:
        if db_donadores is not None and donaciones.vence(db_donadores, guild.id, miembro.id):
            return  # paga aparte: el rol no se toca
        try:
            await miembro.remove_roles(rol, reason="Dejo de mejorar")
        except discord.Forbidden:
            log.error("No pude quitar Donador a %s", miembro)
            return
        await registrar(
            guild,
            "Fin de la mejora",
            f"{miembro.mention} dejo de mejorar el servidor",
            0x95A5A6,
        )


async def _revisar_donadores(guild: discord.Guild) -> None:
    rol = guild.get_role(ROL_DONADOR)
    for user_id, vence_en, avisado in donaciones.listar(db_donadores, guild.id):
        miembro = guild.get_member(user_id)
        if miembro is None:
            continue
        restante = vence_en - time.time()
        if restante <= 0:
            if rol is not None and rol in miembro.roles:
                try:
                    await miembro.remove_roles(rol, reason="Donacion vencida")
                except discord.Forbidden:
                    log.error("No pude quitar el rol donador a %s", miembro)
                    continue
            if colores is not None:
                await colores.quitar_colores(miembro)
            habitual = guild.get_role(ROL_HABITUAL)
            if habitual is not None and habitual not in miembro.roles:
                try:
                    await miembro.add_roles(habitual, reason="Ex donador: pasa a habitual")
                except discord.Forbidden:
                    log.error("No pude dar %s a %s", habitual.name, miembro)
            donaciones.quitar(db_donadores, guild.id, user_id)
            await registrar(
                guild,
                "Donador vencido",
                f"{miembro.mention} paso a {habitual.mention if habitual else 'miembro comun'}",
                0xE67E22,
            )
            try:
                await miembro.send(
                    "Se te vencio el mes de 💎 Donador en **"
                    f"{guild.name}**. Volviste a ⭐ Pudin Fiel. "
                    "Si queres renovar, hablá con el staff 🍮"
                )
            except discord.HTTPException:
                pass
            continue
        if colores is not None:
            await colores.aplicar_nivel(db_donadores, miembro)
        if restante <= donaciones.DIAS_DE_AVISO * 86400 and not avisado:
            donaciones.marcar_avisado(db_donadores, guild.id, user_id)
            dias = donaciones.dias_restantes(vence_en)
            try:
                await miembro.send(
                    f"Te quedan **{dias} dias** de 💎 Donador en **{guild.name}**. "
                    "Si queres seguir, avisale al staff 🍮"
                )
            except discord.HTTPException:
                pass


@tasks.loop(seconds=30)
async def tarea_recordatorios() -> None:
    if comunidad is None:
        return
    for aviso in comunidad.recordatorios_vencidos():
        comunidad.borrar_recordatorio(aviso["id"])
        texto = f"⏰ Te lo prometi: **{aviso['texto']}**"
        usuario = client.get_user(aviso["usuario"])
        enviado = False
        if usuario is not None:
            try:
                await usuario.send(texto)
                enviado = True
            except discord.HTTPException:
                pass
        if not enviado and aviso.get("canal"):
            canal = client.get_channel(aviso["canal"])
            if canal is not None:
                try:
                    await canal.send(
                        f"<@{aviso['usuario']}> {texto}",
                        allowed_mentions=discord.AllowedMentions(users=True),
                    )
                except discord.HTTPException:
                    pass


@tarea_recordatorios.before_loop
async def antes_de_recordatorios() -> None:
    await client.wait_until_ready()


@tasks.loop(minutes=30)
async def tarea_cumples() -> None:
    if comunidad is None:
        return
    hoy = date.today()
    for guild in client.guilds:
        canal = guild.get_channel(CANAL_GENERAL) if guild.id == GUILD_ID else None
        for usuario_id in comunidad.cumples_pendientes(guild.id, hoy):
            if canal is not None:
                embed = discord.Embed(
                    title="🎂 Feliz cumpleanos",
                    description=f"<@{usuario_id}> esta de cumpleanos hoy. Saludalo!",
                    color=0xE91E63,
                )
                try:
                    await canal.send(
                        embed=embed, allowed_mentions=discord.AllowedMentions(users=True)
                    )
                except discord.HTTPException:
                    continue
            comunidad.marcar_cumple_anunciado(guild.id, usuario_id, hoy)


@tarea_cumples.before_loop
async def antes_de_cumples() -> None:
    await client.wait_until_ready()


@tasks.loop(minutes=10)
async def tarea_contador() -> None:
    if comunidad is None:
        return
    for guild in client.guilds:
        canal_id = comunidad.canal_contador(guild.id)
        if not canal_id:
            continue
        canal = guild.get_channel(canal_id)
        if canal is None:
            continue
        nuevo = comunidad.nombre_contador(guild)
        if canal.name == nuevo:
            continue
        try:
            await canal.edit(name=nuevo, reason="Contador de miembros")
        except discord.HTTPException as error:
            log.warning("No pude renombrar el contador: %s", error)


@tarea_contador.before_loop
async def antes_de_contador() -> None:
    await client.wait_until_ready()


@tasks.loop(minutes=30)
async def revisar_actualizaciones() -> None:
    if not await asyncio.to_thread(actualizar.buscar):
        return
    if actualizar.caliente():
        recargar_calientes()
        await _sincronizar_arbol()
        log.info("Actualizacion aplicada sin reiniciar")
        return
    if any(rep.esta_sonando() for rep in reproductores.values()):
        global _REINICIO_PENDIENTE
        _REINICIO_PENDIENTE = True
        log.info(
            "Hay una actualizacion que pide reinicio: la aplico en el proximo hueco, "
            "sin cortar la cancion"
        )
        return
    log.info("Actualizacion aplicada: reiniciando el bot")
    for rep in reproductores.values():
        rep.guardar_estado()
    await _despedir_voz()
    try:
        await client.close()
    finally:
        actualizar.reiniciar()


MODULOS_CALIENTES = ("cuentas", "antibot", "vigilancia", "niveles", "moderacion", "colores")

# hay una version nueva que pide reinicio, esperando a que no haya musica
_REINICIO_PENDIENTE = False


def recargar_calientes() -> list[str]:
    """Recarga los modulos que no guardan estado, sin cerrar el bot.

    Se recarga sobre el mismo objeto de modulo, asi que `cuentas.analizar` y
    compania ya apuntan al codigo nuevo. Lo que tiene instancias vivas (el
    reproductor, el panel, los eventos de este archivo) necesita reinicio.
    """
    global ANTISPAM, RAID
    importlib.invalidate_caches()
    recargados = []
    for nombre in MODULOS_CALIENTES:
        modulo = sys.modules.get(nombre)
        if modulo is None:
            continue
        # si el .pyc quedo viejo, Python puede correr el codigo anterior
        cache = getattr(modulo, "__cached__", None)
        if cache:
            try:
                Path(cache).unlink()
            except OSError:
                pass
        try:
            importlib.reload(modulo)
            recargados.append(nombre)
        except Exception as error:  # noqa: BLE001
            log.error("No pude recargar %s: %s", nombre, error)
    if "vigilancia" in recargados and vigilancia is not None:
        ANTISPAM = vigilancia.AntiSpam()
        RAID = vigilancia.AntiRaid()
    if recargados:
        log.info("Recargue sin reiniciar: %s", ", ".join(recargados))
    return recargados


async def _sincronizar_arbol() -> int:
    total = 0
    for gremio in client.guilds:
        try:
            tree.copy_global_to(guild=gremio)
            total += len(await tree.sync(guild=gremio))
        except Exception as error:  # noqa: BLE001
            log.warning("No pude sincronizar en %s: %s", gremio.name, error)
    return total


@tasks.loop(seconds=45)
async def aplicar_reinicio_pendiente() -> None:
    """Reinicia en cuanto la musica para un segundo, sin cortar la cancion."""
    global _REINICIO_PENDIENTE
    if not _REINICIO_PENDIENTE:
        return
    if any(rep.esta_sonando() for rep in reproductores.values()):
        return
    _REINICIO_PENDIENTE = False
    log.info("Aplico la actualizacion pendiente (no habia musica sonando)")
    for rep in reproductores.values():
        rep.guardar_estado()
    await _despedir_voz()
    try:
        await client.close()
    finally:
        actualizar.reiniciar()


async def _despedir_voz() -> None:
    """Sale del canal de voz y espera: si no, Discord deja la sesion abierta."""
    for rep in reproductores.values():
        if rep.voz is not None and rep.voz.is_connected():
            try:
                await rep.voz.disconnect(force=True)
            except Exception as error:
                log.warning("No pude salir del canal de voz: %s", error)
    await asyncio.sleep(1.5)


async def _retomar_musica() -> None:
    """Espera a que Discord suelte la sesion de voz anterior y retoma la musica."""
    await asyncio.sleep(8)
    for servidor in client.guilds:
        for intento in range(1, 4):
            try:
                if await reproductor_de(servidor).restaurar(servidor):
                    log.info("Musica retomada en %s", servidor.name)
                break
            except Exception as error:
                log.warning(
                    "No pude retomar la musica en %s (intento %s/3): %s",
                    servidor.name, intento, error,
                )
                await asyncio.sleep(5)


async def _panel_con_reintentos() -> None:
    """Si el puerto estaba ocupado al arrancar, prueba de nuevo hasta que se libere."""
    global _PANEL_LISTO, _PANEL_REINTENTANDO
    if _PANEL_REINTENTANDO:
        return
    _PANEL_REINTENTANDO = True
    try:
        for intento in range(1, 13):
            if _PANEL_LISTO or panel is None:
                return
            await asyncio.sleep(_PANEL_ESPERA)
            _PANEL_LISTO = await panel.iniciar(
                client,
                tree,
                recargar_plugins=recargar_plugins,
                recargar_modulos=recargar_calientes,
                reproductores=reproductores,
            )
            if _PANEL_LISTO:
                log.info("Panel arriba en el intento %s", intento)
                return
        log.warning("No pude abrir el panel: el puerto 8777 sigue ocupado")
    finally:
        _PANEL_REINTENTANDO = False


async def _reparar_comandos() -> None:
    """Un comando que Discord tiene y el bot no: recarga y vuelve a sincronizar."""
    try:
        resultados = await recargar_plugins()
        log.info("Repare comandos: %s", [r["nombre"] for r in resultados] or "sin plugins")
    except Exception as error:  # noqa: BLE001
        log.error("No pude reparar los comandos: %s", error)
    log.info("El arbol tiene %s comandos", len(tree.get_commands()))


async def _refrescar_guias() -> None:
    """Edita las guias ya publicadas para que muestren los comandos de esta version."""
    if guia is None:
        return
    pendientes = ("comandos", "staff")
    datos = guia.leer()
    for cual in pendientes:
        anotado = datos.get(cual) or {}
        if not (anotado.get("canal") and anotado.get("mensaje")):
            continue
        canal = client.get_channel(int(anotado["canal"]))
        if canal is None:
            continue
        try:
            await _publicar_en(cual, canal)
            log.info("Guia de %s puesta al dia", cual)
        except Exception as error:  # noqa: BLE001
            log.warning("No pude poner al dia la guia de %s: %s", cual, error)


@client.event
async def on_ready() -> None:
    log.info(
        "Conectado como %s (%s) - %s",
        client.user,
        client.user.id,
        ia._version() or "version desconocida",
    )
    if seguridad is not None:
        for aviso in seguridad.revisar(Path(__file__).resolve().parent):
            log.warning("Seguridad: %s", aviso)
    await _publicar_guias_iniciales()
    await _refrescar_guias()
    if _HAY_PRESENCIAS:
        try:
            MARCA_SIN_PRESENCIAS.unlink()
        except OSError:
            pass
    await _cocinado_borrar_al_arrancar()
    await _estilo_arreglar()
    if antibot is not None:
        antibot.sembrar(client.user.id, client.user.name)
        # Solo Pudines: La Secta del Vicio no se toca salvo pedido explicito.
        colados = [
            bot
            for bot in antibot.intrusos(client.guilds)
            if bot.guild is not None and bot.guild.id == GUILD_ID
        ]
        if colados:
            log.warning(
                "Bots fuera de la lista: %s",
                ", ".join(f"{bot} ({bot.id})" for bot in colados),
            )
            for guild in client.guilds:
                if guild.id != GUILD_ID:
                    continue
                suyos = [bot for bot in colados if bot.guild.id == guild.id]
                if not suyos:
                    continue
                await registrar(
                    guild,
                    "Bots fuera de la lista",
                    "\n".join(f"{bot.mention} `{bot.id}`" for bot in suyos)
                    + "\nSi alguno es tuyo: `bots permitir <id>`. Si no: `bots echar <id>`.",
                    0xE67E22,
                )
    global _BANDEJA_LISTA, _PANEL_LISTO, _SINCRONIZADO, _LATENCIA_LISTA
    if bandeja is not None and not _BANDEJA_LISTA:
        _BANDEJA_LISTA = bandeja.iniciar(client)
    if panel is not None and not _PANEL_LISTO:
        _PANEL_LISTO = await panel.iniciar(
            client,
            tree,
            recargar_plugins=recargar_plugins,
            recargar_modulos=recargar_calientes,
            reproductores=reproductores,
            publicar_guias=_publicar_guia_pedida,
            acomodar_edades=_acomodar_edades_pedido,
            cocinado=_cocinado_pedido,
            estilo=_estilo_pedido,
            barrido=_barrido_pedido,
        )
        if not _PANEL_LISTO:
            # pasa al reiniciar: la copia vieja todavia tiene el puerto tomado
            asyncio.create_task(_panel_con_reintentos())
    en_mantenimiento = ajustes is not None and ajustes.en_mantenimiento()
    try:
        await client.change_presence(
            activity=discord.Game(texto_presencia()),
            status=discord.Status.idle if en_mantenimiento else discord.Status.online,
        )
    except Exception as error:  # noqa: BLE001
        log.warning("No pude poner la version en el estado: %s", error)
    if ia is not None:
        log.info("%s", ia.resumen())
    musica.anotar_cookies()
    for servidor in client.guilds:
        log.info("Servidor: %s | miembros: %s", servidor.name, servidor.member_count)
    principal = client.get_guild(SERVIDOR_PRINCIPAL) or (client.guilds[0] if client.guilds else None)
    if edad is not None and principal is not None:
        try:
            hechos = await edad.acomodar(principal)
            if hechos:
                log.info("Roles de edad: %s", ", ".join(hechos))
        except Exception as error:  # noqa: BLE001
            log.warning("No pude acomodar los roles de edad: %s", error)
    await _guardar_icono(principal)
    await _avatar_del_servidor(principal)

    if latencia is not None and not _LATENCIA_LISTA:
        _LATENCIA_LISTA = True
        asyncio.create_task(latencia.vigilar())

    # Sincronizar en cada reconexion gasta llamadas a Discord y frena el arranque.
    global _ENTORNO_PLUGINS
    if plugins is not None and _ENTORNO_PLUGINS is None:
        _ENTORNO_PLUGINS = _armar_entorno_plugins()
        for anotacion in plugins.cargar_todos(_ENTORNO_PLUGINS):
            if anotacion["estado"] == "ok":
                log.info("Plugin %s: %s", anotacion["nombre"], ", ".join(anotacion["comandos"]) or "sin comandos")
            else:
                log.error("Plugin %s fallo: %s", anotacion["nombre"], anotacion["error"])

    if not _SINCRONIZADO:
        _SINCRONIZADO = True
        if estado is not None and estado.SEPARADOS:
            # Con el bot de trivia aparte, el /trivia de este lado sobra y solo
            # confunde: quedan dos entradas iguales en el menu de Discord.
            if tree.get_command("trivia") is not None:
                tree.remove_command("trivia")
                log.info("Bot de trivia activo: saco el /trivia de este bot")
        for servidor in client.guilds:
            try:
                tree.copy_global_to(guild=servidor)
                comandos = await tree.sync(guild=servidor)
                log.info(
                    "Comandos sincronizados en %s: %s", servidor.name, [c.name for c in comandos]
                )
            except Exception as error:
                log.error("No pude registrar comandos en %s: %s", servidor.name, error)
    if False:
        log.error("Sin permisos para registrar comandos (falta el scope applications.commands)")

    musica.verificar_ffmpeg()
    musica.verificar_motor_js()
    try:
        from importlib.metadata import version

        import davey  # noqa: F401

        log.info("Soporte de voz DAVE: OK (davey %s)", version("davey"))
    except Exception as error:
        log.warning("davey no disponible: la voz puede fallar (%s)", error)

    if not tarea_voz.is_running():
        tarea_voz.start()
    if not tarea_circulos.is_running():
        tarea_circulos.start()
    if not revisar_actualizaciones.is_running():
        revisar_actualizaciones.start()
    if barrido is not None:
        tarea_barrido.start()
        aplicar_reinicio_pendiente.start()
    if not tarea_donadores.is_running():
        tarea_donadores.start()
    if not tarea_recordatorios.is_running():
        tarea_recordatorios.start()
    if not tarea_cumples.is_running():
        tarea_cumples.start()
    if not tarea_contador.is_running():
        tarea_contador.start()
    if radio is not None and not tarea_radio.is_running():
        tarea_radio.start()
    if edad is not None and not tarea_edad.is_running():
        tarea_edad.start()
    for servidor in client.guilds:
        for miembro in servidor.members:
            if miembro.premium_since is not None:
                await _revisar_boost(miembro)
    if edad is not None:
        try:
            client.add_view(edad.PanelEdad())
        except Exception as error:
            log.warning("No pude registrar el panel de edad: %s", error)
    if colores is not None:
        try:
            client.add_view(colores.Selector(db_donadores))
        except Exception as error:
            log.warning("No pude registrar el selector de colores: %s", error)
    if tickets is not None:
        for vista in (tickets.PanelTicket(), tickets.CerrarTicket()):
            try:
                client.add_view(vista)
            except Exception as error:
                log.warning("No pude registrar la vista de tickets: %s", error)
    if comunidad is not None:
        cuantas = comunidad.registrar_vistas(client)
        if cuantas:
            log.info("Encuestas restauradas: %s", cuantas)

    client.loop.create_task(_retomar_musica())


# Salas donde solo entra quien tiene el rol Donador. Se detectan por nombre
# ("donador" en el nombre) y ademas se pueden fijar por ID aca.
SALAS_DONADORES: set[int] = set()

# Salas cerradas por /canal-cerrado: {canal_id: rol_id o None}. Se guarda en
# disco para sobrevivir reinicios y para que el bot pueda desalojar aunque los
# permisos del canal esten mal.
ARCHIVO_CERRADOS = Path(__file__).resolve().parent / "canales_cerrados.json"


def _leer_cerrados() -> dict[int, int | None]:
    try:
        crudo = json.loads(ARCHIVO_CERRADOS.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    salida: dict[int, int | None] = {}
    for clave, valor in crudo.items():
        try:
            salida[int(clave)] = int(valor) if valor else None
        except (TypeError, ValueError):
            continue
    return salida


def _guardar_cerrados(datos: dict[int, int | None]) -> None:
    try:
        ARCHIVO_CERRADOS.write_text(
            json.dumps({str(k): v for k, v in datos.items()}), encoding="utf-8"
        )
    except Exception as error:  # noqa: BLE001
        log.warning("No pude guardar canales_cerrados.json: %s", error)


CANALES_CERRADOS: dict[int, int | None] = _leer_cerrados()

_sacados_de_donadores: dict[int, float] = {}


def _es_sala_donadores(canal) -> bool:
    if canal is None:
        return False
    if canal.id in SALAS_DONADORES:
        return True
    return "donador" in _normalizar(getattr(canal, "name", ""))


async def _sacar_de_donadores(
    miembro: discord.Member, canal, rol_id: int | None = None
) -> None:
    """Respaldo por si un permiso quedo mal: nadie sin el rol se queda."""
    if rol_id is None:
        rol = miembro.guild.get_role(ROL_DONADOR)
        if rol is not None and rol in miembro.roles:
            return
    elif any(r.id == rol_id for r in miembro.roles):
        return
    if miembro.guild_permissions.administrator:
        return
    ahora = time.monotonic()
    if ahora - _sacados_de_donadores.get(miembro.id, 0.0) < 30.0:
        return
    _sacados_de_donadores[miembro.id] = ahora
    try:
        await miembro.move_to(None, reason="Sala solo para Donador")
    except Exception as error:  # noqa: BLE001
        log.warning("No pude sacar a %s de %s: %s", miembro, canal, error)
        return
    nombre_rol = "💎 Donador"
    if rol_id is not None:
        elegido = miembro.guild.get_role(rol_id)
        if elegido is not None:
            nombre_rol = elegido.name
    log.info("Saque a %s de %s: no tiene el rol %s", miembro, canal, nombre_rol)
    try:
        await miembro.send(
            f"**{canal.name}** es solo para **{nombre_rol}**.\n"
            "Cuando lo tengas, volve cuando quieras."
        )
    except Exception:  # noqa: BLE001
        pass


@client.event
async def on_voice_state_update(
    member: discord.Member,
    antes: discord.VoiceState,
    despues: discord.VoiceState,
) -> None:
    if client.user is None:
        return
    if member.id != client.user.id:
        canal = despues.channel
        if canal is not None and member.guild.id == GUILD_ID:
            if canal.id in CANALES_CERRADOS:
                client.loop.create_task(
                    _sacar_de_donadores(member, canal, CANALES_CERRADOS[canal.id])
                )
            elif _es_sala_donadores(canal):
                client.loop.create_task(_sacar_de_donadores(member, canal))
        return
    rep = reproductores.get(member.guild.id)
    if rep is None or rep.canal_voz is None:
        return
    if despues.channel is not None and despues.channel.id == rep.canal_voz.id:
        return
    if rep.actual is None and not rep.cola:
        return
    ahora = time.monotonic()
    if ahora - _ultima_reconexion.get(member.guild.id, 0.0) < 30.0:
        return
    _ultima_reconexion[member.guild.id] = ahora
    if despues.channel is not None:
        # Me movieron a otro canal a proposito: me quedo ahi, no vuelvo al viejo.
        log.info("Me movieron a %s: me quedo ahi", despues.channel)
        rep.canal_voz = despues.channel
    else:
        log.info("Me sacaron del canal de voz: vuelvo a %s", rep.canal_voz)
    client.loop.create_task(rep.reconectar())


def _normalizar(texto: str) -> str:
    return unicodedata.normalize("NFKC", texto).lower()


def canal_bienvenida(guild: discord.Guild) -> discord.abc.Messageable | None:
    if guild.id == GUILD_ID:
        canal = guild.get_channel(CANAL_BIENVENIDA)
        if canal is not None:
            return canal
    for canal in guild.text_channels:
        nombre = _normalizar(canal.name)
        if "bienvenid" in nombre or "welcome" in nombre:
            return canal
    return None


def rol_entrada(guild: discord.Guild) -> discord.Role | None:
    if guild.id == GUILD_ID:
        rol = guild.get_role(ROL_ENTRADA)
        if rol is not None:
            return rol
    for buscado in ("aspirante", "ignavi", "miembro", "nuevo", "iniciado"):
        for rol in guild.roles:
            if buscado in _normalizar(rol.name):
                return rol
    # ultimo recurso: el rol que tiene la mayoria de los miembros
    humanos = [m for m in guild.members if not m.bot]
    if humanos:
        candidatos = [r for r in guild.roles if not r.managed and not r.is_default()]
        if candidatos:
            popular = max(candidatos, key=lambda r: len(r.members))
            if len(popular.members) >= len(humanos) * 0.5:
                return popular
    return None


def _nombres_circulos() -> list[str]:
    return [nombre for nombre, _, _ in CIRCULOS]


async def aplicar_circulo(member: discord.Member) -> None:
    """Asciende de circulo segun actividad y antiguedad. Nunca baja a nadie."""
    guild = member.guild
    if guild.id != SECTA_ID or member.bot:
        return
    nombres = _nombres_circulos()
    por_nombre = {r.name: r for r in guild.roles if r.name in nombres}
    if not por_nombre:
        return

    _, nivel_xp = niveles.fila(db, guild.id, member.id)
    dias = (discord.utils.utcnow() - member.joined_at).days if member.joined_at else 0
    ganado = None
    for nombre, nivel_min, dias_min in CIRCULOS:
        if nivel_xp >= nivel_min and dias >= dias_min:
            ganado = nombre
    if ganado is None:
        return

    actuales = [r for r in member.roles if r.name in por_nombre]
    if actuales:
        mejor = max(actuales, key=lambda r: nombres.index(r.name))
        if nombres.index(mejor.name) > nombres.index(ganado):
            ganado = mejor.name

    sobrantes = [r for r in actuales if r.name != ganado]
    try:
        if sobrantes:
            await member.remove_roles(*sobrantes, reason="Ascenso de circulo")
        if por_nombre[ganado] not in member.roles:
            await member.add_roles(por_nombre[ganado], reason=f"Ascenso a {ganado}")
            log.info("%s asciende a %s", member, ganado)
    except discord.Forbidden:
        log.error("Sin permisos para cambiar el circulo de %s", member)


@tasks.loop(hours=6)
async def tarea_circulos() -> None:
    guild = client.get_guild(SECTA_ID)
    if guild is None:
        return
    for member in guild.members:
        await aplicar_circulo(member)
        await asyncio.sleep(0.25)


@tarea_circulos.before_loop
async def antes_de_circulos() -> None:
    await client.wait_until_ready()


async def revisar_bot(member: discord.Member) -> None:
    """Un bot solo se queda si esta anotado en bots-permitidos.txt.

    Solo Pudines: La Secta del Vicio no se toca salvo pedido explicito.
    """
    if antibot is None or member.guild.id != GUILD_ID:
        return
    if member.id == client.user.id or antibot.puede(member.id):
        await registrar(
            member.guild,
            "Entro un bot permitido",
            f"{member.mention} `{member}`\nEsta en la lista, lo dejo pasar.",
            0x2ECC71,
        )
        return
    autor = await antibot.quien_lo_agrego(member.guild, member.id)
    quien = (
        f"{autor.mention} `{autor}`"
        if autor is not None
        else "no lo pude ver (falta el permiso de ver la auditoria)"
    )
    try:
        await member.kick(reason="Bot no autorizado: no esta en bots-permitidos.txt")
        hecho = "**Lo expulse.**"
    except discord.HTTPException as error:
        hecho = f"No pude expulsarlo ({error}). Fijate que mi rol este mas arriba que el suyo."
    log.warning("Bot no autorizado %s (%s) en %s", member, member.id, member.guild)
    await registrar(
        member.guild,
        "Bot no autorizado",
        f"{member.mention} `{member.id}`\nLo agrego: {quien}\n{hecho}\n"
        f"Si era de confianza: consola del panel -> `bots permitir {member.id}`",
        0xE74C3C,
    )


async def revisar_cuenta(member: discord.Member) -> bool:
    """Cuentas que entran a spamear o estafar. Solo Pudines.

    Devuelve True si la expulse (para no seguir con la bienvenida).
    """
    if cuentas is None or member.guild.id != GUILD_ID:
        return False
    puntaje, motivos, duro = cuentas.analizar(member)
    if puntaje < cuentas.UMBRAL_AVISO or not motivos:
        return False
    detalle = "\n".join(f"• {motivo}" for motivo in motivos)
    if puntaje >= cuentas.UMBRAL_EXPULSION and duro:
        try:
            await member.kick(reason=f"Cuenta de estafa ({puntaje}/100): {motivos[0]}")
            hecho = "**La expulse.**"
        except discord.HTTPException as error:
            hecho = f"No pude expulsarla ({error}). Revisa que mi rol este arriba del suyo."
        log.warning("Cuenta sospechosa expulsada %s (%s): %s", member, member.id, motivos)
        await registrar(
            member.guild,
            "Cuenta de estafa expulsada",
            f"{member.mention} `{member}` `{member.id}`\n{detalle}\n"
            f"Puntaje: {puntaje}/100. {hecho}",
            0xE74C3C,
        )
        return True
    await registrar(
        member.guild,
        "Cuenta sospechosa (ojo)",
        f"{member.mention} `{member}` `{member.id}`\n{detalle}\n"
        f"Puntaje: {puntaje}/100. La deje entrar: si manda links, la saco sola.",
        0xE67E22,
    )
    return False


@client.event
async def on_presence_update(antes: discord.Member, despues: discord.Member) -> None:
    """Mantiene al dia el rol de los desconectados."""
    if cocinado is None or not _HAY_PRESENCIAS:
        return
    if antes.status == despues.status:
        return
    try:
        await cocinado.actualizar_uno(despues)
    except Exception as error:  # noqa: BLE001
        log.warning("No pude actualizar Cocinado Pudines de %s: %s", despues, error)


@client.event
async def on_member_join(member: discord.Member) -> None:
    if member.bot:
        await revisar_bot(member)
        return
    if await revisar_cuenta(member):
        return
    if RAID is not None and RAID.registrar(member.guild.id):
        joven = RAID.sospechosa(member)
        if joven:
            try:
                await member.kick(reason="Anti-raid: cuenta recien creada durante una ola de ingresos")
            except discord.HTTPException:
                pass
        await registrar(
            member.guild,
            "Posible raid",
            f"Entraron muchas cuentas juntas. **{member}** `{member.id}`"
            f" (cuenta creada {discord.utils.format_dt(member.created_at, 'R')})"
            + ("\n**Expulsada** por ser cuenta nueva." if joven else "\nLa deje entrar pero queda anotada."),
            0xE74C3C,
        )
        if joven:
            return
    pendiente = " (falta aceptar las reglas)" if member.pending else ""
    await registrar(member.guild, "Entro un miembro", f"{member.mention} `{member}`{pendiente}", 0x2ECC71)
    # con el filtro de entrada la bienvenida espera a que acepte las reglas
    if member.pending:
        return
    await recibir_miembro(member)


async def esta_baneado(guild: discord.Guild, user: discord.abc.User) -> bool:
    try:
        await guild.fetch_ban(user)
        return True
    except discord.NotFound:
        return False
    except discord.HTTPException:
        return False


@client.event
async def on_member_remove(member: discord.Member) -> None:
    if member.bot:
        return
    if await esta_baneado(member.guild, member):
        return  # el baneo se registra y se anuncia en on_member_ban
    sancion = await sancion_reciente(member.guild, member.id, intentos=2)
    if sancion is not None:
        accion, motivo, autor = sancion
        tipo, color, verbo = ACCIONES_SANCION[accion]
        await registrar(
            member.guild,
            tipo,
            f"{member} `{member.id}`\nMotivo: {motivo or 'sin motivo'}\nPor: {autor}",
            color,
        )
        await anunciar_sancion(member.guild, member, motivo, autor, tipo, color, verbo)
        return
    await registrar(member.guild, "Salio un miembro", f"{member} `{member.id}`", 0xE74C3C)


@client.event
async def on_member_update(antes: discord.Member, despues: discord.Member) -> None:
    if despues.bot:
        return
    if antes.pending and not despues.pending:
        await registrar(despues.guild, "Acepto las reglas", f"{despues.mention} `{despues}`", 0x2ECC71)
        await recibir_miembro(despues)
        return
    if antes.premium_since != despues.premium_since:
        await _revisar_boost(despues)
    if antes.nick != despues.nick:
        await registrar(
            despues.guild,
            "Cambio de apodo",
            f"{despues.mention}: `{antes.nick}` -> `{despues.nick}`",
        )
    antes_ids = {rol.id for rol in antes.roles}
    despues_ids = {rol.id for rol in despues.roles}
    if antes_ids != despues_ids:
        nuevos = [rol.mention for rol in despues.roles if rol.id not in antes_ids]
        quitados = [rol.mention for rol in antes.roles if rol.id not in despues_ids]
        partes = []
        if nuevos:
            partes.append("+ " + ", ".join(nuevos))
        if quitados:
            partes.append("- " + ", ".join(quitados))
        await registrar(despues.guild, "Cambio de roles", f"{despues.mention}\n" + "\n".join(partes))
        if ROL_DONADOR in despues_ids and ROL_DONADOR not in antes_ids:
            await _avisar_donador(despues.guild, despues)


@client.event
async def on_message_delete(message: discord.Message) -> None:
    if message.guild is None or message.author.bot:
        return
    if message.channel.id == CANAL_REGISTRO:
        return
    texto = (message.content or "(sin texto)")[:600]
    await registrar(
        message.guild,
        "Mensaje borrado",
        f"**{message.author}** en {message.channel.mention}\n>>> {texto}",
        0xE67E22,
    )


@client.event
async def on_bulk_message_delete(mensajes) -> None:
    lista = list(mensajes)
    if not lista or lista[0].guild is None:
        return
    await registrar(
        lista[0].guild,
        "Borrado masivo",
        f"{len(lista)} mensajes en {lista[0].channel.mention}",
        0xE67E22,
    )


ACCIONES_SANCION = {
    discord.AuditLogAction.ban: ("Baneo", 0x992D22, "ya no está en el servidor"),
    discord.AuditLogAction.kick: ("Expulsión", 0xE67E22, "fue expulsado del servidor"),
    discord.AuditLogAction.member_prune: ("Inactividad", 0x95A5A6, "fue removido por inactividad"),
}


async def sancion_reciente(
    guild: discord.Guild, user_id: int, segundos: int = 120, intentos: int = 2
) -> tuple | None:
    """Busca si esa persona acaba de ser baneada, expulsada o limpiada por inactividad."""
    for intento in range(intentos):
        try:
            async for entrada in guild.audit_logs(limit=15):
                if entrada.action not in ACCIONES_SANCION:
                    continue
                if entrada.target is None or entrada.target.id != user_id:
                    continue
                edad = (
                    datetime.datetime.now(datetime.timezone.utc) - entrada.created_at
                ).total_seconds()
                if edad > segundos:
                    return None
                autor = getattr(entrada.user, "display_name", None) or "el staff"
                return entrada.action, (entrada.reason or "").strip(), autor
        except discord.HTTPException:
            return None
        if intento + 1 < intentos:
            await asyncio.sleep(1)
    return None


async def anunciar_sancion(
    guild: discord.Guild,
    user: discord.abc.User,
    motivo: str,
    autor: str,
    tipo: str = "Baneo",
    color: int = 0x992D22,
    verbo: str = "ya no está en el servidor",
) -> None:
    """Publica la sancion en anuncios para que quede a la vista de todos."""
    if not es_pudines(guild):
        return
    canal = _canal(guild, "📢・anuncios")
    if canal is None:
        return
    nombre = getattr(user, "display_name", None) or str(user)
    embed = discord.Embed(
        title=f"🔨 {tipo}",
        description=f"**{nombre}** {verbo}.",
        color=color,
    )
    embed.add_field(name="Motivo", value=(motivo or "no se especificó")[:1000], inline=False)
    embed.add_field(name="Decidido por", value=autor, inline=True)
    embed.set_footer(text=f"ID {user.id}")
    try:
        await canal.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        log.warning("No pude anunciar la sancion de %s", user)


@client.event
async def on_member_ban(guild: discord.Guild, user: discord.User) -> None:
    sancion = await sancion_reciente(guild, user.id, intentos=4)
    motivo = sancion[1] if sancion else ""
    autor = sancion[2] if sancion else "el staff"
    await registrar(
        guild,
        "Baneo",
        f"{getattr(user, 'display_name', None) or user} `{user.id}`\n"
        f"Motivo: {motivo or 'sin motivo'}\nPor: {autor}",
        0x992D22,
    )
    await anunciar_sancion(guild, user, motivo, autor)


@client.event
async def on_member_unban(guild: discord.Guild, user: discord.User) -> None:
    await registrar(guild, "Desbaneo", f"{user} `{user.id}`", 0x2ECC71)


AVISO_DONADOR = (
    "🎙️ Crackle... static... 🎙️\n\n"
    "{quien}\n\n"
    '"¡Vaya, vaya, VAYA! 😈📻\n\n'
    "¡Parece que alguien ha decidido alimentar a este humilde Demonio de la Radio! "
    "¡Y no con cualquier cosa, no, no, no... con generosidad! 🎁✨\n\n"
    "Déjenme decirles, queridos oyentes, que este gesto tan... deliciosamente "
    "inesperado merece un aplauso de mi parte. ¡Y créanme, yo NO aplaudo gratis! 👏😏\""
)


def _canal_donaciones(guild: discord.Guild) -> discord.TextChannel | None:
    for canal in guild.text_channels:
        if "donacion" in canal.name.casefold():
            return canal
    return None


async def _avisar_donador(gremio: discord.Guild, miembro: discord.Member) -> None:
    """Anuncia en donaciones que alguien entro al club."""
    if not es_pudines(gremio):
        return
    canal = _canal_donaciones(gremio)
    if canal is None:
        log.warning("No encuentro el canal de donaciones para el aviso")
        return
    try:
        await canal.send(
            AVISO_DONADOR.format(quien=miembro.mention),
            allowed_mentions=discord.AllowedMentions(users=[miembro]),
        )
    except Exception as error:  # noqa: BLE001
        log.warning("No pude anunciar al donador %s: %s", miembro, error)


def _canal(guild: discord.Guild, nombre: str) -> discord.TextChannel | None:
    return discord.utils.get(guild.text_channels, name=nombre)


async def avisar_entrada(member: discord.Member) -> None:
    """Manda el aviso de edad y de tolerancia cero apenas entra."""
    guild = member.guild
    edad_canal = _canal(guild, "✅・edad")
    reglas = _canal(guild, "📜・reglas")
    reportes = _canal(guild, "🚨・reportes")

    embed = discord.Embed(
        title=f"Antes de empezar en {guild.name}",
        description="Dos cosas y arrancamos.",
        color=0xE74C3C,
    )
    pasos = []
    if edad_canal is not None:
        pasos.append(f"**1.** Elegí tu grupo de edad en {edad_canal.mention}: +18 o -18.\nUn clic. No se guarda nada, solo queda el rol.")
    if reglas is not None:
        pasos.append(f"**2.** Leé las reglas en {reglas.mention}.")
    if pasos:
        embed.add_field(name="Primero", value="\n\n".join(pasos), inline=False)
    embed.add_field(
        name="Sean honestos",
        value=(
            "Si mentís con la edad y se descubre, hay sanción o ban directo.\n"
            "Si te equivocaste, avisale al staff y se corrige sin problema."
        ),
        inline=False,
    )
    embed.add_field(
        name="Tolerancia cero",
        value=(
            "Si alguien hace grooming, acoso o algo raro con un menor, "
            "se lo banea en el momento. Sin aviso y sin vuelta.\n"
            + (f"Si te pasa algo, escribí en {reportes.mention} o hablá con un moderador."
               if reportes is not None else
               "Si te pasa algo, hablá con un moderador.")
        ),
        inline=False,
    )
    try:
        await member.send(embed=embed)
    except discord.HTTPException:
        log.info("No pude mandarle el aviso a %s (privados cerrados)", member)


async def recibir_miembro(member: discord.Member) -> None:
    guild = member.guild
    if not es_pudines(guild):
        return
    rol = rol_entrada(guild)
    if rol is not None and rol not in member.roles:
        try:
            await member.add_roles(rol, reason="Rol de entrada automatico")
            log.info("Rol %s asignado a %s en %s", rol.name, member, guild.name)
        except discord.Forbidden:
            log.error("Sin permisos para asignar el rol a %s", member)

    if not niveles.reclamar_bienvenida(db, guild.id, member.id):
        log.info("Bienvenida repetida de %s, la salteo", member)
        return

    await aplicar_circulo(member)
    await avisar_entrada(member)

    canal = canal_bienvenida(guild)
    if canal is None:
        return

    general = guild.get_channel(CANAL_GENERAL) if guild.id == GUILD_ID else None
    embed = discord.Embed(
        title=f"Bienvenido a {guild.name}",
        description=f"{member.mention} acaba de entrar.",
        color=0xF1C40F,
    )
    embed.add_field(name="Tu rol", value=f"**{rol.name if rol else 'Sin rol'}**", inline=True)
    if general is not None:
        embed.add_field(name="Empeza por aca", value=general.mention, inline=True)
    embed.set_thumbnail(url=member.display_avatar.url)
    tarjeta = None
    if comunidad is not None:
        tarjeta = await comunidad.tarjeta_bienvenida(member, guild.member_count or 0)
    if tarjeta is not None:
        embed.set_image(url="attachment://bienvenida.png")
    try:
        await canal.send(
            embed=embed,
            file=tarjeta,
            allowed_mentions=discord.AllowedMentions(users=True),
        )
    except discord.Forbidden:
        log.error("Sin permisos para escribir en %s", canal.name)


def _es_admin_ia(autor, guild) -> bool:
    """El dueño no entra en el tope diario de la IA: paga la cuenta."""
    return bool(ia is not None and ia.acciones is not None and ia.acciones.puede(autor, guild))


async def _charla_ia(message: discord.Message) -> None:
    """Contesta cuando mencionan al bot en el chat."""
    pregunta = message.content or ""
    if client.user is not None:
        pregunta = pregunta.replace(client.user.mention, "")
        pregunta = pregunta.replace(f"@{client.user.name}", "")
    pregunta = pregunta.strip()
    if not pregunta:
        await message.reply("¿Qué querés preguntarme?", mention_author=False)
        return
    if not _es_admin_ia(message.author, message.guild):
        permitido, motivo = ia.puede_usar(message.author.id)
        if not permitido:
            await message.reply(motivo, mention_author=False)
            return
    try:
        async with message.channel.typing():
            respuesta = await ia.responder_con_acciones(
                pregunta, message.guild, message.author, canal=message.channel.id
            )
    except Exception as error:  # noqa: BLE001
        log.error("La IA fallo: %s", error)
        respuesta = "Se me trabó la cabeza. Probá de nuevo."
    cuerpo = respuesta[:1900]
    try:
        await message.reply(
            cuerpo,
            mention_author=False,
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.HTTPException:
        # La accion pedida puede haber borrado el mensaje al que ibamos a
        # responder (ej: "borra los ultimos 100"), y ahi la cita ya no existe.
        await message.channel.send(
            cuerpo, allowed_mentions=discord.AllowedMentions.none()
        )


# Canales donde solo se suben clips: el texto se borra y los clips se reaccionan.
REACCIONES_CLIPS = ("🔥", "😂", "💎")


async def _vigilar_clips(mensaje: discord.Message) -> bool:
    """Devuelve True si el mensaje era texto en #clips y ya se borro."""
    if mensaje.guild is None or mensaje.guild.id != GUILD_ID:
        return False
    nombre = _normalizar(getattr(mensaje.channel, "name", ""))
    if "clip" not in nombre:
        return False
    # Con los permisos bien puestos nadie sin permiso puede escribir. Si igual
    # pasa, se borra; pero a quien si puede publicar no se le toca nada.
    if mensaje.author.guild_permissions.administrator:
        return False
    if mensaje.channel.permissions_for(mensaje.author).manage_messages:
        return False
    if mensaje.attachments or mensaje.embeds:
        for emoji in REACCIONES_CLIPS:
            try:
                await mensaje.add_reaction(emoji)
            except Exception:  # noqa: BLE001
                pass
        return False
    try:
        await mensaje.delete()
    except Exception as error:  # noqa: BLE001
        log.warning("No pude borrar en #clips: %s", error)
        return False
    log.info("Borre un mensaje de texto en #clips de %s", mensaje.author)
    try:
        await mensaje.author.send(
            f"En **{mensaje.channel.name}** solo van clips. "
            "En vez de escribir, reacciona con un emoji en el clip que te gusto."
        )
    except Exception:  # noqa: BLE001
        pass
    return True


@client.event
async def on_message(message: discord.Message) -> None:
    if message.guild is None:
        return
    if message.author.bot:
        return
    if await vigilar(message):
        return
    if await _vigilar_clips(message):
        return
    if (
        ia is not None
        and client.user is not None
        and client.user in message.mentions
    ):
        if ajustes is not None and ajustes.en_mantenimiento():
            return  # en mantenimiento no charla, pero el filtro de arriba sigue andando
        await _charla_ia(message)
        return
    if not niveles.puede_ganar_por_mensaje(
        db, message.guild.id, message.author.id, ENFRIAMIENTO_MENSAJE
    ):
        return

    anterior, nuevo, _ = niveles.sumar_xp(
        db,
        message.guild.id,
        message.author.id,
        random.randint(XP_MENSAJE_MIN, XP_MENSAJE_MAX),
    )
    if nuevo > anterior:
        log.info("%s subio a nivel %s", message.author, nuevo)
        await aplicar_recompensas(message.author, anterior, nuevo)
        await aplicar_circulo(message.author)


@tasks.loop(hours=3)
async def tarea_edad() -> None:
    """Si alguien entro con el bot apagado, igual le llega el aviso."""
    if edad is None:
        return
    for guild in client.guilds:
        if not es_pudines(guild):
            continue
        try:
            llegaron, cerrados = await edad.avisar_faltantes(guild)
        except Exception as error:
            log.error("Fallo el aviso de edad en %s: %s", guild.name, error)
            continue
        if llegaron:
            log.info("Aviso de edad enviado a: %s", ", ".join(llegaron))
        if cerrados:
            log.warning("Sin privados para avisar de la edad: %s", ", ".join(cerrados))
            canal = discord.utils.get(guild.text_channels, name="🛡️・staff")
            if canal is not None:
                try:
                    await canal.send(
                        "**Falta la edad**\n"
                        + ", ".join(cerrados)
                        + " no eligieron y tienen los privados cerrados.\n"
                        "Avisales en `✅・edad`.",
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
                except discord.HTTPException:
                    pass


@tarea_edad.before_loop
async def antes_de_edad() -> None:
    await client.wait_until_ready()


@tasks.loop(minutes=1)
async def tarea_radio() -> None:
    if radio is None:
        return
    for guild in client.guilds:
        try:
            await radio.revisar(guild, reproductor_de(guild))
        except Exception as error:
            log.error("Fallo la radio en %s: %s", guild.name, error)


@tarea_radio.before_loop
async def antes_de_radio() -> None:
    await client.wait_until_ready()


@tasks.loop(minutes=1)
async def tarea_voz() -> None:
    for guild in client.guilds:
        await _voz_del_servidor(guild)


async def _voz_del_servidor(guild: discord.Guild) -> None:
    for canal in guild.voice_channels:
        if guild.afk_channel and canal.id == guild.afk_channel.id:
            continue
        humanos = [m for m in canal.members if not m.bot]
        if len(humanos) < MINIMO_EN_VOZ:
            continue
        for miembro in humanos:
            if miembro.voice.self_deaf or miembro.voice.deaf:
                continue
            anterior, nuevo, _ = niveles.sumar_xp(
                db, guild.id, miembro.id, XP_VOZ_POR_MINUTO
            )
            if nuevo > anterior:
                log.info("%s subio a nivel %s (voz)", miembro, nuevo)
                await aplicar_recompensas(miembro, anterior, nuevo)
                await aplicar_circulo(miembro)


@tarea_voz.before_loop
async def antes_de_voz() -> None:
    await client.wait_until_ready()


@tree.command(name="version", description="Muestra que version del bot esta corriendo")
async def comando_version(interaction: discord.Interaction) -> None:
    embed = discord.Embed(
        title="Bot Pudin v2",
        description=f"**{version_actual()}**",
        color=0xF1C40F,
    )
    embed.add_field(name="Encendido hace", value=tiempo_encendido(), inline=True)
    embed.add_field(name="Comandos", value=len(tree.get_commands()), inline=True)
    embed.add_field(name="Servidores", value=len(client.guilds), inline=True)
    embed.add_field(
        name="Panel",
        value="andando en http://127.0.0.1:8777" if _PANEL_LISTO else "sin panel",
        inline=False,
    )
    embed.add_field(
        name="Presencia",
        value="activa" if _HAY_PRESENCIAS else "apagada (falta el permiso)",
        inline=True,
    )
    embed.set_footer(text="Se actualiza sola desde GitHub al arrancar")
    await interaction.response.send_message(embed=embed, ephemeral=True)


class Sorteo(discord.ui.View):
    """Boton para anotarse en un sorteo."""

    def __init__(self, premio: str, solo_donadores: bool) -> None:
        super().__init__(timeout=None)
        self.premio = premio
        self.solo_donadores = solo_donadores
        self.participantes: dict[int, str] = {}
        boton = discord.ui.Button(
            label="Participar",
            emoji="🎉",
            style=discord.ButtonStyle.success,
            custom_id=f"pudin_sorteo_{int(time.time() * 1000)}",
        )
        boton.callback = self.participar
        self.add_item(boton)

    async def participar(self, interaction: discord.Interaction) -> None:
        if self.solo_donadores and not musica.es_donador(interaction.user):
            await interaction.response.send_message(
                "Este sorteo es solo para 💎 Donador.", ephemeral=True
            )
            return
        if interaction.user.id in self.participantes:
            await interaction.response.send_message("Ya estas participando 🍮", ephemeral=True)
            return
        self.participantes[interaction.user.id] = interaction.user.display_name
        await interaction.response.send_message(
            f"Estas dentro. Ya somos {len(self.participantes)} 🍮", ephemeral=True
        )


@tree.command(name="sorteo", description="Arma un sorteo con boton de participar")
@app_commands.describe(
    premio="Que se sortea",
    minutos="Cuanto dura el sorteo",
    solo_donadores="Solo 💎 Donador puede participar",
)
@app_commands.default_permissions(manage_guild=True)
async def comando_sorteo(
    interaction: discord.Interaction,
    premio: str,
    minutos: int = 60,
    solo_donadores: bool = False,
) -> None:
    minutos = max(1, min(minutos, 60 * 24 * 7))
    vista = Sorteo(premio, solo_donadores)
    embed = discord.Embed(title="🎉 Sorteo", description=f"**{premio}**", color=0xF1C40F)
    embed.add_field(name="Cómo participar", value="Tocá el botón de abajo.")
    embed.add_field(name="Termina", value=f"<t:{int(time.time()) + minutos * 60}:R>")
    if solo_donadores:
        embed.add_field(name="Requisito", value="💎 Donador", inline=False)
    embed.set_footer(text="Suerte 🍮")
    await interaction.response.send_message(embed=embed, view=vista)
    mensaje = await interaction.original_response()

    await asyncio.sleep(minutos * 60)

    for hijo in vista.children:
        hijo.disabled = True
    if not vista.participantes:
        embed.description = f"**{premio}**\n\nNadie participó."
        embed.color = 0x95A5A6
        ganador = None
    else:
        ganador_id, _ = random.choice(list(vista.participantes.items()))
        ganador = f"<@{ganador_id}>"
        embed.description = f"**{premio}**\n\nGanador: {ganador}"
        embed.color = 0x2ECC71
    try:
        await mensaje.edit(embed=embed, view=vista)
        if ganador:
            await mensaje.reply(f"🎉 {ganador} ganó **{premio}**.")
    except discord.HTTPException:
        pass


_trivias_activas: dict[int, object] = {}


@tree.command(name="trivia", description="Arranca una trivia en el canal de voz")
@app_commands.describe(
    preguntas="Cuantas preguntas (1 a 20)",
    temario="De que son las preguntas",
    borrar="Borrar los mensajes al terminar",
    sala="En que sala de voz jugar (si no, la tuya)",
)
@app_commands.choices(
    temario=[
        app_commands.Choice(name="Mezcla", value="mezcla"),
        app_commands.Choice(name="Musica", value="musica"),
        app_commands.Choice(name="Anime", value="anime"),
        app_commands.Choice(name="Deporte", value="deporte"),
        app_commands.Choice(name="Argentina", value="argentina"),
        app_commands.Choice(name="General", value="general"),
    ]
)
async def comando_trivia(
    interaction: discord.Interaction,
    preguntas: int = 10,
    temario: str = "mezcla",
    borrar: bool = True,
    sala: discord.VoiceChannel | None = None,
) -> None:
    if trivia is None:
        await interaction.response.send_message("Falta trivia.py.", ephemeral=True)
        return
    guild = interaction.guild
    if guild is None or guild.id != GUILD_ID:
        await interaction.response.send_message("La trivia no esta habilitada aca.", ephemeral=True)
        return
    if guild.id in _trivias_activas:
        await interaction.response.send_message("Ya hay una trivia andando.", ephemeral=True)
        return

    # Conectar puede tardar mas de los 3 s que da Discord para responder.
    await interaction.response.defer()

    voz = guild.voice_client
    destino = sala or getattr(getattr(interaction.user, "voice", None), "channel", None)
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
            await interaction.followup.send(
                "Elegi una sala con el campo sala, o entra vos a un canal de voz.",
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
    _trivias_activas[guild.id] = partida

    if voz.is_playing() or voz.is_paused():
        voz.stop()
        aviso = "Corte la musica para poder hablar. "
    else:
        aviso = ""
    donde = f" Escucha en {voz.channel.name}." if voz.channel is not None else ""
    arranque = await interaction.followup.send(
        f"{aviso}Arranca la trivia: {preguntas} preguntas de {nombre_temario}.{donde}"
    )
    if borrar:
        partida.mensajes.append(arranque)
    try:
        await partida.correr()
    except Exception as error:  # noqa: BLE001
        log.error("La trivia se corto: %s", error)
    finally:
        _trivias_activas.pop(guild.id, None)
        # Si entre solo para la trivia, me voy: no me quedo colgado en el canal.
        if entre_solo and voz.is_connected() and not voz.is_playing():
            try:
                await voz.disconnect(force=True)
            except Exception:  # noqa: BLE001
                pass


@tree.command(
    name="canal-cerrado",
    description="Cierra un canal de voz y saca a quien no tenga permiso",
)
@app_commands.describe(
    canal="Canal de voz a cerrar",
    rol="Rol que si puede entrar (opcional)",
)
@app_commands.default_permissions(manage_guild=True)
async def comando_canal_cerrado(
    interaction: discord.Interaction,
    canal: discord.VoiceChannel,
    rol: discord.Role | None = None,
) -> None:
    guild = interaction.guild
    if guild is None or guild.id != GUILD_ID:
        await interaction.response.send_message("Solo en Pudines o La Secta del Vicio.", ephemeral=True)
        return
    if not guild.me.guild_permissions.manage_channels:
        await interaction.response.send_message(
            "Necesito el permiso Gestionar canales.", ephemeral=True
        )
        return

    await interaction.response.defer(ephemeral=True)

    # Todos ven el canal (para que sepan que existe y quien esta adentro) pero
    # nadie entra, salvo el rol elegido.
    permisos = canal.overwrites_for(guild.default_role)
    permisos.view_channel = True
    permisos.connect = False
    try:
        await canal.set_permissions(
            guild.default_role, overwrite=permisos, reason="Canal cerrado"
        )
    except Exception as error:  # noqa: BLE001
        await interaction.followup.send(f"No pude cerrarlo: {error}", ephemeral=True)
        return

    if rol is not None:
        del_rol = canal.overwrites_for(rol)
        del_rol.view_channel = True
        del_rol.connect = True
        del_rol.speak = True
        try:
            await canal.set_permissions(rol, overwrite=del_rol, reason="Canal cerrado")
        except Exception as error:  # noqa: BLE001
            await interaction.followup.send(
                f"Cerre el canal pero no pude darle paso a {rol.name}: {error}",
                ephemeral=True,
            )
            return

    CANALES_CERRADOS[canal.id] = rol.id if rol is not None else None
    _guardar_cerrados(CANALES_CERRADOS)

    sacados = []
    for miembro in list(canal.members):
        if miembro.bot or miembro.guild_permissions.administrator:
            continue
        if rol is not None and rol in miembro.roles:
            continue
        try:
            await miembro.move_to(None, reason="Canal cerrado")
            sacados.append(miembro.display_name)
        except Exception as error:  # noqa: BLE001
            log.warning("No pude sacar a %s de %s: %s", miembro, canal, error)

    log.info("Cerre %s (rol: %s). Saque a %s", canal, rol, sacados)
    detalle = f"\nSaque a: {', '.join(sacados)}" if sacados else ""
    quien = f" Solo **{rol.name}** puede entrar." if rol is not None else ""
    await interaction.followup.send(
        f"Listo: **{canal.name}** quedo cerrado.{quien}{detalle}", ephemeral=True
    )


@tree.command(
    name="canal-abierto",
    description="Vuelve a abrir un canal cerrado con /canal-cerrado",
)
@app_commands.describe(canal="Canal de voz a abrir")
@app_commands.default_permissions(manage_guild=True)
async def comando_canal_abierto(
    interaction: discord.Interaction, canal: discord.VoiceChannel
) -> None:
    guild = interaction.guild
    if guild is None or guild.id != GUILD_ID:
        await interaction.response.send_message("Solo en Pudines o La Secta del Vicio.", ephemeral=True)
        return
    CANALES_CERRADOS.pop(canal.id, None)
    _guardar_cerrados(CANALES_CERRADOS)
    try:
        await canal.set_permissions(guild.default_role, connect=None, reason="Canal abierto")
    except Exception as error:  # noqa: BLE001
        await interaction.response.send_message(
            f"Lo saque de la lista pero no pude tocar los permisos: {error}",
            ephemeral=True,
        )
        return
    log.info("Abri %s", canal)
    await interaction.response.send_message(
        f"Listo: **{canal.name}** quedo abierto otra vez.", ephemeral=True
    )


ARCHIVO_TIKTOK = Path(__file__).resolve().parent / "tiktok_usuario.txt"


def _leer_tiktok_usuario() -> str | None:
    try:
        valor = ARCHIVO_TIKTOK.read_text(encoding="utf-8").strip().lstrip("@")
    except OSError:
        return None
    return valor or None


def _guardar_tiktok_usuario(usuario: str) -> None:
    try:
        ARCHIVO_TIKTOK.write_text(usuario, encoding="utf-8")
    except OSError as error:  # noqa: BLE001
        log.warning("No pude guardar tiktok_usuario.txt: %s", error)


@tree.command(
    name="anunciar", description="Publica un anuncio en el canal de anuncios"
)
@app_commands.describe(
    mensaje="El texto del anuncio",
    titulo="Titulo del anuncio (opcional)",
    rol="A quien avisarle (opcional)",
    imagen="Link de una imagen (opcional)",
    canal="Donde publicarlo (si no, el de anuncios)",
)
@app_commands.default_permissions(manage_messages=True)
async def comando_anunciar(
    interaction: discord.Interaction,
    mensaje: str,
    titulo: str | None = None,
    rol: discord.Role | None = None,
    imagen: str | None = None,
    canal: discord.TextChannel | None = None,
) -> None:
    guild = interaction.guild
    if guild is None or guild.id not in SERVIDORES_ANUNCIOS:
        await interaction.response.send_message("Solo en Pudines o La Secta del Vicio.", ephemeral=True)
        return

    if canal is None:
        canal = next(
            (c for c in guild.text_channels if "anuncio" in _normalizar(c.name)), None
        )
    if canal is None:
        canal = interaction.channel

    embed = discord.Embed(
        title=titulo or "📢 Anuncio",
        description=mensaje,
        colour=discord.Colour.from_str("#FEE75C"),
    )
    if imagen and imagen.startswith("http"):
        embed.set_image(url=imagen)
    embed.set_footer(
        text=f"Por {interaction.user.display_name}",
        icon_url=getattr(interaction.user.display_avatar, "url", None),
    )

    try:
        aviso = await canal.send(
            content=rol.mention if rol is not None else None,
            embed=embed,
            allowed_mentions=discord.AllowedMentions(roles=True),
        )
    except Exception as error:  # noqa: BLE001
        await interaction.response.send_message(
            f"No pude publicar en {canal.mention}: {error}", ephemeral=True
        )
        return

    log.info("Anuncio publicado en %s por %s", canal, interaction.user)
    await interaction.response.send_message(
        f"Publicado en {aviso.jump_url}", ephemeral=True
    )


PLATAFORMAS = {
    "tiktok": {"nombre": "TikTok", "emoji": "🎵", "color": "#FE2C55"},
    "youtube": {"nombre": "YouTube", "emoji": "▶️", "color": "#FF0000"},
    "kick": {"nombre": "Kick", "emoji": "🟢", "color": "#53FC18"},
    "twitch": {"nombre": "Twitch", "emoji": "🟣", "color": "#9146FF"},
}


def _plataforma_del_enlace(enlace: str) -> str | None:
    bajo = enlace.lower()
    if "tiktok.com" in bajo:
        return "tiktok"
    if "youtube.com" in bajo or "youtu.be" in bajo:
        return "youtube"
    if "kick.com" in bajo:
        return "kick"
    if "twitch.tv" in bajo:
        return "twitch"
    return None


@tree.command(name="live", description="Avisa que estas en vivo, en la plataforma que sea")
@app_commands.describe(
    mensaje="Lo que quieras decir en el anuncio (si no, uso uno mio)",
    plataforma="Donde estas en vivo (si no, la deduzco del enlace)",
    enlace="La direccion del live (obligatoria salvo en TikTok)",
    usuario="Tu usuario de TikTok (si no, uso el que quedo guardado)",
    rol="A quien avisarle",
    canal="Donde publicarlo (si no, el canal de anuncios)",
)
@app_commands.choices(
    plataforma=[
        app_commands.Choice(name="TikTok", value="tiktok"),
        app_commands.Choice(name="YouTube", value="youtube"),
        app_commands.Choice(name="Kick", value="kick"),
        app_commands.Choice(name="Twitch", value="twitch"),
    ]
)
async def comando_live(
    interaction: discord.Interaction,
    mensaje: str | None = None,
    plataforma: app_commands.Choice[str] | None = None,
    enlace: str | None = None,
    usuario: str | None = None,
    rol: discord.Role | None = None,
    canal: discord.TextChannel | None = None,
) -> None:
    guild = interaction.guild
    if guild is None or guild.id not in SERVIDORES_ANUNCIOS:
        await interaction.response.send_message("Solo en Pudines o La Secta del Vicio.", ephemeral=True)
        return

    direccion = (enlace or "").strip()
    if direccion and not direccion.startswith("http"):
        await interaction.response.send_message(
            "El enlace tiene que empezar con https://", ephemeral=True
        )
        return

    clave = plataforma.value if plataforma is not None else None
    if clave is None and direccion:
        clave = _plataforma_del_enlace(direccion)
    if clave is None:
        clave = "tiktok"
    estilo = PLATAFORMAS[clave]

    nombre = (usuario or _leer_tiktok_usuario() or "").strip().lstrip("@")
    if clave == "tiktok":
        if not nombre and not direccion:
            await interaction.response.send_message(
                "Pasame tu usuario de TikTok: /live usuario:tu_usuario "
                "(o el enlace del live).",
                ephemeral=True,
            )
            return
        if usuario:
            _guardar_tiktok_usuario(nombre)
        if not direccion:
            direccion = f"https://www.tiktok.com/@{nombre}/live"
    elif not direccion:
        await interaction.response.send_message(
            f"Para {estilo['nombre']} pasame el enlace del live: /live enlace:https://...",
            ephemeral=True,
        )
        return

    if canal is None:
        canal = next(
            (c for c in guild.text_channels if "anuncio" in _normalizar(c.name)), None
        )
    if canal is None:
        canal = interaction.channel

    texto = (mensaje or "").strip() or (
        "Buenas noches, queridos oyentes... ¡Es su amigable anfitrión de siempre! "
        "Y tengo el placer de anunciarles que nuestra encantadora Sweet Gummibear "
        "ha encendido los micrófonos. ¡Sí, sí, están en vivo! Vengan, vengan todos "
        "a TikTok... no se lo pierdan, o tendré que invitarlos personalmente. "
        "¡Y eso sería tan divertido!"
    )
    embed = discord.Embed(
        title=f"🔴 Estoy en vivo en {estilo['nombre']}",
        description=texto,
        url=direccion,
        colour=discord.Colour.from_str(estilo["color"]),
    )
    valor = f"@{nombre}" if clave == "tiktok" and nombre else direccion
    embed.add_field(name=estilo["nombre"], value=valor[:1024], inline=True)
    embed.set_footer(text="Toca el boton para entrar")
    vista = discord.ui.View()
    vista.add_item(
        discord.ui.Button(
            label=f"Ver el live en {estilo['nombre']}",
            url=direccion,
            emoji=estilo["emoji"],
        )
    )

    try:
        aviso = await canal.send(
            content=rol.mention if rol is not None else None, embed=embed, view=vista
        )
    except Exception as error:  # noqa: BLE001
        await interaction.response.send_message(
            f"No pude publicar en {canal.mention}: {error}", ephemeral=True
        )
        return

    log.info("Anuncie el live de @%s en %s", nombre, canal)
    await interaction.response.send_message(
        f"Anunciado en {aviso.jump_url}", ephemeral=True
    )


@tree.command(
    name="anuncios",
    description="Deja un canal de solo lectura y reacciones para los anuncios",
)
@app_commands.describe(
    canal="Cual es el canal de anuncios (si no, lo busco por nombre)",
    rol="Rol que si puede publicar (si no, solo admins y yo)",
    crear="Crearlo si no existe",
)
@app_commands.default_permissions(manage_guild=True)
async def comando_anuncios(
    interaction: discord.Interaction,
    canal: discord.TextChannel | None = None,
    rol: discord.Role | None = None,
    crear: bool = True,
) -> None:
    guild = interaction.guild
    if guild is None or guild.id not in SERVIDORES_ANUNCIOS:
        await interaction.response.send_message("Solo en Pudines o La Secta del Vicio.", ephemeral=True)
        return
    if not guild.me.guild_permissions.manage_channels:
        await interaction.response.send_message(
            "Necesito el permiso Gestionar canales.", ephemeral=True
        )
        return

    await interaction.response.defer(ephemeral=True)

    creado = False
    if canal is None:
        canal = next(
            (c for c in guild.text_channels if "anuncio" in _normalizar(c.name)), None
        )
    if canal is None:
        if not crear:
            await interaction.followup.send(
                "No encontre el canal. Pasalo con el campo canal o deja crear en si.",
                ephemeral=True,
            )
            return
        categoria = next(
            (c for c in guild.categories if "informacion" in _normalizar(c.name)), None
        )
        try:
            canal = await guild.create_text_channel(
                "📢・anuncios", category=categoria, reason="Canal de anuncios"
            )
            creado = True
        except Exception as error:  # noqa: BLE001
            await interaction.followup.send(
                f"No pude crear el canal: {error}", ephemeral=True
            )
            return

    # Todos leen y reaccionan; nadie escribe, salvo el rol elegido y el bot.
    permisos = canal.overwrites_for(guild.default_role)
    permisos.view_channel = True
    permisos.read_message_history = True
    permisos.add_reactions = True
    permisos.send_messages = False
    permisos.send_messages_in_threads = False
    permisos.create_public_threads = False
    permisos.create_private_threads = False
    permisos.attach_files = False
    permisos.embed_links = False
    try:
        await canal.set_permissions(
            guild.default_role, overwrite=permisos, reason="Canal de anuncios"
        )
    except Exception as error:  # noqa: BLE001
        await interaction.followup.send(f"No pude: {error}", ephemeral=True)
        return

    if rol is not None:
        del_rol = canal.overwrites_for(rol)
        del_rol.view_channel = True
        del_rol.send_messages = True
        del_rol.embed_links = True
        del_rol.attach_files = True
        del_rol.add_reactions = True
        try:
            await canal.set_permissions(
                rol, overwrite=del_rol, reason="Canal de anuncios"
            )
        except Exception as error:  # noqa: BLE001
            log.warning("No pude dar paso a %s en %s: %s", rol, canal, error)

    del_bot = canal.overwrites_for(guild.me)
    del_bot.view_channel = True
    del_bot.send_messages = True
    del_bot.embed_links = True
    del_bot.attach_files = True
    try:
        await canal.set_permissions(
            guild.me, overwrite=del_bot, reason="Canal de anuncios"
        )
    except Exception as error:  # noqa: BLE001
        log.warning("No pude asegurar mi permiso en %s: %s", canal, error)

    log.info("Canal de anuncios listo: %s (rol: %s, creado: %s)", canal, rol, creado)
    quien = f" Solo **{rol.name}** y yo podemos publicar." if rol else " Solo admins y yo publicamos."
    accion = "Cree" if creado else "Acomode"
    await interaction.followup.send(
        f"{accion} **{canal.name}**: todos leen y reaccionan, nadie escribe.{quien}",
        ephemeral=True,
    )


@tree.command(
    name="clips-solo-reacciones",
    description="Deja el canal de clips para reaccionar, sin poder escribir",
)
@app_commands.describe(canal="Cual es el canal de clips (si no, lo busco por nombre)")
@app_commands.default_permissions(manage_guild=True)
async def comando_clips_solo_reacciones(
    interaction: discord.Interaction, canal: discord.TextChannel | None = None
) -> None:
    guild = interaction.guild
    if guild is None or guild.id != GUILD_ID:
        await interaction.response.send_message("Solo en Pudines o La Secta del Vicio.", ephemeral=True)
        return
    if canal is None:
        canal = next(
            (c for c in guild.text_channels if "clip" in _normalizar(c.name)), None
        )
    if canal is None:
        await interaction.response.send_message(
            "No encontre el canal de clips. Pasalo con el campo canal.", ephemeral=True
        )
        return
    if not guild.me.guild_permissions.manage_channels:
        await interaction.response.send_message(
            "Necesito el permiso Gestionar canales.", ephemeral=True
        )
        return

    permisos = canal.overwrites_for(guild.default_role)
    permisos.view_channel = True
    permisos.read_message_history = True
    permisos.add_reactions = True
    permisos.send_messages = False
    permisos.create_public_threads = False
    permisos.create_private_threads = False
    permisos.send_messages_in_threads = False
    try:
        await canal.set_permissions(
            guild.default_role,
            overwrite=permisos,
            reason="Canal solo para reaccionar",
        )
    except Exception as error:  # noqa: BLE001
        log.error("No pude dejar %s solo para reaccionar: %s", canal, error)
        await interaction.response.send_message(f"No pude: {error}", ephemeral=True)
        return
    log.info("Deje %s solo para reaccionar", canal)
    await interaction.response.send_message(
        f"Listo: **{canal.name}** quedo solo para reaccionar.\n"
        "Nadie sin permiso puede escribir ni abrir hilos. Probalo con otra cuenta.",
        ephemeral=True,
    )


@tree.command(name="donador", description="Da o renueva el rol Donador por un mes")
@app_commands.describe(miembro="A quien", dias="Cuantos dias dura (por defecto 30)")
@app_commands.default_permissions(administrator=True)
async def comando_donador(
    interaction: discord.Interaction, miembro: discord.Member, dias: int = 30
) -> None:
    if db_donadores is None:
        await interaction.response.send_message("Falta el archivo donaciones.py.", ephemeral=True)
        return
    rol = interaction.guild.get_role(ROL_DONADOR)
    if rol is None:
        await interaction.response.send_message(
            "No encuentro el rol 💎 Donador en este servidor.", ephemeral=True
        )
        return
    dias = max(1, min(dias, 365))
    vence_en = donaciones.otorgar(db_donadores, interaction.guild.id, miembro.id, dias)
    if rol not in miembro.roles:
        try:
            await miembro.add_roles(rol, reason=f"Donacion de {dias} dias")
        except discord.Forbidden:
            await interaction.response.send_message(
                "No pude darle el rol: revisá que mi rol esté arriba de Donador.", ephemeral=True
            )
            return
    fecha = f"<t:{int(vence_en)}:D>"
    await interaction.response.send_message(
        f"💎 {miembro.mention} es Donador hasta el {fecha}."
    )
    await registrar(
        interaction.guild,
        "Donador otorgado",
        f"{miembro.mention} por {dias} dias (vence {fecha})",
        0xF1C40F,
    )
    try:
        await miembro.send(
            f"Gracias por bancar los Pudines 🍮\nTenes 💎 Donador hasta el {fecha}."
        )
    except discord.HTTPException:
        pass


@tree.command(name="donadores", description="Lista los donadores y cuando vencen")
@app_commands.default_permissions(administrator=True)
async def comando_donadores(interaction: discord.Interaction) -> None:
    if db_donadores is None:
        await interaction.response.send_message("Falta el archivo donaciones.py.", ephemeral=True)
        return
    filas = donaciones.listar(db_donadores, interaction.guild.id)
    mejoradores = [
        miembro
        for miembro in interaction.guild.members
        if miembro.premium_since is not None and not miembro.bot
    ]
    if not filas and not mejoradores:
        await interaction.response.send_message(
            "No hay donadores ni mejoras por ahora.", ephemeral=True
        )
        return
    lineas = []
    for user_id, vence_en, _ in filas:
        dias = donaciones.dias_restantes(vence_en)
        pagos = donaciones.pagos_de(db_donadores, interaction.guild.id, user_id)
        veces = len(pagos)
        racha = donaciones.racha(db_donadores, interaction.guild.id, user_id)
        tope = colores.DIAS_DORADO if colores else 150
        base = colores.DIAS_COLOR if colores else 60
        marca = "👑 " if racha >= tope else ("🎨 " if racha >= base else "")
        lineas.append(
            f"{marca}<@{user_id}> — {dias} dias (vence <t:{int(vence_en)}:D>) · "
            f"{veces} pago{'s' if veces != 1 else ''} · {racha} seguidos"
        )
    if mejoradores:
        lineas.append("")
        lineas.append("**Mejoran el servidor:**")
        for miembro in mejoradores:
            lineas.append(
                f"<@{miembro.id}> — desde <t:{int(miembro.premium_since.timestamp())}:D>"
            )
    embed = discord.Embed(title="💎 Donadores", description="\n".join(lineas), color=0xF1C40F)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@tree.command(name="quitar-donador", description="Le saca el rol Donador ahora mismo")
@app_commands.describe(miembro="A quien")
@app_commands.default_permissions(administrator=True)
async def comando_quitar_donador(
    interaction: discord.Interaction, miembro: discord.Member
) -> None:
    if db_donadores is None:
        await interaction.response.send_message("Falta el archivo donaciones.py.", ephemeral=True)
        return
    donaciones.quitar(db_donadores, interaction.guild.id, miembro.id)
    rol = interaction.guild.get_role(ROL_DONADOR)
    if rol is not None and rol in miembro.roles:
        try:
            await miembro.remove_roles(rol, reason="Donacion dada de baja")
        except discord.Forbidden:
            await interaction.response.send_message(
                "No pude quitarle el rol.", ephemeral=True
            )
            return
    await interaction.response.send_message(f"💎 {miembro.mention} ya no es Donador.")
    await registrar(
        interaction.guild, "Donador dado de baja", f"{miembro.mention}", 0xE74C3C
    )


@tree.command(name="diagnostico", description="Estado interno del bot de musica")
@app_commands.default_permissions(administrator=True)
async def comando_diagnostico(interaction: discord.Interaction) -> None:
    rep = reproductor_de(interaction.guild)
    archivo = Path(__file__).with_name("version.txt")
    version = archivo.read_text(encoding="utf-8").strip() if archivo.exists() else "sin version"
    lineas = [f"**Version:** {version}"]
    lineas.append(f"**ffmpeg:** `{musica.ruta_ffmpeg() or 'NO ENCONTRADO'}`")
    voz = rep.voz
    if voz is None:
        lineas.append("**Voz:** sin conexion")
    else:
        canal = getattr(rep.canal_voz, "name", "?")
        lineas.append(
            f"**Voz:** {canal} | conectado={voz.is_connected()} | "
            f"sonando={voz.is_playing()} | pausa={voz.is_paused()}"
        )
    if rep.actual is None:
        lineas.append("**Pista:** ninguna")
    else:
        pos = rep._transcurrido()
        lineas.append(
            f"**Pista:** {rep.actual.titulo} — "
            f"{musica.mmss(pos)} / {musica.mmss(rep.actual.duracion)}"
        )
        tiene = bool(rep.actual.archivo and Path(rep.actual.archivo).exists())
        lineas.append(f"**Archivo en disco:** {'si' if tiene else 'no'}")
    lineas.append(f"**Cola:** {len(rep.cola)}")
    guardado = musica._leer_estado().get(str(interaction.guild.id))
    lineas.append(f"**Estado guardado:** {'si' if guardado else 'no'}")
    embed = discord.Embed(title="🔍 Diagnostico", description="\n".join(lineas), color=0x3498DB)
    await interaction.response.send_message(embed=embed, ephemeral=True)


def version_actual() -> str:
    """La version que esta corriendo, leida una sola vez."""
    global _VERSION
    if _VERSION is None:
        archivo = Path(__file__).with_name("version.txt")
        try:
            _VERSION = archivo.read_text(encoding="utf-8").strip() or "sin version"
        except OSError:
            _VERSION = "sin version"
    return _VERSION


def texto_presencia() -> str:
    """Lo que el bot muestra abajo del nombre."""
    if ajustes is not None and ajustes.en_mantenimiento():
        return f"🔧 mantenimiento · {version_actual()}"
    return f"{version_actual()} · /ayuda"


def tiempo_encendido() -> str:
    """Hace cuanto que arranco, en criollo."""
    segundos = int(time.time() - _ARRANQUE)
    dias, resto = divmod(segundos, 86400)
    horas, resto = divmod(resto, 3600)
    minutos = resto // 60
    if dias:
        return f"{dias} d {horas} h"
    if horas:
        return f"{horas} h {minutos} min"
    if minutos:
        return f"{minutos} min"
    return "recien arrancando"


def embeds_guia() -> list[discord.Embed]:
    """Guia publica: solo lo que puede usar cualquiera."""
    if guia is None:
        return []
    return guia.embeds_publicos(tree, plugins, version_actual())


@tree.command(
    name="ban-grooming",
    description="Banea al instante por grooming o acoso a menores",
)
@app_commands.describe(miembro="Quien", prueba="Que paso (queda guardado en el registro)")
@app_commands.default_permissions(ban_members=True)
async def comando_ban_grooming(
    interaction: discord.Interaction,
    miembro: discord.Member,
    prueba: str = "",
) -> None:
    problema = _no_puedo_tocar(interaction, miembro)
    if problema:
        await interaction.response.send_message(problema, ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    motivo = f"Grooming o acoso a menores. Reportado por {interaction.user}. {prueba}".strip()
    try:
        await miembro.ban(reason=motivo[:500], delete_message_days=7)
    except discord.Forbidden:
        await interaction.followup.send("No tengo permiso para banear.", ephemeral=True)
        return
    await registrar(
        interaction.guild,
        "BAN POR GROOMING",
        f"{miembro.mention} `{miembro}` baneado por {interaction.user.mention}\n"
        f"Motivo: {prueba or 'sin detalle'}",
        0x000000,
    )
    await interaction.followup.send(
        f"{miembro.mention} baneado. Sus mensajes de los últimos 7 días se borraron.",
        ephemeral=True,
    )


@tree.command(
    name="edad-faltantes",
    description="Muestra quien no eligio la edad y les manda un privado",
)
@app_commands.describe(avisar="Mandarles privado (por defecto si)")
@app_commands.default_permissions(ban_members=True)
async def comando_edad_faltantes(
    interaction: discord.Interaction, avisar: bool = True
) -> None:
    if edad is None:
        await interaction.response.send_message("Falta el archivo edad.py.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    pendientes = edad.faltantes(interaction.guild)
    if not pendientes:
        await interaction.followup.send("Todos eligieron su grupo de edad.", ephemeral=True)
        return
    lineas = []
    for miembro in pendientes[:25]:
        cuando = (
            f"<t:{int(miembro.joined_at.timestamp())}:R>" if miembro.joined_at else "?"
        )
        lineas.append(f"- {miembro.display_name} (entró {cuando})")
    texto = f"**Faltan {len(pendientes)}:**\n" + "\n".join(lineas)
    if avisar:
        llegaron, cerrados = await edad.avisar_faltantes(interaction.guild, repetir=True)
        texto += f"\n\nLes mandé el aviso a {len(llegaron)}."
        if cerrados:
            texto += (
                f" {len(cerrados)} tienen los privados cerrados: "
                + ", ".join(cerrados)
                + ". Avisales en el canal."
            )
    await interaction.followup.send(texto[:1900], ephemeral=True)


@tree.command(name="edad-panel", description="Publica el boton para elegir mayor o menor de 18")
@app_commands.default_permissions(moderate_members=True)
async def comando_edad_panel(interaction: discord.Interaction) -> None:
    if edad is None:
        await interaction.response.send_message("Falta el archivo edad.py.", ephemeral=True)
        return
    await interaction.response.send_message(
        embed=edad.embed_panel(), view=edad.PanelEdad()
    )


@tree.command(name="edad", description="Marca a alguien como mayor o menor de 18")
@app_commands.default_permissions(moderate_members=True)
@app_commands.describe(miembro="A quien", grupo="Que grupo le corresponde")
@app_commands.choices(
    grupo=[
        app_commands.Choice(name="Mayor de 18", value="18"),
        app_commands.Choice(name="Menor de 18", value="-18"),
    ]
)
@app_commands.default_permissions(administrator=True)
async def comando_edad(
    interaction: discord.Interaction,
    miembro: discord.Member,
    grupo: app_commands.Choice[str],
) -> None:
    if edad is None:
        await interaction.response.send_message("Falta el archivo edad.py.", ephemeral=True)
        return
    nombre = edad.ROL_ADULTO if grupo.value == "18" else edad.ROL_MENOR
    destino = edad.rol(interaction.guild, nombre)
    if destino is None:
        await interaction.response.send_message(
            f"Falta el rol `{nombre}` en el servidor.", ephemeral=True
        )
        return
    actuales = [r for r in miembro.roles if r.name in edad.GRUPOS]
    try:
        if actuales:
            await miembro.remove_roles(*actuales, reason="Cambio manual de grupo de edad")
        await miembro.add_roles(destino, reason=f"Cambio manual por {interaction.user}")
    except discord.Forbidden:
        await interaction.response.send_message(
            "No pude cambiarle el rol: revisá mi jerarquia.", ephemeral=True
        )
        return
    await interaction.response.send_message(
        f"{miembro.mention} quedo como **{nombre}**.", ephemeral=True
    )


@tree.command(name="radio-fija", description="Programa el dia y la hora de la radio semanal")
@app_commands.describe(
    dia="Que dia",
    hora="A que hora (0 a 23), hora argentina",
    minuto="Minuto (por defecto 0)",
    activo="Prender o apagar la radio automatica",
    aviso="Cuantos minutos antes avisar (0 = sin aviso)",
)
@app_commands.choices(
    dia=[app_commands.Choice(name=d.capitalize(), value=i) for i, d in enumerate(radio.DIAS)]
    if radio
    else []
)
@app_commands.default_permissions(administrator=True)
async def comando_radio_fija(
    interaction: discord.Interaction,
    dia: app_commands.Choice[int],
    hora: app_commands.Range[int, 0, 23],
    minuto: app_commands.Range[int, 0, 59] = 0,
    activo: bool = True,
    aviso: app_commands.Range[int, 0, 720] = 60,
) -> None:
    if radio is None:
        await interaction.response.send_message("Falta el archivo radio.py.", ephemeral=True)
        return
    datos = radio.cargar()
    datos.update({
        "dia": dia.value, "hora": hora, "minuto": minuto,
        "activo": activo, "aviso": aviso,
        "ultimo_aviso": "", "ultimo_arranque": "",
    })
    radio.guardar(datos)
    proxima = radio.proxima(datos)
    await interaction.response.send_message(
        f"Radio {'programada' if activo else 'apagada'} para **{radio.cuando(datos)}** "
        f"(hora argentina).\n"
        f"Proxima: <t:{int(proxima.timestamp())}:F>\n"
        f"Aviso previo: {'no' if not aviso else str(aviso) + ' minutos antes'}",
        ephemeral=True,
    )


@tree.command(name="radio-ahora", description="Arranca la radio ahora mismo (para probar)")
@app_commands.default_permissions(administrator=True)
async def comando_radio_ahora(interaction: discord.Interaction) -> None:
    if radio is None:
        await interaction.response.send_message("Falta el archivo radio.py.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    datos = radio.cargar()
    resultado = await radio.arrancar(interaction.guild, reproductor_de(interaction.guild), datos)
    await interaction.followup.send(f"Radio: {resultado}.", ephemeral=True)


@tree.command(name="radio-tema", description="Agrega, saca o lista los temas de la radio")
@app_commands.describe(accion="Que hacer", tema="El tema (link o nombre)")
@app_commands.choices(
    accion=[
        app_commands.Choice(name="Agregar", value="agregar"),
        app_commands.Choice(name="Sacar", value="sacar"),
        app_commands.Choice(name="Ver lista", value="ver"),
    ]
)
@app_commands.default_permissions(administrator=True)
async def comando_radio_tema(
    interaction: discord.Interaction,
    accion: app_commands.Choice[str],
    tema: str = "",
) -> None:
    if radio is None:
        await interaction.response.send_message("Falta el archivo radio.py.", ephemeral=True)
        return
    datos = radio.cargar()
    temas = datos["temas"]

    if accion.value == "ver":
        if not temas:
            await interaction.response.send_message("La radio no tiene temas.", ephemeral=True)
            return
        lista = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(temas))
        await interaction.response.send_message(
            f"**Temas de la radio ({len(temas)}):**\n{lista}"[:1900], ephemeral=True
        )
        return

    if not tema:
        await interaction.response.send_message("Falta el tema.", ephemeral=True)
        return

    if accion.value == "agregar":
        if tema in temas:
            await interaction.response.send_message("Ese tema ya está.", ephemeral=True)
            return
        temas.append(tema)
        radio.guardar(datos)
        await interaction.response.send_message(
            f"Agregado. La radio tiene {len(temas)} temas.", ephemeral=True
        )
        return

    encontrado = next((t for t in temas if tema.lower() in t.lower()), None)
    if encontrado is None:
        await interaction.response.send_message("No lo encontré en la lista.", ephemeral=True)
        return
    temas.remove(encontrado)
    radio.guardar(datos)
    await interaction.response.send_message(f"Saque `{encontrado}`.", ephemeral=True)


# canales donde va cada guia, en orden de preferencia
CANALES_GUIA = {
    "comandos": ("comandos", "comando", "guia", "guia-comandos", "comandos-bot"),
    "staff": ("staff", "mod-staff", "staff-general", "moderacion", "equipo"),
}


def _sin_acentos(texto: str) -> str:
    return "".join(
        letra for letra in unicodedata.normalize("NFKD", texto.casefold())
        if not unicodedata.combining(letra)
    )


def _buscar_canal(nombres) -> "discord.TextChannel | None":
    """El canal de la guia: primero el nombre exacto, despues el que lo contiene."""
    gremio = client.get_guild(SERVIDOR_PRINCIPAL) or (client.guilds[0] if client.guilds else None)
    if gremio is None:
        return None
    por_nombre = {}
    for canal in gremio.text_channels:
        por_nombre.setdefault(_sin_acentos(canal.name), canal)
    for nombre in nombres:
        if nombre in por_nombre:
            return por_nombre[nombre]

    candidatos = [
        canal
        for canal in gremio.text_channels
        if any(nombre in _sin_acentos(canal.name) for nombre in nombres)
    ]
    if not candidatos:
        return None
    candidatos.sort(key=lambda canal: len(canal.name))
    return candidatos[0]


async def _publicar_en(cual: str, canal) -> "discord.Message | None":
    """Manda la guia al canal o edita la que ya estaba, y la deja anotada."""
    embeds = guia.embeds_staff(tree, version_actual()) if cual == "staff" else embeds_guia()
    if not embeds:
        return None
    anotado = guia.leer().get(cual) or {}
    if anotado.get("canal") == canal.id and anotado.get("mensaje"):
        try:
            viejo = await canal.fetch_message(int(anotado["mensaje"]))
            return await viejo.edit(embeds=embeds)
        except Exception:  # noqa: BLE001
            pass
    mensaje = await canal.send(embeds=embeds)
    guia.recordar(cual, canal.id, mensaje.id)
    return mensaje


def _gremio_principal():
    return client.get_guild(SERVIDOR_PRINCIPAL) or (client.guilds[0] if client.guilds else None)


async def _estilo_arreglar() -> None:
    """Deja los roles de la tabla con emoji y mayuscula."""
    if estilo is None:
        return
    gremio = _gremio_principal()
    if gremio is None:
        return
    try:
        cambiados = await estilo.arreglar(gremio)
        if cambiados:
            log.info("Roles acomodados: %s", ", ".join(cambiados))
    except Exception as error:  # noqa: BLE001
        log.warning("No pude acomodar los roles: %s", error)


async def _cocinado_borrar_al_arrancar() -> None:
    """Saca el rol de desconectados del servidor.

    No lograba lo que se buscaba: Discord junta a todos los offline en la seccion
    "Desconectado" sin importar los roles, y esa etiqueta no se puede cambiar.
    """
    if cocinado is None:
        return
    gremio = _gremio_principal()
    if gremio is None:
        return
    if cocinado.rol(gremio) is None:
        return
    try:
        cuantos = await cocinado.borrar(gremio)
        log.info("Borre el rol de desconectados (lo tenian %s miembros)", cuantos)
    except Exception as error:  # noqa: BLE001
        log.warning("No pude borrar el rol de desconectados: %s", error)


async def _cocinado_pedido(verbo: str) -> str:
    """Consola del panel: 'cocinado' pasa lista y muestra el estado, 'quitar' limpia."""
    if cocinado is None:
        return "Falta cocinado.py."
    gremio = _gremio_principal()
    if gremio is None:
        return "No estoy en ningun servidor."

    if verbo == "quitar":
        cuantos = await cocinado.limpiar(gremio)
        return f"Le saque el rol a {cuantos}."
    if verbo == "borrar":
        cuantos = await cocinado.borrar(gremio)
        return f"Borre el rol (lo tenian {cuantos} miembros)."

    lineas = [f"Permiso de presencia: {'activo' if _HAY_PRESENCIAS else 'APAGADO'}"]
    cada = cocinado.rol(gremio)
    lineas.append(f"Rol: {'existe' if cada is not None else 'NO existe'}")
    lineas.append(f"Miembros: {len(gremio.members)}")
    lineas.append("Ojo: Discord junta a todos los offline en 'Desconectado' y no "
                  "deja cambiar ese texto. El rol no logra nada.")
    if cada is not None:
        lineas.append(f"Con el rol: {sum(1 for m in gremio.members if cada in m.roles)}")
        lineas.append(f"Mostrar por separado: {'si' if cada.hoist else 'NO'}")
        lineas.append(f"Posicion: {cada.position}")

    if not _HAY_PRESENCIAS:
        lineas.append(
            "El bot arranco sin el permiso. Cerra la ventana del bot y abrila de "
            "nuevo (no alcanza con reiniciar desde el panel)."
        )
        return "\n".join(lineas)

    datos = await cocinado.pasar_lista(gremio)
    if "error" in datos:
        lineas.append(f"Error: {datos['error']}")
        return "\n".join(lineas)
    lineas.append(f"Puestos: {datos['puestos']} | Sacados: {datos['sacados']}")
    return "\n".join(lineas)


async def _barrido_pedido(verbo: str) -> str:
    """Consola del panel: 'barrido on|off|ya'."""
    if barrido is None:
        return "Falta barrido.py."
    if verbo in ("on", "prender", "si"):
        barrido.prender(True)
        return "Barrido prendido: cada 6 horas borra mis mensajes de mas de 24 horas."
    if verbo in ("off", "apagar", "no"):
        barrido.prender(False)
        return "Barrido apagado."
    if verbo in ("ver", "revisar", "mirar"):
        gremio = _gremio_principal()
        if gremio is None:
            return "No estoy en ningun servidor."
        detalle = await barrido.revisar(gremio)
        if not detalle:
            return "No hay nada para borrar."
        return "Boraria en:\n" + "\n".join(detalle)
    if verbo in ("ya", "ahora", "correr"):
        gremio = _gremio_principal()
        if gremio is None:
            return "No estoy en ningun servidor."
        cuantos = await barrido.barrer(gremio, horas=0)
        return f"Barri y borre {cuantos} mensajes."
    estado = "prendido" if barrido.activo() else "apagado"
    return f"Barrido {estado}. Usa: barrido on | off | ver | ya"


async def _estilo_pedido() -> str:
    """Consola del panel: 'estilo' vuelve a aplicar la tabla de nombres."""
    if estilo is None:
        return "Falta estilo.py."
    gremio = _gremio_principal()
    if gremio is None:
        return "No estoy en ningun servidor."
    cambiados = await estilo.arreglar(gremio)
    if not cambiados:
        return "Ya estaban todos como corresponde."
    return "Acomodados: " + ", ".join(cambiados)


async def _acomodar_edades_pedido() -> str:
    """Desde la consola del panel: deja los roles de edad al fondo."""
    if edad is None:
        return "Falta edad.py."
    gremio = client.get_guild(SERVIDOR_PRINCIPAL) or (client.guilds[0] if client.guilds else None)
    if gremio is None:
        return "No estoy en ningun servidor."
    hechos = await edad.acomodar(gremio)
    return "\n".join(hechos) if hechos else "Ya estaban como secundarios."


async def _publicar_guia_pedida() -> str:
    """Desde la consola del panel: publica lo que falte y pone al dia lo que hay."""
    if guia is None:
        return "Falta guia.py."
    await _publicar_guias_iniciales()
    await _refrescar_guias()
    anotadas = guia.leer()
    partes = []
    for cual in CANALES_GUIA:
        anotado = anotadas.get(cual) or {}
        if anotado.get("canal"):
            partes.append(f"{cual}: <#{anotado['canal']}> mensaje {anotado.get('mensaje')}")
        else:
            partes.append(f"{cual}: sin publicar")
    return "\n".join(partes)


async def _publicar_guias_iniciales() -> None:
    """Si nunca se publicaron, las pone en #comandos y #staff sin que nadie las pida."""
    if guia is None:
        return
    anotadas = guia.leer()
    for cual, nombres in CANALES_GUIA.items():
        if (anotadas.get(cual) or {}).get("mensaje"):
            continue
        canal = _buscar_canal(nombres)
        if canal is None:
            log.info("No encontre el canal de la guia de %s (%s)", cual, ", ".join(nombres))
            continue
        try:
            mensaje = await _publicar_en(cual, canal)
            if mensaje is not None:
                log.info("Guia de %s publicada en #%s", cual, canal.name)
        except Exception as error:  # noqa: BLE001
            log.warning("No pude publicar la guia de %s en #%s: %s", cual, canal.name, error)


async def _publicar_guia(interaction: discord.Interaction, cual: str, canal=None) -> None:
    """Publica la guia en el canal que pida y la deja anotada."""
    if guia is None:
        await interaction.response.send_message("Falta guia.py.", ephemeral=True)
        return
    destino = canal or interaction.channel
    await interaction.response.defer(ephemeral=True)
    try:
        mensaje = await _publicar_en(cual, destino)
    except Exception as error:  # noqa: BLE001
        await interaction.followup.send(f"No pude publicarla: {error}", ephemeral=True)
        return
    if mensaje is None:
        await interaction.followup.send("No tengo comandos para mostrar.", ephemeral=True)
        return
    await interaction.followup.send(
        f"Guia publicada en {destino.mention}. La actualizo sola en cada version.",
        ephemeral=True,
    )


@tree.command(name="comandos", description="Muestra la guia de comandos del servidor")
@app_commands.describe(canal="Donde publicarla (si no, en este canal)")
async def comando_comandos(
    interaction: discord.Interaction, canal: discord.TextChannel = None
) -> None:
    await _publicar_guia(interaction, "comandos", canal)


@tree.command(
    name="comandos-staff",
    description="Publica la guia de moderacion y administracion para el equipo",
)
@app_commands.describe(canal="Donde publicarla (si no, en este canal)")
@app_commands.default_permissions(moderate_members=True)
async def comando_comandos_staff(
    interaction: discord.Interaction, canal: discord.TextChannel = None
) -> None:
    await _publicar_guia(interaction, "staff", canal)


@tree.command(name="colores", description="Publica el menu de colores de nombre")
@app_commands.default_permissions(administrator=True)
async def comando_colores(interaction: discord.Interaction) -> None:
    if colores is None:
        await interaction.response.send_message("Falta el archivo colores.py.", ephemeral=True)
        return
    await interaction.response.send_message(
        embed=colores.embed_panel(), view=colores.Selector(db_donadores)
    )


@tree.command(name="ticket-panel", description="Publica el panel de donaciones con el boton")
@app_commands.default_permissions(moderate_members=True)
async def comando_ticket_panel(interaction: discord.Interaction) -> None:
    if tickets is None:
        await interaction.response.send_message("Falta el archivo tickets.py.", ephemeral=True)
        return
    await interaction.response.send_message(
        embed=tickets.embed_panel(), view=tickets.PanelTicket()
    )


@tree.command(name="ranking", description="Ranking de donadores del servidor")
async def comando_ranking(interaction: discord.Interaction) -> None:
    if db_donadores is None:
        await interaction.response.send_message("Falta el archivo donaciones.py.", ephemeral=True)
        return
    filas = donaciones.resumen(db_donadores, interaction.guild.id)
    if not filas:
        await interaction.response.send_message(
            "Todavia no hay donaciones anotadas.", ephemeral=True
        )
        return
    medallas = ["🥇", "🥈", "🥉"]
    lineas = []
    for puesto, (user_id, total, veces, _ultimo) in enumerate(filas[:10]):
        marca = medallas[puesto] if puesto < 3 else f"`{puesto + 1}.`"
        pagos = "pago" if veces == 1 else "pagos"
        lineas.append(f"{marca} <@{user_id}> — **{total} dias** en {veces} {pagos}")
    embed = discord.Embed(
        title="🏆 Donadores",
        description="\n".join(lineas),
        color=0xF1C40F,
    )
    embed.set_footer(text="Gracias por bancar el servidor 🍮")
    await interaction.response.send_message(embed=embed)


@tree.command(name="encuesta", description="Crea una encuesta con botones")
@app_commands.describe(pregunta="La pregunta", opciones="Opciones separadas con |")
async def comando_encuesta(
    interaction: discord.Interaction, pregunta: str, opciones: str
) -> None:
    if comunidad is None:
        await interaction.response.send_message("Falta el archivo comunidad.py.", ephemeral=True)
        return
    lista = [opcion.strip() for opcion in opciones.split("|") if opcion.strip()]
    if len(lista) < 2:
        await interaction.response.send_message(
            "Pone al menos 2 opciones separadas con `|`.\n"
            "Ejemplo: `Minecraft | Valorant | CS2`",
            ephemeral=True,
        )
        return
    lista = lista[:5]
    ident = comunidad.crear_encuesta(
        pregunta, lista, interaction.user.display_name, interaction.user.id
    )
    if ident is None:
        await interaction.response.send_message(
            "Ya tenés varias encuestas abiertas. Esperá a que se cierren.", ephemeral=True
        )
        return
    embed = comunidad.embed_encuesta(ident)
    await interaction.response.send_message(
        embed=embed, view=comunidad.VistaEncuesta(ident)
    )


@tree.command(name="recordar", description="Te aviso en un rato")
@app_commands.describe(tiempo="Ejemplo: 10m, 2h, 1d", mensaje="De que te tengo que avisar")
async def comando_recordar(
    interaction: discord.Interaction, tiempo: str, mensaje: str
) -> None:
    if comunidad is None:
        await interaction.response.send_message("Falta el archivo comunidad.py.", ephemeral=True)
        return
    segundos = comunidad.leer_duracion(tiempo)
    if not segundos or segundos < 10:
        await interaction.response.send_message(
            "Usa algo como `10m`, `2h` o `1d`.", ephemeral=True
        )
        return
    if comunidad.cuantos_recordatorios(
        interaction.user.id
    ) >= comunidad.MAX_RECORDATORIOS_POR_PERSONA:
        await interaction.response.send_message(
            "Ya tenés muchos recordatorios esperando. Esperá a que se cumpla alguno.",
            ephemeral=True,
        )
        return
    cuando = time.time() + segundos
    comunidad.agregar_recordatorio(
        interaction.user.id, interaction.channel_id, interaction.guild_id, cuando, mensaje
    )
    await interaction.response.send_message(
        f"Listo. Te aviso <t:{int(cuando)}:R> ({tiempo}).", ephemeral=True
    )


@tree.command(name="cumple", description="Guarda tu cumpleanos")
@app_commands.describe(fecha="Dia y mes, por ejemplo 15/03")
async def comando_cumple(interaction: discord.Interaction, fecha: str) -> None:
    if comunidad is None:
        await interaction.response.send_message("Falta el archivo comunidad.py.", ephemeral=True)
        return
    try:
        dia, mes = [int(parte) for parte in fecha.replace("-", "/").split("/")]
        date(2024, mes, dia)
    except Exception:
        await interaction.response.send_message(
            "Pone la fecha asi: `15/03` (dia/mes).", ephemeral=True
        )
        return
    comunidad.guardar_cumple(interaction.guild_id, interaction.user.id, dia, mes)
    await interaction.response.send_message(
        f"Anotado: **{dia:02d}/{mes:02d}** 🎂", ephemeral=True
    )


@tree.command(name="contador", description="Canal que muestra la cantidad de miembros")
@app_commands.describe(canal="Canal a renombrar (vacio para apagarlo)")
@app_commands.default_permissions(administrator=True)
async def comando_contador(
    interaction: discord.Interaction, canal: discord.VoiceChannel | None = None
) -> None:
    if comunidad is None:
        await interaction.response.send_message("Falta el archivo comunidad.py.", ephemeral=True)
        return
    if canal is None:
        comunidad.guardar_canal_contador(interaction.guild_id, None)
        await interaction.response.send_message("Contador apagado.", ephemeral=True)
        return
    comunidad.guardar_canal_contador(interaction.guild_id, canal.id)
    try:
        await canal.edit(name=comunidad.nombre_contador(interaction.guild), reason="Contador")
    except discord.HTTPException as error:
        await interaction.response.send_message(
            f"No pude renombrar el canal: `{error}`", ephemeral=True
        )
        return
    await interaction.response.send_message(
        f"Listo, voy a mantener {canal.mention} actualizado.", ephemeral=True
    )


async def _responder(interaction: discord.Interaction, texto: str) -> None:
    """Contesta sin romper: si la interaccion vencio (10062), no ensucia el log."""
    try:
        await interaction.followup.send(texto, ephemeral=True)
    except discord.HTTPException as error:
        log.warning("No pude contestar el comando: %s", error)


@tree.command(name="actualizar", description="Busca actualizaciones del bot ahora mismo")
@app_commands.default_permissions(administrator=True)
async def comando_actualizar(interaction: discord.Interaction) -> None:
    await interaction.response.defer(ephemeral=True)
    local = actualizar.version_local()
    try:
        remota = await asyncio.to_thread(actualizar.version_remota)
    except Exception as error:
        await interaction.followup.send(
            f"**No pude consultar GitHub**\nVersion actual: `{local}`\n"
            f"Error: `{error!r}`",
            ephemeral=True,
        )
        return
    if remota == local:
        await interaction.followup.send(f"Ya estas al dia: `{local}`", ephemeral=True)
        return
    aplicado = await asyncio.to_thread(actualizar.buscar)
    if not aplicado:
        await _responder(interaction,
            f"Hay una version nueva (`{remota}`) pero no pude instalarla. "
            "Fijate el mensaje en la consola del bot.")
        return
    if actualizar.caliente():
        recargar_calientes()
        total = await _sincronizar_arbol()
        await _responder(
            interaction,
            f"Actualizado a `{remota}` sin reiniciar. "
            f"Recargue {total} comandos y no corte la musica.",
        )
        return
    await _responder(interaction, f"Actualizado a `{remota}`. Reiniciando...")
    for rep in reproductores.values():
        rep.guardar_estado()
    await _despedir_voz()
    try:
        await client.close()
    finally:
        actualizar.reiniciar()


@tree.command(name="nivel", description="Muestra tu nivel, tu XP y tu puesto en el servidor")
@app_commands.describe(usuario="Consultar el nivel de otra persona")
async def comando_nivel(interaction: discord.Interaction, usuario: discord.Member | None = None) -> None:
    objetivo = usuario or interaction.user
    guild_id = interaction.guild.id
    xp_total, nivel = niveles.fila(db, guild_id, objetivo.id)
    dentro = niveles.nivel_desde_xp(xp_total)[1]
    necesario = niveles.xp_para_nivel(nivel)
    puesto = niveles.puesto(db, guild_id, objetivo.id)

    lleno = int(12 * dentro / necesario)
    barra = "#" * lleno + "-" * (12 - lleno)

    embed = discord.Embed(
        title=f"Nivel de {objetivo.display_name}",
        color=objetivo.color if getattr(objetivo, "color", None) else 0xF1C40F,
    )
    embed.set_thumbnail(url=objetivo.display_avatar.url)
    embed.add_field(name="Nivel", value=f"**{nivel}**", inline=True)
    embed.add_field(name="XP total", value=f"{xp_total:,}".replace(",", "."), inline=True)
    embed.add_field(name="Puesto", value=f"#{puesto}" if puesto else "sin actividad", inline=True)
    embed.add_field(
        name=f"Progreso al nivel {nivel + 1}",
        value=f"`{barra}` {dentro}/{necesario} XP",
        inline=False,
    )
    siguiente = next((n for n in sorted(RECOMPENSAS) if n > nivel), None)
    if siguiente:
        embed.set_footer(text=f"Al nivel {siguiente} desbloqueas un rol nuevo")
    await interaction.response.send_message(embed=embed)


@tree.command(name="top", description="Los 10 miembros mas activos del servidor")
async def comando_top(interaction: discord.Interaction) -> None:
    filas = niveles.ranking(db, interaction.guild.id, 10)
    if not filas:
        await interaction.response.send_message("Todavia no hay actividad registrada.")
        return

    lineas = []
    medallas = {1: "1.", 2: "2.", 3: "3."}
    for posicion, (user_id, xp, nivel) in enumerate(filas, start=1):
        miembro = interaction.guild.get_member(user_id)
        nombre = miembro.display_name if miembro else f"<@{user_id}>"
        prefijo = medallas.get(posicion, f"{posicion}.")
        lineas.append(f"{prefijo} **{nombre}** - nivel {nivel} - {xp:,} XP".replace(",", "."))

    embed = discord.Embed(
        title="Ranking de actividad",
        description="\n".join(lineas),
        color=0xF1C40F,
    )
    await interaction.response.send_message(embed=embed)


# ---------- musica ----------
reproductores: dict[int, musica.Reproductor] = {}
_ultima_reconexion: dict[int, float] = {}


def reproductor_de(guild: discord.Guild) -> musica.Reproductor:
    if guild.id not in reproductores:
        reproductores[guild.id] = musica.Reproductor(client)
    return reproductores[guild.id]


async def mandar_controles(interaction: discord.Interaction, silencioso: bool = False) -> None:
    """Panel de musica privado: solo lo ve quien lo pide."""
    guild = interaction.guild
    if guild is None:
        return
    if guild.id in musica.GUILDS_PRIVADOS and not musica.es_donador(interaction.user):
        if not silencioso:
            await interaction.followup.send(
                "Los botones son para 💎 Donador. Igual podes pedir temas con /play.",
                ephemeral=True,
            )
        return
    rep = reproductor_de(guild)
    vista = musica.Panel(rep, efimero=True)
    rep._ajustar_vista(vista)
    await interaction.followup.send(content=rep.texto_panel(), view=vista, ephemeral=True)


@tree.command(name="controles", description="Panel de musica privado con los botones")
async def comando_controles(interaction: discord.Interaction) -> None:
    await interaction.response.defer(ephemeral=True)
    await mandar_controles(interaction)


@tree.command(name="panel", description="Fija este canal para la tarjeta de musica")
@app_commands.default_permissions(manage_guild=True)
async def comando_panel(interaction: discord.Interaction) -> None:
    rep = reproductor_de(interaction.guild)
    rep.canal_texto = interaction.channel
    rep.panel = None
    rep.panel_donadores = None
    musica.guardar_canal_panel(interaction.guild.id, interaction.channel.id)
    await interaction.response.send_message(
        f"Listo. La tarjeta de musica va a aparecer en {interaction.channel.mention}, "
        "sin importar en que sala de voz estes.",
        ephemeral=True,
    )
    if rep.actual is not None:
        await rep._mostrar_panel()


# topes anti-abuso: una lista de YouTube puede traer cientos de temas y llenar el disco
LIMITE_POR_PEDIDO = 25
LIMITE_COLA = 100
LIMITE_POR_PERSONA = 20


@tree.command(name="play", description="Reproduce una cancion, un enlace o una lista")
@app_commands.describe(consulta="Nombre de la cancion, enlace de video o enlace de lista")
async def comando_play(interaction: discord.Interaction, consulta: str) -> None:
    if (
        estado is not None
        and interaction.guild is not None
        and estado.ocupado_por(interaction.guild.id) == "trivia"
    ):
        await interaction.response.send_message(
            "Hay una trivia andando y usa el mismo reproductor. "
            "Espera a que termine y volve a pedir el tema.",
            ephemeral=True,
        )
        return
    if interaction.user.voice is None or interaction.user.voice.channel is None:
        await interaction.response.send_message("Primero entra a un canal de voz.", ephemeral=True)
        return
    await interaction.response.defer()
    rep = reproductor_de(interaction.guild)
    try:
        await rep.asegurar_conexion(interaction.user.voice.channel)
        pistas = await rep.buscar(consulta)
        if not pistas:
            await interaction.followup.send("No encontre nada con eso.", ephemeral=True)
            return
        if len(pistas) > LIMITE_POR_PEDIDO:
            await interaction.followup.send(
                f"Eso trae {len(pistas)} temas. Te agrego los primeros "
                f"{LIMITE_POR_PEDIDO}.",
                ephemeral=True,
            )
            pistas = pistas[:LIMITE_POR_PEDIDO]
        if len(rep.cola) >= LIMITE_COLA:
            await interaction.followup.send(
                f"La cola ya tiene {LIMITE_COLA} temas. Espera a que suene algo "
                "o usa `/parar` para vaciarla.",
                ephemeral=True,
            )
            return
        suyas = sum(
            1 for pista in rep.cola
            if getattr(pista, "pedido_por", "") == interaction.user.display_name
        )
        if suyas >= LIMITE_POR_PERSONA:
            await interaction.followup.send(
                f"Ya tenes {LIMITE_POR_PERSONA} temas en la cola. "
                "Deja sonar algunos antes de pedir mas.",
                ephemeral=True,
            )
            return
        await rep.encolar(pistas, interaction.channel, interaction.user.display_name)
    except Exception as error:
        if musica.es_error_de_verificacion(error):
            await interaction.followup.send(
                "YouTube pidio verificacion de cuenta.\n"
                "Exporta tus cookies de YouTube y guardalas como `cookies.txt` "
                "en la carpeta del bot, al lado de `Iniciar Bot.bat`. "
                "Despues reinicia el bot.",
                ephemeral=True,
            )
            return
        await interaction.followup.send(f"No pude reproducir eso: `{error}`", ephemeral=True)
        return

    if len(pistas) > 1:
        texto = f"➕ {len(pistas)} temas agregados a la cola"
    else:
        texto = f"➕ {pistas[0].titulo}"
    await interaction.followup.send(texto, ephemeral=True)
    await mandar_controles(interaction, silencioso=True)


@tree.command(name="cola", description="Muestra lo que esta sonando y lo que sigue")
async def comando_cola(interaction: discord.Interaction) -> None:
    rep = reproductor_de(interaction.guild)
    if not rep.actual and not rep.cola:
        await interaction.response.send_message("No hay nada reproduciendose.", ephemeral=True)
        return
    lineas = []
    if rep.actual:
        lineas.append(f"**Sonando:** {rep.actual.titulo}")
    if rep.cola:
        lineas.append("**Sigue:**")
        for i, pista in enumerate(list(rep.cola)[:10], start=1):
            lineas.append(f"{i}. {pista.titulo}")
        if len(rep.cola) > 10:
            lineas.append(f"… y {len(rep.cola) - 10} mas")
    await interaction.response.send_message("\n".join(lineas))


@tree.command(name="pausa", description="Pausa la musica, o la reanuda si estaba en pausa")
async def comando_pausa(interaction: discord.Interaction) -> None:
    rep = reproductor_de(interaction.guild)
    await interaction.response.send_message(await rep.alternar_pausa(), ephemeral=True, delete_after=4)


@tree.command(name="saltar", description="Pasa a la siguiente cancion de la cola")
async def comando_saltar(interaction: discord.Interaction) -> None:
    rep = reproductor_de(interaction.guild)
    anterior = await rep.saltar()
    texto = f"Saltada: **{anterior}**" if anterior else "No hay nada sonando."
    await interaction.response.send_message(texto)


@tree.command(name="parar", description="Detiene la musica y vacia la cola")
async def comando_parar(interaction: discord.Interaction) -> None:
    rep = reproductor_de(interaction.guild)
    await rep.detener()
    await interaction.response.send_message("Musica detenida y cola vaciada.")


@tree.command(name="salir", description="Saca al bot del canal de voz")
async def comando_salir(interaction: discord.Interaction) -> None:
    rep = reproductor_de(interaction.guild)
    await rep.desconectar()
    await interaction.response.send_message("Listo, sali del canal de voz.")


# ---------- filtro de audio y memes ----------
FILTROS_MUSICA = ("ninguno", "bassboost", "nightcore", "vaporwave", "8d", "radio", "cafe")


@tree.command(name="filtro", description="Cambia el filtro de audio de la musica (bassboost, nightcore...)")
@app_commands.describe(nombre="Que efecto querés")
@app_commands.choices(
    nombre=[app_commands.Choice(name=nombre, value=nombre) for nombre in FILTROS_MUSICA]
)
async def comando_filtro(
    interaction: discord.Interaction,
    nombre: app_commands.Choice[str],
) -> None:
    if musica is None:
        await interaction.response.send_message("La musica no esta disponible.", ephemeral=True)
        return
    if interaction.user.voice is None or interaction.user.voice.channel is None:
        await interaction.response.send_message("Primero entra a un canal de voz.", ephemeral=True)
        return
    rep = reproductor_de(interaction.guild)
    aplicado = rep.fijar_filtro(nombre.value)
    if aplicado == "ninguno":
        texto = "Saque el filtro: suena normal."
    else:
        texto = f"Filtro **{aplicado}** puesto. Si estaba sonando algo, lo retome donde iba."
    await interaction.response.send_message(texto)


PLANTILLAS_MEME = (
    ("drake", "Drake"),
    ("db", "Novio distraído"),
    ("fine", "This is fine"),
    ("buzz", "Buzz y los memes"),
    ("success", "Éxito"),
    ("gru", "El plan de Gru"),
    ("doge", "Doge"),
    ("rollsafe", "Pensador"),
)


def _texto_meme(texto: str) -> str:
    """Lo que la API de memes entiende: sin acentos, con _ en vez de espacios."""
    plano = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    plano = re.sub(r"[^A-Za-z0-9\- ]", "", plano).strip()
    return plano.replace(" ", "_").replace("-", "--") or "_"


@tree.command(name="meme", description="Arma un meme con una plantilla y dos textos")
@app_commands.describe(arriba="Texto de arriba", abajo="Texto de abajo")
@app_commands.choices(
    plantilla=[app_commands.Choice(name=rotulo, value=clave) for clave, rotulo in PLANTILLAS_MEME]
)
async def comando_meme(
    interaction: discord.Interaction,
    arriba: str,
    abajo: str = "",
    plantilla: app_commands.Choice[str] | None = None,
) -> None:
    clave = plantilla.value if plantilla is not None else "drake"
    enlace = (
        f"https://api.memegen.link/images/{clave}/"
        f"{_texto_meme(arriba)}/{_texto_meme(abajo)}.png?width=700"
    )
    embed = discord.Embed(color=0xF1C40F)
    embed.set_image(url=enlace)
    embed.set_footer(text=f"Pedido por {interaction.user.display_name}")
    await interaction.response.send_message(embed=embed)


# ---------- moderacion ----------
def tiene(interaction: discord.Interaction, **permisos: bool) -> bool:
    p = interaction.user.guild_permissions
    return p.administrator or all(getattr(p, nombre, False) for nombre, valor in permisos.items() if valor)


async def negar(interaction: discord.Interaction, permiso: str) -> None:
    await interaction.response.send_message(
        f"Necesitas el permiso **{permiso}** para usar esto.", ephemeral=True
    )


@tree.command(name="borrar", description="Borra los ultimos mensajes del canal")
@app_commands.describe(cantidad="Cuantos mensajes borrar (1 a 100)")
@app_commands.default_permissions(manage_messages=True)
async def comando_borrar(interaction: discord.Interaction, cantidad: app_commands.Range[int, 1, 100]) -> None:
    if not tiene(interaction, manage_messages=True):
        await negar(interaction, "Gestionar mensajes")
        return
    await interaction.response.defer(ephemeral=True)
    borrados = await interaction.channel.purge(limit=cantidad)
    await interaction.followup.send(f"Borre {len(borrados)} mensajes.", ephemeral=True)


def _no_puedo_tocar(interaction: discord.Interaction, miembro: discord.Member) -> str:
    """Motivo por el que quien ejecuta no puede sancionar a ese miembro. Vacio = puede.

    Sin esto un moderador podia banear al dueño o a alguien de mas jerarquia: el
    bot tiene rol alto, asi que Discord lo dejaba pasar.
    """
    if miembro.id == interaction.user.id:
        return "No te podés sancionar a vos mismo."
    if client.user is not None and miembro.id == client.user.id:
        return "Ese soy yo."
    if miembro.id == interaction.guild.owner_id:
        return "No puedo tocar al dueño del servidor."
    if interaction.user.id != interaction.guild.owner_id:
        if miembro.top_role >= interaction.user.top_role:
            return "Ese rol está arriba o igual al tuyo."
    if miembro.top_role >= interaction.guild.me.top_role:
        return "Su rol está arriba del mío."
    return ""


@tree.command(name="expulsar", description="Expulsa a un miembro del servidor")
@app_commands.describe(usuario="A quien expulsar", motivo="Por que")
@app_commands.default_permissions(kick_members=True)
async def comando_expulsar(interaction: discord.Interaction, usuario: discord.Member, motivo: str = "sin motivo") -> None:
    if not tiene(interaction, kick_members=True):
        await negar(interaction, "Expulsar miembros")
        return
    problema = _no_puedo_tocar(interaction, usuario)
    if problema:
        await interaction.response.send_message(problema, ephemeral=True)
        return
    try:
        await usuario.kick(reason=motivo)
    except discord.Forbidden:
        await interaction.response.send_message("No pude expulsarlo: su rol esta por encima del mio.", ephemeral=True)
        return
    await interaction.response.send_message(f"Expulsado **{usuario}**. Motivo: {motivo}")


@tree.command(name="banear", description="Banea a un miembro del servidor")
@app_commands.describe(usuario="A quien banear", motivo="Por que")
@app_commands.default_permissions(ban_members=True)
async def comando_banear(interaction: discord.Interaction, usuario: discord.Member, motivo: str = "sin motivo") -> None:
    if not tiene(interaction, ban_members=True):
        await negar(interaction, "Banear miembros")
        return
    problema = _no_puedo_tocar(interaction, usuario)
    if problema:
        await interaction.response.send_message(problema, ephemeral=True)
        return
    try:
        await usuario.ban(reason=motivo, delete_message_days=0)
    except discord.Forbidden:
        await interaction.response.send_message("No pude banearlo: su rol esta por encima del mio.", ephemeral=True)
        return
    await interaction.response.send_message(f"Baneado **{usuario}**. Motivo: {motivo}")


@tree.command(name="silenciar", description="Silencia temporalmente a un miembro")
@app_commands.describe(usuario="A quien silenciar", minutos="Duracion en minutos", motivo="Por que")
@app_commands.default_permissions(moderate_members=True)
async def comando_silenciar(
    interaction: discord.Interaction,
    usuario: discord.Member,
    minutos: app_commands.Range[int, 1, 10080] = 10,
    motivo: str = "sin motivo",
) -> None:
    if not tiene(interaction, moderate_members=True):
        await negar(interaction, "Silenciar miembros")
        return
    problema = _no_puedo_tocar(interaction, usuario)
    if problema:
        await interaction.response.send_message(problema, ephemeral=True)
        return
    try:
        await usuario.timeout(datetime.timedelta(minutes=minutos), reason=f"{interaction.user}: {motivo}")
    except discord.Forbidden:
        await interaction.response.send_message("No pude silenciarlo: su rol esta por encima del mio.", ephemeral=True)
        return
    await interaction.response.send_message(f"**{usuario}** silenciado por {minutos} minutos. Motivo: {motivo}")


# ---------- advertencias ----------
def _fecha(marca: float) -> str:
    return discord.utils.format_dt(
        datetime.datetime.fromtimestamp(marca, datetime.timezone.utc), "d"
    )


@tree.command(name="warn", description="Le pone una advertencia a un miembro (a las 3 se silencia solo)")
@app_commands.describe(usuario="A quien advertir", motivo="Por que")
@app_commands.default_permissions(moderate_members=True)
async def comando_warn(
    interaction: discord.Interaction,
    usuario: discord.Member,
    motivo: str = "sin motivo",
) -> None:
    if not tiene(interaction, moderate_members=True):
        await negar(interaction, "Advertir miembros")
        return
    if moderacion is None:
        await interaction.response.send_message(
            "Falta el archivo moderacion.py en la carpeta del bot.", ephemeral=True
        )
        return
    if usuario.bot:
        await interaction.response.send_message("Los bots no juntan advertencias.", ephemeral=True)
        return
    problema = _no_puedo_tocar(interaction, usuario)
    if problema:
        await interaction.response.send_message(problema, ephemeral=True)
        return

    total = moderacion.agregar(interaction.guild.id, usuario.id, interaction.user.id, motivo)
    partes = [f"**{usuario}** tiene **{total}** advertencia(s). Motivo: {motivo}"]
    silenciado = False
    if moderacion.toca_silenciar(total):
        try:
            await usuario.timeout(
                datetime.timedelta(minutes=moderacion.MINUTOS_SILENCIO),
                reason=f"{total} advertencias: {motivo}",
            )
            silenciado = True
            partes.append(
                f"Llego a {total} y lo silencie {moderacion.MINUTOS_SILENCIO} minutos."
            )
        except discord.Forbidden:
            partes.append("No pude silenciarlo: su rol esta por encima del mio.")
        except discord.HTTPException as error:
            partes.append(f"No pude silenciarlo ({error}).")
    else:
        faltan = moderacion.LIMITE_SILENCIO - (total % moderacion.LIMITE_SILENCIO)
        partes.append(f"Con {faltan} mas lo silencio solo.")

    await interaction.response.send_message("\n".join(partes))
    await registrar(
        interaction.guild,
        "Advertencia",
        f"{usuario.mention} `{usuario.id}` — {total} en total"
        f"{' (silenciado)' if silenciado else ''}\nMotivo: {motivo}\nPor: {interaction.user}",
        0xE67E22 if not silenciado else 0xC0392B,
    )


@tree.command(name="warns", description="Muestra el historial de advertencias de un miembro")
@app_commands.describe(usuario="De quien querés ver las advertencias")
@app_commands.default_permissions(moderate_members=True)
async def comando_warns(
    interaction: discord.Interaction,
    usuario: discord.Member,
) -> None:
    if not tiene(interaction, moderate_members=True):
        await negar(interaction, "Ver advertencias")
        return
    if moderacion is None:
        await interaction.response.send_message("Falta moderacion.py.", ephemeral=True)
        return
    filas = moderacion.listar(interaction.guild.id, usuario.id)
    if not filas:
        await interaction.response.send_message(
            f"**{usuario}** no tiene advertencias. Bien ahi.", ephemeral=True
        )
        return
    lineas = [
        f"`{numero}.` {_fecha(fila['cuando'])} — {fila['motivo']} (por <@{fila['por']}>)"
        for numero, fila in enumerate(filas, 1)
    ]
    embed = discord.Embed(
        title=f"Advertencias de {usuario.display_name}",
        description="\n".join(lineas)[:4000],
        color=0xE67E22,
    )
    embed.set_footer(text=f"{len(filas)} en total · /unwarn para sacar una")
    await interaction.response.send_message(embed=embed, ephemeral=True)


@tree.command(name="unwarn", description="Saca una advertencia (o todas) de un miembro")
@app_commands.describe(usuario="A quien", numero="Cual sacar (vacío = todas)")
@app_commands.default_permissions(moderate_members=True)
async def comando_unwarn(
    interaction: discord.Interaction,
    usuario: discord.Member,
    numero: app_commands.Range[int, 1, 999] | None = None,
) -> None:
    if not tiene(interaction, moderate_members=True):
        await negar(interaction, "Sacar advertencias")
        return
    if moderacion is None:
        await interaction.response.send_message("Falta moderacion.py.", ephemeral=True)
        return
    sacadas = moderacion.quitar(interaction.guild.id, usuario.id, numero)
    if not sacadas:
        await interaction.response.send_message(
            "No encontre esa advertencia (mira `/warns`).", ephemeral=True
        )
        return
    quedan = moderacion.total(interaction.guild.id, usuario.id)
    await interaction.response.send_message(
        f"Saque {sacadas} advertencia(s) de **{usuario}**. Le quedan {quedan}."
    )
    await registrar(
        interaction.guild,
        "Advertencia quitada",
        f"{usuario.mention} — le quedan {quedan}\nPor: {interaction.user}",
        0x2ECC71,
    )


# ---------- utilidad ----------
@tree.command(name="ping", description="Muestra la latencia del bot")
async def comando_ping(interaction: discord.Interaction) -> None:
    arranque = time.perf_counter()
    await asyncio.sleep(0)
    atraso = (time.perf_counter() - arranque) * 1000
    peor = latencia.peor() if latencia is not None else 0.0
    red = client.latency
    ping = round(red * 1000) if red == red else 0  # nan cuando todavia no hay conexion
    await interaction.response.send_message(
        f"Latencia: **{ping} ms**\n"
        f"Bucle: **{atraso:.1f} ms** (peor: {peor:.0f} ms)"
    )


@tree.command(name="ia", description="Preguntale algo a la IA")
@app_commands.describe(pregunta="Lo que queres saber")
async def comando_ia(interaction: discord.Interaction, pregunta: str) -> None:
    if ia is None:
        await interaction.response.send_message("La IA no esta disponible.", ephemeral=True)
        return
    if not _es_admin_ia(interaction.user, interaction.guild):
        permitido, motivo = ia.puede_usar(interaction.user.id)
        if not permitido:
            await interaction.response.send_message(motivo, ephemeral=True)
            return
    await interaction.response.defer()
    respuesta = await ia.responder_con_acciones(
        pregunta, interaction.guild, interaction.user, canal=interaction.channel_id or 0
    )
    await interaction.followup.send(
        respuesta[:1900], allowed_mentions=discord.AllowedMentions.none()
    )
    problemas = ("No pude usar la IA", "La clave de la IA", "La IA devolvió", "No pude hablar con la IA")
    if not ia.configurada() or respuesta.startswith(problemas):
        await interaction.followup.send(ia.diagnostico(), ephemeral=True)


@tree.command(name="servidor", description="Informacion del servidor")
async def comando_servidor(interaction: discord.Interaction) -> None:
    g = interaction.guild
    embed = discord.Embed(title=g.name, color=0xF1C40F)
    if g.icon:
        embed.set_thumbnail(url=g.icon.url)
    embed.add_field(name="Miembros", value=g.member_count, inline=True)
    embed.add_field(name="Canales", value=len(g.channels), inline=True)
    embed.add_field(name="Roles", value=len(g.roles), inline=True)
    embed.add_field(name="Dueño", value=f"<@{g.owner_id}>", inline=True)
    embed.add_field(name="Creado", value=g.created_at.strftime("%d/%m/%Y"), inline=True)
    await interaction.response.send_message(embed=embed)


@tree.command(name="usuario", description="Informacion de un miembro")
@app_commands.describe(usuario="De quien ver la ficha")
async def comando_usuario(interaction: discord.Interaction, usuario: discord.Member | None = None) -> None:
    m = usuario or interaction.user
    xp_total, nivel = niveles.fila(db, interaction.guild.id, m.id)
    embed = discord.Embed(title=m.display_name, color=m.color or 0xF1C40F)
    embed.set_thumbnail(url=m.display_avatar.url)
    embed.add_field(name="Se unio", value=m.joined_at.strftime("%d/%m/%Y") if m.joined_at else "-", inline=True)
    embed.add_field(name="Nivel", value=nivel, inline=True)
    embed.add_field(name="XP", value=f"{xp_total:,}".replace(",", "."), inline=True)
    embed.add_field(
        name="Roles",
        value=", ".join(r.mention for r in m.roles if r.name != "@everyone") or "ninguno",
        inline=False,
    )
    await interaction.response.send_message(embed=embed)


def _con_marcas(lista: str) -> str:
    """Le pone el candado o el escudo a cada /comando de la lista."""
    if permisos is None:
        return lista
    partes = []
    for trozo in lista.split(" · "):
        nombre = trozo.strip().lstrip("/").split(" ")[0]
        marca = permisos.marca(nombre) if nombre else ""
        partes.append(f"{marca} {trozo}".strip() if marca else trozo)
    return " · ".join(partes)


@tree.command(name="ayuda", description="Lista todo lo que sabe hacer el bot")
async def comando_ayuda(interaction: discord.Interaction) -> None:
    grupos = {
        "Niveles": "/nivel · /top",
        "Musica": "/play · /controles · /cola · /pausa · /saltar · /parar · /salir · /panel",
        "Moderacion": "/borrar · /expulsar · /banear · /silenciar · /warn · /warns",
        "Sorteos": "/sorteo",
        "Comunidad": "/encuesta · /recordar · /cumple · /contador",
        "Guia completa": "/comandos",
        "Edad": "elegí +18 o -18 en el canal de edad",
        "Radio": "/radio-fija para el dia y la hora",
        "Grooming": "/ban-grooming @alguien (staff) - banea al instante",
        "Donadores": "/donador · /donadores · /ranking · /colores · /ticket-panel · /quitar-donador",
        "Utilidad": "/ping · /servidor · /usuario · /ayuda · /version · /actualizar · /diagnostico",
    }
    embed = discord.Embed(
        title="Bot Pudin v.2",
        description=(
            "Todo lo que puedo hacer.\n"
            "🔒 solo Dios Pudin · 🛡️ moderacion · sin marca, todos"
        ),
        color=0xF1C40F,
    )
    for nombre, lista in grupos.items():
        embed.add_field(name=nombre, value=_con_marcas(lista), inline=False)
    embed.set_footer(text=f"Bot Pudin v2 · {version_actual()}")
    await interaction.response.send_message(embed=embed)


@tree.command(name="cookies", description="Revisa si el archivo de cookies de YouTube sirve")
@app_commands.default_permissions(administrator=True)
async def comando_cookies(interaction: discord.Interaction) -> None:
    await interaction.response.defer(ephemeral=True)
    lineas = musica.revisar_cookies()
    prueba = await asyncio.to_thread(musica.probar_cookies)
    texto = "\n".join(lineas + ["", f"Prueba real: {prueba}"])
    await interaction.followup.send(texto[:1900], ephemeral=True)


@tree.command(name="reiniciar", description="Reinicia el bot sin buscar actualizaciones")
@app_commands.default_permissions(administrator=True)
async def comando_reiniciar(interaction: discord.Interaction) -> None:
    await interaction.response.send_message(
        "Reiniciando. Vuelvo en unos segundos.", ephemeral=True
    )
    log.info("Reinicio pedido por %s", interaction.user)
    await _despedir_voz()
    actualizar.reiniciar()


@tree.command(name="estilo", description="Pone los roles con emoji adelante y mayuscula")
@app_commands.default_permissions(manage_guild=True)
async def comando_estilo(interaction: discord.Interaction) -> None:
    if estilo is None:
        await interaction.response.send_message("Falta estilo.py.", ephemeral=True)
        return
    if not es_pudines(interaction.guild):
        await interaction.response.send_message(
            "Esto anda solo en Pudines.", ephemeral=True
        )
        return
    await interaction.response.defer(ephemeral=True)
    try:
        cambiados = await estilo.arreglar(interaction.guild)
    except Exception as error:  # noqa: BLE001
        await interaction.followup.send(f"No pude: {error}", ephemeral=True)
        return
    if not cambiados:
        await interaction.followup.send(
            "Ya estaban todos como corresponde.", ephemeral=True
        )
        return
    await interaction.followup.send(
        "Acomodados: " + ", ".join(cambiados), ephemeral=True
    )


@tree.command(name="rol", description="Renombra o pinta un rol")
@app_commands.describe(
    rol="Nombre actual del rol",
    nombre="Nombre nuevo, sin emoji",
    emoji="Emoji para adelante, por ejemplo 🧁",
    color="Color en hexadecimal, por ejemplo #D9A05B",
)
@app_commands.default_permissions(manage_guild=True)
async def comando_rol(
    interaction: discord.Interaction,
    rol: str,
    nombre: str | None = None,
    emoji: str | None = None,
    color: str | None = None,
) -> None:
    if not es_pudines(interaction.guild):
        await interaction.response.send_message(
            "Esto anda solo en Pudines.", ephemeral=True
        )
        return
    buscado = estilo.limpio(rol) if estilo is not None else rol.casefold()
    cada = next(
        (r for r in interaction.guild.roles if estilo.limpio(r.name) == buscado),
        None,
    )
    if cada is None:
        await interaction.response.send_message(
            f"No encontre un rol que se llame {rol}.", ephemeral=True
        )
        return

    cambios: dict[str, object] = {}
    if nombre is not None or emoji is not None:
        base = nombre if nombre is not None else cada.name.split(" ", 1)[-1]
        if emoji is not None:
            cambios["name"] = f"{emoji} {base}".strip()
        elif nombre is not None:
            cambios["name"] = nombre.strip()
    if color is not None:
        limpio_color = color.strip().lstrip("#")
        try:
            cambios["colour"] = discord.Colour(int(limpio_color, 16))
        except ValueError:
            await interaction.response.send_message(
                f"{color} no es un color. Ponelo asi: #D9A05B", ephemeral=True
            )
            return

    if not cambios:
        await interaction.response.send_message(
            "No me dijiste que cambiar. Usa nombre, emoji o color.", ephemeral=True
        )
        return

    try:
        await cada.edit(reason=f"Pedido por {interaction.user}", **cambios)
    except Exception as error:  # noqa: BLE001
        await interaction.response.send_message(
            f"No pude con {cada.name}: {error}", ephemeral=True
        )
        return
    await interaction.response.send_message(
        f"Listo, {cada.mention} quedo como **{cada.name}**.", ephemeral=True
    )


@tree.command(name="limpiar", description="Borra los mensajes que dejo el bot en este canal")
@app_commands.describe(cantidad="Cuantos mensajes mirar hacia atras")
@app_commands.default_permissions(manage_messages=True)
async def comando_limpiar(
    interaction: discord.Interaction, cantidad: int = 100
) -> None:
    if barrido is None:
        await interaction.response.send_message("Falta barrido.py.", ephemeral=True)
        return
    if not es_pudines(interaction.guild):
        await interaction.response.send_message(
            "Esto anda solo en Pudines.", ephemeral=True
        )
        return
    await interaction.response.defer(ephemeral=True)
    cuantos = await barrido.limpiar_canal(interaction.channel, cantidad)
    await interaction.followup.send(
        f"Borre {cuantos} mensajes mios en {interaction.channel.mention}.",
        ephemeral=True,
    )


@tree.command(name="roles", description="Lista los roles con su color")
@app_commands.default_permissions(manage_guild=True)
async def comando_roles(interaction: discord.Interaction) -> None:
    if not es_pudines(interaction.guild):
        await interaction.response.send_message(
            "Esto anda solo en Pudines.", ephemeral=True
        )
        return
    lineas = []
    for cada in reversed(interaction.guild.roles):
        if cada.is_default():
            continue
        color = f"#{cada.colour.value:06X}" if cada.colour.value else "sin color"
        lineas.append(f"{cada.name} · {color}")
    texto = "\n".join(lineas[:40]) or "No hay roles."
    if len(lineas) > 40:
        texto += f"\n... y {len(lineas) - 40} mas"
    await interaction.response.send_message(texto[:1900], ephemeral=True)


@tree.command(name="probar", description="Prueba de audio: reproduce un tono de 5 segundos")
async def comando_probar(interaction: discord.Interaction) -> None:
    if interaction.user.voice is None or interaction.user.voice.channel is None:
        await interaction.response.send_message("Primero entra a un canal de voz.", ephemeral=True)
        return
    await interaction.response.defer()
    rep = reproductor_de(interaction.guild)
    await rep.asegurar_conexion(interaction.user.voice.channel)
    await rep.detener()
    await rep.tono(5)
    await interaction.followup.send("Tono enviado. Se escucho algo?")


if edad is not None:
    edad.al_cambiar = _registrar_edad


_CANDADO = None


def _ps(orden: str) -> str:
    """Corre PowerShell sin abrir ninguna ventana y devuelve la salida."""
    extra = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # CREATE_NO_WINDOW
    salida = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", orden],
        capture_output=True, text=True, timeout=25, check=False, **extra,
    )
    return (salida.stdout or "").strip()


def _pids_a_cerrar(procesos: list[dict], yo: int, mios: set[int]) -> list[int]:
    """Las copias sobrantes: ni yo ni mis padres."""
    cerrar = []
    for proceso in procesos:
        pid = int(proceso.get("ProcessId") or 0)
        if pid and pid != yo and pid not in mios and pid not in cerrar:
            cerrar.append(pid)
    return cerrar


def _desalojar_copias() -> None:
    """Tengo el candado, asi que las otras copias sobran: las cierro.

    Sirve para los supervisores viejos que quedaron en memoria con el codigo de
    antes (reemplazar los archivos no cambia un proceso ya andando). El PID va
    escrito a mano: $PID en PowerShell es el de PowerShell, no el mio.
    """
    if sys.platform != "win32":
        return
    yo = os.getpid()
    carpeta = str(Path(__file__).resolve().parent).lower()
    try:
        mios_texto = _ps(
            f"$p = {yo}; $m = @($p);"
            " for ($i = 0; $i -lt 6; $i++) {"
            '   $info = Get-CimInstance Win32_Process -Filter "ProcessId=$p" -ErrorAction SilentlyContinue;'
            "   if (-not $info) { break };"
            "   $p = $info.ParentProcessId;"
            "   if (-not $p -or $p -eq 0) { break };"
            "   $m += $p };"
            " ($m -join ',')"
        )
        mios = {int(x) for x in mios_texto.replace("\r", "").split(",") if x.strip().isdigit()}
        mios.add(yo)
        if len(mios) < 2:
            # Si no se leer mi cadena de padres, no toco nada: prefiero que
            # queden copias antes que matarme a mi o a mi supervisor.
            log.warning("No pude leer mis procesos padre; no cierro ninguna copia")
            return

        listado = _ps(
            f"$r = '{carpeta}';"
            " Get-CimInstance Win32_Process | Where-Object {"
            "   $_.Name -like 'python*' -and ("
            "     ($_.ExecutablePath -and $_.ExecutablePath.ToLower().StartsWith($r)) -or"
            "     ($_.CommandLine -and $_.CommandLine.ToLower().Contains($r)) ) } |"
            " Select-Object ProcessId, ParentProcessId | ConvertTo-Json -Compress"
        )
        datos = json.loads(listado) if listado else []
        if isinstance(datos, dict):
            datos = [datos]

        cerrar = _pids_a_cerrar(datos, yo, mios)
        if not cerrar:
            log.info("Sin copias de mas para cerrar")
            return
        _ps("Stop-Process -Id " + ",".join(str(p) for p in cerrar) + " -Force -ErrorAction SilentlyContinue")
        log.warning("Cerre %s copia(s) que sobraban: %s (yo soy %s)", len(cerrar), cerrar, yo)
    except Exception as error:  # noqa: BLE001
        log.warning("No pude cerrar las copias que sobraban: %s", error)


def _avatar_chico(datos: bytes) -> bytes:
    """Recorta a 256x256 para no subir un PNG de un mega."""
    from io import BytesIO

    from PIL import Image

    imagen = Image.open(BytesIO(datos)).convert("RGBA").resize((256, 256), Image.LANCZOS)
    salida = BytesIO()
    imagen.save(salida, format="PNG")
    return salida.getvalue()


async def _poner_avatar(cliente, datos: bytes, clave: str) -> bool:
    """Pone la imagen como avatar del bot, una sola vez por cambio."""
    try:
        if MARCA_AVATAR.exists() and MARCA_AVATAR.read_text(encoding="utf-8").strip() == clave:
            return False
    except OSError:
        pass
    try:
        nuevo = _avatar_chico(datos)
    except Exception as error:  # noqa: BLE001
        log.warning("No pude preparar el avatar, mando el original: %s", error)
        nuevo = datos
    try:
        await cliente.user.edit(avatar=nuevo)
    except Exception as error:  # noqa: BLE001
        log.warning("No pude cambiar el avatar del bot: %s", error)
        return False
    try:
        MARCA_AVATAR.write_text(clave, encoding="utf-8")
    except OSError:
        pass
    log.info("Puse la imagen del servidor como avatar del bot")
    return True


async def _avatar_del_servidor(servidor) -> bool:
    """Usa la imagen del servidor tambien en el avatar de Discord."""
    if servidor is None or getattr(servidor, "icon", None) is None:
        return False
    if not ICONO_SERVIDOR.exists():
        return False
    try:
        datos = ICONO_SERVIDOR.read_bytes()
    except OSError:
        return False
    return await _poner_avatar(client, datos, f"{servidor.id}:{servidor.icon.key}")


async def _guardar_icono(servidor) -> bool:
    """Baja la imagen del servidor y la deja como icono del bot."""
    if servidor is None or getattr(servidor, "icon", None) is None:
        return False
    if ICONO_SERVIDOR.exists() and time.time() - ICONO_SERVIDOR.stat().st_mtime < 86400:
        return False
    try:
        datos = await servidor.icon.replace(size=1024, format="png").read()
    except Exception as error:  # noqa: BLE001
        log.warning("No pude bajar el icono del servidor: %s", error)
        return False
    if len(datos) < 5000:
        return False
    try:
        ICONO_SERVIDOR.write_bytes(datos)
    except OSError as error:
        log.warning("No pude guardar el icono del servidor: %s", error)
        return False
    log.info("Use la imagen del servidor %s como icono", servidor.name)
    if bandeja is not None and hasattr(bandeja, "refrescar"):
        bandeja.refrescar()
    return True


def _anotar_arranque() -> None:
    """Deja escrito quien arranco este bot: sirve para cazar copias."""
    try:
        with (Path(__file__).resolve().parent / "arranques.txt").open("a", encoding="utf-8") as archivo:
            archivo.write(
                f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} pid={os.getpid()} "
                f"padre={os.getppid()} carpeta={Path.cwd()}\n"
            )
    except Exception:  # noqa: BLE001
        pass


def _vigilar_crasheos() -> None:
    """Deja escrito si el proceso revienta por dentro (crash nativo, sin traceback)."""
    try:
        import faulthandler

        carpeta = Path(__file__).resolve().parent
        archivo = open(carpeta / "crasheo.txt", "a", encoding="utf-8")
        archivo.write(f"\n=== arranque {datetime.datetime.now():%Y-%m-%d %H:%M:%S} ===\n")
        archivo.flush()
        faulthandler.enable(file=archivo, all_threads=True)
    except Exception as error:  # noqa: BLE001
        log.warning("No pude vigilar crasheos: %s", error)


if __name__ == "__main__":
    _anotar_arranque()
    _vigilar_crasheos()

    # "Apagar" es definitivo: nadie lo vuelve a prender hasta que lo pidas.
    if (Path(__file__).resolve().parent / "detener.txt").exists():
        log.info("Apagado a pedido: no arranco. Prendelo con Pudin.bat.")
        print("  El bot esta apagado a pedido.")
        print("  Para prenderlo: Pudin.bat (o Arrancar Bot.bat).")
        raise SystemExit(0)

    if CANDADO is None:
        log.error("Ya hay otro Bot Pudin corriendo en esta PC. No arranco una segunda copia.")
        print("  Ya hay otro Bot Pudin corriendo.")
        raise SystemExit(9)
    actualizar.asegurar_archivos()
    _desalojar_copias()
    actualizar.asegurar_paquetes()
    actualizar.asegurar_tkinter()
    if actualizar.reparar():
        actualizar.reiniciar()
    if actualizar.buscar():
        actualizar.reiniciar()

    # Windows: el ProactorEventLoop rompe el socket de voz al reconectar
    # (OSError WinError 10038). SelectorEventLoop no. El proceso del bot no usa
    # asyncio.create_subprocess_*, asi que no perdemos nada.
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    salud.iniciar()
    if leer_token_trivia():
        estado.SEPARADOS = True
        _lanzar_bot_trivia()
    try:
        client.run(leer_token(), log_handler=None)
    except discord.PrivilegedIntentsRequired:
        log.warning(
            "El portal de Discord no tiene habilitado Presence Intent: arranco sin el "
            "y dejo apagado el rol de los desconectados"
        )
        try:
            MARCA_SIN_PRESENCIAS.write_text(str(int(time.time())), encoding="utf-8")
        except OSError:
            pass
        actualizar.reiniciar()
    finally:
        _parar_bot_trivia()
        if bandeja is not None:
            bandeja.parar()
