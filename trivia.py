"""Trivia jugable en el chat de un canal de voz.

La pregunta se lee en voz alta con la voz que ya tiene Windows (SAPI5), asi que
no hace falta instalar nada ni tener internet. La gente responde tocando
botones en el chat del mismo canal de voz.
"""

from __future__ import annotations

import asyncio
import logging
import random
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import discord

log = logging.getLogger("pudin.trivia")

CARPETA = Path(__file__).resolve().parent
SEGUNDOS = 15
PUNTOS = (3, 2, 1)
MAXIMO = 40


@dataclass
class Pregunta:
    texto: str
    opciones: list[str]
    correcta: int


PREGUNTAS: list[Pregunta] = [
    Pregunta("¿Quién canta «Ella y Yo»?", ["Don Omar", "Bad Bunny", "Maluma", "Romeo Santos"], 0),
    Pregunta("¿Cuántas cuerdas tiene una guitarra clásica?", ["4", "5", "6", "7"], 2),
    Pregunta("¿Qué país ganó el Mundial 2022?", ["Brasil", "Francia", "Argentina", "Alemania"], 2),
    Pregunta("¿Quién compuso «La Cumparsita»?", ["Carlos Gardel", "Gerardo Matos Rodríguez", "Astor Piazzolla", "Piazzolla"], 1),
    Pregunta("¿Cuál es el río más caudaloso del mundo?", ["Nilo", "Amazonas", "Paraná", "Misisipi"], 1),
    Pregunta("¿En qué año cayó el muro de Berlín?", ["1985", "1989", "1991", "1993"], 1),
    Pregunta("¿Qué planeta es conocido como el planeta rojo?", ["Venus", "Júpiter", "Marte", "Mercurio"], 2),
    Pregunta("¿Quién escribió «Cien años de soledad»?", ["Borges", "Cortázar", "García Márquez", "Vargas Llosa"], 2),
    Pregunta("¿Cuántos jugadores tiene un equipo de fútbol en cancha?", ["9", "10", "11", "12"], 2),
    Pregunta("¿Cuál es el animal terrestre más rápido?", ["León", "Guepardo", "Antílope", "Caballo"], 1),
    Pregunta("¿Qué instrumento toca Gustavo Cerati en «De Música Ligera»?", ["Batería", "Guitarra", "Bajo", "Teclado"], 1),
    Pregunta("¿Cuál es la capital de Australia?", ["Sídney", "Melbourne", "Canberra", "Perth"], 2),
    Pregunta("¿Qué gas respiramos principalmente?", ["Oxígeno", "Nitrógeno", "Hidrógeno", "Helio"], 1),
    Pregunta("¿Quién pintó la Mona Lisa?", ["Miguel Ángel", "Rafael", "Da Vinci", "Botticelli"], 2),
    Pregunta("¿Cuántos colores tiene el arcoíris según la tradición?", ["5", "6", "7", "8"], 2),
    Pregunta("¿Qué significa «Pudines» en este servidor?", ["Una marca de flan", "El apodo de la comunidad", "Un tipo de música", "Un juego"], 1),
    Pregunta("¿Cuál es el océano más grande?", ["Atlántico", "Índico", "Pacífico", "Ártico"], 2),
    Pregunta("¿Qué banda canta «Bohemian Rhapsody»?", ["The Beatles", "Queen", "Led Zeppelin", "Pink Floyd"], 1),
    Pregunta("¿Cuántos huesos tiene el cuerpo humano adulto?", ["186", "206", "226", "246"], 1),
    Pregunta("¿Cuál es el país más grande del mundo?", ["China", "Canadá", "Rusia", "EE.UU."], 2),
    Pregunta("¿Qué moneda se usa en Japón?", ["Yuan", "Won", "Yen", "Ringgit"], 2),
    Pregunta("¿Quién dirigió «El Padrino»?", ["Scorsese", "Coppola", "Spielberg", "Tarantino"], 1),
    Pregunta("¿Cuál es el metal más abundante en la corteza terrestre?", ["Hierro", "Aluminio", "Cobre", "Oro"], 1),
    Pregunta("¿Cuántos lados tiene un hexágono?", ["5", "6", "7", "8"], 1),
    Pregunta("¿Qué selección ganó la primera Copa del Mundo?", ["Brasil", "Uruguay", "Italia", "Argentina"], 1),
    Pregunta("¿Quién canta «Despacito» junto a Daddy Yankee?", ["Enrique Iglesias", "Luis Fonsi", "Ricky Martin", "Maluma"], 1),
    Pregunta("¿Cuál es el desierto más grande del mundo?", ["Sahara", "Gobi", "Antártico", "Atacama"], 2),
    Pregunta("¿En qué continente está Egipto?", ["Asia", "África", "Europa", "Oceanía"], 1),
    Pregunta("¿Qué animal es el símbolo de Argentina en el escudo?", ["Cóndor", "Sol", "Puma", "Yaguareté"], 0),
    Pregunta("¿Cuántos minutos dura un partido de fútbol reglamentario?", ["80", "90", "100", "120"], 1),
    Pregunta("¿Quién escribió «El principito»?", ["Saint-Exupéry", "Verne", "Hugo", "Camus"], 0),
    Pregunta("¿Cuál es el hueso más largo del cuerpo humano?", ["Tibia", "Fémur", "Húmero", "Peroné"], 1),
    Pregunta("¿Qué red social nació primero?", ["Facebook", "Twitter", "YouTube", "Instagram"], 0),
    Pregunta("¿Cuál es la montaña más alta del mundo?", ["K2", "Everest", "Aconcagua", "Kilimanjaro"], 1),
    Pregunta("¿Quién es el máximo goleador histórico del fútbol argentino?", ["Messi", "Batistuta", "Maradona", "Kempes"], 0),
    Pregunta("¿Qué idioma se habla en Brasil?", ["Español", "Portugués", "Italiano", "Francés"], 1),
    Pregunta("¿Cuántos corazones tiene un pulpo?", ["1", "2", "3", "4"], 2),
    Pregunta("¿Qué película ganó el Óscar a mejor película en 2023?", ["Oppenheimer", "Barbie", "Todo en todas partes", "Los Fabelman"], 0),
    Pregunta("¿Cuál es la velocidad de la luz aproximada?", ["300 km/s", "3.000 km/s", "300.000 km/s", "3.000.000 km/s"], 2),
    Pregunta("¿Qué grupo argentino canta «Costumbres Argentinas»?", ["Los Fabulosos Cadillacs", "Los Abuelos de la Nada", "Soda Stereo", "Patricio Rey"], 1),
]


