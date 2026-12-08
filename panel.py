"""Panel de control del bot: una pagina local con botones y registro en vivo.

Se levanta dentro del mismo proceso del bot y solo escucha en 127.0.0.1.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import re
import secrets
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
import discord

try:
    import permisos
except ImportError:
    permisos = None

CARPETA = Path(__file__).resolve().parent
REGISTRO = CARPETA / "bot.log"
PAGINA = CARPETA / "panel.html"
ICONO = CARPETA / "icono.png"

NOMBRE_COMANDO = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


def _codigo_comando(nombre: str, descripcion: str, respuesta: str) -> str:
    """El plugin que arma el comando nuevo.

    Los textos van con repr(): asi una comilla o un salto de linea no rompen el
    archivo y no se puede colar codigo por la respuesta.
    """
    return (
        '"""Comando /' + nombre + ' armado desde el panel."""\n'
        "\n"
        "\n"
        "def cargar(entorno) -> None:\n"
        "    arbol = entorno.tree\n"
        "\n"
        "    @arbol.command(name=" + repr(nombre) + ", description=" + repr(descripcion) + ")\n"
        "    async def responder(interaction) -> None:\n"
        "        await interaction.response.send_message(" + repr(respuesta) + ")\n"
        "\n"
        '    entorno.log.info("comando /' + nombre + ' listo")\n'
    )
PUERTO = 8777
CANAL_GENERAL = 1575699461777260645
PUERTO_REMOTO = 8778
MINUTOS_REMOTO = 120

_ACCESO = {"clave": "", "hasta": 0.0}
_REMOTO = {"sitio": None}
_TUNEL = {"proceso": None, "url": "", "error": "", "arrancando": False}
_APP = {"aplicacion": None}

EXE_TUNEL = "cloudflared.exe" if sys.platform == "win32" else "cloudflared"
BAJADAS_TUNEL = {
    "win32": "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe",
    "darwin": "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-darwin-amd64.tgz",
}
BAJADA_LINUX = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"

log = logging.getLogger("pudin")

_ACCION = {"cuando": 0.0, "cual": ""}
SEGUNDOS_ENTRE_ACCIONES = 12


def _accion_ocupada(nombre: str) -> bool:
    """Evita que varios clics seguidos disparen reinicios en paralelo."""
    if time.time() - _ACCION["cuando"] < SEGUNDOS_ENTRE_ACCIONES:
        return True
    _ACCION["cuando"] = time.time()
    _ACCION["cual"] = nombre
    return False

try:
    import ajustes
except ModuleNotFoundError:
    ajustes = None

try:
    import metricas
except ModuleNotFoundError:
    metricas = None

try:
    import plugins
except ModuleNotFoundError:
    plugins = None

try:
    import antibot
except ModuleNotFoundError:
    antibot = None

try:
    import seguridad
except ModuleNotFoundError:
    seguridad = None

try:
    import permisos
except ModuleNotFoundError:
    permisos = None

try:
    import procesos
except ModuleNotFoundError:
    procesos = None

# El control de bots es solo de Pudines: La Secta del Vicio no se toca.
PUDINES_ID = 1575699459680112721

try:
    import latencia
except ModuleNotFoundError:
    latencia = None

try:
    import ia as ia_modulo
except ModuleNotFoundError:
    ia_modulo = None

def _ms(segundos) -> int:
    """Milisegundos redondos. discord.py devuelve infinito hasta el primer ping."""
    try:
        valor = float(segundos)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(valor):
        return 0
    return int(max(0.0, valor) * 1000)


_arranque = time.time()


def _version() -> str:
    try:
        return (CARPETA / "version.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return "?"


PAGINA_CLAVE = """<!doctype html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark light">
<title>Bot Pudin · clave</title>
<style>
  :root{--fondo:#0a0c10;--panel:#12151c;--borde:#242a35;--texto:#e8ecf3;--tenue:#7b8595;--verde:#3ddc97}
  @media (prefers-color-scheme: light){
    :root{--fondo:#eef1f6;--panel:#ffffff;--borde:#dbe1ea;--texto:#111721;--tenue:#697487;--verde:#0f9c67}
  }
  *{box-sizing:border-box}
  body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--fondo);color:var(--texto);
    font:16px/1.55 "Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;padding:20px}
  form{background:var(--panel);border:1px solid var(--borde);border-radius:20px;padding:28px 26px;
    width:min(360px,100%);box-shadow:0 30px 60px -30px rgba(0,0,0,.6)}
  .marca{display:flex;align-items:center;gap:11px;margin-bottom:18px}
  .logo{width:40px;height:40px;border-radius:13px;display:grid;place-items:center;font-size:20px;
    background:linear-gradient(160deg,#3d2f22,#1d1712);border:1px solid #4a3628}
  h1{font-size:17px;margin:0}
  .sub{color:var(--tenue);font-size:12.5px}
  p{color:var(--tenue);font-size:13px;margin:0 0 16px}
  input{width:100%;font:inherit;font-size:17px;letter-spacing:4px;text-align:center;padding:12px;
    border-radius:12px;border:1px solid var(--borde);background:transparent;color:var(--texto);
    margin-bottom:12px;font-family:"Cascadia Mono",Consolas,monospace}
  input:focus{outline:none;border-color:var(--verde);box-shadow:0 0 0 3px rgba(61,220,151,.18)}
  button{width:100%;font:inherit;font-weight:650;padding:12px;border-radius:12px;border:1px solid var(--verde);
    background:rgba(61,220,151,.14);color:var(--verde);cursor:pointer}
  button:hover{background:rgba(61,220,151,.22)}
  .pie{margin:14px 0 0;font-size:11.5px;color:var(--tenue);text-align:center}
</style>
<form method="get">
  <div class="marca"><div class="logo">🍮</div>
    <div><h1>Panel de Bot Pudin</h1><div class="sub">acceso protegido</div></div></div>
  <p>Poné la clave que muestra el panel en la compu.</p>
  <input name="clave" placeholder="••••••" autofocus autocomplete="off" maxlength="12"
         inputmode="latin" spellcheck="false">
  <button>Entrar</button>
  <p class="pie">Si no la sabés, mirá la tarjeta “Ver el panel desde afuera”.</p>
</form></html>"""


_IP_LOCAL = {"valor": "", "hasta": 0.0}


def _ip_local() -> str:
    """La IP de esta PC en la red wifi, sin depender de estar conectado."""
    if _IP_LOCAL["valor"] and time.time() < _IP_LOCAL["hasta"]:
        return _IP_LOCAL["valor"]
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as prueba:
            prueba.settimeout(0.3)
            prueba.connect(("8.8.8.8", 80))
            valor = prueba.getsockname()[0]
    except OSError:
        try:
            valor = socket.gethostbyname(socket.gethostname())
        except OSError:
            valor = "127.0.0.1"
    _IP_LOCAL["valor"] = valor
    _IP_LOCAL["hasta"] = time.time() + 60
    return valor


def _clave_vigente() -> str:
    """La clave compartida entre el acceso wifi y el tunel. Vacia si vencio."""
    if not _ACCESO["clave"] or time.time() >= _ACCESO["hasta"]:
        return ""
    return _ACCESO["clave"]


def _clave_nueva() -> str:
    _ACCESO["clave"] = secrets.token_hex(6)
    _ACCESO["hasta"] = time.time() + MINUTOS_REMOTO * 60
    return _ACCESO["clave"]


def _minutos_que_quedan() -> int:
    return max(0, int((_ACCESO["hasta"] - time.time()) / 60)) if _clave_vigente() else 0


def _remoto_activo() -> bool:
    return _REMOTO["sitio"] is not None and bool(_clave_vigente())


def _tunel_activo() -> bool:
    proceso = _TUNEL["proceso"]
    if proceso is None or proceso.returncode is not None:
        return False
    return bool(_TUNEL["url"]) and bool(_clave_vigente())


def _ruta_tunel() -> Path:
    return CARPETA / EXE_TUNEL


async def _bajar_cloudflared() -> Path:
    """Baja cloudflared oficial de Cloudflare la primera vez."""
    import urllib.request

    destino = _ruta_tunel()
    if destino.exists():
        return destino
    if sys.platform == "darwin":
        raise RuntimeError("en Mac bajalo a mano desde cloudflare.com/cloudflared")
    url = BAJADAS_TUNEL.get(sys.platform, BAJADA_LINUX)
    log.info("Bajando cloudflared de %s", url)

    def bajar() -> None:
        with urllib.request.urlopen(url, timeout=90) as respuesta:
            datos = respuesta.read()
        if len(datos) < 1_000_000:
            raise RuntimeError("la descarga vino incompleta")
        destino.write_bytes(datos)
        if sys.platform != "win32":
            destino.chmod(0o755)

    await asyncio.get_running_loop().run_in_executor(None, bajar)
    return destino


async def _arrancar_tunel() -> str:
    """Levanta el tunel y devuelve la URL publica."""
    if _tunel_activo():
        return _TUNEL["url"]
    if _TUNEL["arrancando"]:
        raise RuntimeError("el tunel esta arrancando, dame unos segundos")
    _TUNEL["arrancando"] = True
    _TUNEL["error"] = ""
    try:
        exe = await _bajar_cloudflared()
        extra = {}
        if sys.platform == "win32":
            extra["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proceso = await asyncio.create_subprocess_exec(
            str(exe), "tunnel", "--url", f"http://127.0.0.1:{PUERTO}", "--no-autoupdate",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            **extra,
        )
        patron = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
        limite = time.time() + 45
        url = ""
        while time.time() < limite:
            try:
                linea = await asyncio.wait_for(proceso.stderr.readline(), timeout=5)
            except asyncio.TimeoutError:
                continue
            if not linea:
                break
            encontrado = patron.search(linea.decode("utf-8", "replace"))
            if encontrado:
                url = encontrado.group(0)
                break
        if not url:
            proceso.terminate()
            raise RuntimeError("no pude leer la URL del tunel (revisá si cloudflared arrancó bien)")
        _TUNEL.update({"proceso": proceso, "url": url})
        log.info("Tunel arriba en %s", url)
        return url
    except FileNotFoundError as error:
        _TUNEL["error"] = str(error)
        raise RuntimeError("no encontre cloudflared") from error
    except Exception as error:  # noqa: BLE001
        _TUNEL["error"] = str(error)
        raise
    finally:
        _TUNEL["arrancando"] = False


async def _vigilar_accesos() -> None:
    """Cada minuto cierra lo que ya vencio: nadie queda abierto de mas."""
    while True:
        await asyncio.sleep(60)
        if _clave_vigente():
            continue
        if _REMOTO["sitio"] is not None:
            try:
                await _REMOTO["sitio"].stop()
            except Exception as error:  # noqa: BLE001
                log.warning("No pude cerrar el acceso wifi vencido: %s", error)
            _REMOTO["sitio"] = None
            log.info("Acceso por wifi cerrado por vencimiento")
        if _TUNEL["proceso"] is not None:
            await _parar_tunel()
            log.info("Tunel cerrado por vencimiento")


async def _parar_tunel() -> None:
    proceso = _TUNEL["proceso"]
    if proceso is not None and proceso.returncode is None:
        proceso.terminate()
        try:
            await asyncio.wait_for(proceso.wait(), timeout=8)
        except asyncio.TimeoutError:
            proceso.kill()
    _TUNEL.update({"proceso": None, "url": "", "error": ""})


def _abrir(ruta: Path) -> bool:
    if not ruta.exists():
        return False
    try:
        if sys.platform == "win32":
            os.startfile(str(ruta))  # type: ignore[attr-defined]
        else:
            import subprocess

            subprocess.Popen(["xdg-open", str(ruta)])
        return True
    except OSError as error:
        log.warning("No pude abrir %s: %s", ruta, error)
        return False


def _ultimas_lineas(cantidad: int) -> list[str]:
    try:
        with REGISTRO.open("rb") as archivo:
            archivo.seek(0, os.SEEK_END)
            tamano = archivo.tell()
            archivo.seek(max(0, tamano - 96 * 1024))
            texto = archivo.read().decode("utf-8", "replace")
    except OSError:
        return []
    return texto.splitlines()[-cantidad:]


async def iniciar(cliente, arbol=None, recargar_plugins=None, reproductores=None,
                  recargar_modulos=None, publicar_guias=None, acomodar_edades=None,
                  cocinado=None, estilo=None, barrido=None) -> bool:
    """Prende el panel. Si el puerto esta ocupado o falta aiohttp, el bot sigue igual."""
    try:
        from aiohttp import web
    except ImportError as error:
        log.info("Sin panel de control: %s", error)
        return False

    async def pagina(_peticion):
        try:
            return web.FileResponse(PAGINA)
        except Exception:
            return web.Response(text="Falta panel.html", status=500)

    async def icono(_peticion):
        if not ICONO.exists():
            return web.Response(status=404)
        return web.FileResponse(ICONO)

    def _musica() -> dict:
        """La musica del primer reproductor que tenga algo sonando."""
        if not reproductores:
            return {}
        datos = []
        for rep in reproductores.values():
            try:
                datos.append(rep.diagnostico())
            except Exception as error:  # noqa: BLE001
                log.warning("No pude leer el estado de la musica: %s", error)
        if not datos:
            return {}
        sonando = next((d for d in datos if d["sonando"] or d["titulo"]), None)
        return sonando or (datos[0] if datos else {})

    async def estado(_peticion):
        servidores = [
            {"nombre": gremio.name, "miembros": gremio.member_count or 0}
            for gremio in cliente.guilds
        ]
        return web.json_response(
            {
                "version": _version(),
                "usuario": str(cliente.user) if cliente.user else "",
                "conectado": cliente.is_ready(),
                "servidores": servidores,
                "miembros": sum(s["miembros"] for s in servidores),
                "comandos": len(arbol.get_commands()) if arbol is not None else 0,
                "ping": _ms(cliente.latency),
                "bucle": round(latencia.ultimo(), 1) if latencia is not None else 0.0,
                "ia": ia_modulo.resumen() if ia_modulo is not None else "sin modulo",
                "mantenimiento": bool(ajustes and ajustes.en_mantenimiento()),
                "remoto": _remoto_activo(),
                "tunel": _tunel_activo(),
                "musica": _musica(),
                "plugins": len(plugins.estado()) if plugins is not None else 0,
                "apagados": sorted(ajustes.comandos_apagados()) if ajustes else [],
                "encendido": int(time.time() - _arranque),
                "desde": datetime.fromtimestamp(_arranque).strftime("%d/%m %H:%M"),
            }
        )

    async def registro(peticion):
        try:
            cantidad = int(peticion.query.get("lineas", 150))
        except ValueError:
            cantidad = 150
        lineas = _ultimas_lineas(max(10, min(cantidad, 2000)))
        buscar = (peticion.query.get("buscar") or "").strip().lower()
        if buscar:
            lineas = [linea for linea in lineas if buscar in linea.lower()]
        return web.json_response({"lineas": lineas, "total": len(lineas)})

    async def descargar_registro(_peticion):
        """Todo el registro como archivo, para mandarselo a alguien."""
        texto = ""
        try:
            with REGISTRO.open("r", encoding="utf-8", errors="replace") as archivo:
                texto = archivo.read()
        except OSError:
            texto = "(todavia no hay bot.log)"
        nombre = f"bot-pudin-{datetime.now().strftime('%Y%m%d-%H%M')}.log"
        return web.Response(
            body=texto.encode("utf-8", "replace"),
            headers={
                "Content-Type": "text/plain; charset=utf-8",
                "Content-Disposition": f'attachment; filename="{nombre}"',
            },
        )

    async def metricas_ahora(_peticion):
        datos = metricas.uso() if metricas is not None else {"cpu": 0, "ram_mb": 0, "hilos": 0}
        return web.json_response(
            {
                **datos,
                "ping": _ms(cliente.latency),
                "encendido": int(time.time() - _arranque),
                "servidores": len(cliente.guilds),
                "miembros": sum(g.member_count or 0 for g in cliente.guilds),
            }
        )

    async def invitacion(_peticion):
        """El enlace OAuth2 para meter el bot en otro servidor."""
        if cliente.user is None:
            return web.json_response({"mensaje": "El bot todavia no esta conectado."}, status=503)
        enlace = discord.utils.oauth_url(
            cliente.user.id,
            permissions=discord.Permissions(administrator=True),
            scopes=("bot", "applications.commands"),
        )
        return web.json_response({"enlace": enlace, "bot": str(cliente.user)})

    async def mantenimiento(peticion):
        if ajustes is None:
            return web.json_response({"mensaje": "Falta ajustes.py."}, status=503)
        cuerpo = {}
        try:
            cuerpo = await peticion.json()
        except Exception:  # noqa: BLE001
            cuerpo = {}
        pedido = cuerpo.get("encendido")
        if pedido is None:
            pedido = not ajustes.en_mantenimiento()
        prendido = ajustes.fijar_mantenimiento(bool(pedido))
        log.info("Mantenimiento %s (desde el panel)", "prendido" if prendido else "apagado")
        try:
            if prendido:
                await cliente.change_presence(
                    activity=discord.Game("🔧 en mantenimiento"),
                    status=discord.Status.idle,
                )
            else:
                await cliente.change_presence(activity=None, status=discord.Status.online)
        except Exception as error:  # noqa: BLE001
            log.warning("No pude cambiar el estado del bot: %s", error)
        return web.json_response(
            {
                "mantenimiento": prendido,
                "mensaje": "Modo mantenimiento prendido: el bot no atiende comandos."
                if prendido
                else "Listo, el bot volvio a atender comandos.",
            }
        )

    async def recargar(_peticion):
        """Vuelve a subir los comandos a Discord sin reiniciar el bot."""
        if arbol is None:
            return web.json_response({"mensaje": "No tengo el arbol de comandos."}, status=503)
        subidos = 0
        errores = []
        for gremio in cliente.guilds:
            try:
                arbol.copy_global_to(guild=gremio)
                enviados = await arbol.sync(guild=gremio)
                subidos += len(enviados)
            except Exception as error:  # noqa: BLE001
                errores.append(f"{gremio.name}: {error}")
                log.warning("No pude sincronizar comandos en %s: %s", gremio.name, error)
        mensaje = f"Comandos recargados en {len(cliente.guilds)} servidor(es): {subidos} comandos."
        if errores:
            mensaje += " Fallaron: " + "; ".join(errores)[:300]
        return web.json_response({"mensaje": mensaje, "comandos": subidos})

    async def lista_comandos(_peticion):
        if arbol is None:
            return web.json_response({"comandos": []})
        apagados = ajustes.comandos_apagados() if ajustes else set()
        salida = [
            {
                "nombre": comando.name,
                "descripcion": comando.description,
                "prendido": comando.name.lower() not in apagados,
            }
            for comando in sorted(arbol.get_commands(), key=lambda c: c.name)
        ]
        return web.json_response({"comandos": salida})

    async def alternar_comando(peticion):
        if ajustes is None:
            return web.json_response({"mensaje": "Falta ajustes.py."}, status=503)
        try:
            cuerpo = await peticion.json()
        except Exception:  # noqa: BLE001
            cuerpo = {}
        nombre = (cuerpo.get("nombre") or "").strip().lower()
        if not nombre:
            return web.json_response({"mensaje": "Falta el nombre del comando."}, status=400)
        prendido = ajustes.alternar_comando(nombre)
        log.info("Comando /%s %s desde el panel", nombre, "prendido" if prendido else "apagado")
        return web.json_response(
            {
                "nombre": nombre,
                "prendido": prendido,
                "mensaje": f"/{nombre} " + ("prendido." if prendido else "apagado."),
            }
        )

    async def estado_plugins(_peticion):
        if plugins is None:
            return web.json_response({"plugins": [], "carpeta": ""})
        return web.json_response(
            {"plugins": plugins.estado(), "carpeta": str(plugins.CARPETA_PLUGINS)}
        )

    async def recargar_los_plugins(_peticion):
        if recargar_plugins is None:
            return web.json_response(
                {"mensaje": "Este bot no tiene recarga de plugins.", "plugins": []}, status=503
            )
        try:
            resultados = await recargar_plugins()
        except Exception as error:  # noqa: BLE001
            log.exception("Fallo la recarga de plugins: %s", error)
            return web.json_response({"mensaje": f"Fallo: {error}", "plugins": []}, status=500)
        bien = sum(1 for uno in resultados if uno["estado"] == "ok")
        mal = len(resultados) - bien
        mensaje = f"Recargue {len(resultados)} plugin(s): {bien} bien"
        mensaje += f", {mal} con error." if mal else "."
        return web.json_response({"mensaje": mensaje, "plugins": resultados})

    async def abrir_carpeta_plugins(_peticion):
        if plugins is None:
            return web.json_response({"mensaje": "Falta plugins.py."}, status=503)
        plugins.CARPETA_PLUGINS.mkdir(exist_ok=True)
        listo = _abrir(plugins.CARPETA_PLUGINS)
        return web.json_response(
            {"mensaje": "Abri la carpeta comandos." if listo else "No pude abrir la carpeta."}
        )

    def _respuesta_acceso(activo: bool, url: str, mensaje: str) -> dict:
        return {
            "activo": activo,
            "url": url if activo else "",
            "clave": _clave_vigente() if activo else "",
            "minutos": _minutos_que_quedan(),
            "mensaje": mensaje,
        }

    async def ver_remoto(_peticion):
        return web.json_response(
            _respuesta_acceso(
                _remoto_activo(), f"http://{_ip_local()}:{PUERTO_REMOTO}/", ""
            )
        )

    async def cambiar_remoto(peticion):
        """Panel en la red wifi, con clave y por 2 horas."""
        try:
            cuerpo = await peticion.json()
        except Exception:  # noqa: BLE001
            cuerpo = {}
        quiero = bool(cuerpo.get("encendido", not _remoto_activo()))
        url = f"http://{_ip_local()}:{PUERTO_REMOTO}/"

        if not quiero:
            if _REMOTO["sitio"] is not None:
                try:
                    await _REMOTO["sitio"].stop()
                except Exception as error:  # noqa: BLE001
                    log.warning("No pude cerrar el acceso wifi: %s", error)
            _REMOTO["sitio"] = None
            if not _tunel_activo():
                _ACCESO.update({"clave": "", "hasta": 0.0})
            log.info("Acceso por wifi apagado")
            return web.json_response(_respuesta_acceso(False, url, "Acceso por wifi apagado."))

        if _remoto_activo():
            return web.json_response(_respuesta_acceso(True, url, "Ya estaba prendido."))

        corredor = _APP.get("corredor")
        if corredor is None:
            return web.json_response(
                {"activo": False, "url": "", "clave": "", "minutos": 0,
                 "mensaje": "El panel todavía no terminó de arrancar."},
                status=503,
            )
        sitio = web.TCPSite(corredor, "0.0.0.0", PUERTO_REMOTO)
        try:
            await sitio.start()
        except OSError as error:
            log.warning("No pude abrir el puerto %s: %s", PUERTO_REMOTO, error)
            return web.json_response(
                {"activo": False, "url": "", "clave": "", "minutos": 0,
                 "mensaje": f"No pude abrir el puerto {PUERTO_REMOTO}: {error}"},
                status=409,
            )
        _REMOTO["sitio"] = sitio
        clave = _clave_nueva()
        log.info("Acceso por wifi prendido por %s minutos", MINUTOS_REMOTO)
        return web.json_response(
            _respuesta_acceso(True, url, f"Prendido. La clave es {clave}.")
        )

    async def ver_tunel(_peticion):
        return web.json_response(
            {
                "activo": _tunel_activo(),
                "url": _TUNEL["url"] if _tunel_activo() else "",
                "clave": _clave_vigente() if _tunel_activo() else "",
                "minutos": _minutos_que_quedan(),
                "error": _TUNEL["error"],
                "arrancando": _TUNEL["arrancando"],
            }
        )

    async def cambiar_tunel(peticion):
        """Abre el panel a internet con un tunel de Cloudflare."""
        try:
            cuerpo = await peticion.json()
        except Exception:  # noqa: BLE001
            cuerpo = {}
        quiero = bool(cuerpo.get("encendido", not _tunel_activo()))

        if not quiero:
            await _parar_tunel()
            if not _remoto_activo():
                _ACCESO.update({"clave": "", "hasta": 0.0})
            log.info("Tunel apagado")
            return web.json_response(
                {"activo": False, "url": "", "clave": "", "minutos": 0,
                 "error": "", "mensaje": "Túnel apagado."}
            )

        if _tunel_activo():
            return web.json_response(
                {"activo": True, "url": _TUNEL["url"], "clave": _clave_vigente(),
                 "minutos": _minutos_que_quedan(), "error": "", "mensaje": "Ya estaba prendido."}
            )

        try:
            url = await _arrancar_tunel()
        except Exception as error:  # noqa: BLE001
            log.warning("No pude abrir el tunel: %s", error)
            return web.json_response(
                {"activo": False, "url": "", "clave": "", "minutos": 0, "error": str(error),
                 "mensaje": f"No pude abrir el túnel: {error}"},
                status=502,
            )
        clave = _clave_vigente() or _clave_nueva()
        return web.json_response(
            {"activo": True, "url": url, "clave": clave, "minutos": _minutos_que_quedan(),
             "error": "",
             "mensaje": f"Túnel arriba. La clave es {clave}."}
        )

    async def subir_plugin(peticion):
        """Recibe un .py por el panel y lo deja en la carpeta comandos/."""
        if plugins is None:
            return web.json_response({"mensaje": "Falta plugins.py."}, status=503)
        if not peticion.content_type.startswith("multipart/"):
            return web.json_response({"mensaje": "Mandá el archivo como formulario."}, status=400)
        lector = await peticion.post()
        campo = lector.get("archivo")
        if campo is None or not getattr(campo, "file", None):
            return web.json_response({"mensaje": "No vino ningún archivo."}, status=400)
        nombre = getattr(campo, "filename", "") or ""
        try:
            destino = plugins.instalar(nombre, campo.file.read())
        except ValueError as error:
            return web.json_response({"mensaje": str(error)}, status=400)
        except OSError as error:
            log.warning("No pude guardar el plugin: %s", error)
            return web.json_response({"mensaje": f"No pude guardar: {error}"}, status=500)
        if recargar_plugins is not None:
            try:
                await recargar_plugins()
            except Exception as error:  # noqa: BLE001
                log.warning("Se guardo el plugin pero no pude recargar: %s", error)
        return web.json_response(
            {"mensaje": f"Listo, subí {destino.name}.", "plugins": plugins.estado()}
        )

    async def borrar_plugin(peticion):
        if plugins is None:
            return web.json_response({"mensaje": "Falta plugins.py."}, status=503)
        try:
            cuerpo = await peticion.json()
        except Exception:  # noqa: BLE001
            cuerpo = {}
        nombre = str(cuerpo.get("archivo", ""))
        if not plugins.borrar(nombre):
            return web.json_response({"mensaje": f"No encontré {nombre}."}, status=404)
        if recargar_plugins is not None:
            try:
                await recargar_plugins()
            except Exception as error:  # noqa: BLE001
                log.warning("Borre el plugin pero no pude recargar: %s", error)
        return web.json_response({"mensaje": f"Borrré {nombre}.", "plugins": plugins.estado()})

    async def alternar_plugin(peticion):
        if plugins is None:
            return web.json_response({"mensaje": "Falta plugins.py."}, status=503)
        try:
            cuerpo = await peticion.json()
        except Exception:  # noqa: BLE001
            cuerpo = {}
        nombre = str(cuerpo.get("nombre", ""))
        prendido = plugins.alternar(nombre)
        if recargar_plugins is not None:
            try:
                await recargar_plugins()
            except Exception as error:  # noqa: BLE001
                log.warning("Cambie el plugin pero no pude recargar: %s", error)
        return web.json_response(
            {"prendido": prendido,
             "mensaje": f"{nombre}: {'prendido' if prendido else 'apagado'}.",
             "plugins": plugins.estado()}
        )

    async def _ejecutar(orden: str) -> str:
        """Ordenes permitidas desde la consola del panel. Nada de eval."""
        partes = orden.split(maxsplit=1)
        verbo = partes[0].lower()
        resto = partes[1].strip() if len(partes) > 1 else ""

        if verbo in ("ayuda", "help", "?"):
            return (
                "ordenes: estado · say <texto> · anuncio <texto> · decir <canal_id> <texto> · "
                "mantenimiento on|off · recargar · comandos · plugins · voz · "
                "bots [permitir|echar <id>] · seguridad · permisos · guias · edades · cocinado · estilo · barrido · reiniciar"
            )
        if verbo == "barrido":
            if barrido is None:
                return "Esta version no sabe de barrido."
            return await barrido(resto)
        if verbo == "estilo":
            if estilo is None:
                return "Esta version no sabe de estetica de roles."
            return await estilo()
        if verbo == "cocinado":
            if cocinado is None:
                return "Esta version no sabe del rol de desconectados."
            return await cocinado(resto)
        if verbo == "edades":
            if acomodar_edades is None:
                return "Esta version no sabe acomodar los roles de edad."
            return await acomodar_edades()
        if verbo == "guias":
            if publicar_guias is None:
                return "Esta version no sabe publicar guias."
            return await publicar_guias()
        if verbo == "permisos":
            if permisos is None:
                return "Falta permisos.py."
            return permisos.tabla()
        if verbo == "seguridad":
            if seguridad is None:
                return "Falta seguridad.py."
            return seguridad.resumen(CARPETA)
        if verbo == "voz":
            datos = _musica()
            if not datos:
                return "todavia no hay musica en este arranque"
            lineas = [
                f"sonando: {datos.get('sonando')} (pausado: {datos.get('pausado')})",
                f"tema: {datos.get('titulo') or '(nada)'}",
                f"modo: {datos.get('modo')} · filtro: {datos.get('filtro')} · volumen: {datos.get('volumen')}%",
                f"cola: {datos.get('cola')} · cortes de audio: {datos.get('cortes')}",
                f"voz cifrada (DAVE): {datos.get('cifrado')} · latencia: {datos.get('latencia_ms')} ms",
            ]
            return "\n".join(lineas)
        if verbo == "bots":
            if antibot is None:
                return "este bot no tiene la lista de bots"
            permitidos = antibot.permitidos()
            accion = resto.split(maxsplit=1)
            que = accion[0].lower() if accion else ""
            numero = accion[1].strip() if len(accion) > 1 else ""
            if que == "permitir" and numero.isdigit():
                nuevo = antibot.permitir(int(numero))
                return (
                    f"Anote {numero} como permitido."
                    if nuevo
                    else f"{numero} ya estaba permitido."
                )
            if que == "echar" and numero.isdigit():
                fuera = []
                for guild in cliente.guilds:
                    if guild.id != PUDINES_ID:
                        continue
                    miembro = guild.get_member(int(numero))
                    if miembro is None:
                        try:
                            miembro = await guild.fetch_member(int(numero))
                        except discord.HTTPException:
                            continue
                    try:
                        await miembro.kick(reason="Bot echado desde el panel")
                        fuera.append(str(guild))
                    except discord.HTTPException as error:
                        fuera.append(f"{guild}: no pude ({error})")
                antibot.olvidar(int(numero))
                return (
                    f"Eche {numero} de: {', '.join(fuera)}"
                    if fuera
                    else f"{numero} no estaba en ningun servidor. Igual lo saque de la lista."
                )
            lineas = []
            for guild in cliente.guilds:
                if guild.id != PUDINES_ID:
                    continue
                bots = [m for m in guild.members if m.bot]
                if not bots:
                    continue
                lineas.append(f"— {guild.name}")
                for bot in bots:
                    marca = "permitido" if bot.id in permitidos else "NO permitido"
                    lineas.append(f"   {bot} `{bot.id}` · {marca}")
            if not lineas:
                return "no hay bots en Pudines (La Secta del Vicio no se toca)"
            lineas.append("para permitir: bots permitir <id> · para echar: bots echar <id>")
            return "\n".join(lineas)
        if verbo == "plugins":
            if plugins is None:
                return "este bot no tiene plugins"
            lista = plugins.estado()
            if not lista:
                return "no hay plugins en la carpeta comandos/"
            return "\n".join(
                f"{p['archivo']}: {p['estado']}"
                + (f" ({', '.join(p['comandos'])})" if p["comandos"] else "")
                + (f" — {p['error']}" if p["error"] else "")
                for p in lista
            )
        if verbo == "estado":
            filas = [f"bot: {cliente.user}", f"conectado: {cliente.is_ready()}"]
            filas.append(f"ping: {_ms(cliente.latency)} ms")
            filas.append(f"servidores: {len(cliente.guilds)}")
            filas.append(f"comandos: {len(arbol.get_commands()) if arbol else 0}")
            if metricas is not None:
                filas.append("recursos: " + metricas.resumen())
            if ajustes is not None:
                filas.append("mantenimiento: " + ("si" if ajustes.en_mantenimiento() else "no"))
            return "\n".join(filas)
        if verbo in ("say", "decir", "anuncio", "aviso"):
            if not resto:
                return "Falta el texto. Ejemplo: say hola a todos"
            canal = cliente.get_channel(CANAL_GENERAL)
            texto = resto
            if verbo == "decir":
                trozos = resto.split(maxsplit=1)
                if len(trozos) == 2 and trozos[0].isdigit():
                    canal = cliente.get_channel(int(trozos[0]))
                    texto = trozos[1]
            if canal is None:
                return "No encuentro ese canal."
            try:
                if verbo in ("anuncio", "aviso"):
                    embed = discord.Embed(description=texto, color=0xF1C40F)
                    embed.set_footer(text="Aviso del staff")
                    await canal.send(embed=embed)
                else:
                    await canal.send(texto, allowed_mentions=discord.AllowedMentions.none())
            except Exception as error:  # noqa: BLE001
                return f"No pude mandar el mensaje: {error}"
            return f"Mande el mensaje a #{canal.name}."
        if verbo == "mantenimiento":
            if ajustes is None:
                return "Falta ajustes.py."
            quiero = resto.lower() in ("on", "si", "sí", "1", "true", "prendido")
            if resto.lower() in ("off", "no", "0", "false", "apagado"):
                quiero = False
            elif not resto:
                quiero = not ajustes.en_mantenimiento()
            prendido = ajustes.fijar_mantenimiento(quiero)
            return "Mantenimiento " + ("prendido." if prendido else "apagado.")
        if verbo == "recargar":
            if arbol is None:
                return "No tengo el arbol de comandos."
            modulos = recargar_modulos() if recargar_modulos else []
            total = 0
            for gremio in cliente.guilds:
                try:
                    arbol.copy_global_to(guild=gremio)
                    total += len(await arbol.sync(guild=gremio))
                except Exception as error:  # noqa: BLE001
                    return f"Fallo en {gremio.name}: {error}"
            hecho = f"Recargue {total} comandos"
            if modulos:
                hecho += f" y los modulos {', '.join(modulos)}"
            return hecho + ". Lo que pide reinicio: bot.py, musica.py, panel.py."
        if verbo == "comandos":
            if arbol is None:
                return "No tengo el arbol de comandos."
            return ", ".join("/" + c.name for c in sorted(arbol.get_commands(), key=lambda c: c.name))
        if verbo == "reiniciar":
            asyncio.create_task(despues(cerrar=True))
            return "Reiniciando…"
        return f"No conozco esa orden: {verbo}. Probá con ayuda"

    async def consola(peticion):
        """Una consola chiquita para el panel, con ordenes de la lista blanca."""
        try:
            cuerpo = await peticion.json()
        except Exception:  # noqa: BLE001
            cuerpo = {}
        orden = (cuerpo.get("orden") or "").strip()
        if not orden:
            return web.json_response({"salida": "Escribi algo. Probá: ayuda"})
        salida = await _ejecutar(orden)
        return web.json_response({"salida": salida})

    async def servidor(_peticion):
        """Foto del servidor para el diagnostico: canales, roles y permisos (solo lectura)."""

        def clase(canal) -> str:
            if isinstance(canal, discord.CategoryChannel):
                return "categoria"
            if isinstance(canal, discord.StageChannel):
                return "escenario"
            if isinstance(canal, discord.VoiceChannel):
                return "voz"
            if isinstance(canal, discord.ForumChannel):
                return "foro"
            if getattr(canal, "is_news", lambda: False)():
                return "anuncios"
            return "texto"

        salida = []
        for gremio in cliente.guilds:
            yo = gremio.me
            canales = []
            for canal in gremio.channels:
                permisos = canal.permissions_for(yo) if yo else None
                todos = canal.overwrites_for(gremio.default_role)
                tipo = clase(canal)
                canales.append(
                    {
                        "nombre": canal.name,
                        "tipo": tipo,
                        "categoria": canal.category.name if canal.category else "",
                        "ve": bool(permisos.view_channel) if permisos else None,
                        "escribe": bool(permisos.send_messages) if permisos and tipo in ("texto", "anuncios", "foro") else None,
                        "conecta": bool(permisos.connect) if permisos and tipo in ("voz", "escenario") else None,
                        "todos_ve": todos.view_channel,
                        "todos_escribe": todos.send_messages,
                        "todos_conecta": todos.connect,
                    }
                )
            roles = sorted(gremio.roles, key=lambda rol: -rol.position)
            mio = [rol for rol in roles if yo and rol in yo.roles]
            alto = max((rol.position for rol in mio), default=-1)
            arriba = [
                rol.name
                for rol in roles
                if rol.position >= alto and rol not in mio and not rol.managed and rol != gremio.default_role
            ]
            todos = gremio.default_role.permissions
            salida.append(
                {
                    "nombre": gremio.name,
                    "id": gremio.id,
                    "miembros": gremio.member_count or 0,
                    "verificacion": str(gremio.verification_level),
                    "filtro": str(gremio.explicit_content_filter),
                    "roles": [
                        {
                            "nombre": rol.name,
                            "posicion": rol.position,
                            "administrador": rol.permissions.administrator,
                            "gestionado": rol.managed,
                            "mio": bool(yo and rol in yo.roles),
                        }
                        for rol in roles
                    ],
                    "todos_administrador": todos.administrator,
                    "todos_gestiona": todos.manage_guild,
                    "rol_mas_alto_del_bot": alto,
                    "roles_arriba": arriba,
                    "canales": canales,
                    "comandos_servidor": sorted(c.name for c in arbol.get_commands(guild=gremio)) if arbol else [],
                    "comandos_globales": sorted(c.name for c in arbol.get_commands()) if arbol else [],
                }
            )
        return web.json_response({"servidores": salida})

    def nombres_de_comandos() -> list[str]:
        """Los comandos que el bot tiene registrados ahora mismo."""
        if arbol is None:
            return []
        try:
            return [comando.name for comando in arbol.get_commands()]
        except Exception:  # noqa: BLE001
            return []

    async def ver_permisos(_peticion):
        if permisos is None:
            return web.json_response({"mensaje": "Falta permisos.py."}, status=500)
        return web.json_response({
            "comandos": permisos.listado(nombres_de_comandos()),
            "niveles": [
                {"valor": valor, "nombre": nombre, "marca": marca}
                for valor, nombre, marca in permisos.NIVELES_UI
            ],
        })

    async def cambiar_permiso(peticion):
        if permisos is None:
            return web.json_response({"mensaje": "Falta permisos.py."}, status=500)
        try:
            datos = await peticion.json()
        except Exception:  # noqa: BLE001
            return web.json_response({"mensaje": "No entendí el pedido."}, status=400)
        nombre = str(datos.get("comando", "")).strip().lstrip("/").lower()
        try:
            nivel = int(datos.get("nivel"))
        except (TypeError, ValueError):
            return web.json_response({"mensaje": "Nivel inválido."}, status=400)
        conocidos = set(nombres_de_comandos()) or set(permisos.NIVELES)
        if nombre not in conocidos:
            return web.json_response({"mensaje": "Ese comando no existe."}, status=400)
        if not permisos.cambiar(nombre, nivel):
            return web.json_response({"mensaje": "Nivel inválido."}, status=400)
        quien = permisos.ETIQUETAS.get(nivel) or "todos"
        log.info("Permiso de /%s ahora es %s (desde el panel)", nombre, quien)
        return web.json_response({"mensaje": f"/{nombre}: ahora lo puede usar {quien}."})

    async def reiniciar_permisos(_peticion):
        if permisos is None:
            return web.json_response({"mensaje": "Falta permisos.py."}, status=500)
        permisos.reiniciar()
        log.info("Permisos de comandos: vueltos a los del codigo")
        return web.json_response({"mensaje": "Listo, todos los permisos volvieron a como vienen."})

    async def ver_procesos(_peticion):
        """Que proceso esta comiendo la maquina ahora mismo.

        Se corre en un hilo aparte: medir tarda medio segundo y no queremos
        frenar el bot mientras espera.
        """
        if procesos is None:
            return web.json_response({"mensaje": "Falta procesos.py.", "procesos": []}, status=500)
        try:
            lista = await asyncio.get_running_loop().run_in_executor(None, procesos.top, 10)
        except Exception as error:  # noqa: BLE001
            log.warning("No pude leer los procesos: %s", error)
            return web.json_response({"mensaje": f"No pude leer: {error}", "procesos": []}, status=500)
        total = round(sum(fila["cpu"] for fila in lista), 1)
        return web.json_response(
            {"procesos": lista, "total": total, "nucleos": procesos.NUCLEOS}
        )

    async def crear_comando(peticion):
        """Arma un comando nuevo escribiendo un plugin en comandos/."""
        if permisos is None:
            return web.json_response({"mensaje": "Falta permisos.py."}, status=500)
        try:
            datos = await peticion.json()
        except Exception:  # noqa: BLE001
            return web.json_response({"mensaje": "No entendí el pedido."}, status=400)

        nombre = str(datos.get("nombre", "")).strip().lstrip("/").lower()
        descripcion = str(datos.get("descripcion", "")).strip()
        respuesta = str(datos.get("respuesta", "")).strip()
        try:
            nivel = int(datos.get("nivel", permisos.BASICO))
        except (TypeError, ValueError):
            nivel = permisos.BASICO

        if not NOMBRE_COMANDO.match(nombre):
            return web.json_response(
                {"mensaje": "El nombre va en minúsculas, sin espacios (a-z, 0-9, - y _)."},
                status=400,
            )
        if not descripcion or len(descripcion) > 100:
            return web.json_response(
                {"mensaje": "La descripción tiene que tener entre 1 y 100 letras."}, status=400
            )
        if not respuesta or len(respuesta) > 2000:
            return web.json_response(
                {"mensaje": "La respuesta tiene que tener entre 1 y 2000 letras."}, status=400
            )
        if nombre in set(nombres_de_comandos()) or nombre in permisos.NIVELES:
            return web.json_response({"mensaje": f"Ya existe un comando /{nombre}."}, status=400)

        destino = CARPETA / "comandos" / f"{nombre}.py"
        if destino.exists():
            return web.json_response({"mensaje": f"Ya hay un archivo {nombre}.py."}, status=400)

        try:
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(_codigo_comando(nombre, descripcion, respuesta), encoding="utf-8")
        except OSError as error:
            return web.json_response({"mensaje": f"No pude escribir el archivo: {error}"}, status=500)

        permisos.cambiar(nombre, nivel)
        log.info("Comando /%s creado desde el panel (%s)", nombre, destino.name)

        cargado = False
        if recargar_plugins is not None:
            try:
                await recargar_plugins()
                cargado = True
            except Exception as error:  # noqa: BLE001
                log.warning("El comando /%s quedo escrito pero no se pudo recargar: %s", nombre, error)

        aviso = f"/{nombre} creado y listo." if cargado else f"/{nombre} creado. Reiniciá para que aparezca."
        return web.json_response({"mensaje": aviso, "cargado": cargado})

    async def carpeta(_peticion):
        listo = _abrir(CARPETA)
        return web.json_response(
            {"mensaje": "Abrí la carpeta." if listo else "No pude abrir la carpeta."}
        )

    async def ver_registro(_peticion):
        listo = _abrir(REGISTRO)
        return web.json_response(
            {"mensaje": "Abrí bot.log." if listo else "Todavía no hay bot.log."}
        )

    async def despues(cerrar: bool, modo: str = "reiniciar") -> None:
        await asyncio.sleep(0.4)
        if cerrar:
            try:
                await cliente.close()
            except Exception as error:  # noqa: BLE001
                log.warning("No pude cerrar el cliente: %s", error)
        if modo == "apagar":
            # Apagar no reinicia nada: termino el proceso y el supervisor lee la nota.
            os._exit(0)
        try:
            import actualizar

            actualizar.reiniciar()
        except Exception as error:  # noqa: BLE001
            log.exception("Fallo al reiniciar: %s", error)

    async def reiniciar(_peticion):
        if _accion_ocupada("reiniciar"):
            return web.json_response(
                {"mensaje": "Ya hay una acción en curso. Esperá unos segundos."}, status=409
            )
        log.info("Reinicio pedido desde el panel")
        asyncio.create_task(despues(cerrar=True))
        return web.json_response({"mensaje": "Reiniciando el bot…"})

    async def actualizar(_peticion):
        if _accion_ocupada("actualizar"):
            return web.json_response(
                {"mensaje": "Ya hay una acción en curso. Esperá unos segundos."}, status=409
            )
        log.info("Actualizacion pedida desde el panel")
        asyncio.create_task(despues(cerrar=True))
        return web.json_response({"mensaje": "Reiniciando y buscando versión nueva…"})

    async def detener(_peticion):
        if _accion_ocupada("detener"):
            return web.json_response(
                {"mensaje": "Ya hay una acción en curso. Esperá unos segundos."}, status=409
            )
        log.info("Apagado pedido desde el panel")
        try:
            (CARPETA / "detener.txt").write_text("apagado desde el panel", encoding="utf-8")
        except OSError as error:
            log.warning("No pude escribir detener.txt: %s", error)
        asyncio.create_task(despues(cerrar=True, modo="apagar"))
        return web.json_response(
            {"mensaje": "Apagando. Queda apagado hasta que aprietes Arrancar el bot."}
        )

    _FALLOS = {"cuenta": 0, "hasta": 0.0}
    FALLOS_MAXIMOS = 8
    CASTIGO_SEGUNDOS = 300.0

    def _host_local(peticion) -> bool:
        """El Host tiene que ser de esta compu.

        Sin esto, una pagina web puede apuntar un dominio propio a 127.0.0.1
        (DNS rebinding) y el pedido llega desde local sin pedir la clave.
        """
        cabecera = (peticion.headers.get("Host") or "").strip().lower()
        if not cabecera:
            return False
        if cabecera.startswith("["):
            host = cabecera.split("]")[0].lstrip("[")
        else:
            host = cabecera.split(":")[0]
        return host in ("127.0.0.1", "localhost", "::1", _ip_local())

    def _de_afuera(peticion) -> bool:
        """True si el pedido no viene de esta misma compu.

        Se miran las cabeceras que agrega cloudflared (esas no las puede borrar
        nadie desde afuera), el Host y de donde viene la conexion.
        """
        for cabecera in ("cf-connecting-ip", "cf-ray", "x-forwarded-for", "x-real-ip"):
            if peticion.headers.get(cabecera):
                return True
        if not _host_local(peticion):
            return True
        transporte = getattr(peticion, "transport", None)
        par = transporte.get_extra_info("peername") if transporte is not None else None
        ip = par[0] if isinstance(par, tuple) else str(par or "")
        ip = ip.split("%")[0].strip()
        return ip not in ("127.0.0.1", "::1", "localhost", "")

    def _endurecer(respuesta, peticion):
        respuesta.headers.setdefault("X-Content-Type-Options", "nosniff")
        respuesta.headers.setdefault("X-Frame-Options", "DENY")
        respuesta.headers.setdefault("Referrer-Policy", "no-referrer")
        if peticion.path.startswith("/api"):
            respuesta.headers.setdefault("Cache-Control", "no-store")
        return respuesta

    @web.middleware
    async def candado(peticion, handler):
        """De la compu pasa todo; de afuera (wifi o tunel) hace falta la clave."""
        if not _de_afuera(peticion):
            return _endurecer(await handler(peticion), peticion)

        if time.monotonic() < _FALLOS["hasta"]:
            return web.Response(
                text="Demasiados intentos con la clave. Espera unos minutos.",
                status=429, content_type="text/plain",
            )

        if not (_remoto_activo() or _tunel_activo()):
            return web.Response(
                text="El acceso desde afuera esta apagado.", status=403,
                content_type="text/plain",
            )

        clave = peticion.query.get("clave") or peticion.cookies.get("pudin_clave") or ""
        if not secrets.compare_digest(clave, _clave_vigente()):
            _FALLOS["cuenta"] += 1
            if _FALLOS["cuenta"] >= FALLOS_MAXIMOS:
                _FALLOS["cuenta"] = 0
                _FALLOS["hasta"] = time.monotonic() + CASTIGO_SEGUNDOS
                log.warning("Muchos intentos con la clave del panel: freno 5 minutos")
            if peticion.path.startswith("/api"):
                return web.json_response({"mensaje": "Clave incorrecta."}, status=401)
            return web.Response(text=PAGINA_CLAVE, content_type="text/html")

        _FALLOS["cuenta"] = 0
        respuesta = _endurecer(await handler(peticion), peticion)
        if peticion.query.get("clave"):
            respuesta.set_cookie(
                "pudin_clave", clave, httponly=True, samesite="Lax",
                max_age=max(60, int(_ACCESO["hasta"] - time.time())),
            )
        return respuesta

    aplicacion = web.Application(middlewares=[candado])
    _APP["aplicacion"] = aplicacion
    aplicacion["cliente"] = cliente
    aplicacion.router.add_get("/", pagina)
    aplicacion.router.add_get("/icono.png", icono)
    aplicacion.router.add_get("/api/estado", estado)
    aplicacion.router.add_get("/api/log", registro)
    aplicacion.router.add_get("/api/log.txt", descargar_registro)
    aplicacion.router.add_get("/api/metricas", metricas_ahora)
    aplicacion.router.add_get("/api/invitacion", invitacion)
    aplicacion.router.add_get("/api/comandos", lista_comandos)
    aplicacion.router.add_get("/api/permisos", ver_permisos)
    aplicacion.router.add_post("/api/permisos", cambiar_permiso)
    aplicacion.router.add_post("/api/permisos/reiniciar", reiniciar_permisos)
    aplicacion.router.add_post("/api/comandos/nuevo", crear_comando)
    aplicacion.router.add_get("/api/procesos", ver_procesos)
    aplicacion.router.add_post("/api/mantenimiento", mantenimiento)
    aplicacion.router.add_post("/api/recargar", recargar)
    aplicacion.router.add_post("/api/comandos", alternar_comando)
    aplicacion.router.add_post("/api/consola", consola)
    aplicacion.router.add_get("/api/plugins", estado_plugins)
    aplicacion.router.add_post("/api/plugins", recargar_los_plugins)
    aplicacion.router.add_post("/api/plugins/carpeta", abrir_carpeta_plugins)
    aplicacion.router.add_get("/api/remoto", ver_remoto)
    aplicacion.router.add_post("/api/remoto", cambiar_remoto)
    aplicacion.router.add_get("/api/tunel", ver_tunel)
    aplicacion.router.add_post("/api/tunel", cambiar_tunel)
    aplicacion.router.add_post("/api/plugins/subir", subir_plugin)
    aplicacion.router.add_post("/api/plugins/borrar", borrar_plugin)
    aplicacion.router.add_post("/api/plugins/alternar", alternar_plugin)
    aplicacion.router.add_get("/api/servidor", servidor)
    aplicacion.router.add_post("/api/reiniciar", reiniciar)
    aplicacion.router.add_post("/api/actualizar", actualizar)
    aplicacion.router.add_post("/api/detener", detener)
    aplicacion.router.add_post("/api/carpeta", carpeta)
    aplicacion.router.add_post("/api/registro", ver_registro)

    servidor = web.AppRunner(aplicacion, access_log=None)
    _APP["corredor"] = servidor
    await servidor.setup()
    try:
        await web.TCPSite(servidor, "127.0.0.1", PUERTO).start()
    except OSError as error:
        log.warning("El panel no pudo abrir el puerto %s: %s", PUERTO, error)
        await servidor.cleanup()
        return False
    aplicacion["vigia"] = asyncio.create_task(_vigilar_accesos())
    log.info("Panel listo en http://127.0.0.1:%s", PUERTO)
    return True
