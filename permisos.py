"""Quien puede usar que comando.

Tres niveles, de mayor a menor:

  DIOS     el dueño del servidor, quien tenga el rol "Dios Pudin" o el permiso
           Administrador de Discord. Puede con todo.
  MOD      quien tenga el rol "Moderador" o algun permiso de moderacion.
           Puede moderar y todo lo basico.
  DONADOR  quien tenga el rol de donador. Paneles que son beneficio de quien
           dona, como el de musica. El equipo tambien puede.
  BASICO   cualquier miembro. Musica, niveles, perfil y ayuda.
"""

from __future__ import annotations

import json
from pathlib import Path

DIOS, MOD, DONADOR, BASICO = 4, 3, 2, 1

NOMBRES_DIOS = {"dios pudin", "dios", "dios pudin v2", "owner", "dueño"}
NOMBRES_MOD = {"moderador", "moderadora", "mod", "mods", "staff", "moderacion"}
NOMBRES_DONADOR = {"donador", "donadora", "donadores", "donante", "vip"}

# Nombres de comando (los mismos de Discord, con guion) y su nivel minimo.
NIVELES = {
    # --- solo Dios Pudin: configuracion, dinero, radio y mantenimiento ---
    "actualizar": DIOS,
    "colores": DIOS,
    "comandos": BASICO,
    "controles": DONADOR,
    "contador": DIOS,
    "cookies": DIOS,
    "diagnostico": DIOS,
    "donador": DIOS,
    "donadores": DIOS,
    "edad-panel": MOD,
    "estilo": DIOS,
    "quitar-donador": DIOS,
    "radio-ahora": DIOS,
    "radio-fija": DIOS,
    "radio-tema": DIOS,
    "reiniciar": DIOS,
    "rol": DIOS,
    "roles": DIOS,
    "ticket-panel": MOD,
    # --- moderacion ---
    "ban-grooming": MOD,
    "banear": MOD,
    "borrar": MOD,
    "comandos-staff": MOD,
    "edad": MOD,
    "edad-faltantes": MOD,
    "expulsar": MOD,
    "limpiar": MOD,
    "panel": MOD,
    "silenciar": MOD,
    "unwarn": MOD,
    "warn": MOD,
    "warns": MOD,
    # --- basicos: cualquiera ---
    "ayuda": BASICO,
    "cola": BASICO,
    "cumple": BASICO,
    "encuesta": BASICO,
    "filtro": BASICO,
    "ia": BASICO,
    "meme": BASICO,
    "nivel": BASICO,
    "parar": BASICO,
    "pausa": BASICO,
    "ping": BASICO,
    "play": BASICO,
    "probar": BASICO,
    "ranking": BASICO,
    "recordar": BASICO,
    "salir": BASICO,
    "saltar": BASICO,
    "servidor": BASICO,
    "sorteo": BASICO,
    "top": BASICO,
    "usuario": BASICO,
    "version": BASICO,
}

ETIQUETAS = {DIOS: "Dios Pudin", MOD: "moderacion", DONADOR: "donadores", BASICO: ""}
MARCAS = {DIOS: "🔒", MOD: "🛡️", DONADOR: "💎", BASICO: ""}


def nivel_del_comando(nombre: str) -> int:
    return NIVELES.get(nombre, BASICO)


def nivel_de(miembro) -> int:
    """Nivel del que esta usando el comando."""
    if miembro is None:
        return BASICO

    gremio = getattr(miembro, "guild", None)
    if gremio is not None and getattr(miembro, "id", None) == getattr(gremio, "owner_id", None):
        return DIOS

    roles = getattr(miembro, "roles", None) or ()
    nombres = {
        str(getattr(rol, "name", "")).strip().casefold() for rol in roles
    }
    if nombres & NOMBRES_DIOS:
        return DIOS

    permisos = getattr(miembro, "guild_permissions", None)
    if permisos is not None and getattr(permisos, "administrator", False):
        return DIOS
    if nombres & NOMBRES_MOD:
        return MOD
    if permisos is not None and any(
        getattr(permisos, campo, False)
        for campo in ("moderate_members", "manage_messages", "kick_members",
                      "ban_members", "manage_guild")
    ):
        return MOD
    if any(cada in nombre for nombre in nombres for cada in NOMBRES_DONADOR):
        return DONADOR
    return BASICO


