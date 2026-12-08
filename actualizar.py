"""Auto-actualizacion: baja los .py nuevos desde GitHub."""
from __future__ import annotations

import logging
import os
import ssl
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

REPO = "gumivocaloid97-ai/bot-pudin"
API = f"https://api.github.com/repos/{REPO}/contents"
CRUDO = f"https://raw.githubusercontent.com/{REPO}/main"
ARCHIVOS = tuple(dict.fromkeys((
    "bot.py", "musica.py", "niveles.py", "salud.py", "actualizar.py",
    "vigilancia.py", "donaciones.py", "comunidad.py", "tickets.py",
    "colores.py", "edad.py", "radio.py", "supervisor.py", "inicio.py",
    "bandeja.py", "icono.png",
    "panel.py", "panel.html", "procesos.py", "app.py", "pudin.py",
    "diagnostico.py", "limpiar.py", "latencia.py", "red.py", "acciones.py", "ia.py", "ver_logs.py",
    "empaquetar_registros.py",
    "BotPudin.exe",
    "Como activar la IA.txt", "archivos.txt",
)))
ESPERA = 20
MANIFIESTO = "archivos.txt"

# Lo ultimo que se bajo, y que de eso se puede aplicar sin cerrar el bot.
CAMBIOS: list[str] = []
CALIENTES = frozenset({
    "cuentas.py", "antibot.py", "vigilancia.py", "niveles.py", "moderacion.py",
    "colores.py", "filtro.txt", "panel.html", "Como activar la IA.txt",
    "comandos/ejemplo.py", "plugins.py",
})

CARPETA = Path(__file__).resolve().parent
log = logging.getLogger("pudin")
VERSION_LOCAL = CARPETA / "version.txt"
AGENTE = f"BotPudin (https://github.com/{REPO})"


def _contexto():
    """El Python portable a veces no tiene los certificados del sistema."""
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return None


def _bajar(url: str, extra: dict) -> bytes:
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE, **extra})
    try:
        with urllib.request.urlopen(pedido, timeout=ESPERA, context=_contexto()) as respuesta:
            return respuesta.read()
    except TypeError:
        with urllib.request.urlopen(pedido, timeout=ESPERA) as respuesta:
            return respuesta.read()


def _descargar(nombre: str) -> bytes:
    # los nombres con espacios tienen que ir codificados en la URL
    ruta = urllib.parse.quote(nombre)
    try:
        return _bajar(f"{API}/{ruta}?ref=main", {"Accept": "application/vnd.github.raw"})
    except Exception:
        return _bajar(f"{CRUDO}/{ruta}", {})


def _guardar(nombre: str, datos: bytes) -> None:
    """Escribe el archivo creando la subcarpeta si hace falta (viejos/...)."""
    destino = CARPETA / nombre
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(datos)


def lista() -> list[str]:
    """Los archivos a actualizar. Manda el servidor; si no, la lista de fabrica.

    Va al servidor porque la lista de aca adentro es la del dia que se armo el
    .exe: si agrego un archivo nuevo, esta version no se enteraria.
    """
    try:
        texto = _bajar(f"{CRUDO}/{MANIFIESTO}", {}).decode("utf-8", "replace")
        nombres = [
            linea.strip()
            for linea in texto.splitlines()
            if linea.strip() and not linea.strip().startswith("#")
        ]
        if nombres:
            return nombres
    except Exception:
        pass
    return list(ARCHIVOS)


def asegurar_archivos() -> list[str]:
    """Baja lo que falte en la carpeta (por ejemplo, una actualizacion a medias)."""
    faltan = [nombre for nombre in lista() if not (CARPETA / nombre).exists()]
    if not faltan:
        return []
    log.warning("Faltan %s archivo(s), los bajo: %s", len(faltan), ", ".join(faltan))
    for nombre in faltan:
        try:
            datos = _descargar(nombre)
            _guardar(nombre, datos)
        except Exception as error:  # noqa: BLE001
            # La subcarpeta a veces no existe todavia (viejos/...): la creo y reintento.
            try:
                (CARPETA / nombre).parent.mkdir(parents=True, exist_ok=True)
                _guardar(nombre, _descargar(nombre))
                continue
            except Exception:
                pass
            log.error("No pude bajar %s: %r", nombre, error)
    return faltan


