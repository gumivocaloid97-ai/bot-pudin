"""Quien puede usar que comando.

Tres niveles, de mayor a menor:

  DIOS     el dueño del servidor, quien tenga el rol "Dios Pudin" o el permiso
           Administrador de Discord. Puede con todo.
  MOD      quien tenga el rol "Moderador" o algun permiso de moderacion.
           Puede moderar y todo lo basico.
  BASICO   cualquier miembro. Musica, niveles, perfil y ayuda.
"""

from __future__ import annotations

DIOS, MOD, BASICO = 3, 2, 1

NOMBRES_DIOS = {"dios pudin", "dios", "dios pudin v2", "owner", "dueño"}
NOMBRES_MOD = {"moderador", "moderadora", "mod", "mods", "staff", "moderacion"}

# Nombres de comando (los mismos de Discord, con guion) y su nivel minimo.
NIVELES = {
    # --- solo Dios Pudin: configuracion, dinero, radio y mantenimiento ---
    "actualizar": DIOS,
    "colores": DIOS,
    "comandos": BASICO,
    "contador": DIOS,
    "cookies": DIOS,
    "diagnostico": DIOS,
    "donador": DIOS,
    "donadores": DIOS,
    "edad-panel": DIOS,
    "estilo": DIOS,
    "quitar-donador": DIOS,
    "radio-ahora": DIOS,
    "radio-fija": DIOS,
    "radio-tema": DIOS,
    "reiniciar": DIOS,
    "rol": DIOS,
    "roles": DIOS,
    "ticket-panel": DIOS,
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
    "sorteo": MOD,
    "unwarn": MOD,
    "warn": MOD,
    "warns": MOD,
    # --- basicos: cualquiera ---
    "ayuda": BASICO,
    "cola": BASICO,
    "controles": BASICO,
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
    "top": BASICO,
    "usuario": BASICO,
    "version": BASICO,
}

ETIQUETAS = {DIOS: "Dios Pudin", MOD: "moderacion", BASICO: ""}
MARCAS = {DIOS: "🔒", MOD: "🛡️", BASICO: ""}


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
    return BASICO


def puede(miembro, nombre_comando: str) -> tuple[bool, str]:
    """(si puede, motivo del rechazo)."""
    necesario = nivel_del_comando(nombre_comando)
    if nivel_de(miembro) >= necesario:
        return True, ""
    if necesario == DIOS:
        return False, "Ese comando es solo para Dios Pudin."
    return False, "Ese comando es para el equipo de moderacion."


def marca(nombre_comando: str) -> str:
    return MARCAS[nivel_del_comando(nombre_comando)]


def tabla() -> str:
    """La tabla para revisar de un vistazo."""
    orden = {DIOS: 0, MOD: 1, BASICO: 2}
    filas = sorted(NIVELES.items(), key=lambda par: (orden[par[1]], par[0]))
    lineas = []
    for nivel in (DIOS, MOD, BASICO):
        titulo = {DIOS: "DIOS PUDIN", MOD: "MODERACION", BASICO: "BASICOS (todos)"}[nivel]
        nombres = [nombre for nombre, n in filas if n == nivel]
        lineas.append(f"\n{titulo} ({len(nombres)}):")
        lineas.append("  " + " · ".join(nombres))
    return "\n".join(lineas)
