"""Junta los registros en registros.zip para mandarlos al soporte.

Lee los archivos como Python, que si puede leer un log que el bot tiene abierto
(Compress-Archive de PowerShell falla con "el proceso no puede obtener acceso").
"""

import zipfile
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
DESTINO = CARPETA / "registros.zip"
ARCHIVOS = (
    "bot.log",
    "supervisor.log",
    "bandeja-panel.log",
    "arranques.txt",
    "crasheo.txt",
    "panel.log",
    "diagnostico.txt",
    "version.txt",
)


def main() -> int:
    metidos = []
    fallados = []
    with zipfile.ZipFile(DESTINO, "w", zipfile.ZIP_DEFLATED) as paquete:
        for nombre in ARCHIVOS:
            ruta = CARPETA / nombre
            if not ruta.exists():
                continue
            try:
                paquete.write(ruta, nombre)
            except OSError:
                try:
                    paquete.writestr(nombre, ruta.read_bytes())
                except OSError:
                    fallados.append(nombre)
                    continue
            metidos.append(nombre)

    if not metidos:
        print("  Todavia no hay ningun registro para juntar.")
        DESTINO.unlink(missing_ok=True)
        return 1

    print(f"  Listo: {DESTINO}")
    print(f"  Archivos: {', '.join(metidos)}")
    moles = DESTINO.stat().st_size / 1024
    print(f"  Pesa {moles:.0f} KB")
    if fallados:
        print(f"  No pude leer: {', '.join(fallados)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
