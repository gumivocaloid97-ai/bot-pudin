"""Arma la guia de comandos de los canales.

Sale de los comandos reales del bot, asi que no queda vieja: si mañana se
agrega uno, aparece solo en la guia que le corresponde.
"""

from __future__ import annotations

import json
from pathlib import Path

import discord

import permisos

ARCHIVO = "guia.json"

# (titulo, color, comandos en el orden que se muestran)
CATEGORIAS = [
    ("🎵 Música", 0x1ABC9C, [
        "play", "cola", "pausa", "saltar", "parar", "salir", "filtro", "controles",
    ]),
    ("🎚 Niveles y perfil", 0x3498DB, [
        "nivel", "top", "usuario", "servidor", "ping", "version",
    ]),
    ("🎉 Comunidad", 0xE67E22, [
        "encuesta", "recordar", "cumple", "meme", "ia", "probar", "ranking",
    ]),
    ("🧭 Ayuda", 0x95A5A6, ["ayuda", "comandos"]),
    ("🛡️ Moderación", 0xE74C3C, [
        "borrar", "limpiar", "expulsar", "banear", "silenciar", "warn", "warns",
        "unwarn", "ban-grooming", "edad", "edad-faltantes", "sorteo", "panel",
    ]),
    ("🔒 Dios Pudin", 0x8E44AD, [
        "reiniciar", "actualizar", "cookies", "diagnostico", "comandos-staff",
        "colores", "contador", "donador", "donadores", "quitar-donador",
        "ticket-panel", "edad-panel", "radio-fija", "radio-ahora", "radio-tema",
        "estilo", "rol", "roles",
    ]),
]


def descripciones(arbol) -> dict[str, str]:
    """nombre del comando -> lo que dice su descripcion en Discord."""
    salida = {}
    for comando in arbol.get_commands():
        salida[comando.name] = (comando.description or "").strip().rstrip(".")
    return salida


def _lineas(nombres, descs, maximo=4000) -> str:
    partes = []
    for nombre in nombres:
        texto = descs.get(nombre, "")
        partes.append(f"`/{nombre}` — {texto}" if texto else f"`/{nombre}`")
    armado = "\n".join(partes)
    return armado[:maximo]


def embeds(
    arbol, niveles, titulo: str, pie: str, plugins_modulo=None, version: str = ""
) -> list[discord.Embed]:
    """Un embed por categoria, con los comandos de esos niveles."""
    descs = descripciones(arbol)
    salida = []
    for nombre_categoria, color, nombres in CATEGORIAS:
        elegidos = [
            nombre for nombre in nombres
            if nombre in descs and permisos.nivel_del_comando(nombre) in niveles
        ]
        if not elegidos:
            continue
        salida.append(
            discord.Embed(
                title=nombre_categoria,
                description=_lineas(elegidos, descs),
                color=color,
            )
        )

    if plugins_modulo is not None:
        cargados = [p for p in plugins_modulo.estado() if p["estado"] == "ok" and p["comandos"]]
        if cargados:
            detalle = "\n".join(
                "`/" + "` `/" .join(p["comandos"]) + f"` — {p['nombre']}" for p in cargados
            )
            salida.append(
                discord.Embed(title="🔌 Plugins", description=detalle[:4000], color=0x9B59B6)
            )

    if salida:
        salida[0].description = f"{titulo}\n\n{salida[0].description}"[:4000]
        salida[-1].set_footer(text=f"{pie} · {version}" if version else pie)
    return salida[:10]


def embeds_publicos(arbol, plugins_modulo=None, version: str = "") -> list[discord.Embed]:
    """Lo que ve cualquiera en #comandos."""
    return embeds(
        arbol,
        {permisos.BASICO},
        "**Estos los puede usar cualquiera.**",
        "Si sos del staff, mirá el canal de staff",
        plugins_modulo,
        version,
    )


def embeds_staff(arbol, version: str = "") -> list[discord.Embed]:
    """Lo que ve el equipo en #staff: moderacion y Dios Pudin."""
    return embeds(
        arbol,
        {permisos.MOD, permisos.DONADOR, permisos.DIOS},
        "**Estos son para el equipo y los donadores.**\n"
        "💎 donadores · 🛡️ moderación · 🔒 solo Dios Pudin",
        "Bot Pudin · si falta algo, avisale a Dios Pudin",
        None,
        version,
    )


# --- memoria de donde quedo publicada cada guia ---

def leer(carpeta: Path | None = None) -> dict:
    ruta = (carpeta or Path(__file__).resolve().parent) / ARCHIVO
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def recordar(cual: str, canal_id: int, mensaje_id: int, carpeta: Path | None = None) -> None:
    ruta = (carpeta or Path(__file__).resolve().parent) / ARCHIVO
    datos = leer(carpeta)
    datos[cual] = {"canal": int(canal_id), "mensaje": int(mensaje_id)}
    try:
        ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass
