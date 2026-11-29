"""Interruptores que se manejan desde el panel y los lee el bot.

- Modo mantenimiento: el bot queda conectado pero no atiende comandos.
- Comandos apagados: cada uno se puede prender/apagar desde el panel.

Todo se guarda en archivos de texto para que sobreviva a un reinicio.
"""

from __future__ import annotations

from pathlib import Path

CARPETA = Path(__file__).resolve().parent
ARCHIVO_MANTENIMIENTO = CARPETA / "mantenimiento.txt"
ARCHIVO_APAGADOS = CARPETA / "comandos-apagados.txt"


def en_mantenimiento() -> bool:
    return ARCHIVO_MANTENIMIENTO.exists()


def fijar_mantenimiento(encendido: bool) -> bool:
    try:
        if encendido:
            ARCHIVO_MANTENIMIENTO.write_text("mantenimiento\n", encoding="utf-8")
        else:
            ARCHIVO_MANTENIMIENTO.unlink(missing_ok=True)
    except OSError:
        pass
    return en_mantenimiento()


def comandos_apagados() -> set[str]:
    try:
        texto = ARCHIVO_APAGADOS.read_text(encoding="utf-8")
    except OSError:
        return set()
    return {
        linea.strip().lower()
        for linea in texto.splitlines()
        if linea.strip() and not linea.startswith("#")
    }


def comando_apagado(nombre: str) -> bool:
    return (nombre or "").lower() in comandos_apagados()


def alternar_comando(nombre: str) -> bool:
    """Prende o apaga un comando. Devuelve True si quedo prendido."""
    nombre = (nombre or "").lower().strip()
    apagados = comandos_apagados()
    if nombre in apagados:
        apagados.discard(nombre)
        prendido = True
    else:
        apagados.add(nombre)
        prendido = False
    try:
        ARCHIVO_APAGADOS.write_text(
            "# comandos apagados desde el panel (uno por linea)\n"
            + "\n".join(sorted(apagados))
            + ("\n" if apagados else ""),
            encoding="utf-8",
        )
    except OSError:
        pass
    return prendido
