"""Panel de control del bot: una pagina local con botones y registro en vivo.

Se levanta dentro del mismo proceso del bot y solo escucha en 127.0.0.1.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path
import discord

CARPETA = Path(__file__).resolve().parent
REGISTRO = CARPETA / "bot.log"
PAGINA = CARPETA / "panel.html"
ICONO = CARPETA / "icono.png"
PUERTO = 8777
CANAL_GENERAL = 1575699461777260645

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
    import latencia
except ModuleNotFoundError:
    latencia = None

try:
    import ia as ia_modulo
except ModuleNotFoundError:
    ia_modulo = None

_arranque = time.time()


def _version() -> str:
    try:
        return (CARPETA / "version.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return "?"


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


async def iniciar(cliente, arbol=None) -> bool:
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

    async def estado(_peticion):
        servidores = [
            {"nombre": gremio.name, "miembros": gremio.member_count or 0}
            for gremio in cliente.guilds
        ]
        red = cliente.latency
        return web.json_response(
            {
                "version": _version(),
                "usuario": str(cliente.user) if cliente.user else "",
                "conectado": cliente.is_ready(),
                "servidores": servidores,
                "miembros": sum(s["miembros"] for s in servidores),
                "comandos": len(arbol.get_commands()) if arbol is not None else 0,
                "ping": int(red * 1000) if red else 0,
                "bucle": round(latencia.ultimo(), 1) if latencia is not None else 0.0,
                "ia": ia_modulo.resumen() if ia_modulo is not None else "sin modulo",
                "mantenimiento": bool(ajustes and ajustes.en_mantenimiento()),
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
        red = cliente.latency or 0
        return web.json_response(
            {
                **datos,
                "ping": int(red * 1000),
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

    async def _ejecutar(orden: str) -> str:
        """Ordenes permitidas desde la consola del panel. Nada de eval."""
        partes = orden.split(maxsplit=1)
        verbo = partes[0].lower()
        resto = partes[1].strip() if len(partes) > 1 else ""

        if verbo in ("ayuda", "help", "?"):
            return (
                "ordenes: estado · say <texto> · anuncio <texto> · decir <canal_id> <texto> · "
                "mantenimiento on|off · recargar · comandos · reiniciar"
            )
        if verbo == "estado":
            filas = [f"bot: {cliente.user}", f"conectado: {cliente.is_ready()}"]
            filas.append(f"ping: {int((cliente.latency or 0) * 1000)} ms")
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
            total = 0
            for gremio in cliente.guilds:
                try:
                    arbol.copy_global_to(guild=gremio)
                    total += len(await arbol.sync(guild=gremio))
                except Exception as error:  # noqa: BLE001
                    return f"Fallo en {gremio.name}: {error}"
            return f"Recargue {total} comandos."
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

    aplicacion = web.Application()
    aplicacion["cliente"] = cliente
    aplicacion.router.add_get("/", pagina)
    aplicacion.router.add_get("/icono.png", icono)
    aplicacion.router.add_get("/api/estado", estado)
    aplicacion.router.add_get("/api/log", registro)
    aplicacion.router.add_get("/api/log.txt", descargar_registro)
    aplicacion.router.add_get("/api/metricas", metricas_ahora)
    aplicacion.router.add_get("/api/invitacion", invitacion)
    aplicacion.router.add_get("/api/comandos", lista_comandos)
    aplicacion.router.add_post("/api/mantenimiento", mantenimiento)
    aplicacion.router.add_post("/api/recargar", recargar)
    aplicacion.router.add_post("/api/comandos", alternar_comando)
    aplicacion.router.add_post("/api/consola", consola)
    aplicacion.router.add_get("/api/servidor", servidor)
    aplicacion.router.add_post("/api/reiniciar", reiniciar)
    aplicacion.router.add_post("/api/actualizar", actualizar)
    aplicacion.router.add_post("/api/detener", detener)
    aplicacion.router.add_post("/api/carpeta", carpeta)
    aplicacion.router.add_post("/api/registro", ver_registro)

    servidor = web.AppRunner(aplicacion, access_log=None)
    await servidor.setup()
    try:
        await web.TCPSite(servidor, "127.0.0.1", PUERTO).start()
    except OSError as error:
        log.warning("El panel no pudo abrir el puerto %s: %s", PUERTO, error)
        await servidor.cleanup()
        return False
    log.info("Panel listo en http://127.0.0.1:%s", PUERTO)
    return True
