"""Cuentas que entran a spamear o estafar.

Mira el perfil en el momento en que la persona entra, sin esperar a que mande
nada: cuenta nueva + nombre con pinta de estafa es lo que se ve en estos casos.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone

UMBRAL_AVISO = 50
UMBRAL_EXPULSION = 75

ESTAFA = (
    "nitro", "free", "gratis", "regalo", "gift", "steam", "airdrop", "crypto",
    "bitcoin", "inverti", "inversion", "ganancia", "premio", "sorteo", "giveaway",
    "hack", "cheat", "onlyfans", "packs", "xxx", "18+", "robux", "casino",
    "apuestas", "cripto", "usdt",
)

IMITACION = (
    "discord", "pudin", "pudines", "soporte", "support", "admin", "moderador",
    "owner", "dueno", "staff", "verificado", "verified", "oficial", "official",
    "seguridad", "security",
)

ENLACE = re.compile(r"(?:https?://|www\.|discord\.gg|t\.me/|wa\.me/)", re.I)
INVISIBLES = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
DIGITOS_FINAL = re.compile(r"\d{4,}$")
GENERADO = re.compile(r"^[a-z]{5,}\d{3,}$", re.I)


def _sin_acentos(texto: str) -> str:
    plano = unicodedata.normalize("NFKD", texto)
    return "".join(letra for letra in plano if not unicodedata.combining(letra))


def _dias(member) -> float:
    creada = getattr(member, "created_at", None)
    if creada is None:
        return 9999.0
    return (datetime.now(timezone.utc) - creada).total_seconds() / 86400


def es_nueva(member, dias: float = 7.0) -> bool:
    return _dias(member) < dias


def _sin_foto(member) -> bool:
    """Sin foto propia. `Member.avatar` es solo la del servidor: hay que mirar la global."""
    usuario = getattr(member, "user", None) or member
    return getattr(usuario, "avatar", None) is None


def nombre_completo(member) -> str:
    partes = [
        getattr(member, "name", "") or "",
        getattr(member, "global_name", "") or "",
        getattr(member, "nick", "") or "",
    ]
    return " ".join(parte for parte in partes if parte).strip()


def analizar(member) -> tuple[int, list[str], bool]:
    """Puntaje 0-100, motivos, y si hay una senal fuerte (para expulsar sin dudar)."""
    puntaje = 0
    motivos: list[str] = []
    duro = False

    edad = _dias(member)
    if edad < 1:
        puntaje += 45
        motivos.append("la cuenta se creo hace menos de un dia")
    elif edad < 3:
        puntaje += 35
        motivos.append("la cuenta tiene menos de 3 dias")
    elif edad < 7:
        puntaje += 20
        motivos.append("la cuenta tiene menos de una semana")
    elif edad < 30:
        puntaje += 8

    if _sin_foto(member):
        puntaje += 15
        motivos.append("no tiene foto de perfil")

    crudo = nombre_completo(member)
    bajo = _sin_acentos(crudo).lower()
    usuario = getattr(member, "name", "") or ""

    if ENLACE.search(crudo):
        puntaje += 40
        duro = True
        motivos.append("el nombre tiene un enlace")
    if INVISIBLES.search(crudo):
        puntaje += 20
        duro = True
        motivos.append("el nombre tiene caracteres invisibles")
    if DIGITOS_FINAL.search(usuario):
        puntaje += 15
        motivos.append("el nombre termina en muchos numeros")
    if GENERADO.match(usuario):
        puntaje += 10
        motivos.append("el nombre parece generado")

    estafa = [palabra for palabra in ESTAFA if palabra in bajo]
    if estafa:
        duro = True
        if edad < 7:
            puntaje += 55
        elif edad < 30:
            puntaje += 25
        else:
            puntaje += 10
        motivos.append(f"el nombre dice «{estafa[0]}», tipico de estafas")

    imita = [palabra for palabra in IMITACION if palabra in bajo]
    if imita:
        duro = True
        if edad < 7:
            puntaje += 60
        elif edad < 30:
            puntaje += 40
        else:
            puntaje += 15
        motivos.append(f"el nombre imita al staff o al bot («{imita[0]}»)")

    return min(puntaje, 100), motivos, duro
