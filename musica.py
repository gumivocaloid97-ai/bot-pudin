"""Reproduccion de audio en canales de voz, con cola y panel de control."""

import asyncio
import json
import unicodedata
import logging
import math
import os
import random
import shlex
import shutil
import tempfile
import threading
import time
import urllib.parse
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import discord

try:
    import estado
except ImportError:  # pragma: no cover
    estado = None
import yt_dlp

log = logging.getLogger("pudin.musica")

# filtros de audio: se le pasan a ffmpeg con -af
FILTROS = {
    "ninguno": "",
    "bassboost": "bass=g=12,dynaudnorm=f=200",
    "nightcore": "asetrate=48000*1.25,aresample=48000",
    "vaporwave": "asetrate=48000*0.8,aresample=48000",
    "8d": "apulsator=hz=0.1",
    "radio": "highpass=f=300,lowpass=f=3400",
    "cafe": "lowpass=f=1200,highpass=f=90",
}

# yt-dlp necesita un motor de JavaScript (deno) para descifrar YouTube.
# En el paquete portable viene en la carpeta bin/, al lado de este archivo.
_CARPETA_BIN = Path(__file__).resolve().parent / "bin"
if _CARPETA_BIN.is_dir():
    os.environ["PATH"] = str(_CARPETA_BIN) + os.pathsep + os.environ.get("PATH", "")

CARPETA = Path(tempfile.gettempdir()) / "pudin_musica"
CARPETA.mkdir(exist_ok=True)

MAX_PISTAS = 50

# Servidores donde los botones son exclusivos de 💎 Donador (para monetizar).
# En el resto, los botones los ve y los usa cualquiera.
GUILDS_PRIVADOS = {1575699459680112721}

# Si el usuario exporta sus cookies de YouTube aca, yt-dlp las usa automaticamente.
COOKIES = Path(__file__).resolve().parent / "cookies.txt"
COOKIES_NS = Path(__file__).resolve().parent / "cookies-convertidas.txt"

# Canal fijo donde vive la tarjeta de musica (se configura con /panel).
ARCHIVO_PANEL = Path(__file__).resolve().parent / "panel.txt"

# Ids de las tarjetas publicadas, para editarlas en vez de duplicarlas al reiniciar.
ARCHIVO_PANELES = Path(__file__).resolve().parent / "paneles.json"


ARCHIVO_ESTADO = Path(__file__).resolve().parent / "estado_reproduccion.json"