@dataclass
class Jugador:
    nombre: str
    puntos: int = 0
    aciertos: int = 0


def _decir(texto: str) -> Path | None:
    """Genera un WAV con la voz del sistema. Solo Windows; sin dependencias."""
    if sys.platform != "win32":
        return None
    salida = CARPETA / "voz_trivia.wav"
    entrada = CARPETA / "voz_trivia.txt"
    try:
        entrada.write_text(texto, encoding="utf-8")
        guion = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Rate = 1; "
            f"$s.SetOutputToWaveFile('{salida}'); "
            f"$s.Speak((Get-Content -Raw -Encoding UTF8 '{entrada}')); "
            "$s.Dispose()"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", guion],
            capture_output=True,
            timeout=30,
        )
    except Exception as error:  # noqa: BLE001
        log.warning("No pude generar la voz: %s", error)
        return None
    try:
        return salida if salida.stat().st_size > 1000 else None
    except OSError:
        return None


async def hablar(voz: discord.VoiceClient | None, texto: str) -> None:
    """Dice el texto por el canal de voz y espera a que termine."""
    if voz is None or not voz.is_connected():
        return
    from musica import ruta_ffmpeg

    wav = await asyncio.to_thread(_decir, texto)
    if wav is None:
        return
    listo = asyncio.Event()

    def _fin(error=None) -> None:
        if error is not None:
            log.warning("La voz fallo: %s", error)
        try:
            voz.loop.call_soon_threadsafe(listo.set)
        except Exception:  # noqa: BLE001
            pass

    try:
        voz.play(discord.FFmpegPCMAudio(str(wav), executable=ruta_ffmpeg() or "ffmpeg"), after=_fin)
    except discord.ClientException:
        voz.stop()
        await asyncio.sleep(0.3)
        voz.play(discord.FFmpegPCMAudio(str(wav), executable=ruta_ffmpeg() or "ffmpeg"), after=_fin)
    try:
        await asyncio.wait_for(listo.wait(), timeout=40)
    except asyncio.TimeoutError:
        log.warning("La voz se quedo colgada.")


class Botones(discord.ui.View):
    def __init__(self, pregunta: Pregunta, ronda: "Ronda") -> None:
        super().__init__(timeout=None)
        self.pregunta = pregunta
        self.ronda = ronda
        for indice, texto in enumerate(pregunta.opciones):
            boton = discord.ui.Button(
                label=f"{indice + 1}. {texto}"[:80],
                style=discord.ButtonStyle.secondary,
                custom_id=f"trivia_{ronda.numero}_{indice}",
            )
            boton.callback = self._crear(indice)
            self.add_item(boton)

    def _crear(self, indice: int):
        async def _callback(interaction: discord.Interaction) -> None:
            await self.ronda.responder(interaction, indice)

        return _callback

    def apagar(self) -> None:
        for hijo in self.children:
            hijo.disabled = True


