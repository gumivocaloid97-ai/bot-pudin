"""Ventana del bot. Al minimizar se esconde y queda el icono en la bandeja."""

from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import queue
import socket
import subprocess
import sys
import threading
import webbrowser
import time
import tkinter as tk
from tkinter import messagebox
import urllib.error
import urllib.request
from pathlib import Path

log = logging.getLogger("pudin")


BOT_PUDIN_ID = 1575717933043286088

# Ver canales, leer historial, enviar mensajes, conectar y hablar.
PERMISOS_INVITACION = 3174336


def url_invitacion(client_id: str) -> str:
    return (
        f"https://discord.com/oauth2/authorize?client_id={client_id}"
        f"&scope=bot+applications.commands&permissions={PERMISOS_INVITACION}"
    )


def id_de_token(token: str) -> str | None:
    """El primer tramo del token es el ID de la aplicacion, en base64."""
    import base64

    parte = token.split(".")[0].strip()
    if not parte:
        return None
    try:
        relleno = "=" * (-len(parte) % 4)
        texto = base64.urlsafe_b64decode(parte + relleno).decode("utf-8")
    except Exception:  # noqa: BLE001
        return None
    return texto if texto.isdigit() else None


def version_en_disco() -> str:
    """La version que quedo en la carpeta (el bot la escribe al actualizar)."""
    try:
        return (CARPETA / "version.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""

CARPETA = Path(__file__).resolve().parent
ICONO = CARPETA / "icono.png"
ICONO_SERVIDOR = CARPETA / "icono-servidor.png"
AJUSTES_VENTANA = CARPETA / "ventana.txt"


def icono() -> Path:
    """La imagen del servidor si el bot ya la bajo; si no, la de fabrica."""
    return ICONO_SERVIDOR if ICONO_SERVIDOR.exists() else ICONO


AJUSTES = (
    ("ocultar_inicio", "Ocultar las ventanas principales al inicio", False),
    ("minimizar_bandeja", "Minimizar a la bandeja del sistema", True),
    ("cerrar_bandeja", "Cerrar a la bandeja del sistema", True),
)


def leer_ajustes() -> dict:
    """Las casillas tal como quedaron la ultima vez."""
    valores = {nombre: si for nombre, _, si in AJUSTES}
    try:
        for linea in AJUSTES_VENTANA.read_text(encoding="utf-8").splitlines():
            if "=" not in linea:
                continue
            nombre, valor = linea.split("=", 1)
            nombre = nombre.strip().lower()
            if nombre in valores:
                valores[nombre] = valor.strip().lower() not in ("0", "no", "false")
    except OSError:
        pass
    return valores


def guardar_ajuste(nombre: str, valor: bool) -> None:
    valores = leer_ajustes()
    valores[nombre] = valor
    try:
        AJUSTES_VENTANA.write_text(
            "".join(f"{clave}={1 if si else 0}\n" for clave, si in valores.items()),
            encoding="utf-8",
        )
    except OSError:
        pass
PUERTO_BOT = 8777
PUERTO_VENTANA = 8778
PUERTO_REGISTROS = 8788
API = f"http://127.0.0.1:{PUERTO_BOT}"

FONDO = "#101216"
PANEL = "#181b21"
PANEL2 = "#1f232b"
BORDE = "#2a2f39"
TEXTO = "#e8eaee"
TENUE = "#8b93a1"
CARAMELO = "#f6c48a"
VERDE = "#3ecf8e"
AMARILLO = "#f5a623"
ROJO = "#e5484d"

FUENTE = "Segoe UI"


def pedir(ruta: str, metodo: str = "GET", espera: float = 1.5) -> dict:
    pedido = urllib.request.Request(API + ruta, method=metodo)
    with urllib.request.urlopen(pedido, timeout=espera) as respuesta:
        return json.loads(respuesta.read().decode("utf-8"))


def _mensaje_de_error(error: urllib.error.HTTPError) -> str:
    """El panel contesta con {"mensaje": ...} cuando algo no sale."""
    try:
        return str(json.loads(error.read().decode("utf-8")).get("mensaje") or "")
    except (ValueError, OSError):
        return ""


def _pedir_con_cuerpo(ruta: str, cuerpo: dict, espera: float = 6.0) -> dict:
    """POST con JSON, para las ordenes del panel que llevan datos."""
    datos = json.dumps(cuerpo).encode("utf-8")
    pedido = urllib.request.Request(
        API + ruta, data=datos, method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(pedido, timeout=espera) as respuesta:
        return json.loads(respuesta.read().decode("utf-8"))


def humano(segundos: int) -> str:
    if segundos < 60:
        return f"{segundos}s"
    if segundos < 3600:
        return f"{segundos // 60}m {segundos % 60}s"
    if segundos < 86400:
        return f"{segundos // 3600}h {segundos % 3600 // 60}m"
    return f"{segundos // 86400}d {segundos % 86400 // 3600}h"


def avisar_ventana(orden: str) -> bool:
    """True si ya habia una ventana abierta y entendio la orden."""
    try:
        with socket.create_connection(("127.0.0.1", PUERTO_VENTANA), timeout=0.5) as caño:
            caño.sendall(orden.encode("utf-8"))
        return True
    except OSError:
        return False


class Ventana:
    def __init__(self, raiz: tk.Tk) -> None:
        self.raiz = raiz
        self.icono_bandeja = None
        self._hilo_bandeja = None
        self.version_arranque = version_en_disco()
        self._reiniciando = False
        self._intentos_reinicio = 0
        self._versiones_distintas = 0
        self.ordenes: queue.Queue[str] = queue.Queue()
        self.chips: list[tk.Label] = []
        self.encendido = time.time()
        self.arrancando = os.environ.get("PUDIN_ARRANCANDO") == "1"
        self._estados: queue.Queue = queue.Queue()
        self._registros: queue.Queue = queue.Queue()
        self._avisos: queue.Queue = queue.Queue()
        self._consultando = False
        self._leyendo = False
        self._caido_avisado = False
        self._estaba_conectado = False
        self.dibujar()
        self.escuchar()
        if not self.viva():
            return
        self.refrescar()
        self.leer_registro()

    def viva(self) -> bool:
        try:
            return bool(self.raiz.winfo_exists())
        except tk.TclError:
            return False

    # ---------- dibujo ----------

    def dibujar(self) -> None:
        raiz = self.raiz
        raiz.title("Bot Pudin v2")
        raiz.geometry("1060x780")
        raiz.minsize(900, 600)
        raiz.configure(bg=FONDO)
        if icono().exists():
            try:
                raiz.iconphoto(True, tk.PhotoImage(file=str(icono())))
            except tk.TclError:
                pass

        raiz.bind("<Unmap>", self.al_minimizar)
        raiz.protocol("WM_DELETE_WINDOW", self.esconder)

        envuelto = tk.Frame(raiz, bg=FONDO, padx=22, pady=18)
        envuelto.pack(fill="both", expand=True)

        cabecera = tk.Frame(envuelto, bg=FONDO)
        cabecera.pack(fill="x", pady=(0, 16))

        if icono().exists():
            try:
                from tkinter import PhotoImage

                self.logo = PhotoImage(file=str(icono()))
                self.logo = self.logo.subsample(max(1, self.logo.width() // 44))
                tk.Label(cabecera, image=self.logo, bg=FONDO).pack(side="left", padx=(0, 4))
            except tk.TclError:
                tk.Label(cabecera, text="🍮", font=(FUENTE, 22), bg=FONDO, fg=CARAMELO).pack(side="left")
        else:
            tk.Label(cabecera, text="🍮", font=(FUENTE, 22), bg=FONDO, fg=CARAMELO).pack(side="left")
        titulos = tk.Frame(cabecera, bg=FONDO, padx=12)
        titulos.pack(side="left")
        tk.Label(titulos, text="Bot Pudin v2", font=(FUENTE, 16, "bold"), bg=FONDO, fg=TEXTO).pack(anchor="w")
        self.subtitulo = tk.Label(titulos, text="panel de control", font=(FUENTE, 9), bg=FONDO, fg=TENUE)
        self.subtitulo.pack(anchor="w")

        self.estado = tk.Label(
            cabecera, text="  Conectando…  ", font=(FUENTE, 10, "bold"),
            bg=PANEL2, fg=TENUE, padx=10, pady=5,
        )
        self.estado.pack(side="right")
        self.version = tk.Label(cabecera, text="v—", font=(FUENTE, 9), bg=PANEL, fg=TENUE, padx=10, pady=5)
        self.version.pack(side="right", padx=8)

        tarjetas = tk.Frame(envuelto, bg=FONDO)
        tarjetas.pack(fill="x")
        self.valores: dict[str, tk.Label] = {}
        self.detalles: dict[str, tk.Label] = {}
        for columna, (clave, rotulo) in enumerate(
            (
                ("servidores", "SERVIDORES"),
                ("miembros", "MIEMBROS"),
                ("comandos", "COMANDOS"),
                ("encendido", "EN LÍNEA"),
                ("ping", "LATENCIA"),
                ("cpu", "CPU"),
                ("ram", "RAM"),
            )
        ):
            tarjetas.columnconfigure(columna, weight=1, uniform="tarjeta")
            caja = tk.Frame(tarjetas, bg=PANEL, highlightbackground=BORDE, highlightthickness=1)
            caja.grid(row=0, column=columna, sticky="nsew", padx=(0 if columna == 0 else 5, 0))
            tk.Label(caja, text=rotulo, font=(FUENTE, 7, "bold"), bg=PANEL, fg=TENUE).pack(
                anchor="w", padx=14, pady=(11, 0)
            )
            valor = tk.Label(caja, text="—", font=(FUENTE, 17, "bold"), bg=PANEL, fg=TEXTO)
            self.valores[clave] = valor
            if clave == "ping":
                valor.pack(anchor="w", padx=14)
                lineas = []
                for _ in range(2):
                    linea = tk.Label(caja, text="", font=(FUENTE, 7), bg=PANEL, fg=TENUE)
                    linea.pack(anchor="w", padx=14)
                    lineas.append(linea)
                lineas[1].pack_configure(pady=(0, 10))
                self.detalles[clave] = lineas
            else:
                valor.pack(anchor="w", padx=14, pady=(0, 11))

        self.servidores = tk.Frame(envuelto, bg=FONDO)
        self.servidores.pack(fill="x", pady=(12, 0))

        botones = tk.Frame(envuelto, bg=FONDO)
        botones.pack(fill="x", pady=(12, 14))
        self.boton_arrancar = self.boton(botones, "Arrancar el bot", self.arrancar, principal=True)
        self.boton_arrancar.configure(disabledforeground="#5c6470")
        self.boton_reiniciar = self.boton(
            botones, "Reiniciar", lambda: self.accion("reiniciar", "Reiniciando el bot…"), principal=True)
        self.boton_actualizar = self.boton(
            botones, "Buscar actualización", lambda: self.accion("actualizar", "Buscando versión nueva…"))
        self.boton_carpeta = self.boton(botones, "Carpeta", lambda: self.accion("carpeta", "Abrí la carpeta."))
        self.boton_registros = self.boton(botones, "Registros", self.ver_registros)
        self.boton_apagar = self.boton(botones, "Apagar", self.apagar, peligro=True)
        self.prender(self.boton_arrancar, False)
        self.prender(self.boton_reiniciar, False)
        self.prender(self.boton_actualizar, False)
        self.prender(self.boton_apagar, False)

        herramientas = tk.Frame(envuelto, bg=FONDO)
        herramientas.pack(fill="x", pady=(0, 14))
        self.boton_diagnostico = self.boton(herramientas, "Diagnóstico", self.correr_diagnostico)
        self.boton_limpiar = self.boton(herramientas, "Limpiar copias", self.correr_limpiar)
        self.boton_empaquetar = self.boton(herramientas, "Empaquetar registros", self.correr_empaquetar)
        self.boton_inicio = self.boton(herramientas, "Inicio automático", self.alternar_inicio)
        self.actualizar_boton_inicio()

        gestos = tk.Frame(envuelto, bg=FONDO)
        gestos.pack(fill="x", pady=(0, 14))
        self.boton_mantenimiento = self.boton(gestos, "Mantenimiento", self.alternar_mantenimiento)
        self.boton_recargar = self.boton(gestos, "Recargar comandos", self.recargar_comandos)
        self.boton_invitacion = self.boton(gestos, "Copiar invitación", self.copiar_invitacion)
        self.boton_movil = self.boton(gestos, "Panel en el móvil", self.alternar_movil)
        self.boton_permisos = self.boton(gestos, "Permisos", self.abrir_permisos)
        self.boton_tokens = self.boton(gestos, "Tokens", self.abrir_tokens)
        self.boton_procesos = self.boton(gestos, "Qué come la CPU", self.abrir_procesos)

        caja_opciones = tk.Frame(envuelto, bg=PANEL, highlightbackground=BORDE, highlightthickness=1)
        caja_opciones.pack(fill="x", pady=(0, 14))
        guardados = leer_ajustes()
        self.casillas = {}
        for nombre, texto, si in AJUSTES:
            variable = tk.BooleanVar(value=guardados[nombre])
            self.casillas[nombre] = variable
            tk.Checkbutton(
                caja_opciones, text=texto, variable=variable,
                command=lambda n=nombre: self.guardar_ajuste(n),
                font=(FUENTE, 8), bg=PANEL, fg=TEXTO, selectcolor=PANEL2,
                activebackground=PANEL, activeforeground=TEXTO, bd=0,
                highlightthickness=0, cursor="hand2", anchor="w", padx=12, pady=3,
            ).pack(fill="x")

        caja_registro = tk.Frame(envuelto, bg=PANEL, highlightbackground=BORDE, highlightthickness=1)
        caja_registro.pack(fill="both", expand=True)
        barra = tk.Frame(caja_registro, bg=PANEL, pady=8, padx=14)
        barra.pack(fill="x")
        tk.Label(barra, text="REGISTRO EN VIVO", font=(FUENTE, 7, "bold"), bg=PANEL, fg=TENUE).pack(side="left")
        self.cuenta = tk.Label(barra, text="—", font=(FUENTE, 8), bg=PANEL, fg=TENUE)
        self.cuenta.pack(side="right")

        self.texto = tk.Text(
            caja_registro, bg="#0c0e11", fg="#a9b2c0", font=("Consolas", 9),
            bd=0, highlightthickness=0, padx=14, pady=10, wrap="word", height=10,
        )
        self.texto.pack(fill="both", expand=True)
        self.texto.tag_configure("aviso", foreground=AMARILLO)
        self.texto.tag_configure("error", foreground="#ff8b8e")
        self.texto.tag_configure("hora", foreground="#5c6470")
        self.texto.configure(state="disabled")

        self.nota = tk.Label(envuelto, text="Se actualiza solo cada 2 segundos.", font=(FUENTE, 8),
                             bg=FONDO, fg=TENUE)
        self.nota.pack(anchor="w", pady=(8, 0))

    def boton(self, padre: tk.Frame, texto: str, accion, principal: bool = False,
              peligro: bool = False) -> tk.Button:
        if peligro:
            fondo, activo, color = "#2a1c1e", "#362325", "#ffb3b5"
        elif principal:
            fondo, activo, color = "#33261c", "#3b2b1f", CARAMELO
        else:
            fondo, activo, color = PANEL2, "#262b34", TEXTO
        boton = tk.Button(
            padre, text=texto, command=accion, font=(FUENTE, 9, "bold"),
            bg=fondo, fg=color, activebackground=activo, activeforeground=color,
            bd=0, highlightthickness=0, padx=14, pady=7, cursor="hand2", relief="flat",
        )
        boton.pack(side="left", padx=(0, 8))
        return boton

    # ---------- que come la cpu ----------

    def abrir_procesos(self) -> None:
        """Ventana con los procesos que mas CPU estan usando ahora.

        Sirve para saber de una si el que traba la musica es ffmpeg (el filtro
        de audio), el propio bot, o algo ajeno como el antivirus.
        """
        abierta = getattr(self, "_ventana_procesos", None)
        if abierta is not None:
            try:
                if abierta.winfo_exists():
                    abierta.lift()
                    abierta.focus_force()
                    return
            except tk.TclError:
                pass

        ventana = tk.Toplevel(self.raiz)
        self._ventana_procesos = ventana
        self._vivo_procesos = True
        ventana.title("Qué come la CPU · Bot Pudin")
        ventana.geometry("660x470")
        ventana.minsize(560, 380)
        ventana.configure(bg=FONDO)
        ventana.transient(self.raiz)

        tk.Label(
            ventana, text="Qué está comiendo la CPU", font=(FUENTE, 14, "bold"),
            bg=FONDO, fg=TEXTO, anchor="w",
        ).pack(fill="x", padx=18, pady=(16, 2))
        tk.Label(
            ventana,
            text="Se actualiza solo cada 3 segundos. Si ves ffmpeg arriba mientras suena "
                 "música, es el filtro de audio. Si ves el bot, es la IA o las descargas.",
            font=(FUENTE, 9), bg=FONDO, fg=TENUE, anchor="w", justify="left", wraplength=620,
        ).pack(fill="x", padx=18, pady=(0, 6))

        self._resumen_procesos = tk.Label(
            ventana, text="Midiendo…", font=(FUENTE, 9, "bold"), bg=FONDO, fg=TENUE, anchor="w",
        )
        self._resumen_procesos.pack(fill="x", padx=18, pady=(0, 10))

        marco = tk.Frame(ventana, bg=PANEL, highlightbackground=BORDE, highlightthickness=1)
        marco.pack(fill="both", expand=True, padx=18, pady=(0, 16))
        interior = tk.Frame(marco, bg=PANEL)
        interior.pack(fill="both", expand=True, padx=10, pady=8)

        encabezado = tk.Frame(interior, bg=PANEL)
        encabezado.pack(fill="x", pady=(0, 4))
        encabezado.columnconfigure(0, weight=1)
        for texto, columna, ancho, pegado in (
            ("PROCESO", 0, 0, "w"), ("CPU", 1, 8, "e"), ("RAM", 2, 10, "e")
        ):
            tk.Label(
                encabezado, text=texto, font=(FUENTE, 7, "bold"), bg=PANEL, fg=TENUE,
                anchor=pegado, width=ancho,
            ).grid(row=0, column=columna, sticky="ew")

        filas_ui = []
        for _ in range(10):
            fila = tk.Frame(interior, bg=PANEL)
            fila.pack(fill="x", pady=1)
            fila.columnconfigure(0, weight=1)
            nombre = tk.Label(fila, text="", font=("Consolas", 9), bg=PANEL, fg=TEXTO, anchor="w")
            nombre.grid(row=0, column=0, sticky="ew")
            cpu = tk.Label(fila, text="", font=(FUENTE, 9, "bold"), bg=PANEL, fg=TEXTO, width=8, anchor="e")
            cpu.grid(row=0, column=1, sticky="e")
            ram = tk.Label(fila, text="", font=(FUENTE, 9), bg=PANEL, fg=TENUE, width=10, anchor="e")
            ram.grid(row=0, column=2, sticky="e")
            filas_ui.append((nombre, cpu, ram))

        def pintar(datos: dict) -> None:
            if not self._vivo_procesos:
                return
            lista = datos.get("procesos") or []
            nucleos = datos.get("nucleos") or 1
            total = datos.get("total")
            if total is None:
                self._resumen_procesos.configure(text="Sin datos todavía.", fg=TENUE)
            else:
                color = ROJO if total >= 80 else (AMARILLO if total >= 50 else VERDE)
                self._resumen_procesos.configure(
                    text=f"Máquina al {total:.0f}% · {nucleos} núcleos", fg=color
                )
            for indice, (etiqueta, cpu, ram) in enumerate(filas_ui):
                if indice >= len(lista):
                    etiqueta.configure(text="")
                    cpu.configure(text="")
                    ram.configure(text="")
                    continue
                fila = lista[indice]
                etiqueta.configure(text=f"{fila['nombre']}  ({fila['pid']})")
                valor = round(fila["cpu"])
                cpu.configure(
                    text=f"{valor}%",
                    fg=ROJO if valor >= 60 else (AMARILLO if valor >= 25 else VERDE),
                )
                ram.configure(text=f"{fila['ram_mb']:.0f} MB")

        # Tkinter no se puede tocar desde otro hilo: el que mide deja el
        # resultado en la cola y el hilo principal lo pinta.
        cola: queue.Queue[dict] = queue.Queue()

        def traer() -> None:
            try:
                cola.put(pedir("/api/procesos", espera=8.0))
            except (urllib.error.URLError, OSError, ValueError):
                cola.put({})

        def drenar() -> None:
            try:
                while True:
                    pintar(cola.get_nowait())
            except queue.Empty:
                pass
            if self._vivo_procesos:
                try:
                    ventana.after(400, drenar)
                except tk.TclError:
                    pass

        def ciclo() -> None:
            if not self._vivo_procesos:
                return
            threading.Thread(target=traer, daemon=True).start()
            try:
                ventana.after(3000, ciclo)
            except tk.TclError:
                pass

        def cerrar() -> None:
            self._vivo_procesos = False
            ventana.destroy()

        ventana.protocol("WM_DELETE_WINDOW", cerrar)
        ciclo()
        drenar()

    # ---------- permisos ----------

    def abrir_tokens(self) -> None:
        """Pega aca los tokens y quedan guardados en la carpeta del bot."""
        abierta = getattr(self, "_ventana_tokens", None)
        if abierta is not None:
            try:
                if abierta.winfo_exists():
                    abierta.lift()
                    abierta.focus_force()
                    return
            except tk.TclError:
                pass

        carpeta = Path(__file__).resolve().parent
        ventana = tk.Toplevel(self.raiz)
        self._ventana_tokens = ventana
        ventana.title("Tokens · Bot Pudin")
        ventana.geometry("660x450")
        ventana.minsize(560, 400)
        ventana.configure(bg=FONDO)
        ventana.transient(self.raiz)

        tk.Label(
            ventana, text="Tokens de los bots", font=(FUENTE, 14, "bold"),
            bg=FONDO, fg=TEXTO, anchor="w",
        ).pack(fill="x", padx=18, pady=(16, 2))
        tk.Label(
            ventana,
            text="Se guardan en la carpeta del bot como token.txt y token_trivia.txt. "
                 "Nunca los compartas: con un token cualquiera maneja el bot.",
            font=(FUENTE, 9), bg=FONDO, fg=TENUE, anchor="w",
            justify="left", wraplength=600,
        ).pack(fill="x", padx=18, pady=(0, 14))

        def campo(titulo: str, archivo: str, ayuda: str):
            tk.Label(
                ventana, text=titulo, font=(FUENTE, 10, "bold"),
                bg=FONDO, fg=TEXTO, anchor="w",
            ).pack(fill="x", padx=18)
            tk.Label(
                ventana, text=ayuda, font=(FUENTE, 8), bg=FONDO, fg=TENUE,
                anchor="w", justify="left", wraplength=600,
            ).pack(fill="x", padx=18, pady=(0, 4))
            fila = tk.Frame(ventana, bg=FONDO)
            fila.pack(fill="x", padx=18, pady=(0, 14))
            variable = tk.StringVar()
            ruta = carpeta / archivo
            if ruta.exists():
                try:
                    variable.set(ruta.read_text(encoding="utf-8").strip())
                except OSError:
                    pass
            entrada = tk.Entry(
                fila, textvariable=variable, font=(FUENTE, 9), bg=PANEL2, fg=TEXTO,
                insertbackground=TEXTO, bd=0, highlightthickness=1,
                highlightbackground=BORDE, show="•",
            )
            entrada.pack(side="left", fill="x", expand=True, ipady=5)

            def alternar():
                entrada.configure(show="" if entrada.cget("show") else "•")

            tk.Button(
                fila, text="Ver", command=alternar, font=(FUENTE, 9),
                bg=PANEL2, fg=TEXTO, bd=0, padx=10, activebackground=BORDE,
            ).pack(side="left", padx=(6, 0))

            def invitar() -> None:
                ident = id_de_token(variable.get())
                if not ident:
                    messagebox.showwarning(
                        "Invitacion", "Primero pega un token valido en este campo."
                    )
                    return
                enlace = url_invitacion(ident)
                self.raiz.clipboard_clear()
                self.raiz.clipboard_append(enlace)
                try:
                    import webbrowser

                    webbrowser.open(enlace)
                except Exception:  # noqa: BLE001
                    pass
                messagebox.showinfo(
                    "Invitacion",
                    "Link copiado y abierto en el navegador. Elegi el servidor "
                    "Comunidad Oficial de los Pudines y autoriza.",
                )

            tk.Button(
                fila, text="Invitar", command=invitar, font=(FUENTE, 9),
                bg=PANEL2, fg=TEXTO, bd=0, padx=10, activebackground=BORDE,
            ).pack(side="left", padx=(6, 0))

            pista = tk.Label(
                ventana, text="", font=(FUENTE, 8), bg=FONDO, fg=TENUE, anchor="w",
            )
            pista.pack(fill="x", padx=18, pady=(0, 10))

            def mirar(*_ignorado):
                ident = id_de_token(variable.get())
                if not ident:
                    pista.configure(text="", fg=TENUE)
                elif ident == str(BOT_PUDIN_ID):
                    pista.configure(text=f"Aplicacion {ident} · es Bot Pudin v2", fg="#e0574f")
                else:
                    pista.configure(text=f"Aplicacion {ident}", fg=TENUE)

            variable.trace_add("write", mirar)
            mirar()
            return variable

        variable_pudin = campo(
            "Bot Pudin v2",
            "token.txt",
            "El token del bot principal: musica, moderacion, todo lo de siempre.",
        )
        variable_trivia = campo(
            "Trivia Pudin",
            "token_trivia.txt",
            "Opcional. Con token, la trivia corre en un bot aparte y tiene su propia voz.",
        )

        aviso = tk.Label(
            ventana, text="", font=(FUENTE, 9), bg=FONDO, fg=TENUE,
            anchor="w", justify="left", wraplength=600,
        )
        aviso.pack(fill="x", padx=18)

        def guardar() -> None:
            principal = variable_pudin.get().strip()
            secundario = variable_trivia.get().strip()
            if not principal:
                messagebox.showwarning(
                    "Tokens", "El token de Bot Pudin no puede quedar vacio."
                )
                return
            if secundario and secundario == principal:
                messagebox.showerror(
                    "Tokens",
                    "Los dos campos tienen el mismo token. Con un token repetido "
                    "Discord apaga el bot de musica. El de Trivia Pudin tiene que "
                    "ser el de la otra aplicacion.",
                )
                return
            if secundario and id_de_token(secundario) == str(BOT_PUDIN_ID):
                messagebox.showerror(
                    "Tokens",
                    "Ese es el token de Bot Pudin v2, no el de Trivia Pudin. "
                    "Usa el token de la aplicacion Trivia Pudin.",
                )
                return
            try:
                (carpeta / "token.txt").write_text(principal, encoding="utf-8")
                if secundario:
                    (carpeta / "token_trivia.txt").write_text(
                        secundario, encoding="utf-8"
                    )
            except OSError as error:
                messagebox.showerror("Tokens", f"No pude guardar: {error}")
                return
            aviso.configure(text="Guardado. Reinicia el bot para que tome el token nuevo.")
            if messagebox.askyesno("Tokens", "Guardado. ¿Reinicio el bot ahora?"):
                self.accion("reiniciar", "Reiniciando el bot…")

        barra = tk.Frame(ventana, bg=FONDO)
        barra.pack(fill="x", padx=18, pady=12)
        self.boton(barra, "Guardar", guardar, principal=True)
        self.boton(barra, "Cerrar", ventana.destroy)

    def abrir_permisos(self) -> None:
        """Tabla para decidir quien puede usar cada comando.

        Los cambios van al panel (que vive en el proceso del bot), asi se
        aplican al instante y no hay que reiniciar nada.
        """
        abierta = getattr(self, "_ventana_permisos", None)
        if abierta is not None:
            try:
                if abierta.winfo_exists():
                    abierta.lift()
                    abierta.focus_force()
                    return
            except tk.TclError:
                pass
        try:
            datos = pedir("/api/permisos", espera=4.0)
        except urllib.error.HTTPError as error:
            messagebox.showwarning("Permisos", _mensaje_de_error(error) or "El panel no me dejó leer los permisos.")
            return
        except (urllib.error.URLError, OSError):
            messagebox.showwarning(
                "Permisos",
                "El panel no contesta. Fijate que el bot esté andando y volvé a probar.",
            )
            return

        self._niveles_permiso = {c["nombre"]: c["nivel"] for c in datos.get("comandos", [])}
        self._definidos = {c["nombre"] for c in datos.get("comandos", []) if c.get("definido", True)}
        self._etiquetas_permiso: dict[str, tk.Label] = {}
        self._botones_permiso: dict[str, list[tuple[int, tk.Button]]] = {}
        self._filas_permiso: list[tuple[str, tk.Frame]] = []
        niveles = datos.get("niveles", [])

        ventana = tk.Toplevel(self.raiz)
        self._ventana_permisos = ventana
        ventana.title("Permisos de comandos · Bot Pudin")
        ventana.geometry("820x720")
        ventana.minsize(680, 480)
        ventana.configure(bg=FONDO)
        ventana.transient(self.raiz)

        tk.Label(
            ventana, text="Quién puede usar cada comando", font=(FUENTE, 14, "bold"),
            bg=FONDO, fg=TEXTO, anchor="w",
        ).pack(fill="x", padx=18, pady=(16, 2))
        tk.Label(
            ventana,
            text="Tocá una columna y el comando pasa a ese nivel. El marcado en verde es el "
                 "mínimo: los de su derecha también pueden. Se aplica al toque.",
            font=(FUENTE, 9), bg=FONDO, fg=TENUE, anchor="w", justify="left", wraplength=760,
        ).pack(fill="x", padx=18, pady=(0, 12))

        barra = tk.Frame(ventana, bg=FONDO)
        barra.pack(fill="x", padx=18, pady=(0, 10))
        buscar = tk.StringVar()
        entrada = tk.Entry(
            barra, textvariable=buscar, font=(FUENTE, 10), bg=PANEL2, fg=TEXTO,
            insertbackground=TEXTO, bd=0, highlightthickness=1,
            highlightbackground=BORDE, highlightcolor=VERDE,
        )
        entrada.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))
        tk.Button(
            barra, text="Agregar comando", command=self._nuevo_comando,
            font=(FUENTE, 9, "bold"), bg="#33261c", fg=CARAMELO, activebackground="#3b2b1f",
            activeforeground=CARAMELO, bd=0, highlightthickness=0, padx=12, pady=6, cursor="hand2",
        ).pack(side="left", padx=(0, 8))
        tk.Button(
            barra, text="Actualizar lista", command=self._refrescar_permisos,
            font=(FUENTE, 9, "bold"), bg=PANEL2, fg=TEXTO, activebackground="#262b34",
            activeforeground=TEXTO, bd=0, highlightthickness=0, padx=12, pady=6, cursor="hand2",
        ).pack(side="left", padx=(0, 8))
        tk.Button(
            barra, text="Volver a los del código", command=self._reiniciar_permisos,
            font=(FUENTE, 9, "bold"), bg=PANEL2, fg=TEXTO, activebackground="#262b34",
            activeforeground=TEXTO, bd=0, highlightthickness=0, padx=12, pady=6, cursor="hand2",
        ).pack(side="left")

        marco = tk.Frame(ventana, bg=PANEL, highlightbackground=BORDE, highlightthickness=1)
        marco.pack(fill="both", expand=True, padx=18, pady=(0, 16))
        lienzo = tk.Canvas(marco, bg=PANEL, highlightthickness=0)
        barra_scroll = tk.Scrollbar(marco, orient="vertical", command=lienzo.yview)
        lienzo.configure(yscrollcommand=barra_scroll.set)
        barra_scroll.pack(side="right", fill="y")
        lienzo.pack(side="left", fill="both", expand=True)
        interior = tk.Frame(lienzo, bg=PANEL)
        dentro = lienzo.create_window((0, 0), window=interior, anchor="nw")
        interior.bind(
            "<Configure>", lambda _e: lienzo.configure(scrollregion=lienzo.bbox("all"))
        )
        lienzo.bind(
            "<Configure>", lambda e: lienzo.itemconfigure(dentro, width=e.width)
        )

        def rueda(evento):
            lienzo.yview_scroll(int(-evento.delta / 120), "units")

        ventana.bind_all("<MouseWheel>", rueda)
        ventana.bind("<Destroy>", lambda _e: ventana.unbind_all("<MouseWheel>"))

        encabezado = tk.Frame(interior, bg=PANEL)
        encabezado.pack(fill="x", padx=10, pady=(8, 4))
        encabezado.columnconfigure(0, weight=1)
        tk.Label(
            encabezado, text="COMANDO", font=(FUENTE, 7, "bold"), bg=PANEL, fg=TENUE, anchor="w",
        ).grid(row=0, column=0, sticky="w")
        cortos = {"Miembro común": "Todos"}
        for columna, nivel in enumerate(niveles, start=1):
            tk.Label(
                encabezado, text=cortos.get(nivel["nombre"], nivel["nombre"]),
                font=(FUENTE, 7, "bold"), bg=PANEL, fg=TENUE, width=11,
            ).grid(row=0, column=columna, sticky="ew", padx=2)

        for nombre in sorted(self._niveles_permiso):
            fila = tk.Frame(interior, bg=PANEL)
            fila.pack(fill="x", padx=10, pady=1)
            fila.columnconfigure(0, weight=1)
            etiqueta = tk.Label(
                fila, text=self._texto_comando(nombre), font=("Consolas", 9), bg=PANEL,
                fg=TEXTO if nombre in self._definidos else CARAMELO, anchor="w",
            )
            etiqueta.grid(row=0, column=0, sticky="w")
            self._etiquetas_permiso[nombre] = etiqueta
            botones = []
            for columna, nivel in enumerate(niveles, start=1):
                boton = tk.Button(
                    fila, text="", width=11, font=(FUENTE, 8, "bold"), bd=0,
                    highlightthickness=0, cursor="hand2",
                    command=lambda n=nombre, v=nivel["valor"]: self._poner_permiso(n, v),
                )
                boton.grid(row=0, column=columna, padx=2, pady=1, sticky="ew")
                botones.append((nivel["valor"], boton))
            self._botones_permiso[nombre] = botones
            self._filas_permiso.append((nombre, fila))
            self._pintar_fila(nombre)

        buscar.trace_add("write", lambda *_a: self._filtrar_permisos(buscar.get()))
        entrada.focus_set()

    def _texto_comando(self, nombre: str) -> str:
        return f"/{nombre}" if nombre in getattr(self, "_definidos", set()) else f"/{nombre}  · nuevo"

    def _nuevo_comando(self) -> None:
        """Ventana chica para crear un comando sin tocar el codigo.

        Lo que escribe se guarda como un plugin en comandos/ y se recarga, asi
        el comando queda andando en el acto.
        """
        dlg = tk.Toplevel(self.raiz)
        dlg.title("Agregar comando · Bot Pudin")
        dlg.geometry("600x540")
        dlg.minsize(520, 460)
        dlg.configure(bg=FONDO)
        dlg.transient(self.raiz)

        tk.Label(
            dlg, text="Agregar un comando", font=(FUENTE, 14, "bold"),
            bg=FONDO, fg=TEXTO, anchor="w",
        ).pack(fill="x", padx=18, pady=(16, 2))
        tk.Label(
            dlg,
            text="Se guarda como un plugin en la carpeta comandos/ y se carga solo, "
                 "sin reiniciar. Después lo podés cambiar de nivel acá mismo.",
            font=(FUENTE, 9), bg=FONDO, fg=TENUE, anchor="w", justify="left", wraplength=560,
        ).pack(fill="x", padx=18, pady=(0, 10))

        def campo(titulo: str) -> tk.Entry:
            tk.Label(
                dlg, text=titulo, font=(FUENTE, 8, "bold"), bg=FONDO, fg=TENUE, anchor="w",
            ).pack(fill="x", padx=18, pady=(8, 2))
            entrada = tk.Entry(
                dlg, font=(FUENTE, 10), bg=PANEL2, fg=TEXTO, insertbackground=TEXTO,
                bd=0, highlightthickness=1, highlightbackground=BORDE, highlightcolor=VERDE,
            )
            entrada.pack(fill="x", padx=18, ipady=5)
            return entrada

        nombre = campo("NOMBRE (sin la barra, en minúsculas: saludo, mi-comando)")
        descripcion = campo("DESCRIPCIÓN (lo que se lee en Discord)")

        tk.Label(
            dlg, text="QUÉ CONTESTA", font=(FUENTE, 8, "bold"), bg=FONDO, fg=TENUE, anchor="w",
        ).pack(fill="x", padx=18, pady=(8, 2))
        respuesta = tk.Text(
            dlg, font=(FUENTE, 10), bg=PANEL2, fg=TEXTO, height=5, insertbackground=TEXTO,
            bd=0, highlightthickness=1, highlightbackground=BORDE, padx=10, pady=8, wrap="word",
        )
        respuesta.pack(fill="both", expand=True, padx=18)

        tk.Label(
            dlg, text="QUIÉN LO PUEDE USAR", font=(FUENTE, 8, "bold"), bg=FONDO, fg=TENUE,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(10, 2))
        elegido = tk.IntVar(value=1)
        fila_niveles = tk.Frame(dlg, bg=FONDO)
        fila_niveles.pack(fill="x", padx=18)
        for texto, valor in (("Todos", 1), ("Donador", 2), ("Mod", 3), ("Admin", 4)):
            tk.Radiobutton(
                fila_niveles, text=texto, variable=elegido, value=valor, indicatoron=0,
                font=(FUENTE, 9, "bold"), bg=PANEL2, fg=TEXTO, selectcolor="#1b3a2b",
                activebackground="#262b34", activeforeground=TEXTO, bd=0,
                highlightthickness=0, padx=12, pady=6, cursor="hand2", width=9,
            ).pack(side="left", padx=(0, 6))

        botones = tk.Frame(dlg, bg=FONDO)
        botones.pack(fill="x", padx=18, pady=14)

        def crear() -> None:
            datos = {
                "nombre": nombre.get().strip().lstrip("/").lower(),
                "descripcion": descripcion.get().strip(),
                "respuesta": respuesta.get("1.0", "end").strip(),
                "nivel": elegido.get(),
            }
            if not (datos["nombre"] and datos["descripcion"] and datos["respuesta"]):
                messagebox.showwarning(
                    "Agregar comando",
                    "Faltan datos: nombre, descripción y qué contesta.",
                    parent=dlg,
                )
                return
            try:
                salida = _pedir_con_cuerpo("/api/comandos/nuevo", datos)
            except urllib.error.HTTPError as error:
                messagebox.showwarning(
                    "Agregar comando", _mensaje_de_error(error) or "No se pudo crear.", parent=dlg
                )
                return
            except (urllib.error.URLError, OSError):
                messagebox.showwarning(
                    "Agregar comando", "El panel no contesta. Fijate que el bot esté andando.", parent=dlg
                )
                return
            dlg.destroy()
            messagebox.showinfo("Agregar comando", salida.get("mensaje") or "Listo.")
            self._refrescar_permisos()

        tk.Button(
            botones, text="Crear comando", command=crear, font=(FUENTE, 9, "bold"),
            bg="#33261c", fg=CARAMELO, activebackground="#3b2b1f", activeforeground=CARAMELO,
            bd=0, highlightthickness=0, padx=16, pady=7, cursor="hand2",
        ).pack(side="right")
        tk.Button(
            botones, text="Cancelar", command=dlg.destroy, font=(FUENTE, 9, "bold"),
            bg=PANEL2, fg=TEXTO, activebackground="#262b34", activeforeground=TEXTO,
            bd=0, highlightthickness=0, padx=16, pady=7, cursor="hand2",
        ).pack(side="right", padx=(0, 8))

        nombre.focus_set()

    def _pintar_fila(self, nombre: str) -> None:
        nivel = self._niveles_permiso.get(nombre, 1)
        for valor, boton in self._botones_permiso.get(nombre, []):
            puede = nivel <= valor
            activo = nivel == valor
            boton.configure(
                text="SÍ" if puede else "NO",
                bg="#1b3a2b" if activo else PANEL2,
                fg=VERDE if activo else (TEXTO if puede else TENUE),
                activebackground="#22452f" if activo else "#262b34",
                activeforeground=VERDE if activo else TEXTO,
            )

    def _filtrar_permisos(self, texto: str) -> None:
        texto = texto.strip().lower()
        for nombre, fila in self._filas_permiso:
            if texto and texto not in nombre:
                fila.pack_forget()
            else:
                fila.pack(fill="x", padx=10, pady=1)

    def _poner_permiso(self, nombre: str, nivel: int) -> None:
        try:
            respuesta = _pedir_con_cuerpo("/api/permisos", {"comando": nombre, "nivel": nivel})
        except urllib.error.HTTPError as error:
            messagebox.showwarning("Permisos", _mensaje_de_error(error) or "No pude cambiarlo.")
            return
        except (urllib.error.URLError, OSError):
            messagebox.showwarning("Permisos", "El panel no contesta. Fijate que el bot esté andando.")
            return
        self._niveles_permiso[nombre] = nivel
        self._definidos.add(nombre)
        etiqueta = self._etiquetas_permiso.get(nombre)
        if etiqueta is not None:
            etiqueta.configure(text=self._texto_comando(nombre), fg=TEXTO)
        self._pintar_fila(nombre)
        self.pintar_aviso(respuesta.get("mensaje") or f"/{nombre} actualizado.")

    def _refrescar_permisos(self) -> None:
        """Vuelve a pedir la lista: asi aparece un comando o un plugin nuevo."""
        ventana = getattr(self, "_ventana_permisos", None)
        if ventana is not None:
            try:
                ventana.destroy()
            except tk.TclError:
                pass
        self._ventana_permisos = None
        self.abrir_permisos()

    def _reiniciar_permisos(self) -> None:
        if not messagebox.askyesno(
            "Permisos", "¿Volver todos los permisos a como vienen en el código?"
        ):
            return
        try:
            _pedir_con_cuerpo("/api/permisos/reiniciar", {})
            datos = pedir("/api/permisos", espera=4.0)
        except urllib.error.HTTPError as error:
            messagebox.showwarning("Permisos", _mensaje_de_error(error) or "No pude reiniciarlos.")
            return
        except (urllib.error.URLError, OSError):
            messagebox.showwarning("Permisos", "El panel no contesta.")
            return
        self._niveles_permiso = {c["nombre"]: c["nivel"] for c in datos.get("comandos", [])}
        self._definidos = {c["nombre"] for c in datos.get("comandos", []) if c.get("definido", True)}
        for nombre, etiqueta in self._etiquetas_permiso.items():
            etiqueta.configure(text=self._texto_comando(nombre), fg=TEXTO if nombre in self._definidos else CARAMELO)
        for nombre in self._niveles_permiso:
            self._pintar_fila(nombre)
        self.pintar_aviso("Permisos vueltos a los del código.")

    def prender(self, boton: tk.Button, prendido: bool) -> None:
        """Habilita o apaga el boton. Apagado no lleva la manito del mouse."""
        try:
            boton.configure(
                state="normal" if prendido else "disabled",
                cursor="hand2" if prendido else "",
            )
        except tk.TclError:
            pass

    # ---------- ventana ----------

    def al_minimizar(self, evento) -> None:
        if evento.widget is not self.raiz or self.raiz.state() != "iconic":
            return
        if self.casillas["minimizar_bandeja"].get() and self.tiene_bandeja():
            self.en_la_bandeja("Queda en la bandeja, al lado del reloj.")
        else:
            self.nota.configure(text="Lo dejo en la barra de tareas (no hay icono de bandeja).")

    def guardar_ajuste(self, nombre: str) -> None:
        prendido = self.casillas[nombre].get()
        guardar_ajuste(nombre, prendido)
        avisos = {
            "ocultar_inicio": "Listo: la proxima vez el panel arranca escondido.",
            "minimizar_bandeja": "Listo: minimizar manda el panel a la bandeja."
            if prendido
            else "Listo: minimizar lo deja en la barra de tareas.",
            "cerrar_bandeja": "Listo: la X esconde en la bandeja."
            if prendido
            else "Listo: la X cierra el panel.",
        }
        self.nota.configure(text=avisos[nombre])

    def _anotar_bandeja(self, texto: str) -> None:
        """Deja rastro de la bandeja: es lo unico que se puede mirar despues."""
        log.info("[bandeja del panel] %s", texto)
        try:
            with (CARPETA / "bandeja-panel.log").open("a", encoding="utf-8") as salida:
                salida.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {texto}\n")
        except OSError:
            pass

    def preparar_bandeja(self) -> None:
        """Anota si hay con que poner el icono (no lo pone todavia)."""
        try:
            import pystray  # noqa: F401

            self._anotar_bandeja("pystray disponible")
        except Exception as error:  # noqa: BLE001
            self._anotar_bandeja(f"pystray NO disponible: {error!r}")

    def tiene_bandeja(self) -> bool:
        """True si se puede poner un icono para volver a abrir la ventana."""
        try:
            import pystray  # noqa: F401

            return True
        except Exception:  # noqa: BLE001
            return False

    def _imagen_bandeja(self):
        try:
            import bandeja as del_bot

            return del_bot._imagen()
        except Exception:  # noqa: BLE001
            from PIL import Image

            return Image.new("RGBA", (64, 64), (246, 196, 138, 255))

    def poner_icono(self) -> bool:
        """Pone el icono del panel. Se crea de cero cada vez: lo mas confiable."""
        self.sacar_icono()
        try:
            import pystray
        except Exception as error:  # noqa: BLE001
            self._anotar_bandeja(f"sin pystray: {error!r}")
            return False

        def accion(funcion):
            def envoltura(icono=None, item=None) -> None:
                try:
                    funcion()
                except Exception as error:  # noqa: BLE001
                    self._anotar_bandeja(f"fallo una accion del icono: {error!r}")

            return envoltura

        try:
            menu = pystray.Menu(
                pystray.MenuItem(
                    "Mostrar el panel", accion(lambda: self.raiz.after(0, self.mostrar)), default=True
                ),
                pystray.MenuItem("Abrir la carpeta", accion(lambda: self.accion("carpeta", "Abrí la carpeta."))),
                pystray.MenuItem("Abrir el registro", accion(self.ver_registros)),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(
                    "Diagnóstico", accion(lambda: self.raiz.after(0, self.correr_diagnostico))
                ),
                pystray.MenuItem(
                    "Empaquetar registros", accion(lambda: self.raiz.after(0, self.correr_empaquetar))
                ),
                pystray.MenuItem(
                    "Inicio automático", accion(lambda: self.raiz.after(0, self.alternar_inicio))
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Salir del panel", accion(lambda: self.raiz.after(0, self._salir))),
            )
            imagen = self._imagen_bandeja()
        except Exception as error:  # noqa: BLE001
            self._anotar_bandeja(f"no pude armar el icono: {error!r}")
            return False

        try:
            self.icono_bandeja = pystray.Icon("pudin-panel", imagen, "Panel de Bot Pudin", menu)
            self._hilo_bandeja = threading.Thread(
                target=self.icono_bandeja.run, name="bandeja-panel", daemon=True
            )
            self._hilo_bandeja.start()
        except Exception as error:  # noqa: BLE001
            self._anotar_bandeja(f"no pude arrancar el icono: {error!r}")
            self.icono_bandeja = None
            return False

        self._anotar_bandeja("icono puesto")
        self.raiz.after(1500, self.revisar_icono)
        return True

    def reiniciar_panel(self) -> None:
        """Quedo con el codigo viejo en memoria: lo reemplazo por el de la carpeta."""
        if self._intentos_reinicio >= 3:
            self._reiniciando = True
            return
        self._reiniciando = True
        self.nota.configure(text="Hay una versión nueva del panel: reiniciando…")
        self._anotar_bandeja(f"version nueva ({version_en_disco()}): reinicio el panel")
        self.sacar_icono()
        self.raiz.after(400, self._execv_panel)

    def _execv_panel(self) -> None:
        os.environ["PUDIN_PANEL_NUEVO"] = "1"
        try:
            os.execv(sys.executable, [sys.executable, str(CARPETA / "app.py")])
        except Exception as error:  # noqa: BLE001
            self._intentos_reinicio += 1
            self._anotar_bandeja(f"no pude reiniciar el panel ({self._intentos_reinicio}): {error!r}")
            self._reiniciando = False
            if self._intentos_reinicio >= 3:
                self.nota.configure(text="Cerrá el panel y volvé a abrir BotPudin.exe para tomar la versión nueva.")

    def revisar_icono(self) -> None:
        """Si el icono se cayo, devuelve la ventana en vez de dejarte sin nada."""
        if self.icono_bandeja is None:
            return
        hilo = self._hilo_bandeja
        if hilo is not None and hilo.is_alive():
            return
        self._anotar_bandeja("el hilo del icono se murio: devuelvo la ventana")
        self.sacar_icono()
        self.mostrar()
        self.nota.configure(text="El icono de la bandeja se cayó: te dejé la ventana abierta.")

    def en_la_bandeja(self, aviso: str) -> None:
        """Esconde la ventana, pero solo si el icono quedo puesto de verdad."""
        if not self.poner_icono():
            self.nota.configure(text="No pude poner el icono en la bandeja: dejo la ventana abierta.")
            self.mostrar()
            return
        self.raiz.withdraw()
        self.nota.configure(text=aviso)

    def sacar_icono(self) -> None:
        icono = self.icono_bandeja
        self.icono_bandeja = None
        self._hilo_bandeja = None
        if icono is None:
            return
        try:
            icono.stop()
            self._anotar_bandeja("icono sacado")
        except Exception as error:  # noqa: BLE001
            self._anotar_bandeja(f"no pude sacar el icono: {error!r}")

    def _salir(self) -> None:
        self.sacar_icono()
        self.raiz.destroy()

    def hay_bandeja(self) -> bool:
        """True si el bot tiene el icono puesto al lado del reloj."""
        try:
            return time.time() - (CARPETA / "bandeja.txt").stat().st_mtime < 90
        except OSError:
            return False

    def esconder(self) -> None:
        """La X: esconde en la bandeja o cierra, segun el casillero."""
        if self.casillas["cerrar_bandeja"].get():
            self.en_la_bandeja("Sigo en la bandeja, al lado del reloj.")
        else:
            self.sacar_icono()
            self.raiz.destroy()

    def mostrar(self) -> None:
        self.sacar_icono()
        self.raiz.deiconify()
        self.raiz.state("normal")
        self.raiz.lift()
        self.raiz.focus_force()

    def escuchar(self) -> None:
        """Una sola ventana: si ya hay otra, le pide que se muestre."""
        # Al reiniciarse solo, la ventana vieja tarda un instante en soltar el
        # puerto: espero, en vez de creer que hay otra ventana abierta.
        intentos = 30 if os.environ.get("PUDIN_PANEL_NUEVO") else 1
        servidor = None
        for _ in range(intentos):
            try:
                servidor = socket.socket()
                servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                servidor.bind(("127.0.0.1", PUERTO_VENTANA))
                servidor.listen(4)
                break
            except OSError:
                if servidor is not None:
                    servidor.close()
                servidor = None
                time.sleep(0.2)

        if servidor is None:
            if avisar_ventana("mostrar"):
                self.raiz.destroy()
                return

        def atender() -> None:
            if servidor is None:
                return
            while True:
                try:
                    caño, _ = servidor.accept()
                except OSError:
                    return
                orden = caño.recv(64).decode("utf-8", "replace").strip()
                caño.close()
                self.ordenes.put(orden)

        if servidor is not None:
            threading.Thread(target=atender, name="ventana", daemon=True).start()

        def revisar() -> None:
            try:
                while True:
                    orden = self.ordenes.get_nowait()
                    if orden == "mostrar":
                        self.mostrar()
                    elif orden == "salir":
                        self._salir()
                        return
            except queue.Empty:
                pass
            for cola, pintor in (
                (self._estados, self.pintar),
                (self._registros, self.pintar_registro),
                (self._avisos, self.pintar_aviso),
            ):
                try:
                    while True:
                        pintor(cola.get_nowait())
                except queue.Empty:
                    pass
            if self.viva():
                self.raiz.after(250, revisar)

        self.raiz.after(250, revisar)

    # ---------- acciones ----------

    def accion(self, nombre: str, mensaje: str) -> None:
        self.nota.configure(text=mensaje)
        if nombre in ("reiniciar", "actualizar"):
            self.arrancando = True
            self.encendido = time.time()
            self.prender(self.boton_arrancar, False)
            self.prender(self.boton_reiniciar, False)
            self.prender(self.boton_actualizar, False)
            self.prender(self.boton_apagar, False)
        threading.Thread(target=self._mandar, args=(nombre, mensaje), daemon=True).start()

    def _mandar(self, nombre: str, mensaje: str) -> None:
        try:
            respuesta = pedir(f"/api/{nombre}", metodo="POST", espera=2.0)
        except urllib.error.HTTPError as error:
            try:
                respuesta = json.loads(error.read().decode("utf-8"))
            except (ValueError, OSError):
                respuesta = None
        except (urllib.error.URLError, OSError, ValueError):
            respuesta = None
        if respuesta is None:
            texto = "El bot no responde. Probalo de nuevo en un rato."
        else:
            texto = respuesta.get("mensaje") or mensaje
        self._avisos.put(texto)

    def pintar_aviso(self, texto: str) -> None:
        if self.viva():
            self.nota.configure(text=texto)

    def _sin_consola(self, funcion, *args):
        """Corre algo del proyecto con la salida capturada: la app no tiene consola."""
        salida = io.StringIO()
        try:
            with contextlib.redirect_stdout(salida):
                resultado = funcion(*args)
            return resultado, salida.getvalue()
        except (Exception, SystemExit) as error:  # noqa: BLE001
            log.warning("Fallo %s: %s", getattr(funcion, "__name__", funcion), error)
            return None, f"{salida.getvalue()}\n{error!r}"

    def _en_segundo_plano(self, trabajo, cuando_termina) -> None:
        """Corre algo pesado sin congelar la ventana y avisa cuando termina."""

        def correr() -> None:
            resultado, texto = trabajo()
            self.raiz.after(0, lambda: cuando_termina(resultado, texto))

        threading.Thread(target=correr, name="herramienta", daemon=True).start()

    def correr_diagnostico(self) -> None:
        self.nota.configure(text="Revisando todo, dame unos segundos…")

        def trabajo():
            import diagnostico

            return self._sin_consola(diagnostico.generar)

        def listo(texto, detalle):
            ruta = CARPETA / "diagnostico.txt"
            self.nota.configure(text="Listo: abrí diagnostico.txt.")
            abrir = getattr(os, "startfile", None)
            if abrir is None or not ruta.exists():
                self.nota.configure(text=f"Está en {ruta}")
                return
            try:
                abrir(str(ruta))
            except OSError:
                self.nota.configure(text=f"Está en {ruta}")

        self._en_segundo_plano(trabajo, listo)

    def correr_limpiar(self) -> None:
        if not messagebox.askyesno(
            "Limpiar copias",
            "Cierro todas las copias del bot que estén dando vueltas.\n"
            "El bot vuelve a arrancar solo en unos segundos.\n\n¿Sigo?",
        ):
            return
        self.nota.configure(text="Cerrando copias…")

        def trabajo():
            import limpiar

            return self._sin_consola(limpiar.main)

        def listo(_resultado, _detalle):
            self.nota.configure(text="Listo: el bot vuelve solo en unos segundos.")

        self._en_segundo_plano(trabajo, listo)

    def correr_empaquetar(self) -> None:
        self.nota.configure(text="Juntando los registros…")

        def trabajo():
            import empaquetar_registros

            return self._sin_consola(empaquetar_registros.main)

        def listo(codigo, detalle):
            destino = CARPETA / "registros.zip"
            if codigo == 0 and destino.exists():
                self.nota.configure(text="Listo: registros.zip en la carpeta.")
                try:
                    subprocess.Popen(["explorer", "/select,", str(destino)])
                except OSError:
                    pass
            else:
                self.nota.configure(text="No había registros para juntar.")

        self._en_segundo_plano(trabajo, listo)

    def inicio_automatico_instalado(self) -> bool:
        try:
            import inicio

            return (inicio.carpeta_inicio() / inicio.NOMBRE).exists()
        except (Exception, SystemExit):  # noqa: BLE001
            return False

    def actualizar_boton_inicio(self) -> None:
        try:
            puesto = self.inicio_automatico_instalado()
            self.boton_inicio.configure(
                text="Quitar inicio automático" if puesto else "Inicio automático"
            )
        except (tk.TclError, AttributeError):
            pass

    def alternar_inicio(self) -> None:
        import inicio

        estaba = self.inicio_automatico_instalado()
        _, detalle = self._sin_consola(inicio.quitar if estaba else inicio.instalar)
        ahora = self.inicio_automatico_instalado()
        if estaba and not ahora:
            self.nota.configure(text="Listo: ya no arranca solo cuando prendas la PC.")
        elif not estaba and ahora:
            self.nota.configure(text="Listo: va a arrancar solo cuando prendas la PC.")
        else:
            motivo = detalle.strip().splitlines()[-1] if detalle.strip() else "no pude cambiarlo"
            self.nota.configure(text=f"No pude cambiarlo: {motivo[:90]}")
        self.actualizar_boton_inicio()

    def avisar_si_se_cayo(self, conectado: bool) -> None:
        """Cartelito de Windows la primera vez que se cae (no en cada vuelta)."""
        if conectado:
            self._caido_avisado = False
            return
        if self._caido_avisado or not self._estaba_conectado:
            return
        self._caido_avisado = True
        icono = getattr(self, "icono_bandeja", None)
        if icono is not None:
            try:
                icono.notify("Se cortó la conexión con Discord. Revisá Registros.", "Bot Pudin")
                return
            except Exception as error:  # noqa: BLE001
                self._anotar_bandeja(f"no pude avisar: {error!r}")
        self.nota.configure(text="Se cayó la conexión con Discord. Revisá Registros.")

    def alternar_mantenimiento(self) -> None:
        """Prende o apaga el modo mantenimiento desde el panel del bot."""
        self.nota.configure(text="Cambiando el modo mantenimiento…")
        threading.Thread(target=self._mandar_mantenimiento, daemon=True).start()

    def _mandar_mantenimiento(self) -> None:
        try:
            actual = pedir("/api/estado", espera=2.0)
            quiero = not bool(actual.get("mantenimiento"))
            respuesta = _pedir_con_cuerpo("/api/mantenimiento", {"encendido": quiero})
            texto = respuesta.get("mensaje") or "Listo."
        except urllib.error.HTTPError as error:
            texto = _mensaje_de_error(error) or "No pude cambiar el mantenimiento."
        except (urllib.error.URLError, OSError, ValueError):
            texto = "No pude cambiar el mantenimiento."
        self._avisos.put(texto)

    def recargar_comandos(self) -> None:
        self.nota.configure(text="Recargando los comandos en Discord…")
        threading.Thread(target=self._mandar_recarga, daemon=True).start()

    def _mandar_recarga(self) -> None:
        try:
            respuesta = pedir("/api/recargar", metodo="POST", espera=25.0)
            texto = respuesta.get("mensaje") or "Comandos recargados."
        except urllib.error.HTTPError as error:
            texto = _mensaje_de_error(error) or "No pude recargar los comandos."
        except (urllib.error.URLError, OSError, ValueError):
            texto = "No pude recargar los comandos."
        self._avisos.put(texto)

    def alternar_movil(self) -> None:
        """Prende o apaga el panel para el celular y muestra el enlace."""
        self.nota.configure(text="Prendiendo el acceso desde el celular…")
        threading.Thread(target=self._mandar_movil, daemon=True).start()

    def _mandar_movil(self) -> None:
        try:
            actual = pedir("/api/remoto", espera=2.0)
            quiero = not bool(actual.get("activo"))
            respuesta = _pedir_con_cuerpo("/api/remoto", {"encendido": quiero})
        except urllib.error.HTTPError as error:
            self._avisos.put(_mensaje_de_error(error) or "No pude cambiar el acceso desde el celular.")
            return
        except (urllib.error.URLError, OSError, ValueError):
            self._avisos.put("No pude cambiar el acceso desde el celular.")
            return
        if respuesta.get("activo"):
            enlace = f"{respuesta.get('url', '')}  ·  clave {respuesta.get('clave', '')}"
            self._avisos.put(f"Panel en el celular: {enlace} (se apaga en {respuesta.get('minutos', 120)} min)")
            self.raiz.after(0, lambda: self._copiar_enlace(respuesta.get("url", "")))
        else:
            self._avisos.put(str(respuesta.get("mensaje", "Apagado.")))

    def copiar_invitacion(self) -> None:
        self.nota.configure(text="Armando la invitación…")
        threading.Thread(target=self._traer_invitacion, daemon=True).start()

    def _traer_invitacion(self) -> None:
        try:
            enlace = pedir("/api/invitacion", espera=3.0).get("enlace")
        except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError):
            enlace = None
        if not enlace:
            self._avisos.put("No pude armar la invitación.")
            return
        self.raiz.after(0, lambda: self._copiar_enlace(enlace))

    def _copiar_enlace(self, enlace: str) -> None:
        try:
            self.raiz.clipboard_clear()
            self.raiz.clipboard_append(enlace)
            self.raiz.update()
            self._avisos.put("Invitación copiada. Pegala donde quieras.")
        except tk.TclError:
            self._avisos.put(f"Invitación: {enlace}")

    def apagar(self) -> None:
        from tkinter import messagebox

        if not messagebox.askyesno("Apagar", "¿Apagar el bot?\nDespués lo arrancás con el botón Arrancar el bot."):
            return
        self.accion("detener", "Apagando el bot…")

    def ver_registros(self) -> None:
        """Abre los registros en vivo. Anda aunque el bot este apagado."""
        try:
            andando = False
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as prueba:
                prueba.settimeout(0.4)
                andando = prueba.connect_ex(("127.0.0.1", PUERTO_REGISTROS)) == 0
            if not andando:
                import inicio

                extra = {"creationflags": inicio.SIN_VENTANA} if sys.platform == "win32" else {}
                subprocess.Popen(
                    [str(inicio.python_oculto()), str(CARPETA / "ver_logs.py")],
                    cwd=str(CARPETA), **extra,
                )
                for _ in range(20):
                    time.sleep(0.15)
                    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as prueba:
                        prueba.settimeout(0.3)
                        if prueba.connect_ex(("127.0.0.1", PUERTO_REGISTROS)) == 0:
                            break
            webbrowser.open(f"http://127.0.0.1:{PUERTO_REGISTROS}/")
            self.nota.configure(text="Abrí los registros en el navegador.")
        except Exception as error:  # noqa: BLE001
            self.nota.configure(text=f"No pude abrir los registros: {error}")

    def arrancar(self) -> None:
        self.prender(self.boton_arrancar, False)
        try:
            import inicio

            arrancado = inicio.arrancar(limpiar_apagado=True)
        except Exception as error:  # noqa: BLE001
            self.nota.configure(text=f"No pude arrancarlo: {error}")
            self.prender(self.boton_arrancar, True)
            return
        if arrancado is False:
            self.nota.configure(text="El bot ya está andando.")
            return
        self.arrancando = True
        self.encendido = time.time()
        self.nota.configure(text="Arrancando el bot, dale unos segundos…")

    # ---------- datos ----------

    def refrescar(self) -> None:
        """Pide el estado en un hilo aparte: la ventana nunca se congela."""
        if not self.viva():
            return
        if not self._consultando:
            self._consultando = True
            threading.Thread(target=self._traer_estado, daemon=True).start()
        self.raiz.after(2000, self.refrescar)

    def _traer_estado(self) -> None:
        try:
            datos = pedir("/api/estado", espera=1.2)
        except (urllib.error.URLError, OSError, ValueError):
            datos = None
        if datos is not None:
            try:
                datos["recursos"] = pedir("/api/metricas", espera=1.2)
            except (urllib.error.URLError, OSError, ValueError):
                datos["recursos"] = None
        self._estados.put(datos)
        self._consultando = False

    def pintar(self, datos) -> None:
        if not self.viva():
            return
        if datos is None:
            if self.arrancando and time.time() - self.encendido < 75:
                self.estado.configure(text="  Arrancando…  ", bg="#2e2716", fg=AMARILLO)
                self.nota.configure(text="Arrancando el bot, dale unos segundos…")
                self.prender(self.boton_arrancar, False)
            else:
                self.arrancando = False
                self.estado.configure(text="  Apagado  ", bg="#2e1a1c", fg=ROJO)
                self.nota.configure(text="El bot no está corriendo. Apretá Arrancar el bot.")
                self.prender(self.boton_arrancar, True)
                self.prender(self.boton_reiniciar, False)
                self.prender(self.boton_actualizar, False)
                self.prender(self.boton_apagar, False)
                self.boton_arrancar.configure(disabledforeground="#5c6470")
            return

        self.version.configure(text=str(datos.get("version", "—")))
        # Ojo: el actualizador escribe version.txt antes de bajar los archivos.
        # Reinicio recien cuando el bot ya volvio a arrancar con la version nueva
        # (los archivos estan completos) o cuando el cambio se sostiene un rato.
        en_disco = version_en_disco()
        if not self._reiniciando and en_disco and en_disco != self.version_arranque:
            self._versiones_distintas += 1
            recien_arrancado = 0 < (datos.get("encendido") or 0) <= 180
            if recien_arrancado or self._versiones_distintas >= 5:
                self.reiniciar_panel()
                return
        else:
            self._versiones_distintas = 0
        self.prender(self.boton_arrancar, False)
        self.prender(self.boton_reiniciar, True)
        self.prender(self.boton_actualizar, True)
        self.prender(self.boton_apagar, True)
        if datos.get("usuario"):
            self.subtitulo.configure(text=f"{datos['usuario']} · panel de control")
        if datos.get("mantenimiento"):
            self.estado.configure(text="  Mantenimiento  ", bg="#2e2716", fg=AMARILLO)
        elif datos.get("conectado"):
            self.estado.configure(text="  Conectado  ", bg="#17281f", fg=VERDE)
        else:
            self.estado.configure(text="  Arrancando  ", bg="#2e2716", fg=AMARILLO)

        self.boton_mantenimiento.configure(
            text="Salir de mantenimiento" if datos.get("mantenimiento") else "Mantenimiento"
        )

        recursos = datos.get("recursos") or {}
        self.valores["cpu"].configure(text=f"{recursos.get('cpu', 0):g}%")
        self.valores["ram"].configure(text=f"{recursos.get('ram_mb', 0):g} MB")

        conectado_ahora = bool(datos.get("conectado"))
        self.avisar_si_se_cayo(conectado_ahora)
        self._estaba_conectado = conectado_ahora

        self.valores["servidores"].configure(text=str(len(datos.get("servidores", []))))
        self.valores["miembros"].configure(text=str(datos.get("miembros", 0)))
        self.valores["comandos"].configure(text=str(datos.get("comandos", 0)))
        self.valores["encendido"].configure(text=humano(datos.get("encendido", 0)))
        red = datos.get("red")
        principal = red if red is not None else datos.get("ping")
        self.valores["ping"].configure(
            text=f"{round(principal)} ms" if principal else "—"
        )
        self.pintar_bucle(datos.get("ping"), datos.get("bucle"))
        self.pintar_servidores(datos.get("servidores", []))

        self.arrancando = False
        self.prender(self.boton_arrancar, False)

    def pintar_bucle(self, ping, bucle):
        lineas = self.detalles.get("ping")
        if not lineas:
            return
        lineas[0].configure(text=f"latido {round(ping)} ms" if ping else "")
        if bucle is None:
            lineas[1].configure(text="", fg=TENUE)
            return
        color = ROJO if bucle >= 100 else (AMARILLO if bucle >= 40 else VERDE)
        lineas[1].configure(text=f"bucle {bucle:.0f} ms", fg=color)

    def pintar_servidores(self, servidores: list) -> None:
        while len(self.chips) < len(servidores):
            self.chips.append(
                tk.Label(self.servidores, font=(FUENTE, 8), bg=PANEL, fg="#cfd5de", padx=10, pady=4)
            )
        for chip, servidor in zip(self.chips, servidores):
            chip.configure(text=f"{servidor['nombre']}   {servidor['miembros']}")
            chip.pack(side="left", padx=(0, 6))
        for chip in self.chips[len(servidores):]:
            chip.pack_forget()

    def leer_registro(self) -> None:
        if not self.viva():
            return
        if not self._leyendo:
            self._leyendo = True
            threading.Thread(target=self._traer_log, daemon=True).start()
        self.raiz.after(3000, self.leer_registro)

    def _traer_log(self) -> None:
        try:
            datos = pedir("/api/log?lineas=150", espera=1.2)
            lineas = datos.get("lineas", [])
        except (urllib.error.URLError, OSError, ValueError):
            lineas = None
        self._registros.put(lineas)
        self._leyendo = False

    def pintar_registro(self, lineas) -> None:
        if not self.viva():
            return
        if lineas is None:
            self.cuenta.configure(text="sin conexión")
            return
        if not lineas:
            return
        self.cuenta.configure(text=f"{len(lineas)} líneas")
        self.texto.configure(state="normal")
        self.texto.delete("1.0", "end")
        for linea in lineas:
            self._escribir(linea)
        self.texto.configure(state="disabled")
        self.texto.see("end")

    def _escribir(self, linea: str) -> None:
        partes = linea.split(" ", 2)
        if len(partes) == 3 and partes[0][:4].isdigit():
            self.texto.insert("end", partes[1][:8] + " ", "hora")
            resto = partes[2]
        else:
            resto = linea
        if "ERROR" in resto[:8]:
            etiqueta = "error"
        elif "WARNING" in resto[:12]:
            etiqueta = "aviso"
        else:
            etiqueta = ""
        self.texto.insert("end", resto + "\n", etiqueta)


def main() -> None:
    raiz = tk.Tk()
    ventana = Ventana(raiz)
    if ventana.viva():
        # Escondido al inicio solo si hay bandeja para volver a abrirlo.
        ventana.preparar_bandeja()
        if leer_ajustes()["ocultar_inicio"] and ventana.tiene_bandeja():
            ventana.en_la_bandeja("Arrancó escondido: está en la bandeja.")
        raiz.mainloop()


if __name__ == "__main__":
    main()