def _leer_estado() -> dict:
    try:
        return json.loads(ARCHIVO_ESTADO.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _guardar_estado(datos: dict) -> None:
    try:
        ARCHIVO_ESTADO.write_text(json.dumps(datos), encoding="utf-8")
    except OSError:
        pass


def _olvidar_estado(guild_id: int) -> None:
    datos = _leer_estado()
    if datos.pop(str(guild_id), None) is not None:
        _guardar_estado(datos)


def _leer_paneles() -> dict:
    try:
        return json.loads(ARCHIVO_PANELES.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _guardar_paneles(datos: dict) -> None:
    try:
        ARCHIVO_PANELES.write_text(json.dumps(datos), encoding="utf-8")
    except OSError:
        pass

OPCIONES_BUSQUEDA = {
    "quiet": True,
    "no_warnings": True,
    "extract_flat": "in_playlist",
    "noplaylist": False,
}

OPCIONES_DESCARGA = {
    "format": "bestaudio/best/b",
    "quiet": True,
    "no_warnings": True,
    "noplaylist": True,
    "outtmpl": str(CARPETA / "%(id)s.%(ext)s"),
    # la precarga baja mientras suena la pista actual: sin freno se lleva puesto
    # el disco y el audio empieza a cortarse (sobra ancho para 320 kbps)
    "ratelimit": 3_000_000,
    "concurrent_fragment_downloads": 1,
    "retries": 3,
}

# cuanto audio se lee por adelantado para bancar los tirones de ffmpeg
SEGUNDOS_COLCHON = 2.0


class Colchon(discord.AudioSource):
    """Lee el audio por adelantado en otro hilo.

    discord.py pide 20 ms de audio cada 20 ms: si ffmpeg tarda un instante en
    entregar el pedazo siguiente (disco ocupado, antivirus, CPU), el canal se
    queda sin datos y se escucha el corte. Con 2 segundos guardados esos
    tirones no llegan a oirse.
    """

    def __init__(self, fuente: discord.AudioSource, segundos: float = SEGUNDOS_COLCHON) -> None:
        self._fuente = fuente
        self._tope = int(48000 * 2 * 2 * segundos)
        self._pedazos: deque[bytes] = deque()
        self._guardado = 0
        self._cond = threading.Condition()
        self._terminado = False
        self._arrancado = False
        self.cortes = 0
        self._hilo = threading.Thread(target=self._llenar, name="pudin-colchon", daemon=True)
        self._hilo.start()

    def _llenar(self) -> None:
        try:
            while True:
                with self._cond:
                    while self._guardado >= self._tope and not self._terminado:
                        self._cond.wait(0.05)
                    if self._terminado:
                        return
                try:
                    trozo = self._fuente.read()
                except Exception as error:  # noqa: BLE001
                    if self._terminado:
                        return
                    raise error
                if not trozo:
                    break
                with self._cond:
                    self._pedazos.append(trozo)
                    self._guardado += len(trozo)
                    self._cond.notify_all()
        except Exception as error:  # noqa: BLE001
            log.warning("El colchon de audio se corto: %s", error)
        finally:
            with self._cond:
                self._terminado = True
                self._cond.notify_all()

    def read(self) -> bytes:
        with self._cond:
            if not self._pedazos and not self._terminado and self._arrancado:
                self.cortes += 1
            while not self._pedazos and not self._terminado:
                self._cond.wait(0.05)
            if not self._pedazos:
                return b""
            trozo = self._pedazos.popleft()
            self._guardado -= len(trozo)
            self._arrancado = True
            self._cond.notify_all()
            return trozo

    def is_opus(self) -> bool:
        return self._fuente.is_opus()

    def cleanup(self) -> None:
        with self._cond:
            self._terminado = True
            self._pedazos.clear()
            self._guardado = 0
            self._cond.notify_all()
        if self._hilo.is_alive() and threading.current_thread() is not self._hilo:
            self._hilo.join(timeout=1.0)
        try:
            self._fuente.cleanup()
        except Exception as error:  # noqa: BLE001
            log.debug("Error al cerrar la fuente de audio: %s", error)


@dataclass
class Pista:
    titulo: str
    consulta: str
    archivo: Path | None = None
    pedido_por: str = ""
    url_directa: str | None = None
    cabeceras: dict = field(default_factory=dict)
    duracion: float | None = None
    desde: float = 0.0


def _ms(segundos: float | None) -> int:
    """Milisegundos redondos. discord.py devuelve infinito hasta el primer ping."""
    if segundos is None or not math.isfinite(segundos):
        return 0
    return int(max(0.0, segundos) * 1000)


def mmss(segundos: float | None) -> str:
    if segundos is None or segundos < 0:
        return "--:--"
    total = int(segundos)
    horas, resto = divmod(total, 3600)
    minutos, segs = divmod(resto, 60)
    if horas:
        return f"{horas}:{minutos:02d}:{segs:02d}"
    return f"{minutos}:{segs:02d}"


def es_donador(miembro: discord.abc.User) -> bool:
    permisos = getattr(miembro, "guild_permissions", None)
    if permisos is not None and permisos.administrator:
        return True
    guild = getattr(miembro, "guild", None)
    if guild is not None and getattr(guild, "owner_id", None) == getattr(miembro, "id", None):
        return True
    roles = getattr(miembro, "roles", ())
    return any("donador" in rol.name.lower() for rol in roles)


def canal_donadores(guild: discord.Guild | None) -> discord.TextChannel | None:
    """Canal privado de donadores: ahi van los botones de musica."""
    if guild is None:
        return None
    for canal in guild.text_channels:
        if "donador" in canal.name.lower():
            return canal
    return None


AUDIO = (".mp3", ".m4a", ".webm", ".opus", ".ogg", ".mkv", ".mp4", ".wav", ".flac")


def _archivo_bajado(info: dict, ydl) -> Path | None:
    """Donde quedo el audio de verdad.

    `prepare_filename()` acierta casi siempre, pero cuando yt-dlp tiene que unir
    video y audio (o cambiar el formato) el archivo final queda con otra
    extension. Si no se resuelve, la pista se descarga y despues "no hay como
    reproducirla".
    """
    candidatos: list[Path] = []
    for bajada in info.get("requested_downloads") or []:
        for clave in ("filepath", "_filename"):
            if bajada.get(clave):
                candidatos.append(Path(bajada[clave]))
    for clave in ("filepath", "_filename"):
        if info.get(clave):
            candidatos.append(Path(info[clave]))
    try:
        candidatos.append(Path(ydl.prepare_filename(info)))
    except Exception:  # noqa: BLE001
        pass

    for candidato in candidatos:
        if candidato.is_file():
            return candidato
    for candidato in candidatos:
        for otro in sorted(candidato.parent.glob(candidato.stem + ".*")):
            if otro.is_file() and otro.suffix.lower() in AUDIO:
                return otro
    return None


def ruta_ffmpeg() -> str | None:
    """Busca FFmpeg en el PATH y, si no esta, en el binario que trae imageio-ffmpeg."""
    if os.environ.get("FFMPEG_PATH"):
        return os.environ["FFMPEG_PATH"]
    encontrado = shutil.which("ffmpeg")
    if encontrado:
        return encontrado
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def verificar_motor_js() -> bool:
    encontrado = shutil.which("deno") or shutil.which("node") or shutil.which("qjs")
    if encontrado:
        log.info("Motor de JavaScript: %s", encontrado)
        return True
    log.warning("Sin motor de JavaScript: YouTube puede fallar con 'format not available'.")
    return False


def verificar_ffmpeg() -> bool:
    ruta = ruta_ffmpeg()
    if ruta is None:
        log.error("FFmpeg no encontrado: la musica no va a funcionar.")
        return False
    log.info("FFmpeg: %s", ruta)
    return True


def canal_panel_guardado(guild_id: int | None) -> int | None:
    try:
        datos = json.loads(ARCHIVO_PANEL.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        try:
            return int(ARCHIVO_PANEL.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            return None
    if not isinstance(datos, dict) or guild_id is None:
        return None
    valor = datos.get(str(guild_id))
    return int(valor) if valor is not None else None


def guardar_canal_panel(guild_id: int, canal_id: int) -> None:
    try:
        try:
            datos = json.loads(ARCHIVO_PANEL.read_text(encoding="utf-8"))
            if not isinstance(datos, dict):
                datos = {}
        except (OSError, ValueError):
            datos = {}
        datos[str(guild_id)] = str(canal_id)
        ARCHIVO_PANEL.write_text(json.dumps(datos), encoding="utf-8")
    except OSError as error:
        log.warning("No pude guardar el canal del panel: %s", error)


def es_error_de_verificacion(error: Exception) -> bool:
    texto = str(error).lower()
    return "not a bot" in texto or "sign in to confirm" in texto or "confirm you" in texto


def es_error_reintentable(error: Exception) -> bool:
    texto = str(error).lower()
    return (
        es_error_de_verificacion(error)
        or "requested format is not available" in texto
        or "cookie" in texto
        or "could not find" in texto
        or "failed to decrypt" in texto
        or "page needs to be reloaded" in texto
    )


def navegadores_disponibles() -> list[str]:
    """Solo intenta leer cookies de navegadores que estan instalados de verdad."""
    appdata = Path(os.environ.get("APPDATA", ""))
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    candidatos = {
        "firefox": appdata / "Mozilla" / "Firefox" / "Profiles",
        "edge": local / "Microsoft" / "Edge" / "User Data",
        "chrome": local / "Google" / "Chrome" / "User Data",
    }
    return [nombre for nombre, ruta in candidatos.items() if ruta.is_dir()]


def es_netscape(texto: str) -> bool:
    for linea in texto.splitlines():
        if not linea.strip() or linea.startswith("#"):
            continue
        return len(linea.split("\t")) == 7
    return False


def json_a_netscape(texto: str) -> str | None:
    """Las extensiones del navegador exportan JSON; yt-dlp quiere Netscape."""
    try:
        datos = json.loads(texto)
    except json.JSONDecodeError:
        return None
    if not isinstance(datos, list):
        return None
    lineas = ["# Netscape HTTP Cookie File"]
    for cookie in datos:
        if not isinstance(cookie, dict):
            continue
        dominio = str(cookie.get("domain") or "")
        if not dominio:
            continue
        lineas.append(
            "\t".join(
                [
                    dominio,
                    "TRUE" if dominio.startswith(".") else "FALSE",
                    str(cookie.get("path") or "/"),
                    "TRUE" if cookie.get("secure") else "FALSE",
                    str(int(cookie.get("expirationDate") or 0)),
                    str(cookie.get("name") or ""),
                    str(cookie.get("value") or ""),
                ]
            )
        )
    return "\n".join(lineas) + "\n"


def archivo_cookies() -> tuple[Path | None, str]:
    """El archivo que se le va a pasar a yt-dlp, y en que formato estaba."""
    if not COOKIES.exists():
        return None, "no existe"
    try:
        texto = COOKIES.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        return None, f"no lo pude leer: {error}"
    if es_netscape(texto):
        return COOKIES, "netscape"
    convertido = json_a_netscape(texto)
    if convertido:
        try:
            COOKIES_NS.write_text(convertido, encoding="utf-8")
            return COOKIES_NS, "json (convertido)"
        except OSError as error:
            return None, f"no pude convertir: {error}"
    return None, "formato desconocido"


def nombre_variante(extra: dict) -> str:
    partes = []
    if "cookiefile" in extra:
        partes.append("cookies")
    if "cookiesfrombrowser" in extra:
        partes.append(f"cookies de {extra['cookiesfrombrowser'][0]}")
    if "extractor_args" in extra:
        cliente = extra["extractor_args"]["youtube"]["player_client"][0]
        partes.append(f"cliente {cliente}")
    return " + ".join(partes) or "sin cookies"


def primera_linea(error: Exception) -> str:
    texto = str(error).strip().splitlines()
    return texto[0][:160] if texto else error.__class__.__name__


def variantes_descarga() -> list[dict]:
    """Formas de pedirle el audio a YouTube, de la mas simple a la mas completa."""
    variantes: list[dict] = []
    archivo, _ = archivo_cookies()
    if archivo is not None:
        variantes.append({"cookiefile": str(archivo)})
    variantes.append({})
    for cliente in ("tv", "web_safari", "mweb", "web_embedded", "tv_embedded"):
        variantes.append({"extractor_args": {"youtube": {"player_client": [cliente]}}})
    if archivo is not None:
        variantes.append({"cookiefile": str(archivo), "extractor_args": {"youtube": {"player_client": ["web_safari"]}}})
    for navegador in navegadores_disponibles():
        variantes.append({"cookiesfrombrowser": (navegador,)})
    return variantes


def anotar_cookies() -> None:
    """Deja el estado de las cookies en bot.log, sin tener que preguntar."""
    for linea in revisar_cookies():
        log.info("cookies: %s", linea)


def revisar_cookies() -> list[str]:
    """Informe de lo que hay en la carpeta, para saber que falla."""
    lineas = [f"Carpeta: {Path(__file__).resolve().parent}"]
    if not COOKIES.exists():
        lineas.append("cookies.txt: NO EXISTE")
        lineas.append("Tiene que llamarse asi, todo en minuscula, y estar en esa carpeta.")
        return lineas

    lineas.append(f"cookies.txt: SI ({COOKIES.stat().st_size} bytes)")
    archivo, como = archivo_cookies()
    lineas.append(f"Formato: {como}")
    if archivo is None:
        lineas.append("No lo pude usar. Exportalo de nuevo como 'Netscape' o como JSON.")
        return lineas

    texto = archivo.read_text(encoding="utf-8", errors="replace")
    ahora = time.time()
    youtube = 0
    vencidas = 0
    nombres = set()
    for linea in texto.splitlines():
        if not linea.strip() or linea.startswith("#"):
            continue
        partes = linea.split("\t")
        if len(partes) != 7:
            continue
        dominio, _, _, _, expira, nombre, _ = partes
        if "youtube" not in dominio and "google" not in dominio:
            continue
        youtube += 1
        nombres.add(nombre)
        try:
            if 0 < int(expira) < ahora:
                vencidas += 1
        except ValueError:
            pass

    lineas.append(f"Cookies de YouTube/Google: {youtube}")
    if vencidas:
        lineas.append(f"Vencidas: {vencidas} -> volve a exportarlas")
    logueado = {"__Secure-1PSID", "__Secure-3PSID", "SAPISID", "__Secure-1PAPISID"} & nombres
    if logueado:
        lineas.append("Cuenta logueada: SI")
    else:
        lineas.append("Cuenta logueada: NO (exportaste sin estar logueado en youtube.com)")
    return lineas


def probar_cookies() -> str:
    """Baja un video corto de prueba y cuenta que paso."""
    archivo, _ = archivo_cookies()
    opciones = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": 20,
    }
    if archivo is not None:
        opciones["cookiefile"] = str(archivo)
    try:
        with yt_dlp.YoutubeDL(opciones) as ydl:
            info = ydl.extract_info("https://www.youtube.com/watch?v=BaW_jenozKc", download=False)
        return f"OK, YouTube respondio: '{info.get('title')}'"
    except Exception as error:
        return f"FALLO: {str(error)[:300]}"


DOMINIOS_MUSICA = (
    "youtube.com", "youtu.be", "soundcloud.com", "spotify.com", "vimeo.com",
    "dailymotion.com", "twitch.tv", "bandcamp.com", "tiktok.com", "instagram.com",
)


def url_permitida(consulta: str) -> bool:
    """Solo links de sitios de musica.

    Sin esto, cualquiera podia pedir /play con una URL de la red local (o del
    propio panel en 127.0.0.1) y el bot la iba a buscar.
    """
    try:
        partes = urllib.parse.urlsplit(consulta.strip())
    except ValueError:
        return False
    if partes.scheme not in ("http", "https"):
        return False
    host = (partes.hostname or "").lower()
    if not host:
        return False
    return any(host == cada or host.endswith("." + cada) for cada in DOMINIOS_MUSICA)


def es_lista(consulta: str) -> bool:
    return "list=" in consulta or "/playlist" in consulta


class SaltoSelect(discord.ui.Select):
    """Desplegable para saltar a un momento de la cancion."""

    def __init__(self, panel: "Panel") -> None:
        self.panel = panel
        self.reproductor = panel.reproductor
        super().__init__(
            placeholder="⏱️ Ir a un momento",
            custom_id="pudin_salto",
            row=1,
            options=[discord.SelectOption(label="Sin reproduccion", value="0")],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await self.panel.puede_usar(interaction):
            return
        await interaction.response.defer()
        await self.reproductor.saltar_a(float(self.values[0]))
        await self.panel.refrescar(interaction)


class VolumenSelect(discord.ui.Select):
    """Desplegable de volumen."""

    def __init__(self, panel: "Panel") -> None:
        self.panel = panel
        self.reproductor = panel.reproductor
        super().__init__(
            placeholder="🔊 Volumen",
            custom_id="pudin_volumen",
            row=2,
            options=[
                discord.SelectOption(label="Silencio", value="0", emoji="🔇"),
                discord.SelectOption(label="25%", value="0.25"),
                discord.SelectOption(label="50%", value="0.5"),
                discord.SelectOption(label="75%", value="0.75"),
                discord.SelectOption(label="100%", value="1"),
                discord.SelectOption(label="125%", value="1.25"),
                discord.SelectOption(label="150%", value="1.5"),
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await self.panel.puede_usar(interaction):
            return
        await interaction.response.defer()
        self.reproductor.fijar_volumen(float(self.values[0]))
        await self.reproductor.actualizar_panel()
        await self.panel.refrescar(interaction)


class SaltoBoton(discord.ui.Button):
    """Cada boton de la fila es un punto de la cancion."""

    def __init__(self, panel: "Panel", indice: int) -> None:
        self.panel = panel
        self.indice = indice
        self.posicion = 0.0
        super().__init__(
            label="--:--",
            style=discord.ButtonStyle.secondary,
            custom_id=f"pudin_pos{indice}",
            row=4,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await self.panel.puede_usar(interaction):
            return
        await interaction.response.defer()
        await self.panel.reproductor.saltar_a(self.posicion)
        await self.panel.refrescar(interaction)


class Panel(discord.ui.View):
    """Controles de musica."""

    def __init__(self, reproductor: "Reproductor", efimero: bool = False) -> None:
        super().__init__(timeout=None)
        self.reproductor = reproductor
        self.efimero = efimero
        self.add_item(SaltoSelect(self))
        self.add_item(VolumenSelect(self))
        self.posiciones = [SaltoBoton(self, indice) for indice in range(5)]
        for boton in self.posiciones:
            self.add_item(boton)

    async def refrescar(self, interaction: discord.Interaction) -> None:
        """Mantiene al dia el panel privado despues de cada boton."""
        if not self.efimero:
            return
        self.reproductor._ajustar_vista(self)
        try:
            await interaction.edit_original_response(
                content=self.reproductor.texto_panel(), view=self
            )
        except discord.HTTPException:
            pass

    async def puede_usar(self, interaction: discord.Interaction) -> bool:
        privado = getattr(interaction.guild, "id", None) in GUILDS_PRIVADOS
        if privado and not es_donador(interaction.user):
            await interaction.response.send_message(
                "Los botones son para 💎 Donador. Igual podes pedir temas con /play.",
                ephemeral=True,
            )
            return False
        if interaction.user.voice is None or interaction.user.voice.channel is None:
            await interaction.response.send_message(
                "Entra a un canal de voz para usar los controles.", ephemeral=True
            )
            return False
        return True

    @discord.ui.button(emoji="⏯️", style=discord.ButtonStyle.primary, custom_id="pudin_pausa", row=0)
    async def pausar(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self.puede_usar(interaction):
            return
        await interaction.response.defer()
        await self.reproductor.alternar_pausa()
        await self.refrescar(interaction)

    @discord.ui.button(label="-30s", emoji="⏪", style=discord.ButtonStyle.secondary, custom_id="pudin_atras", row=0)
    async def atras(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self.puede_usar(interaction):
            return
        await interaction.response.defer()
        await self.reproductor.mover(-30)
        await self.refrescar(interaction)

    @discord.ui.button(label="+30s", emoji="⏩", style=discord.ButtonStyle.secondary, custom_id="pudin_adelante", row=0)
    async def adelante(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self.puede_usar(interaction):
            return
        await interaction.response.defer()
        await self.reproductor.mover(30)
        await self.refrescar(interaction)

    @discord.ui.button(emoji="⏹️", style=discord.ButtonStyle.danger, custom_id="pudin_parar", row=0)
    async def parar(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self.puede_usar(interaction):
            return
        await interaction.response.defer()
        await self.reproductor.detener()
        await self.refrescar(interaction)

    @discord.ui.button(label="Cola", emoji="📜", style=discord.ButtonStyle.secondary, custom_id="pudin_cola", row=3)
    async def cola(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self.puede_usar(interaction):
            return
        await interaction.response.send_message(self.reproductor.texto_cola(), ephemeral=True)

    @discord.ui.button(
        label="Repetir: no", emoji="🔁", style=discord.ButtonStyle.secondary,
        custom_id="pudin_repetir", row=3,
    )
    async def repetir(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self.puede_usar(interaction):
            return
        await interaction.response.defer()
        await self.reproductor.ciclo_repeticion()
        await self.refrescar(interaction)

    @discord.ui.button(
        label="Aleatorio: no", emoji="🔀", style=discord.ButtonStyle.secondary,
        custom_id="pudin_aleatorio", row=3,
    )
    async def aleatorio(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self.puede_usar(interaction):
            return
        await interaction.response.defer()
        await self.reproductor.alternar_aleatorio()
        await self.refrescar(interaction)

    @discord.ui.button(emoji="⏭️", style=discord.ButtonStyle.secondary, custom_id="pudin_siguiente", row=3)
    async def siguiente(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self.puede_usar(interaction):
            return
        await interaction.response.defer()
        await self.reproductor.saltar()
        await self.refrescar(interaction)


class Reproductor:
    """Una instancia por servidor."""

    def __init__(self, client: discord.Client) -> None:
        self.client = client
        self.cola: deque[Pista] = deque()
        self.actual: Pista | None = None
        self.voz: discord.VoiceClient | None = None
        self.canal_voz: discord.VoiceChannel | None = None
        self.canal_texto: discord.abc.Messageable | None = None
        self.panel: discord.Message | None = None
        self.panel_donadores: discord.Message | None = None
        self.repeticion = "no"  # no | tema | cola
        self.aleatorio = False
        self.historial: list[Pista] = []
        self._salteado = False
        self.vista = Panel(self)
        self.fuente: discord.PCMVolumeTransformer | None = None
        self.colchon: Colchon | None = None
        self.cortes_totales = 0
        self._guardando = None
        self._callado_hasta = 0.0
        self.volumen = 1.0
        self.inicio: float | None = None
        self.pausado_desde: float | None = None
        self._candado = asyncio.Lock()
        self._descargando = False
        self._avanzando = False
        self._avisado_cookies = False
        self._cargando = False
        self._variante_ok: dict | None = None
        self.filtro_nombre = "ninguno"
        self._rehacer = False

    async def buscar(self, consulta: str) -> list[Pista]:
        """Devuelve las pistas a encolar. Una lista de YouTube devuelve todas."""

        def _intento(extra: dict) -> list[Pista]:
            opciones = dict(OPCIONES_BUSQUEDA)
            opciones.update(extra)
            with yt_dlp.YoutubeDL(opciones) as ydl:
                objetivo = consulta if url_permitida(consulta) else f"ytsearch1:{consulta}"
                info = ydl.extract_info(objetivo, download=False)

                if es_lista(consulta) and info.get("entries"):
                    pistas = []
                    for entrada in list(info["entries"])[:MAX_PISTAS]:
                        if not entrada:
                            continue
                        url = entrada.get("url") or entrada.get("webpage_url")
                        if not url:
                            continue
                        pistas.append(
                            Pista(entrada.get("title") or "Sin titulo", url,
                                  duracion=entrada.get("duration"))
                        )
                    return pistas

                if info.get("entries"):
                    info = next((e for e in info["entries"] if e), None) or {}
                url = info.get("webpage_url") or info.get("url") or consulta
                return [Pista(info.get("title") or consulta, url, duracion=info.get("duration"))]

        def _extraer() -> list[Pista]:
            ultimo: Exception | None = None
            for extra in self._orden_variantes():
                try:
                    pistas = _intento(extra)
                except yt_dlp.utils.DownloadError as error:
                    ultimo = error
                    log.warning(
                        "Busqueda con %s fallo: %s", nombre_variante(extra), primera_linea(error)
                    )
                    continue
                if pistas:
                    return pistas
            if ultimo is not None:
                raise ultimo
            return []

        return await asyncio.to_thread(_extraer)

    def _orden_variantes(self) -> list[dict]:
        variantes = variantes_descarga()
        if self._variante_ok in variantes:
            variantes.remove(self._variante_ok)
            variantes.insert(0, self._variante_ok)
        return variantes

    async def descargar(self, pista: Pista) -> None:
        if pista.url_directa or (pista.archivo and pista.archivo.exists()):
            return
        ganadora: dict | None = None
        duracion: float | None = None

        def _bajar() -> tuple[str | None, Path | None, dict]:
            nonlocal ganadora, duracion
            ultimo: Exception | None = None
            intentos = self._orden_variantes()
            for numero, extra in enumerate(intentos, 1):
                opciones = dict(OPCIONES_DESCARGA)
                opciones.update(extra)
                ejecutable = ruta_ffmpeg()
                if ejecutable:
                    opciones["ffmpeg_location"] = ejecutable
                try:
                    with yt_dlp.YoutubeDL(opciones) as ydl:
                        info = ydl.extract_info(pista.consulta, download=False)
                        if info.get("entries"):
                            info = info["entries"][0]
                        duracion = info.get("duration")
                        if info.get("is_live"):
                            # Una transmision en vivo nunca termina: se transmite, no se descarga.
                            return info.get("url"), None, info.get("http_headers") or {}
                        # process_ie_result evita pedir la pagina de YouTube dos veces.
                        info = ydl.process_ie_result(info, download=True)
                        ganadora = extra
                        if extra:
                            log.info("Descarga OK con la variante %s", extra)
                        archivo = _archivo_bajado(info, ydl)
                        if archivo is None:
                            raise RuntimeError(
                                "la descarga termino pero no encuentro el archivo "
                                f"de {pista.consulta}"
                            )
                        return None, archivo, {}
                except yt_dlp.utils.DownloadError as error:
                    ultimo = error
                    log.warning(
                        "Intento %s/%s (%s) fallo: %s",
                        numero, len(intentos), nombre_variante(extra), primera_linea(error),
                    )
                    if not es_error_reintentable(error):
                        raise
            if ultimo:
                raise ultimo
            raise RuntimeError("No pude descargar el audio")

        pista.url_directa, pista.archivo, pista.cabeceras = await asyncio.to_thread(_bajar)
        if pista.duracion is None and duracion:
            pista.duracion = duracion
        if ganadora is not None and ganadora != self._variante_ok:
            self._variante_ok = ganadora
            log.info("Recordando la variante que funciona: %s", ganadora)

    def canal_para_panel(self, por_defecto: discord.abc.Messageable) -> discord.abc.Messageable:
        """La tarjeta va siempre al canal fijado con /panel, no al canal del comando."""
        if self.canal_texto is not None:
            return self.canal_texto
        guild = getattr(por_defecto, "guild", None)
        guardado = canal_panel_guardado(getattr(guild, "id", None))
        if guardado is not None and self.client is not None:
            canal = self.client.get_channel(guardado)
            if canal is not None:
                self.canal_texto = canal
                return canal
        # sin /panel configurado: buscar un canal de texto de comandos o bot
        for clave in ("comando", "bot", "musica"):
            for canal in getattr(guild, "text_channels", []) or []:
                if clave in unicodedata.normalize("NFKC", canal.name).lower():
                    self.canal_texto = canal
                    return canal
        self.canal_texto = por_defecto
        return por_defecto

    async def encolar(self, pistas: list[Pista], canal_texto: discord.abc.Messageable,
                      autor: str) -> None:
        for pista in pistas:
            pista.pedido_por = autor
            self.cola.append(pista)
        if self.aleatorio:
            self.mezclar()
        self.canal_texto = self.canal_para_panel(canal_texto)
        if not (self.voz and (self.voz.is_playing() or self.voz.is_paused())):
            await self._avanzar()

    async def asegurar_conexion(self, canal: discord.VoiceChannel) -> discord.VoiceClient:
        # Conectar dos veces al mismo servidor invalida la sesion anterior (close 4006).
        self.canal_voz = canal
        async with self._candado:
            existente = discord.utils.get(self.client.voice_clients, guild=canal.guild)
            if existente is not None:
                if existente.is_connected():
                    if existente.channel and existente.channel.id != canal.id:
                        await existente.move_to(canal)
                    self.voz = existente
                    return existente
                # Quedo un cliente muerto: si no lo sacamos, Discord cierra la
                # conexion nueva con 4006 (sesion duplicada).
                try:
                    await existente.disconnect(force=True)
                except Exception:
                    pass
                self.voz = None
            self.voz = await canal.connect(self_deaf=True, timeout=30.0, reconnect=True)
            return self.voz

    async def reconectar(self) -> None:
        """Vuelve al canal de voz y retoma el tema que estaba sonando."""
        if self.canal_voz is None:
            return
        # Si Discord nos movio y el audio nunca se corto, no hay nada que hacer:
        # cortar aca reiniciaria el tema desde el principio.
        if (
            self.voz is not None
            and self.voz.is_connected()
            and getattr(self.voz, "channel", None) is not None
            and self.voz.channel.id == self.canal_voz.id
            and (self.voz.is_playing() or self.voz.is_paused())
        ):
            log.info("La musica sigue sonando en %s: no reconecto", self.canal_voz)
            return
        pista = self.actual
        posicion = self._transcurrido()
        self.actual = None
        if pista is not None:
            # Mover el bot no tiene que reiniciar el tema: retomo donde iba.
            if posicion > 1.0:
                pista.desde = posicion
            self.cola.appendleft(pista)
        for intento in range(1, 4):
            try:
                await self.asegurar_conexion(self.canal_voz)
                await self._avanzar()
                return
            except Exception as error:
                log.error("No pude volver al canal de voz (intento %s de 3): %s", intento, error)
                if intento < 3:
                    await asyncio.sleep(4.0 * intento)
        log.error("Me rendi: no pude volver a %s", self.canal_voz)

    def _anotar_seguido(self) -> None:
        """Anota por donde va cada 15 s: si el bot se reinicia, sigue ahi."""
        if self._guardando is not None and not self._guardando.done():
            return
        self._guardando = self.client.loop.create_task(self._bucle_anotar())

    async def _bucle_anotar(self) -> None:
        while self.voz is not None and (self.voz.is_playing() or self.voz.is_paused()):
            if self.actual is None:
                return
            self.guardar_estado()
            await asyncio.sleep(15)

    def diagnostico(self) -> dict:
        """Todo lo que hace falta para entender un corte de audio."""
        conexion = getattr(self.voz, "_connection", None)
        actual = self.actual
        return {
            "sonando": bool(self.voz is not None and self.voz.is_playing()),
            "pausado": bool(self.voz is not None and self.voz.is_paused()),
            "titulo": actual.titulo if actual else "",
            "modo": "stream" if (actual is not None and actual.url_directa) else "archivo",
            "filtro": self.filtro_nombre,
            "volumen": int(self.volumen * 100),
            "cortes": self.cortes_totales,
            "cifrado": bool(conexion.can_encrypt) if conexion is not None else None,
            "latencia_ms": _ms(getattr(self.voz, "latency", None)),
            "cola": len(self.cola),
        }

    # panel

    def _transcurrido(self) -> float:
        if self.inicio is None:
            return 0.0
        fin = self.pausado_desde if self.pausado_desde is not None else time.monotonic()
        return max(0.0, fin - self.inicio)

    def _linea_progreso(self) -> str | None:
        if self.actual is None or not self.actual.duracion:
            return None
        total = self.actual.duracion
        actual = min(self._transcurrido(), total)
        tramos = 12
        lleno = int(tramos * actual / total)
        barra = "▬" * lleno + "🔘" + "▬" * max(0, tramos - lleno)
        return f"{barra} `{mmss(actual)} / {mmss(total)}`"

    def _texto_panel(self) -> str:
        if self.actual is None:
            return "🎵 **Sin reproduccion**"
        if self._cargando:
            icono = "⏳"
        elif self.voz and self.voz.is_paused():
            icono = "⏸️"
        elif self.actual.url_directa:
            icono = "🔴"
        else:
            icono = "🎵"
        lineas = [f"{icono} **{self.actual.titulo}**"]
        progreso = self._linea_progreso()
        if progreso:
            lineas.append(progreso)
        if self.actual.pedido_por:
            lineas.append(f"Pedido por {self.actual.pedido_por}")
        if self.cola:
            lineas.append(f"En cola: {len(self.cola)}")
        modo = []
        if self.repeticion == "tema":
            modo.append("🔂 repitiendo tema")
        elif self.repeticion == "cola":
            modo.append("🔁 repitiendo cola")
        if self.aleatorio:
            modo.append("🔀 aleatorio")
        if modo:
            lineas.append(" · ".join(modo))
        return "\n".join(lineas)

    def guardar_estado(self) -> None:
        """Deja anotado que suena y por donde va, para retomarlo al reiniciar."""
        if self.actual is None or self.canal_voz is None:
            return
        datos = _leer_estado()
        datos[str(self.canal_voz.guild.id)] = {
            "voz": self.canal_voz.id,
            "texto": getattr(self.canal_texto, "id", None),
            "volumen": self.volumen,
            "filtro": self.filtro_nombre,
            "repeticion": self.repeticion,
            "aleatorio": self.aleatorio,
            "actual": {
                "consulta": self.actual.consulta,
                "titulo": self.actual.titulo,
                "duracion": self.actual.duracion,
                "desde": self._transcurrido(),
                "archivo": str(self.actual.archivo) if self.actual.archivo else None,
            },
            "cola": [
                {"consulta": p.consulta, "titulo": p.titulo, "duracion": p.duracion}
                for p in self.cola
            ],
        }
        _guardar_estado(datos)

    async def restaurar(self, guild: discord.Guild) -> bool:
        """Vuelve a poner lo que sonaba antes de reiniciar."""
        datos = _leer_estado().get(str(guild.id))
        if not datos:
            return False
        canal_voz = guild.get_channel(datos.get("voz") or 0)
        if canal_voz is None or not hasattr(canal_voz, "connect"):
            _olvidar_estado(guild.id)
            return False
        if not any(not miembro.bot for miembro in canal_voz.members):
            log.info("No retomo la musica en %s: el canal de voz esta vacio", guild.name)
            _olvidar_estado(guild.id)
            return False

        guardadas: list[Pista] = []
        actual = datos.get("actual") or {}
        if actual.get("consulta"):
            pista = Pista(
                actual.get("titulo") or "Sin titulo",
                actual["consulta"],
                duracion=actual.get("duracion"),
                desde=float(actual.get("desde") or 0.0),
            )
            archivo = actual.get("archivo")
            if archivo and Path(archivo).exists():
                pista.archivo = Path(archivo)
            guardadas.append(pista)
        for guardada in datos.get("cola") or []:
            if guardada.get("consulta"):
                guardadas.append(
                    Pista(guardada.get("titulo") or "Sin titulo", guardada["consulta"],
                          duracion=guardada.get("duracion"))
                )
        if not guardadas:
            _olvidar_estado(guild.id)
            return False

        self.canal_texto = guild.get_channel(datos.get("texto") or 0) or canal_voz
        self.volumen = float(datos.get("volumen") or 1.0)
        filtro = str(datos.get("filtro") or "ninguno")
        self.filtro_nombre = filtro if filtro in FILTROS else "ninguno"
        self.repeticion = datos.get("repeticion") or "no"
        self.aleatorio = bool(datos.get("aleatorio"))
        conectado = False
        for intento in range(1, 6):
            try:
                log.info("Entrando al canal de voz en %s (intento %s/5)", guild.name, intento)
                await self.asegurar_conexion(canal_voz)
                conectado = True
                break
            except Exception as error:
                log.warning(
                    "No pude entrar al canal de voz en %s (intento %s/5): %s",
                    guild.name, intento, error,
                )
                await asyncio.sleep(8)
        if not conectado:
            log.error("No retomo la musica en %s: no pude conectarme al canal", guild.name)
            return False
        self.cola.clear()
        self.cola.extend(guardadas)
        _olvidar_estado(guild.id)
        log.info("Retomo donde habia quedado: %s (%s)", guardadas[0].titulo, mmss(guardadas[0].desde))
        await self._avanzar()
        return True

    def olvidar_estado(self) -> None:
        guild = self.canal_voz.guild.id if self.canal_voz is not None else None
        if guild:
            _olvidar_estado(guild)

    def esta_sonando(self) -> bool:
        if self.voz is None or self.actual is None:
            return False
        return self.voz.is_playing() or self.voz.is_paused()

    def texto_cola(self) -> str:
        if not self.cola:
            return "La cola esta vacia."
        lineas = []
        for numero, pista in enumerate(list(self.cola)[:10], 1):
            duracion = f" `{mmss(pista.duracion)}`" if pista.duracion else ""
            lineas.append(f"{numero}. **{pista.titulo}**{duracion}")
        resto = len(self.cola) - 10
        if resto > 0:
            lineas.append(f"... y {resto} mas")
        return "\n".join(lineas)

    def _opciones_ffmpeg(self) -> str:
        filtro = FILTROS.get(self.filtro_nombre, "")
        return f"-vn -af {filtro}" if filtro else "-vn"

    def fijar_filtro(self, nombre: str) -> str:
        """Cambia el filtro de audio. Si hay algo sonando, lo retoma donde estaba."""
        nombre = (nombre or "ninguno").lower()
        if nombre not in FILTROS:
            nombre = "ninguno"
        self.filtro_nombre = nombre
        self.guardar_estado()
        if self.voz is not None and self.voz.is_playing() and self.actual is not None:
            self.actual.desde = self._transcurrido()
            self._rehacer = True
            self.voz.stop()  # _al_terminar lo vuelve a poner con el filtro nuevo
        return nombre

    def fijar_volumen(self, valor: float) -> float:
        self.volumen = max(0.0, min(1.5, float(valor)))
        if self.fuente is not None:
            self.fuente.volume = self.volumen
        return self.volumen

    def _posiciones(self) -> list[float]:
        total = self.actual.duracion if self.actual else None
        if not total:
            return [0.0] * 5
        return [float(round(total * indice / 5 / 30) * 30) for indice in range(5)]

    def _opciones_salto(self) -> list[discord.SelectOption]:
        if self.actual is None or not self.actual.duracion:
            return [discord.SelectOption(label="Sin reproduccion", value="0")]
        total = self.actual.duracion
        paso = max(30, int(total / 8))
        opciones = []
        pos = 0
        while pos < total - 5 and len(opciones) < 10:
            opciones.append(discord.SelectOption(label=mmss(pos), value=str(pos)))
            pos += paso
        return opciones

    def _ajustar_botones(self) -> None:
        self._ajustar_vista(self.vista)

    def _ajustar_vista(self, vista: "Panel") -> None:
        pausa = discord.utils.get(vista.children, custom_id="pudin_pausa")
        if pausa is not None:
            en_pausa = bool(self.voz and self.voz.is_paused())
            pausa.emoji = "▶️" if en_pausa else "⏸️"
        salto = discord.utils.get(vista.children, custom_id="pudin_salto")
        if salto is not None:
            salto.options = self._opciones_salto()
        posiciones = self._posiciones()
        for boton in vista.posiciones:
            destino = posiciones[boton.indice]
            boton.posicion = destino
            boton.label = mmss(destino) if self.actual and self.actual.duracion else "--:--"
            boton.disabled = not (self.actual and self.actual.duracion)
        volumen = discord.utils.get(vista.children, custom_id="pudin_volumen")
        if volumen is not None:
            for opcion in volumen.options:
                opcion.default = abs(float(opcion.value) - self.volumen) < 0.01
        repetir = discord.utils.get(vista.children, custom_id="pudin_repetir")
        if repetir is not None:
            if self.repeticion == "tema":
                repetir.label = "Repetir: tema"
                repetir.emoji = "🔂"
                repetir.style = discord.ButtonStyle.success
            elif self.repeticion == "cola":
                repetir.label = "Repetir: cola"
                repetir.emoji = "🔁"
                repetir.style = discord.ButtonStyle.success
            else:
                repetir.label = "Repetir: no"
                repetir.emoji = "🔁"
                repetir.style = discord.ButtonStyle.secondary
        azar = discord.utils.get(vista.children, custom_id="pudin_aleatorio")
        if azar is not None:
            azar.label = f"Aleatorio: {'si' if self.aleatorio else 'no'}"
            azar.style = (
                discord.ButtonStyle.success if self.aleatorio else discord.ButtonStyle.secondary
            )

    def texto_panel(self) -> str:
        return self._texto_panel()

    def _guild_id(self) -> int | None:
        guild = getattr(self.canal_texto, "guild", None)
        return getattr(guild, "id", None)

    def _recordar(self, clave: str, mensaje: discord.Message | None) -> None:
        guild = self._guild_id()
        if guild is None:
            return
        datos = _leer_paneles()
        actual = datos.setdefault(str(guild), {})
        if mensaje is None:
            actual.pop(clave, None)
        else:
            actual[clave] = {"canal": mensaje.channel.id, "mensaje": mensaje.id}
        _guardar_paneles(datos)

    async def _recuperar(self, clave: str) -> discord.Message | None:
        guild = self._guild_id()
        if guild is None or self.client is None:
            return None
        datos = _leer_paneles().get(str(guild), {}).get(clave)
        if not datos:
            return None
        canal = self.client.get_channel(datos["canal"])
        if canal is None:
            return None
        try:
            return await canal.fetch_message(datos["mensaje"])
        except discord.HTTPException:
            return None

    async def _editar(self, mensaje: discord.Message | None, texto: str, vista) -> discord.Message | None:
        if mensaje is None:
            return None
        try:
            return await mensaje.edit(content=texto, view=vista)
        except discord.NotFound:
            return None
        except Exception:
            return mensaje

    def _es_privado(self) -> bool:
        return self._guild_id() in GUILDS_PRIVADOS

    async def actualizar_panel(self) -> None:
        try:
            await self._actualizar_panel()
        except Exception as error:
            log.debug("No pude actualizar el panel: %s", error)

    async def _actualizar_panel(self) -> None:
        self._ajustar_botones()
        if self.client is not None:
            try:
                self.client.add_view(self.vista)
            except Exception:
                pass
        texto = self._texto_panel()
        privado = self._es_privado()
        self.panel = await self._editar(self.panel, texto, None if privado else self.vista)
        if privado:
            self.panel_donadores = await self._editar(self.panel_donadores, texto, self.vista)
        self._recordar("publico", self.panel)
        self._recordar("donadores", self.panel_donadores)

    async def _mostrar_panel(self) -> None:
        if self.canal_texto is None:
            return
        self._ajustar_botones()
        texto = self._texto_panel()
        privado = self._es_privado()
        vista_publica = None if privado else self.vista
        if self.panel is None:
            self.panel = await self._recuperar("publico")
        if self.panel is None:
            try:
                self.panel = await self.canal_texto.send(texto, view=vista_publica)
            except Exception:
                pass
        else:
            self.panel = await self._editar(self.panel, texto, vista_publica)
        self._recordar("publico", self.panel)

        if not privado:
            return
        canal = canal_donadores(getattr(self.canal_texto, "guild", None))
        if canal is None:
            return
        if self.panel_donadores is None:
            self.panel_donadores = await self._recuperar("donadores")
        if self.panel_donadores is None:
            try:
                self.panel_donadores = await canal.send(texto, view=self.vista)
            except Exception as error:
                log.warning("No pude publicar los controles de donadores: %s", error)
        else:
            self.panel_donadores = await self._editar(self.panel_donadores, texto, self.vista)
        self._recordar("donadores", self.panel_donadores)

    # reproduccion

    def _al_terminar(self, error: Exception | None) -> None:
        if time.monotonic() < self._callado_hasta:
            return
        colchon = self.colchon
        if colchon is not None and colchon.cortes:
            self.cortes_totales += colchon.cortes
            datos = self.diagnostico()
            log.warning(
                "El audio se quedo sin datos %s vez/veces: %s, filtro %s, "
                "cifrado %s, latencia %s ms",
                colchon.cortes, datos["modo"], datos["filtro"],
                datos["cifrado"], datos["latencia_ms"],
            )
        self.colchon = None
        if getattr(self, "_rehacer", False):
            self._rehacer = False
            if self.actual is not None:
                self.cola.appendleft(self.actual)
            self.client.loop.call_soon_threadsafe(
                lambda: asyncio.ensure_future(self._avanzar())
            )
            return
        if error:
            log.error("Error de reproduccion: %s", error)
        self.client.loop.call_soon_threadsafe(
            lambda: asyncio.ensure_future(self._avanzar())
        )

    def _borrar_actual(self) -> None:
        if self.actual and self.actual.archivo and self.actual.archivo.exists():
            if any(pista is self.actual for pista in self.cola):
                return
            try:
                self.actual.archivo.unlink()
            except OSError:
                pass

    async def _avanzar(self) -> None:
        if self._avanzando:
            return
        guild_id = self._guild_id()
        if (
            estado is not None
            and guild_id is not None
            and estado.ocupado_por(guild_id) == "trivia"
        ):
            log.info("Hay una trivia andando: la musica espera su turno")
            return
        self._avanzando = True
        try:
            while True:
                if not self.cola and not self._reponer():
                    break
                if self.voz is None or not self.voz.is_connected():
                    self.actual = None
                    await self.actualizar_panel()
                    return

                if not self.voz.is_connected():
                    try:
                        await self.voz.wait_until_connected(timeout=20)
                    except asyncio.TimeoutError:
                        log.error("La conexion de voz no termino de establecerse.")
                        return

                self._borrar_actual()
                pista = self.cola.popleft()
                self.actual = pista
                self._salteado = False
                self.historial.append(pista)
                del self.historial[:-50]
                self._cargando = True
                try:
                    await self._mostrar_panel()
                except Exception as error:
                    log.warning("No pude actualizar el panel: %s", error)

                try:
                    await self.descargar(pista)
                except Exception as error:
                    self._cargando = False
                    log.error("No pude descargar %s: %s", pista.titulo, error)
                    if es_error_de_verificacion(error) and not self._avisado_cookies:
                        self._avisado_cookies = True
                        if self.canal_texto is not None:
                            try:
                                await self.canal_texto.send(
                                    "YouTube pidio verificacion de cuenta. "
                                    "Exporta tus cookies y guardalas como `cookies.txt` "
                                    "en la carpeta del bot, despues reinicia."
                                )
                            except discord.HTTPException:
                                pass
                    continue

                if not pista.url_directa and (not pista.archivo or not pista.archivo.exists()):
                    log.error(
                        "No tengo como reproducir %s (%s), salto a la siguiente.",
                        pista.titulo,
                        pista.archivo or "sin archivo",
                    )
                    continue

                conexion = getattr(self.voz, "_connection", None)
                for _ in range(20):
                    if conexion is None or conexion.can_encrypt:
                        break
                    await asyncio.sleep(0.5)
                if conexion is not None and not conexion.can_encrypt:
                    log.warning(
                        "La sesion de voz no se cifro (DAVE no negociado) despues de "
                        "10s: es probable que NADIE escuche. Proba /salir y /play de "
                        "nuevo; si sigue, revisar davey y la version de discord.py."
                    )

                if pista.url_directa:
                    antes = ["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5"]
                    if pista.desde:
                        antes = ["-ss", f"{pista.desde:.2f}"] + antes
                    agente = pista.cabeceras.get("User-Agent")
                    if agente:
                        antes += ["-user_agent", agente]
                    extra = {k: v for k, v in pista.cabeceras.items() if k.lower() != "user-agent"}
                    if extra:
                        antes += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in extra.items())]
                    fuente = discord.FFmpegPCMAudio(
                        pista.url_directa,
                        executable=ruta_ffmpeg() or "ffmpeg",
                        before_options=" ".join(shlex.quote(opcion) for opcion in antes),
                        options=self._opciones_ffmpeg(),
                    )
                else:
                    fuente = discord.FFmpegPCMAudio(
                        str(pista.archivo),
                        executable=ruta_ffmpeg() or "ffmpeg",
                        before_options=f"-ss {pista.desde:.2f}" if pista.desde else None,
                        options=self._opciones_ffmpeg(),
                    )

                self._cargando = False
                self.colchon = Colchon(fuente)
                self.fuente = discord.PCMVolumeTransformer(self.colchon, volume=self.volumen)
                self.inicio = time.monotonic() - pista.desde
                self.pausado_desde = None
                self.guardar_estado()
                try:
                    self.voz.play(self.fuente, after=self._al_terminar)
                except discord.ClientException:
                    # Ya habia audio de otra conexion: lo corto y arranco igual.
                    log.info("Habia audio viejo sonando; lo corto y arranco el tema")
                    self._callado_hasta = time.monotonic() + 1.0
                    self.voz.stop()
                    await asyncio.sleep(0.3)
                    self.voz.play(self.fuente, after=self._al_terminar)
                self._anotar_seguido()
                log.info("Reproduciendo: %s", pista.titulo)
                try:
                    await self._mostrar_panel()
                except Exception as error:
                    log.warning("No pude actualizar el panel: %s", error)
                self.client.loop.create_task(self._precargar())
                return

            self._borrar_actual()
            self.actual = None
            self.olvidar_estado()
            await self.actualizar_panel()
        finally:
            self._avanzando = False

    async def _precargar(self) -> None:
        """Baja la proxima pista mientras suena la actual, para que no haya silencio."""
        if self._descargando or not self.cola:
            return
        siguiente = next((p for p in self.cola if p.archivo is None), None)
        if siguiente is None:
            return
        self._descargando = True
        try:
            await self.descargar(siguiente)
            log.info("Precargada: %s", siguiente.titulo)
        except Exception as error:
            log.warning("No pude precargar %s: %s", siguiente.titulo, error)
        finally:
            self._descargando = False

    async def alternar_pausa(self) -> str:
        if self.voz is None or self.actual is None:
            return "No hay nada sonando."
        if self.voz.is_paused():
            self.voz.resume()
            if self.pausado_desde is not None and self.inicio is not None:
                self.inicio += time.monotonic() - self.pausado_desde
            self.pausado_desde = None
            await self.actualizar_panel()
            return "▶️ Reanudado."
        if self.voz.is_playing():
            self.voz.pause()
            self.pausado_desde = time.monotonic()
            await self.actualizar_panel()
            return "⏸️ En pausa."
        return "No hay nada sonando."

    async def tono(self, segundos: int = 5) -> None:
        """Tono de prueba, sin pasar por YouTube."""
        if self.voz is None:
            return
        if self.voz.is_playing():
            self.voz.stop()
            await asyncio.sleep(0.5)
        fuente = discord.FFmpegPCMAudio(
            f"sine=frequency=440:duration={segundos}",
            executable=ruta_ffmpeg() or "ffmpeg",
            before_options="-f lavfi",
            options="-vn",
        )
        self.voz.play(fuente)
        log.info("Tono de prueba de %s segundos", segundos)

    async def saltar_a(self, segundos: float) -> str:
        if self.actual is None or self.voz is None:
            return "No hay nada sonando."
        pista = self.actual
        total = pista.duracion or 0
        destino = max(0.0, float(segundos))
        if total and destino >= total - 1:
            await self.saltar()
            return "Fin del tema."
        pista.desde = destino
        # se saca de "actual" para que _avanzar no borre el archivo ya descargado
        self.actual = None
        self.cola.appendleft(pista)
        self.inicio = time.monotonic() - destino
        if self.voz.is_playing() or self.voz.is_paused():
            self.voz.stop()
        else:
            await self._avanzar()
        return f"⏱️ {mmss(destino)}"

    async def mover(self, delta: float) -> str:
        return await self.saltar_a(self._transcurrido() + delta)

    async def ciclo_repeticion(self) -> str:
        orden = ["no", "tema", "cola"]
        self.repeticion = orden[(orden.index(self.repeticion) + 1) % len(orden)]
        await self.actualizar_panel()
        return self.repeticion

    async def alternar_aleatorio(self) -> bool:
        self.aleatorio = not self.aleatorio
        if self.aleatorio:
            self.mezclar()
        await self.actualizar_panel()
        return self.aleatorio

    def mezclar(self) -> None:
        lista = list(self.cola)
        random.shuffle(lista)
        self.cola.clear()
        self.cola.extend(lista)

    def _reponer(self) -> bool:
        """Llena la cola segun el modo de repeticion. False si no hay mas nada."""
        if self._salteado:
            self._salteado = False
            return False
        if self.repeticion == "tema" and self.actual is not None:
            self.cola.append(self.actual)
            return True
        if self.repeticion == "cola" and self.historial:
            self.cola.extend(self.historial)
            self.historial.clear()
            if self.aleatorio:
                self.mezclar()
            return True
        return False

    async def saltar(self) -> str | None:
        anterior = self.actual.titulo if self.actual else None
        self._salteado = True
        if self.voz and (self.voz.is_playing() or self.voz.is_paused()):
            self.voz.stop()
        return anterior

    async def detener(self) -> None:
        self.cola.clear()
        self.historial.clear()
        if self.voz and (self.voz.is_playing() or self.voz.is_paused()):
            self.voz.stop()
        self.actual = None
        self._borrar_actual()
        self.fuente = None
        self.inicio = None
        self.pausado_desde = None
        self.olvidar_estado()
        await self.actualizar_panel()

    async def desconectar(self) -> None:
        await self.detener()
        if self.voz and self.voz.is_connected():
            await self.voz.disconnect()
        self.voz = None
        self.canal_voz = None
        self.panel = None
        self.panel_donadores = None
        self.fuente = None
        self.inicio = None
        self.pausado_desde = None
        self.olvidar_estado()
