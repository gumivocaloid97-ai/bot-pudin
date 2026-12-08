"""Revisa como esta todo y deja el resultado en diagnostico.txt."""

from __future__ import annotations

import json
import socket
import sys
import urllib.request
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
SALIDA = CARPETA / "diagnostico.txt"

ARCHIVOS = (
    "bot.py", "app.py", "pudin.py", "panel.py", "panel.html", "bandeja.py",
    "supervisor.py", "inicio.py", "icono.png", "version.txt", "ia.py", "latencia.py", "red.py", "acciones.py",
    "limpiar.py", "vigilancia.py", "moderacion.py", "ajustes.py", "metricas.py",
    "musica.py", "panel.html", "plugins.py", "BotPudin.exe",
)
RUNTIME = (
    "python.exe", "pythonw.exe", "python312.dll", "_tkinter.pyd",
    "tcl86t.dll", "tk86t.dll", "zlib1.dll", "vcruntime140.dll",
)


def puerto_abierto(puerto: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", puerto), timeout=0.6):
            return True
    except OSError:
        return False


def cola(ruta: Path, cantidad: int = 40) -> list[str]:
    try:
        return ruta.read_text(encoding="utf-8", errors="replace").splitlines()[-cantidad:]
    except OSError:
        return ["(no existe)"]


def generar() -> str:
    """Arma el diagnostico, lo guarda en diagnostico.txt y devuelve el texto."""
    raiz_runtime = Path(sys.prefix)
    sitio = raiz_runtime / "Lib" / "site-packages"
    lineas: list[str] = []

    def anotar(texto: str = "") -> None:
        lineas.append(texto)

    anotar("=== DIAGNOSTICO BOT PUDIN ===")
    anotar(f"carpeta    : {CARPETA}")
    anotar(f"python     : {sys.version.split()[0]}")
    anotar(f"prefijo    : {raiz_runtime}")
    try:
        anotar(f"version    : {(CARPETA / 'version.txt').read_text(encoding='utf-8').strip()}")
    except OSError:
        anotar("version    : (falta version.txt)")

    anotar("")
    anotar("--- archivos del bot ---")
    for nombre in ARCHIVOS:
        ruta = CARPETA / nombre
        anotar(f"  {nombre:14} {'OK' if ruta.exists() else 'FALTA':6}"
               f"{(ruta.stat().st_size if ruta.exists() else 0):>9} bytes")

    anotar("")
    anotar("--- runtime de la ventana ---")
    for nombre in RUNTIME:
        anotar(f"  {nombre:18} {'OK' if (raiz_runtime / nombre).exists() else 'FALTA'}")
    tcl = raiz_runtime / "tcl" / "tcl8.6" / "init.tcl"
    paquete = sitio / "tkinter" / "__init__.py"
    anotar(f"  {'tcl/':18} {'OK' if tcl.exists() else 'FALTA'}")
    anotar(f"  {'tkinter/':18} {'OK' if paquete.exists() else 'FALTA'}")

    anotar("")
    anotar("--- icono en la bandeja (PC) ---")
    for modulo in ("pystray", "PIL"):
        try:
            __import__(modulo)
            anotar(f"  {modulo:8}: OK")
        except Exception as error:  # noqa: BLE001
            anotar(f"  {modulo:8}: FALTA ({error}) -> volvé a bajar el zip completo")
    anotar(f"  icono.png : {'SI' if (CARPETA / 'icono.png').exists() else 'NO'}")
    anotar("  Si la libreria esta OK y no ves el icono, puede estar en la flechita ^ de la barra.")

    anotar("")
    anotar("--- ultimos arranques (quien levanto cada copia) ---")
    arranques = CARPETA / "arranques.txt"
    if arranques.exists():
        for linea in arranques.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-10:]:
            anotar(f"  {linea}")
    else:
        anotar("  sin registro todavia")

    anotar("")
    anotar("--- ultimo crasheo (si hubo) ---")
    crasheo = CARPETA / "crasheo.txt"
    if crasheo.exists():
        lineas = crasheo.read_text(encoding="utf-8", errors="replace").strip().splitlines()
        for linea in lineas[-12:]:
            anotar(f"  {linea}")
    else:
        anotar("  no hay crasheo.txt (nunca reviento por dentro)")

    anotar("")
    anotar("--- IA ---")
    try:
        import ia

        anotar(f"  clave      : {'SI' if ia.configurada() else 'NO (respuestas basicas)'}")
        anotar(f"  proveedor  : {ia.proveedor()}")
        anotar(f"  modelo     : {ia.modelo()}")
    except Exception as error:
        anotar(f"  ia.py      : ERROR {error!r}")

    anotar("")
    anotar("--- probando la ventana ---")
    try:
        import tkinter

        anotar(f"  import tkinter : OK (Tk {tkinter.TkVersion})")
        try:
            prueba = tkinter.Tk()
            prueba.withdraw()
            prueba.destroy()
            anotar("  abrir ventana  : OK")
        except Exception as error:
            anotar(f"  abrir ventana  : ERROR {error!r}")
    except Exception as error:
        anotar(f"  import tkinter : ERROR {error!r}")

    anotar("")
    anotar("--- puertos ---")
    for puerto, nombre in ((47777, "candado del bot"), (8777, "panel"), (8778, "ventana")):
        anotar(f"  {puerto} ({nombre}): {'abierto' if puerto_abierto(puerto) else 'cerrado'}")

    anotar("")
    anotar("--- el bot ---")
    try:
        with urllib.request.urlopen("http://127.0.0.1:8777/api/estado", timeout=2) as respuesta:
            datos = json.loads(respuesta.read().decode("utf-8"))
        anotar(f"  responde si, version {datos.get('version')}, "
               f"{len(datos.get('servidores', []))} servidores")
    except Exception as error:
        anotar(f"  no responde ({error!r})")

    anotar("")
    anotar("--- servidor de Discord (solo lectura) ---")
    try:
        with urllib.request.urlopen("http://127.0.0.1:8777/api/servidor", timeout=10) as respuesta:
            foto = json.loads(respuesta.read().decode("utf-8"))
    except Exception as error:  # noqa: BLE001
        anotar(f"  no pude mirarlo ({error!r}): el bot tiene que estar andando")
        foto = {"servidores": []}

    for gremio in foto.get("servidores", []):
        anotar("")
        anotar(f"  {gremio['nombre']} (id {gremio['id']}) - {gremio['miembros']} miembros")
        anotar(f"    verificacion: {gremio['verificacion']} | filtro de contenido: {gremio['filtro']}")
        anotar(f"    @everyone administrador: {'SI (PELIGROSO)' if gremio['todos_administrador'] else 'no'}"
               f" | gestiona servidor: {'SI' if gremio['todos_gestiona'] else 'no'}")
        arriba = ", ".join(gremio["roles_arriba"]) or "ninguno"
        anotar(f"    rol mas alto del bot: {gremio['rol_mas_alto_del_bot']} | roles ARRIBA del bot: {arriba}")

        roles = gremio.get("roles", [])
        lista = ", ".join(f"{rol['nombre']}({rol['posicion']})" for rol in roles)
        anotar(f"    roles ({len(roles)}): {lista}")
        con_admin = [rol["nombre"] for rol in roles if rol["administrador"]]
        anotar(f"    con administrador: {', '.join(con_admin) or 'ninguno'}")

        cerrados = [
            canal
            for canal in gremio["canales"]
            if canal["tipo"] in ("voz", "escenario") and canal["todos_conecta"] is False
        ]
        anotar(f"    CANALES DE VOZ CERRADOS PARA @everyone: {len(cerrados)}")
        for canal in cerrados:
            anotar(f"      {canal['nombre']}  [{canal['tipo']}]  categoria: {canal['categoria'] or '(sin categoria)'}")
        if not cerrados:
            anotar("      (ninguno: todos los de voz se pueden usar)")

        ocultos = [
            canal["nombre"]
            for canal in gremio["canales"]
            if canal["tipo"] != "categoria" and canal["todos_ve"] is False
        ]
        anotar(f"    canales ocultos para @everyone ({len(ocultos)}): {', '.join(ocultos) or 'ninguno'}")

        trabas = []
        for canal in gremio["canales"]:
            if canal["tipo"] == "categoria":
                continue
            fallas = []
            if canal["ve"] is False:
                fallas.append("no ve")
            if canal["escribe"] is False:
                fallas.append("no escribe")
            if canal["conecta"] is False:
                fallas.append("no conecta")
            if fallas:
                trabas.append(f"{canal['nombre']}: {', '.join(fallas)}")
        anotar(f"    canales donde el BOT no puede ({len(trabas)}):")
        for traba in trabas:
            anotar(f"      {traba}")
        if not trabas:
            anotar("      (ninguno: el bot puede en todos)")

        nombres = {}
        for canal in gremio["canales"]:
            if canal["tipo"] != "categoria":
                nombres.setdefault(canal["nombre"], []).append(canal["tipo"])
        repetidos = {nombre: tipos for nombre, tipos in nombres.items() if len(tipos) > 1}
        anotar(f"    canales repetidos: {repetidos or 'ninguno'}")

        anotar(f"    comandos: {len(gremio['comandos_servidor'])} en el servidor, "
               f"{len(gremio['comandos_globales'])} globales")
        if gremio["comandos_servidor"]:
            anotar("      " + ", ".join(gremio["comandos_servidor"]))

        anotar("    estructura:")
        por_categoria = {}
        for canal in gremio["canales"]:
            if canal["tipo"] != "categoria":
                por_categoria.setdefault(canal["categoria"] or "(sin categoria)", []).append(
                    f"{canal['nombre']} [{canal['tipo']}]"
                )
        for categoria, hijos in por_categoria.items():
            anotar(f"      {categoria}: {', '.join(hijos)}")

    anotar("")
    anotar("--- bot.log (ultimas 40) ---")
    lineas.extend(cola(CARPETA / "bot.log"))
    anotar("")
    anotar("--- panel.log (ultimas 40) ---")
    lineas.extend(cola(CARPETA / "panel.log"))

    texto = "\n".join(lineas)
    try:
        SALIDA.write_text(texto, encoding="utf-8")
    except OSError:
        pass
    return texto


def main() -> None:
    texto = generar()
    print(texto)
    print(f"\nGuardado en {SALIDA}")
    try:
        input("\nEnter para cerrar...")
    except EOFError:
        pass


if __name__ == "__main__":
    main()