class Ronda:
    def __init__(self, partida: "Partida", pregunta: Pregunta, numero: int) -> None:
        self.partida = partida
        self.pregunta = pregunta
        self.numero = numero
        self.cerrada = False
        self.respondieron: dict[int, bool] = {}
        self.orden = 0
        self.mensaje: discord.Message | None = None
        self.terminada = asyncio.Event()

    async def responder(self, interaction: discord.Interaction, indice: int) -> None:
        quien = interaction.user
        if quien.bot:
            return
        if quien.id in self.respondieron:
            await interaction.response.send_message("Ya respondiste esta.", ephemeral=True)
            return
        acierto = indice == self.pregunta.correcta
        self.respondieron[quien.id] = acierto
        jugador = self.partida.jugador(quien)
        if acierto:
            self.orden += 1
            if self.orden <= len(PUNTOS):
                jugador.puntos += PUNTOS[self.orden - 1]
            jugador.aciertos += 1
            texto = f"✅ ¡Correcto! +{PUNTOS[min(self.orden, len(PUNTOS)) - 1]}"
        else:
            texto = "❌ No era esa."
        await interaction.response.send_message(texto, ephemeral=True)


class Partida:
    def __init__(self, canal: discord.abc.Messageable, voz, preguntas: list[Pregunta]) -> None:
        self.canal = canal
        self.voz = voz
        self.preguntas = preguntas
        self.jugadores: dict[int, Jugador] = {}
        self.activa = True
        self.ultima_ronda: "Ronda | None" = None

    def jugador(self, quien) -> Jugador:
        jugador = self.jugadores.get(quien.id)
        if jugador is None:
            jugador = Jugador(nombre=getattr(quien, "display_name", str(quien)))
            self.jugadores[quien.id] = jugador
        return jugador

    async def correr(self) -> None:
        for numero, pregunta in enumerate(self.preguntas, 1):
            if not self.activa:
                return
            ronda = Ronda(self, pregunta, numero)
            self.ultima_ronda = ronda
            vista = Botones(pregunta, ronda)
            linea = "\n".join(
                f"**{i + 1}.** {opcion}" for i, opcion in enumerate(pregunta.opciones)
            )
            aviso = await self.canal.send(
                f"🎵 **Pregunta {numero} de {len(self.preguntas)}**\n"
                f"**{pregunta.texto}**\n{linea}",
                view=vista,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            ronda.mensaje = aviso
            await hablar(self.voz, f"Pregunta {numero}. {pregunta.texto}")
            try:
                await asyncio.wait_for(ronda.terminada.wait(), timeout=SEGUNDOS)
            except asyncio.TimeoutError:
                pass
            ronda.cerrada = True
            vista.apagar()
            correcta = pregunta.opciones[pregunta.correcta]
            try:
                await aviso.edit(
                    content=(
                        f"🎵 **Pregunta {numero} de {len(self.preguntas)}**\n"
                        f"**{pregunta.texto}**\n"
                        f"✅ La respuesta era: **{correcta}**"
                    ),
                    view=None,
                )
            except discord.HTTPException:
                pass
            await asyncio.sleep(2)

        await self.tabla()

    async def tabla(self) -> None:
        self.activa = False
        if not self.jugadores:
            await self.canal.send("Nadie jugó. La próxima será.")
            return
        orden = sorted(self.jugadores.values(), key=lambda j: (-j.puntos, -j.aciertos))
        lineas = []
        medallas = ["🥇", "🥈", "🥉"]
        for posicion, jugador in enumerate(orden[:10], 1):
            marca = medallas[posicion - 1] if posicion <= 3 else f"{posicion}."
            lineas.append(f"{marca} **{jugador.nombre}** — {jugador.puntos} pts ({jugador.aciertos} aciertos)")
        await self.canal.send(
            "🏁 **Fin de la trivia**\n" + "\n".join(lineas),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        await hablar(self.voz, f"Fin de la trivia. Gana {orden[0].nombre} con {orden[0].puntos} puntos.")


def armar(cantidad: int = 10) -> list[Pregunta]:
    cantidad = max(1, min(cantidad, MAXIMO))
    return random.sample(PREGUNTAS, min(cantidad, len(PREGUNTAS)))
