"""El candado del bot: una sola copia por PC.

Se toma apenas arranca el proceso, ANTES de importar discord, para que un
reinicio no deje la ventana abierta donde el supervisor crea que no hay nadie
y lance otra copia.
"""

from __future__ import annotations

_candado = None


def tomar(puerto: int = 47777) -> bool:
    """Toma el candado. False si ya hay otra copia andando."""
    global _candado
    import socket
    import time

    for _ in range(5):
        try:
            _candado = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            _candado.bind(("127.0.0.1", puerto))
            _candado.listen(1)
            return True
        except OSError:
            if _candado is not None:
                _candado.close()
                _candado = None
            time.sleep(1)
    return False


def tiene() -> bool:
    """True si este proceso es el que tiene el candado."""
    return _candado is not None
