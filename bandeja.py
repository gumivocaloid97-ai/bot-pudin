"""Icono del bot en la bandeja del sistema, al lado del reloj.

El bot corre sin ventana; desde el icono se puede ver el registro,
reiniciarlo o apagarlo.
"""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import subprocess
import sys
import threading
from pathlib import Path

log = logging.getLogger("pudin")

CARPETA = Path(__file__).resolve().parent
ICONO = CARPETA / "icono.png"
REGISTRO = CARPETA / "bot.log"
PUERTO_CANDADO = 47777
PUERTO_VENTANA = 8778


def _abrir(ruta: Path) -> None:
    if not ruta.exists():
        log.warning("No existe %s", ruta)
        return
    try:
        if sys.platform == "win32":
            os.startfile(str(ruta))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(ruta)])
    except OSError as error:
        log.warning("No pude abrir %s: %s", ruta, error)


def _ruta_icono() -> Path:
    """El icono del servidor si el bot ya lo bajo; si no, el de fabrica."""
    propio = CARPETA / "icono-servidor.png"
    return propio if propio.exists() else ICONO


def _imagen():
    """El pudin del icono. Si falta el archivo, un cuadrado caramel."""
    from PIL import Image

    ruta = _ruta_icono()
    if ruta.exists():
        return Image.open(ruta).convert("RGBA")
    return Image.new("RGBA", (64, 64), (246, 196, 138, 255))


def _avisar_ventana(orden: str) -> bool:
    """Habla con la ventana nativa si esta abierta (o escondida en la bandeja)."""
    try:
        with socket.create_connection(("127.0.0.1", PUERTO_VENTANA), timeout=0.5) as caño:
            caño.sendall(orden.encode("utf-8"))
        return True
    except OSError:
        return False


def _hay_tkinter() -> bool:
    try:
        import tkinter  # noqa: F401
    except Exception:
        return False
    return True


NAVEGADORES_APP = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)


def _abrir_panel() -> None:
    """Abre la ventana del bot; si ya esta abierta, la trae al frente."""
    if _avisar_ventana("mostrar"):
        return
    if _hay_tkinter():
        try:
            subprocess.Popen(
                [sys.executable, str(CARPETA / "pudin.py")],
                cwd=str(CARPETA),
                creationflags=0x08000000,  # sin consola
            )
            return
        except OSError as error:
            log.warning("No pude abrir la ventana: %s", error)
    _panel_en_el_navegador()


def _cerrar_panel() -> None:
    if not _avisar_ventana("salir"):
        log.info("No habia ninguna ventana abierta")


def _panel_en_el_navegador() -> None:
    import webbrowser

    for exe in NAVEGADORES_APP:
        if not Path(exe).exists():
            continue
        try:
            subprocess.Popen(
                [exe, "--app=http://127.0.0.1:8777", "--window-size=1040,800"],
                creationflags=0x08000000,  # sin consola
            )
            return
        except OSError:
            continue
    webbrowser.open("http://127.0.0.1:8777")


_ICONO = None
_HILO = None
SELLO = CARPETA / "bandeja.txt"


def _latido() -> None:
    """Mantiene fresco bandeja.txt mientras el icono viva.

    El panel lo consulta antes de esconderse: si no hay icono, no se esconde
    (si no, te quedarias sin ventana y sin bandeja para volver).
    """
    import time

    while True:
        vivo = _HILO is not None and _HILO.is_alive()
        try:
            if vivo:
                SELLO.write_text(f"{os.getpid()}\n", encoding="utf-8")
            else:
                SELLO.unlink(missing_ok=True)
        except OSError:
            pass
        time.sleep(15)


def parar() -> None:
    """Saca el icono antes de cerrar: si no, Windows deja el fantasma pegado
    hasta que le pasas el mouse por encima."""
    global _ICONO
    if _ICONO is None:
        return
    try:
        _ICONO.stop()
    except Exception as error:  # noqa: BLE001
        log.warning("No pude sacar el icono: %s", error)
    _ICONO = None
    try:
        SELLO.unlink(missing_ok=True)
    except OSError:
        pass


def refrescar() -> bool:
    """Vuelve a leer el icono del disco (por ejemplo, el del servidor)."""
    if _ICONO is None:
        return False
    try:
        _ICONO.icon = _imagen()
        return True
    except Exception as error:  # noqa: BLE001
        log.warning("No pude refrescar el icono: %s", error)
        return False


def iniciar(cliente) -> bool:
    """Prende el icono. Si algo falla, el bot sigue andando igual."""
    global _ICONO
    try:
        import pystray
    except Exception as error:  # falta la libreria o no hay escritorio
        log.info("Sin icono en la bandeja: %s", error)
        return False

    def estado() -> str:
        if cliente.is_ready():
            servidores = len(cliente.guilds)
            return f"Bot Pudin v2 · conectado · {servidores} servidores"
        return "Bot Pudin v2 · arrancando"

    def accion(funcion):
        def envoltura(icono, item) -> None:
            try:
                funcion()
            except Exception as error:
                log.error("Fallo la accion de la bandeja: %s", error)
        return envoltura

    def en_el_bot(corrutina) -> None:
        asyncio.run_coroutine_threadsafe(corrotina, cliente.loop)

    async def reiniciar() -> None:
        log.info("Reinicio pedido desde el icono")
        import actualizar

        await cliente.close()
        actualizar.reiniciar()

    async def apagar() -> None:
        log.info("Apagado pedido desde el icono")
        try:
            (CARPETA / "detener.txt").write_text("apagado desde el icono", encoding="utf-8")
        except OSError as error:
            log.warning("No pude escribir detener.txt: %s", error)
        await cliente.close()

    menu = pystray.Menu(
        pystray.MenuItem(estado, accion(lambda: None), enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Abrir el panel", accion(_abrir_panel), default=True),
        pystray.MenuItem("Cerrar el panel", accion(_cerrar_panel)),
        pystray.MenuItem("Abrir el registro", accion(lambda: _abrir(REGISTRO))),
        pystray.MenuItem("Abrir la carpeta", accion(lambda: _abrir(CARPETA))),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Reiniciar el bot", accion(lambda: en_el_bot(reiniciar()))),
        pystray.MenuItem("Apagar el bot", accion(lambda: en_el_bot(apagar()))),
    )

    try:
        icono = _ICONO = pystray.Icon("pudin", _imagen(), "Bot Pudin v2", menu)
    except Exception as error:
        log.warning("No pude crear el icono: %s", error)
        return False

    global _HILO

    _HILO = threading.Thread(target=icono.run, name="bandeja", daemon=True)
    _HILO.start()
    threading.Thread(target=_latido, name="bandeja-latido", daemon=True).start()
    log.info("Icono en la bandeja del sistema listo")
    return True
