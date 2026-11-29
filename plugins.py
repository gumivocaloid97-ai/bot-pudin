"""Carga los comandos que el usuario suelta en la carpeta comandos/.

Cada archivo .py de esa carpeta tiene que tener una funcion `cargar(entorno)`.
El entorno trae lo justo para no depender de las tripas del bot:

    entorno.tree        el arbol de comandos (aca se registra todo)
    entorno.cliente     el cliente de Discord
    entorno.log         logger "pudin.plugins"
    entorno.nombre      nombre del plugin (el del archivo)
    entorno.avisar(guild, titulo, texto)   manda al canal de registro
    entorno.mandar(canal_id, texto)        manda un mensaje a un canal
    entorno.es_staff(interaction)          True si es admin o moderador
    entorno.ajustes     el modulo ajustes (mantenimiento, comandos apagados)

Si un plugin explota, se anota el error y el bot sigue arrancando.
"""

from __future__ import annotations

import importlib.util
import logging
import sys
import traceback
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
CARPETA_PLUGINS = CARPETA / "comandos"

log = logging.getLogger("pudin.plugins")

_cargados: dict[str, dict] = {}


class Entorno:
    """Lo que ve un plugin. Sin acceso directo a las variables del bot."""

    def __init__(self, cliente, tree, avisar, mandar, es_staff, ajustes):
        self.cliente = cliente
        self.tree = tree
        self._avisar = avisar
        self._mandar = mandar
        self._es_staff = es_staff
        self.ajustes = ajustes
        self.log = log
        self.nombre = ""

    async def avisar(self, guild, titulo: str, texto: str, color: int = 0x5AA9E6) -> None:
        await self._avisar(guild, titulo, texto, color)

    async def mandar(self, canal_id: int, texto: str):
        return await self._mandar(canal_id, texto)

    def es_staff(self, interaction) -> bool:
        return self._es_staff(interaction)


def _comandos_del_arbol(tree) -> set[str]:
    return {comando.name for comando in tree.get_commands()}


def cargar_todos(entorno: Entorno, carpeta: Path | None = None) -> list[dict]:
    """Importa todos los plugins de la carpeta y devuelve como les fue."""
    carpeta = carpeta or CARPETA_PLUGINS
    resultados: list[dict] = []
    if not carpeta.is_dir():
        carpeta.mkdir(exist_ok=True)
        return resultados

    for archivo in sorted(carpeta.glob("*.py")):
        if archivo.name.startswith("_"):
            continue
        resultados.append(_cargar_uno(archivo, entorno))
    return resultados


def _cargar_uno(archivo: Path, entorno: Entorno) -> dict:
    nombre = archivo.stem
    anotacion = {"nombre": nombre, "archivo": archivo.name, "estado": "ok",
                 "error": "", "comandos": [], "descripcion": ""}
    antes = _comandos_del_arbol(entorno.tree)
    entorno.nombre = nombre
    try:
        especificacion = importlib.util.spec_from_file_location(f"pudin_plugin_{nombre}", archivo)
        if especificacion is None or especificacion.loader is None:
            raise ImportError("no pude leer el archivo")
        modulo = importlib.util.module_from_spec(especificacion)
        sys.modules[especificacion.name] = modulo
        especificacion.loader.exec_module(modulo)
        cargar = getattr(modulo, "cargar", None)
        if not callable(cargar):
            raise AttributeError("le falta la funcion cargar(entorno)")
        cargar(entorno)
        anotacion["descripcion"] = str(getattr(modulo, "DESCRIPCION", "") or "")
        anotacion["comandos"] = sorted(_comandos_del_arbol(entorno.tree) - antes)
        log.info("Plugin %s cargado (%s comandos)", nombre, len(anotacion["comandos"]))
    except Exception as error:  # noqa: BLE001
        anotacion["estado"] = "error"
        anotacion["error"] = f"{type(error).__name__}: {error}"
        anotacion["comandos"] = sorted(_comandos_del_arbol(entorno.tree) - antes)
        log.error("El plugin %s fallo: %s", nombre, anotacion["error"])
        log.debug("%s", traceback.format_exc())
    _cargados[nombre] = anotacion
    return anotacion


def recargar(entorno: Entorno, carpeta: Path | None = None) -> list[dict]:
    """Saca los comandos de los plugins viejos y los vuelve a cargar."""
    for anotacion in _cargados.values():
        for nombre in anotacion.get("comandos", []):
            try:
                entorno.tree.remove_command(nombre)
            except Exception:  # noqa: BLE001
                pass
    _cargados.clear()
    return cargar_todos(entorno, carpeta)


def estado() -> list[dict]:
    return sorted(_cargados.values(), key=lambda anotacion: anotacion["nombre"])
