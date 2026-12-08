"""Que proceso esta comiendo la maquina, para verlo desde el panel.

Sin dependencias: en Windows se usa ctypes (EnumProcesses / GetProcessTimes) y
en Linux se lee /proc. Si esta psutil instalado, se usa psutil.

El % de CPU sale de comparar dos fotos separadas por un instante. Eso da el uso
de ahora y no el acumulado desde que arranco el proceso, que es lo que muestra
la columna CPU del Administrador de tareas y confunde a cualquiera.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

NUCLEOS = os.cpu_count() or 1


def _psutil_foto():
    """{pid: (segundos de cpu, bytes, nombre)} o None si no hay psutil."""
    try:
        import psutil
    except ImportError:
        return None
    try:
        foto = {}
        for proceso in psutil.process_iter(["pid", "name", "cpu_times", "memory_info"]):
            try:
                info = proceso.info
                tiempos = info.get("cpu_times")
                memoria = info.get("memory_info")
                if tiempos is None or memoria is None:
                    continue
                foto[info["pid"]] = (
                    tiempos.user + tiempos.system,
                    memoria.rss,
                    info.get("name") or "?",
                )
            except Exception:  # noqa: BLE001
                continue
        return foto
    except Exception:  # noqa: BLE001
        return None


def _linux_foto():
    foto = {}
    try:
        ticks = os.sysconf("SC_CLK_TCK") or 100
    except (ValueError, OSError):
        ticks = 100
    for entrada in Path("/proc").iterdir():
        if not entrada.name.isdigit():
            continue
        try:
            datos = (entrada / "stat").read_text(encoding="utf-8", errors="replace")
            nombre = datos[datos.index("(") + 1 : datos.rindex(")")]
            campos = datos[datos.rindex(")") + 2 :].split()
            segundos = (int(campos[11]) + int(campos[12])) / ticks
            memoria = 0
            for linea in (entrada / "status").read_text(
                encoding="utf-8", errors="replace"
            ).splitlines():
                if linea.startswith("VmRSS:"):
                    memoria = int(linea.split()[1]) * 1024
                    break
            foto[int(entrada.name)] = (segundos, memoria, nombre)
        except (OSError, ValueError, IndexError):
            continue
    return foto


def _windows_foto():
    import ctypes
    from ctypes import wintypes

    class CONTADORES(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    nucleo = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)

    # sin argtypes ctypes manda el HANDLE como int de 32 bits y en x64 se corta
    nucleo.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    nucleo.OpenProcess.restype = wintypes.HANDLE
    nucleo.CloseHandle.argtypes = [wintypes.HANDLE]
    nucleo.CloseHandle.restype = wintypes.BOOL
    nucleo.GetProcessTimes.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
    ]
    nucleo.GetProcessTimes.restype = wintypes.BOOL
    nucleo.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    nucleo.QueryFullProcessImageNameW.restype = wintypes.BOOL
    psapi.EnumProcesses.argtypes = [
        ctypes.POINTER(wintypes.DWORD),
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    psapi.EnumProcesses.restype = wintypes.BOOL
    psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(CONTADORES),
        wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL

    ACCESO = 0x1000  # PROCESS_QUERY_LIMITED_INFORMATION
    arreglo = (wintypes.DWORD * 4096)()
    usados = wintypes.DWORD()
    if not psapi.EnumProcesses(arreglo, ctypes.sizeof(arreglo), ctypes.byref(usados)):
        return {}
    cantidad = usados.value // ctypes.sizeof(wintypes.DWORD)

    foto = {}
    for indice in range(cantidad):
        pid = arreglo[indice]
        if not pid:
            continue
        manija = nucleo.OpenProcess(ACCESO, False, pid)
        if not manija:
            continue  # procesos del sistema o ya cerrados
        try:
            creacion, salida = wintypes.FILETIME(), wintypes.FILETIME()
            nucleo_t, usuario_t = wintypes.FILETIME(), wintypes.FILETIME()
            if not nucleo.GetProcessTimes(
                manija,
                ctypes.byref(creacion),
                ctypes.byref(salida),
                ctypes.byref(nucleo_t),
                ctypes.byref(usuario_t),
            ):
                continue
            segundos = (
                ((nucleo_t.dwHighDateTime << 32) | nucleo_t.dwLowDateTime)
                + ((usuario_t.dwHighDateTime << 32) | usuario_t.dwLowDateTime)
            ) / 10_000_000

            memoria = 0
            contadores = CONTADORES()
            contadores.cb = ctypes.sizeof(CONTADORES)
            if psapi.GetProcessMemoryInfo(manija, ctypes.byref(contadores), contadores.cb):
                memoria = contadores.WorkingSetSize

            buffer = ctypes.create_unicode_buffer(300)
            largo = wintypes.DWORD(300)
            nombre = "?"
            if nucleo.QueryFullProcessImageNameW(manija, 0, buffer, ctypes.byref(largo)):
                nombre = os.path.basename(buffer.value) or "?"

            foto[int(pid)] = (segundos, memoria, nombre)
        finally:
            nucleo.CloseHandle(manija)
    return foto


def _foto():
    if sys.platform == "win32":
        foto = _psutil_foto()
        return foto if foto is not None else _windows_foto()
    if sys.platform.startswith("linux"):
        foto = _psutil_foto()
        return foto if foto is not None else _linux_foto()
    return _psutil_foto() or {}


def top(cantidad: int = 8, espera: float = 0.4) -> list[dict]:
    """Los procesos que mas CPU estan usando ahora.

    Devuelve [{pid, nombre, cpu, ram_mb}] de mayor a menor. El cpu va de 0 a 100
    sobre el total de la maquina, igual que el Administrador de tareas: con 4
    nucleos, uno comiendo un nucleo entero marca 25.
    """
    arranque = time.perf_counter()
    primera = _foto()
    time.sleep(max(0.05, espera))
    segunda = _foto()
    transcurrido = time.perf_counter() - arranque
    if not primera or not segunda or transcurrido <= 0:
        return []

    filas = []
    for pid, (segundos, memoria, nombre) in segunda.items():
        antes = primera.get(pid)
        if antes is None:
            continue
        usado = (segundos - antes[0]) / transcurrido / NUCLEOS * 100
        filas.append(
            {
                "pid": pid,
                "nombre": nombre,
                "cpu": round(max(0.0, usado), 1),
                "ram_mb": round(memoria / 1024 / 1024, 1),
            }
        )
    filas.sort(key=lambda fila: (fila["cpu"], fila["ram_mb"]), reverse=True)
    return filas[:cantidad]