def forzar() -> int:
    """Baja todos los archivos de la lista, sirva o no una version nueva.

    Es la ruta de rescate: cuando el bot no arranca, esto lo deja como nuevo.
    """
    nombres = lista()
    print(f"  Archivos a bajar: {len(nombres)}")
    fallos = 0
    for nombre in nombres:
        try:
            datos = _descargar(nombre)
        except Exception as error:  # noqa: BLE001
            print(f"  FALLO {nombre}: {error!r}")
            fallos += 1
            continue
        if nombre.endswith(".py"):
            try:
                compile(datos, nombre, "exec")
            except SyntaxError as error:
                print(f"  {nombre} vino roto ({error}), no lo toco")
                fallos += 1
                continue
        try:
            _guardar(nombre, datos)
        except OSError as error:
            print(f"  FALLO al escribir {nombre}: {error!r}")
            fallos += 1
    try:
        _guardar("version.txt", _descargar("version.txt"))
    except Exception:  # noqa: BLE001
        fallos += 1
    print(f"  Termine. Fallos: {fallos}")
    return 1 if fallos else 0


def version_local() -> str:
    if VERSION_LOCAL.exists():
        return VERSION_LOCAL.read_text(encoding="utf-8").strip()
    return ""


def version_remota() -> str:
    return _descargar("version.txt").decode("utf-8", "replace").strip()


def buscar() -> bool:
    """True si descargo una version nueva."""
    try:
        remota = version_remota()
    except Exception as error:
        print(f"[actualizar] no pude consultar la version: {error!r}")
        return False

    local = version_local()
    if not remota or remota == local:
        return False

    print(f"[actualizar] version nueva: {remota} (tenias {local or 'ninguna'})")
    nuevos = {}
    for nombre in lista():
        try:
            datos = _descargar(nombre)
        except Exception as error:
            print(f"[actualizar] fallo {nombre}: {error!r}")
            return False
        if nombre.endswith(".py"):
            try:
                compile(datos, nombre, "exec")
            except SyntaxError as error:
                print(f"[actualizar] {nombre} vino roto ({error}), cancelo")
                return False
        nuevos[nombre] = datos

    CAMBIOS[:] = list(nuevos)
    try:
        for nombre, datos in nuevos.items():
            _guardar(nombre, datos)
        VERSION_LOCAL.write_text(remota, encoding="utf-8")
    except OSError as error:
        print(f"[actualizar] no pude escribir los archivos: {error!r}")
        return False
    print("[actualizar] archivos actualizados")
    return True


def caliente() -> bool:
    """True si lo ultimo bajado se puede aplicar sin reiniciar el bot.

    Vale para los modulos que no guardan estado (filtros, cuentas, niveles) y
    para el panel.html. `bot.py`, `musica.py` y `panel.py` siempre piden reinicio.
    """
    return bool(CAMBIOS) and all(nombre in CALIENTES for nombre in CAMBIOS)


def faltantes() -> list[str]:
    return [nombre for nombre in ARCHIVOS if not (CARPETA / nombre).exists()]


def reparar() -> bool:
    """Baja los archivos que falten, aunque la version sea la misma."""
    faltan = faltantes()
    if not faltan:
        return False
    print(f"[actualizar] faltan archivos: {', '.join(faltan)}")
    for nombre in faltan:
        try:
            datos = _descargar(nombre)
        except Exception as error:
            print(f"[actualizar] no pude bajar {nombre}: {error!r}")
            return False
        try:
            if nombre.endswith(".py"):
                compile(datos, nombre, "exec")
            _guardar(nombre, datos)
        except (SyntaxError, OSError) as error:
            print(f"[actualizar] {nombre} no se pudo guardar: {error!r}")
            return False
        print(f"[actualizar] recuperado {nombre}")
    return True


def reiniciar() -> None:
    """Avisa al supervisor y se reemplaza por un bot nuevo.

    Nunca levanta excepcion: si no puede reemplazarse, termina el proceso para
    que el supervisor lo vuelva a levantar.
    """
    try:
        (CARPETA / "reinicio.txt").write_text(str(int(time.time())), encoding="utf-8")
    except OSError:
        pass

    try:
        import bandeja

        bandeja.parar()
    except Exception:  # noqa: BLE001
        pass

    try:
        os.execv(sys.executable, [sys.executable, str(CARPETA / "bot.py")])
    except Exception as error:  # noqa: BLE001
        log.error("No pude reiniciar con execv: %r", error)
        try:
            subprocess.Popen([sys.executable, str(CARPETA / "bot.py")], cwd=str(CARPETA))
        except Exception:  # noqa: BLE001
            log.error("Tampoco pude lanzarlo de nuevo")
        os._exit(1)


