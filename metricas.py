"""Cuanto esta comiendo el bot: CPU, memoria e hilos, sin dependencias.

En Windows se usa ctypes (GetProcessTimes / GetProcessMemoryInfo) y en Linux
se lee /proc. Si esta psutil instalado, se usa psutil que es mas comodo.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

_anterior: dict[str, float] = {"cuando": 0.0, "cpu": 0.0}


def _psutil_proceso():
    try:
        import psutil
    except ImportError:
        return None
    try:
        return psutil.Process(os.getpid())
    except Exception:  # noqa: BLE001
        return None


def _windows():
    """Devuelve (segundos de CPU, bytes de memoria) del proceso."""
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
    # sin argtypes, ctypes pasa el HANDLE como int de 32 bits y en x64 se corta
    nucleo.GetCurrentProcess.restype = wintypes.HANDLE
    nucleo.GetProcessTimes.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
    ]
    nucleo.GetProcessTimes.restype = wintypes.BOOL
    proceso = nucleo.GetCurrentProcess()

    creacion = wintypes.FILETIME()
    salida = wintypes.FILETIME()
    kernel = wintypes.FILETIME()
    usuario = wintypes.FILETIME()
    if not nucleo.GetProcessTimes(
        proceso,
        ctypes.byref(creacion),
        ctypes.byref(salida),
        ctypes.byref(kernel),
        ctypes.byref(usuario),
    ):
        return 0.0, 0
    a_entero = lambda tiempo: (tiempo.dwHighDateTime << 32) | tiempo.dwLowDateTime  # noqa: E731
    cpu = (a_entero(kernel) + a_entero(usuario)) / 10_000_000

    contadores = CONTADORES()
    contadores.cb = ctypes.sizeof(contadores)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(CONTADORES),
        wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    if psapi.GetProcessMemoryInfo(proceso, ctypes.byref(contadores), contadores.cb):
        return cpu, int(contadores.WorkingSetSize)
    return cpu, 0


def _linux():
    """Devuelve (segundos de CPU, bytes de memoria) del proceso."""
    cpu = 0.0
    try:
        campos = Path("/proc/self/stat").read_text().split()
        cpu = (int(campos[13]) + int(campos[14])) / os.sysconf("SC_CLK_TCK")
    except (OSError, IndexError, ValueError):
        pass
    memoria = 0
    try:
        for linea in Path("/proc/self/status").read_text().splitlines():
            if linea.startswith("VmRSS:"):
                memoria = int(linea.split()[1]) * 1024
                break
    except (OSError, IndexError, ValueError):
        pass
    return cpu, memoria


def _crudo() -> tuple[float, int]:
    if sys.platform == "win32":
        try:
            return _windows()
        except Exception:  # noqa: BLE001
            return 0.0, 0
    return _linux()


def uso() -> dict:
    """Foto del proceso: CPU en %, memoria en MB e hilos."""
    proceso = _psutil_proceso()
    if proceso is not None:
        try:
            memoria = proceso.memory_info().rss
            cpu = proceso.cpu_percent(interval=None) / 100.0
            hilos = proceso.num_threads()
            return {
                "cpu": round(max(0.0, cpu) * 100, 1),
                "ram_mb": round(memoria / 1024 / 1024, 1),
                "hilos": hilos,
            }
        except Exception:  # noqa: BLE001
            pass

    cpu_segundos, memoria = _crudo()
    ahora = time.monotonic()
    cpu_pct = 0.0
    if _anterior["cuando"] and ahora > _anterior["cuando"]:
        cpu_pct = (cpu_segundos - _anterior["cpu"]) / (ahora - _anterior["cuando"]) * 100
    _anterior["cuando"] = ahora
    _anterior["cpu"] = cpu_segundos
    return {
        "cpu": round(max(0.0, min(cpu_pct, 100.0 * (os.cpu_count() or 1))), 1),
        "ram_mb": round(memoria / 1024 / 1024, 1),
        "hilos": threading.active_count(),
    }


def resumen() -> str:
    datos = uso()
    return f"CPU {datos['cpu']}% · RAM {datos['ram_mb']} MB · {datos['hilos']} hilos"
