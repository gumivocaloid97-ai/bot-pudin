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
import re
import sys
import traceback
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
CARPETA_PLUGINS = CARPETA / "comandos"
ARCHIVO_APAGADOS = CARPETA / "plugins-apagados.txt"
NOMBRE_VALIDO = re.compile(r"^[A-Za-z0-9_-]{1,40}\.py$")
TAMANO_MAXIMO = 256 * 1024

log = logging.getLogger("pudin.plugins")

_cargados: dict[str, dict] = {}


def apagados() -> set[str]:
    """Nombres de plugin que el usuario dejo apagados (sin el .py)."""
    try:
        return {
            linea.strip()
            for linea in ARCHIVO_APAGADOS.read_text(encoding="utf-8").splitlines()
            if linea.strip()
        }
    except OSError:
        return set()


def _guardar_apagados(nombres: set[str]) -> None:
    try:
        ARCHIVO_APAGADOS.write_text("\n".join(sorted(nombres)) + "\n", encoding="utf-8")
    except OSError as error:
        log.warning("No pude guardar los plugins apagados: %s", error)


def alternar(nombre: str) -> bool:
    """Prende o apaga un plugin. Devuelve True si quedo prendido."""
    nombres = apagados()
    if nombre in nombres:
        nombres.discard(nombre)
        _guardar_apagados(nombres)
        return True
    nombres.add(nombre)
    _guardar_apagados(nombres)
    return False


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


def instalar(nombre: str, contenido: bytes) -> Path:
    """Guarda un plugin que subieron por el panel. Revisa nombre y sintaxis."""
    if not NOMBRE_VALIDO.match(nombre or ""):
        raise ValueError("el nombre tiene que ser algo como mi_plugin.py, sin espacios ni acentos")
    if len(contenido) > TAMANO_MAXIMO:
        raise ValueError("el archivo es muy grande (maximo 256 KB)")
    try:
        texto = contenido.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("el archivo no esta en UTF-8") from error
    try:
        compile(texto, nombre, "exec")
    except SyntaxError as error:
        raise ValueError(f"error de sintaxis en la linea {error.lineno}: {error.msg}") from error
    CARPETA_PLUGINS.mkdir(exist_ok=True)
    destino = CARPETA_PLUGINS / nombre
    destino.write_text(texto, encoding="utf-8")
    apagados_ahora = apagados()
    if destino.stem in apagados_ahora:
        alternar(destino.stem)
    return destino


def borrar(nombre: str) -> bool:
    """Saca un plugin de la carpeta. No toca los archivos que no sean .py."""
    if not NOMBRE_VALIDO.match(nombre or ""):
        return False
    archivo = CARPETA_PLUGINS / nombre
    if not archivo.is_file():
        return False
    archivo.unlink()
    return True


def cargar_todos(entorno: Entorno, carpeta: Path | None = None) -> list[dict]:
    """Importa todos los plugins de la carpeta y devuelve como les fue."""
    carpeta = carpeta or CARPETA_PLUGINS
    resultados: list[dict] = []
    if not carpeta.is_dir():
        carpeta.mkdir(exist_ok=True)
        return resultados

    apagados_ahora = apagados() if carpeta == CARPETA_PLUGINS else set()
    for archivo in sorted(carpeta.glob("*.py")):
        if archivo.name.startswith("_"):
            continue
        if archivo.stem in apagados_ahora:
            resultados.append({"nombre": archivo.stem, "archivo": archivo.name,
                               "estado": "apagado", "error": "", "comandos": [],
                               "descripcion": "apagado desde el panel"})
            _cargados[archivo.stem] = resultados[-1]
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