PAQUETES_URL = f"{CRUDO}/paquetes.zip"
PAQUETES = ("pystray", "PIL", "six")


def faltan_paquetes() -> bool:
    """True si el icono de la bandeja no tiene con que arrancar."""
    for nombre in PAQUETES:
        try:
            __import__(nombre)
        except ImportError:
            return True
    return False


def _destino_seguro(base: Path, nombre: str) -> Path | None:
    """Donde escribir un archivo del ZIP, solo si cae dentro de base.

    Sin esto un ZIP con "../../algo" escribe fuera de la carpeta.
    """
    limpio = nombre.replace("\\", "/").lstrip("/")
    if not limpio or ".." in limpio.split("/"):
        return None
    raiz = base.resolve()
    destino = (raiz / limpio).resolve()
    try:
        destino.relative_to(raiz)
    except ValueError:
        return None
    return destino


def asegurar_paquetes() -> bool:
    """Baja pystray y Pillow a la carpeta del runtime la primera vez."""
    if sys.platform != "win32" or not faltan_paquetes():
        return False
    destino = Path(sys.prefix) / "Lib" / "site-packages"
    if not destino.is_dir():
        print(f"[paquetes] no encontre {destino}")
        return False
    temporal = CARPETA / "paquetes.zip"
    print("[paquetes] bajando lo que falta para el icono de la bandeja...")
    try:
        datos = _bajar(PAQUETES_URL, {})
        temporal.write_bytes(datos)
        import zipfile

        with zipfile.ZipFile(temporal) as z:
            for nombre in z.namelist():
                final = _destino_seguro(destino, nombre)
                if final is None:
                    print(f"[paquetes] salteo {nombre}: se va de la carpeta")
                    continue
                if nombre.endswith("/"):
                    final.mkdir(parents=True, exist_ok=True)
                    continue
                final.parent.mkdir(parents=True, exist_ok=True)
                final.write_bytes(z.read(nombre))
        print(f"[paquetes] listo: {len(datos) // 1024} KB en {destino}")
        return True
    except Exception as error:
        print(f"[paquetes] no pude instalarlos: {error!r}")
        return False
    finally:
        try:
            temporal.unlink()
        except OSError:
            pass


TK_URL = f"{CRUDO}/tkinter.zip"


def falta_tkinter() -> bool:
    try:
        import tkinter  # noqa: F401
    except Exception:
        return True
    return False


def asegurar_tkinter() -> bool:
    """Baja Tkinter al runtime para que la ventana nativa del bot funcione."""
    if sys.platform != "win32" or not falta_tkinter():
        return False
    raiz = Path(sys.prefix)
    sitio = raiz / "Lib" / "site-packages"
    if not sitio.is_dir():
        print(f"[tkinter] no encontre {sitio}")
        return False
    temporal = CARPETA / "tkinter.zip"
    print("[tkinter] bajando la ventana del bot, una sola vez...")
    try:
        datos = _bajar(TK_URL, {})
        temporal.write_bytes(datos)
        import zipfile

        with zipfile.ZipFile(temporal) as z:
            for nombre in z.namelist():
                if nombre.endswith("/"):
                    continue
                if nombre.startswith("borde/"):
                    destino = _destino_seguro(raiz, nombre[len("borde/"):])
                elif nombre.startswith("sitio/"):
                    destino = _destino_seguro(sitio, nombre[len("sitio/"):])
                else:
                    continue
                if destino is None:
                    print(f"[tkinter] salteo {nombre}: se va de la carpeta")
                    continue
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.write_bytes(z.read(nombre))
        print(f"[tkinter] listo: {len(datos) // 1024} KB")
        if falta_tkinter():
            print("[tkinter] se copio pero todavia no carga: falta alguna DLL")
            return False
        return True
    except Exception as error:
        print(f"[tkinter] no pude instalarlo: {error!r}")
        return False
    finally:
        try:
            temporal.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    raise SystemExit(forzar())