def puede(miembro, nombre_comando: str) -> tuple[bool, str]:
    """(si puede, motivo del rechazo)."""
    necesario = nivel_del_comando(nombre_comando)
    if nivel_de(miembro) >= necesario:
        return True, ""
    if necesario == DIOS:
        return False, "Ese comando es solo para Dios Pudin."
    if necesario == DONADOR:
        return False, "Ese comando es para donadores y el equipo."
    return False, "Ese comando es para el equipo de moderacion."


def marca(nombre_comando: str) -> str:
    return MARCAS[nivel_del_comando(nombre_comando)]


def tabla() -> str:
    """La tabla para revisar de un vistazo."""
    orden = {DIOS: 0, MOD: 1, DONADOR: 2, BASICO: 3}
    filas = sorted(NIVELES.items(), key=lambda par: (orden[par[1]], par[0]))
    lineas = []
    for nivel in (DIOS, MOD, DONADOR, BASICO):
        titulo = {
            DIOS: "DIOS PUDIN", MOD: "MODERACION", DONADOR: "DONADORES",
            BASICO: "BASICOS (todos)",
        }[nivel]
        nombres = [nombre for nombre, n in filas if n == nivel]
        lineas.append(f"\n{titulo} ({len(nombres)}):")
        lineas.append("  " + " · ".join(nombres))
    return "\n".join(lineas)


# --- lo que se cambia desde el panel de la PC ------------------------------

ARCHIVO = Path(__file__).with_name("permisos.json")
POR_DEFECTO = dict(NIVELES)

# Orden en el que se muestran las columnas de la tabla.
NIVELES_UI = (
    (BASICO, "Miembro común", "👥"),
    (DONADOR, "Donador", "💎"),
    (MOD, "Mod", "🛡️"),
    (DIOS, "Admin", "🔒"),
)


def cargar() -> None:
    """Pisa los niveles con lo que se haya cambiado desde el panel."""
    try:
        datos = json.loads(ARCHIVO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(datos, dict):
        return
    for nombre, nivel in datos.items():
        if nombre in NIVELES and isinstance(nivel, int) and nivel in (DIOS, MOD, DONADOR, BASICO):
            NIVELES[nombre] = nivel


def guardar() -> None:
    """Guarda solo lo que quedo distinto del original, asi las versiones nuevas
    pueden seguir cambiando los valores por defecto."""
    cambios = {nombre: nivel for nombre, nivel in NIVELES.items() if POR_DEFECTO.get(nombre) != nivel}
    try:
        if cambios:
            ARCHIVO.write_text(json.dumps(cambios, ensure_ascii=False, indent=1), encoding="utf-8")
        elif ARCHIVO.exists():
            ARCHIVO.unlink()
    except OSError:
        pass


def cambiar(nombre: str, nivel: int) -> bool:
    """True si el cambio se hizo. Se aplica al toque, sin reiniciar.

    Acepta comandos que no estaban en la lista (un plugin nuevo, por ejemplo):
    se agregan solos con el nivel que elijas.
    """
    nombre = str(nombre or "").strip().lstrip("/").lower()
    if not nombre or nivel not in (DIOS, MOD, DONADOR, BASICO):
        return False
    NIVELES[nombre] = nivel
    guardar()
    return True


def listado(nombres=None) -> list[dict]:
    """Los comandos con su nivel, para la tabla del panel.

    Si le pasan los nombres que tiene el bot de verdad, la tabla sale de ahi:
    asi un comando nuevo (o uno de un plugin) aparece solo, sin tocar codigo.
    Los que no estaban en la lista van con "definido": False para marcarlos.
    """
    if not nombres:
        nombres = list(NIVELES)
    filas = []
    for nombre in sorted({str(cada).strip().lower() for cada in nombres if str(cada).strip()}):
        nivel = NIVELES.get(nombre, BASICO)
        filas.append({
            "nombre": nombre,
            "nivel": nivel,
            "etiqueta": ETIQUETAS.get(nivel, ""),
            "marca": MARCAS.get(nivel, ""),
            "definido": nombre in NIVELES,
        })
    return filas


def reiniciar() -> None:
    """Vuelve todo a como viene en el codigo."""
    NIVELES.clear()
    NIVELES.update(POR_DEFECTO)
    guardar()


cargar()
