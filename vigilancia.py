"""Auto-moderacion: invitaciones, estafas, palabras prohibidas, spam y raids."""

from __future__ import annotations

import re
import time
import unicodedata
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path

import discord

CARPETA = Path(__file__).resolve().parent
LISTA_PALABRAS = CARPETA / "filtro.txt"

INVITACION = re.compile(r"(?:discord\.gg|discord(?:app)?\.com/invite|discord\.me)/[\w-]+", re.I)

SENALES_ESTAFA = (
    "free nitro",
    "nitro gratis",
    "nitro free",
    "regalo de steam",
    "steamcommunity.com/gift",
    "ganaste un",
    "ganaste una",
    "claim your prize",
    "free robux",
    "duplicamos tus",
)

# si no hay filtro.txt, se usa esta lista (se puede ampliar sin tocar el codigo)
PALABRAS = (
    "hijo de puta", "hdp", "forro", "forra", "concha de tu madre",
    "puto", "puta", "putos", "putas", "pendejo", "pendeja", "boludo de mierda",
    "cagon", "mogolico", "retrasado mental", "negro de mierda", "sudaca",
    "matate", "matalo", "ojala te mueras",
)

# parecidos a los de las estafas de nitro/steam (no son los oficiales)
DOMINIOS_FALSOS = (
    "steamcommunlty", "steamcomunnity", "steamcommunnity", "steamcomunity",
    "discord-nitro", "discordnitro", "dlscord", "discord-gift", "discordgift",
    "nitro-gift", "nitrogift", "free-nitro", "nitroairdrop", "csgo-skins",
    "steamcommunity.gift", "steamcommunlty.com",
)

ENLACE = re.compile(r"https?://\S+|www\.\S+", re.I)

# canales donde no se filtra nada (ahi se comparten pruebas y links)
SIN_FILTRO = ("reportes", "staff", "registro")

LIMITE_SPAM = 5
VENTANA_SPAM = 8.0


def es_staff(miembro: discord.Member) -> bool:
    permisos = getattr(miembro, "guild_permissions", None)
    return bool(permisos and (permisos.administrator or permisos.manage_messages))


_CACHE_PALABRAS: dict[str, object] = {"cuando": 0.0, "lista": ()}


def _sin_acentos(texto: str) -> str:
    plano = unicodedata.normalize("NFKD", texto)
    return "".join(letra for letra in plano if not unicodedata.combining(letra))


def palabras_prohibidas() -> tuple[str, ...]:
    """La lista de filtro.txt si existe; si no, la de fabrica (se relee si cambia)."""
    try:
        modificado = LISTA_PALABRAS.stat().st_mtime
    except OSError:
        return PALABRAS
    if _CACHE_PALABRAS["cuando"] == modificado:
        return _CACHE_PALABRAS["lista"]  # type: ignore[return-value]
    lista = []
    try:
        for linea in LISTA_PALABRAS.read_text(encoding="utf-8", errors="replace").splitlines():
            limpia = linea.strip()
            if limpia and not limpia.startswith("#"):
                lista.append(limpia.lower())
    except OSError:
        return PALABRAS
    _CACHE_PALABRAS["cuando"] = modificado
    _CACHE_PALABRAS["lista"] = tuple(lista) or PALABRAS
    return tuple(lista) or PALABRAS


def palabra_prohibida(texto: str) -> str | None:
    bajo = _sin_acentos(texto).lower()
    for palabra in palabras_prohibidas():
        if re.search(rf"(?<!\w){re.escape(_sin_acentos(palabra).lower())}(?!\w)", bajo):
            return palabra
    return None


def dominio_falso(texto: str) -> str | None:
    bajo = texto.lower()
    for dominio in DOMINIOS_FALSOS:
        if dominio in bajo:
            return dominio
    return None


def motivo_bloqueo(texto: str) -> str | None:
    if INVITACION.search(texto):
        return "invitacion a otro servidor"
    bajo = texto.lower()
    if any(senal in bajo for senal in SENALES_ESTAFA):
        return "posible estafa"
    falso = dominio_falso(texto)
    if falso:
        return f"enlace falso de estafa ({falso})"
    prohibida = palabra_prohibida(texto)
    if prohibida:
        return f"palabra prohibida ({prohibida})"
    return None


def canal_sin_filtro(nombre: str) -> bool:
    bajo = (nombre or "").lower()
    return any(clave in bajo for clave in SIN_FILTRO)


class AntiSpam:
    """Cuenta cuantos mensajes manda cada persona en una ventana de segundos."""

    def __init__(self, limite: int = LIMITE_SPAM, ventana: float = VENTANA_SPAM) -> None:
        self.limite = limite
        self.ventana = ventana
        self._marcas: dict[int, deque[float]] = defaultdict(deque)

    def es_spam(self, autor_id: int) -> bool:
        ahora = time.monotonic()
        marcas = self._marcas[autor_id]
        marcas.append(ahora)
        while marcas and ahora - marcas[0] > self.ventana:
            marcas.popleft()
        return len(marcas) >= self.limite


CUENTAS_RAID = 8
VENTANA_RAID = 12.0
CALMA_RAID = 180.0
EDAD_RAID_HORAS = 2.0


class AntiRaid:
    """Mira si entran muchas cuentas juntas y, si pasa, avisa y frena.

    Durante el raid, las cuentas recien creadas (menos de EDAD_RAID_HORAS) se
    expulsan solas; las demas entran pero quedan anotadas en el registro.
    """

    def __init__(
        self,
        cuentas: int = CUENTAS_RAID,
        ventana: float = VENTANA_RAID,
        calma: float = CALMA_RAID,
        edad_horas: float = EDAD_RAID_HORAS,
    ) -> None:
        self.cuentas = cuentas
        self.ventana = ventana
        self.calma = calma
        self.edad_horas = edad_horas
        self._ingresos: dict[int, deque[float]] = defaultdict(deque)
        self._hasta: dict[int, float] = {}

    def en_raid(self, guild_id: int) -> bool:
        return time.monotonic() < self._hasta.get(guild_id, 0.0)

    def registrar(self, guild_id: int) -> bool:
        """Anota un ingreso. True si con este hay raid (o sigue el raid)."""
        ahora = time.monotonic()
        marcas = self._ingresos[guild_id]
        marcas.append(ahora)
        while marcas and ahora - marcas[0] > self.ventana:
            marcas.popleft()
        if len(marcas) >= self.cuentas:
            self._hasta[guild_id] = ahora + self.calma
            marcas.clear()
            return True
        return self.en_raid(guild_id)

    def sospechosa(self, miembro: discord.Member) -> bool:
        creada = getattr(miembro, "created_at", None)
        if creada is None:
            return False
        edad = (datetime.now(timezone.utc) - creada).total_seconds() / 3600
        return edad < self.edad_horas
