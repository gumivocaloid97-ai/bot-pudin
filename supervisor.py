"""Mantiene el bot andando: si se cae, lo vuelve a levantar solo."""

from __future__ import annotations

import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
BOT = BASE / "bot.py"
REGISTRO = BASE / "supervisor.log"

ESPERA = 15
ESPERA_REINICIO = 3
ESPERA_CASTIGO = 300
FALLOS_MAXIMOS = 5
PUERTO_BOT = 47777
PUERTO_CANDADO = 47778
VALE_REINICIO = 90
MIRAR_CADA = 3

_CANDADO = None


def anotar(texto: str) -> None:
    try:
        with REGISTRO.open("a", encoding="utf-8") as archivo:
            archivo.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {texto}\n")
    except OSError:
        pass


def ocupado(puerto: int) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.3)
            return s.connect_ex(("127.0.0.1", puerto)) == 0
    except OSError:
        return False


def unico() -> bool:
    """Un solo supervisor por PC: si ya hay otro, este se va."""
    global _CANDADO
    try:
        _CANDADO = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        _CANDADO.bind(("127.0.0.1", PUERTO_CANDADO))
        _CANDADO.listen(1)
        return True
    except OSError:
        if _CANDADO is not None:
            _CANDADO.close()
            _CANDADO = None
        return False


def reinicio_pedido() -> bool:
    """True si el bot pidio reiniciarse hace poco (y borra la nota)."""
    marca = BASE / "reinicio.txt"
    try:
        edad = time.time() - marca.stat().st_mtime
    except OSError:
        return False
    marca.unlink(missing_ok=True)
    return edad <= VALE_REINICIO


CODIGOS = {
    0: "salio solo",
    9: "ya hay otro bot andando (otra copia tiene el candado)",
    1: "error de Python (mira el final de bot.log)",
    2: "error de argumentos",
    -1: "lo mataron (Task Manager / Limpiar / otro programa)",
    3221225477: "CRASH de una libreria (acceso a memoria invalida)",
    3221225725: "CRASH por pila llena",
    3221225786: "lo cerraron con Ctrl+C",
    3221226505: "CRASH de una libreria (stack buffer overrun)",
}


def apagado_pedido() -> bool:
    return (BASE / "detener.txt").exists()


def esperar(segundos: float) -> None:
    """Espera mirando si pidieron apagar, para no dormirse de mas."""
    fin = time.time() + segundos
    while time.time() < fin:
        if apagado_pedido():
            return
        time.sleep(0.4)


def main() -> None:
    if not unico():
        anotar("ya hay un supervisor andando, este no arranca")
        return

    (BASE / "arrancando.txt").unlink(missing_ok=True)

    fallos = 0
    rotos = 0
    anotar("arranca el supervisor")
    while True:
        if apagado_pedido():
            anotar("apagado a pedido (la nota queda hasta que lo prendan)")
            return

        if ocupado(PUERTO_BOT):
            # Hay un bot andando que no es hijo mio (un reinicio con execv, o una
            # copia abierta a mano). Lo vigilo pero NO lanzo otro.
            time.sleep(MIRAR_CADA)
            continue

        inicio = time.time()
        proceso = subprocess.Popen([sys.executable, str(BOT)], cwd=str(BASE))
        anotar(f"lance el bot con pid {proceso.pid}")
        codigo = proceso.wait()
        segundos = int(time.time() - inicio)
        motivo = CODIGOS.get(codigo, "sin explicacion conocida")
        anotar(f"el bot termino con codigo {codigo} ({motivo}) despues de {segundos}s")

        if apagado_pedido():
            anotar("apagado a pedido (la nota queda hasta que lo prendan)")
            return

        if codigo == 9:
            # Otra copia tiene el candado: no tiene sentido lanzar mas, solo vigilar.
            anotar("ya hay otro bot andando: no lanzo mas, lo vigilo")
            fallos = 0
            while ocupado(PUERTO_BOT) and not apagado_pedido():
                time.sleep(MIRAR_CADA)
            # El bot que vuelve (execv cambia el PID) tarda unos segundos en
            # tomar el candado: sin esta espera lanzo una copia de mas, y dos
            # copias con el mismo token hacen que Discord cierre la sesion (4006).
            esperar(10)
            continue

        if reinicio_pedido():
            anotar("reinicio pedido: espero que vuelva y no lanzo otro")
            fallos = 0
            # El bot que vuelve (execv en Windows cambia el PID) tarda unos
            # segundos en tomar el candado; si no espero, lanzo una copia de mas.
            for _ in range(60):
                if apagado_pedido() or ocupado(PUERTO_BOT):
                    break
                time.sleep(1)
            continue

        if codigo == 1 and segundos < 5:
            rotos += 1
        else:
            rotos = 0
        if rotos >= 3:
            (BASE / "problema.txt").write_text(
                "El bot no arranca: se cierra solo a los pocos segundos.\n"
                "Abrí BotPudin.exe y apretá Diagnóstico.\n"
                "Suele ser una actualizacion a medias: apretá Buscar actualización\n"
                "o bajá el zip completo y pegalo encima.\n",
                encoding="utf-8",
            )
            anotar("el bot no arranca (3 intentos seguidos): dejo problema.txt y espero")
            rotos = 0
            esperar(ESPERA_CASTIGO)
            continue

        fallos = fallos + 1 if segundos < 60 else 0
        if fallos >= FALLOS_MAXIMOS:
            # No me rindo: el motivo suele ser pasajero (internet, Discord, token).
            # Bajo el ritmo para no llenar el disco de intentos y sigo probando.
            anotar(
                f"se cayo {FALLOS_MAXIMOS} veces seguidas; espero {ESPERA_CASTIGO}s "
                "y vuelvo a probar. Mira bot.log"
            )
            fallos = 0
            esperar(ESPERA_CASTIGO)
            continue
        esperar(ESPERA)


if __name__ == "__main__":
    main()
