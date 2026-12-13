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

try:
    import estado
except ImportError:  # pragma: no cover
    estado = None

log = logging.getLogger("pudin.trivia")

CARPETA = Path(__file__).resolve().parent
SEGUNDOS = 15
ESPERA_BORRADO = 30

# Efecto de radio vieja, estilo Alastor: corta graves y agudos, comprime y le
# agrega un eco corto. Sin espacios: discord.py parte las opciones por espacios.
FILTRO_RADIO = (
    "highpass=f=250,lowpass=f=3600,"
    "acompressor=threshold=-20dB:ratio=3:attack=5:release=60,"
    "aecho=0.8:0.5:18:0.25,volume=1.4"
)
PUNTOS = (3, 2, 1)
MAXIMO = 40


@dataclass
class Pregunta:
    texto: str
    opciones: list[str]
    correcta: int
    temario: str = "general"


PREGUNTAS: list[Pregunta] = [
    # --- musica ---
    Pregunta("¿Quién canta «Ella y Yo»?", ["Don Omar", "Bad Bunny", "Maluma", "Romeo Santos"], 0, "musica"),
    Pregunta("¿Cuántas cuerdas tiene una guitarra clásica?", ["4", "5", "6", "7"], 2, "musica"),
    Pregunta("¿Quién compuso «La Cumparsita»?", ["Carlos Gardel", "Gerardo Matos Rodríguez", "Astor Piazzolla", "Enrique Santos"], 1, "musica"),
    Pregunta("¿Qué instrumento toca Gustavo Cerati en «De Música Ligera»?", ["Batería", "Guitarra", "Bajo", "Teclado"], 1, "musica"),
    Pregunta("¿Qué banda canta «Bohemian Rhapsody»?", ["The Beatles", "Queen", "Led Zeppelin", "Pink Floyd"], 1, "musica"),
    Pregunta("¿Quién canta «Despacito» junto a Daddy Yankee?", ["Enrique Iglesias", "Luis Fonsi", "Ricky Martin", "Maluma"], 1, "musica"),
    Pregunta("¿Qué grupo argentino canta «Costumbres Argentinas»?", ["Los Fabulosos Cadillacs", "Los Abuelos de la Nada", "Soda Stereo", "Patricio Rey"], 1, "musica"),
    Pregunta("¿Cuántas notas tiene una escala mayor?", ["5", "6", "7", "8"], 2, "musica"),
    Pregunta("¿Quién es el «Rey del Pop»?", ["Elvis Presley", "Michael Jackson", "Prince", "Freddie Mercury"], 1, "musica"),
    Pregunta("¿Qué artista canta «Bad Bunny»?", ["Benito Martínez", "J Balvin", "Anuel AA", "Ozuna"], 0, "musica"),
    # --- anime ---
    Pregunta("¿Quién es el protagonista de «Naruto»?", ["Sasuke", "Naruto Uzumaki", "Kakashi", "Itachi"], 1, "anime"),
    Pregunta("¿Cómo se llama el capitán de los Sombrero de Paja?", ["Zoro", "Sanji", "Monkey D. Luffy", "Ace"], 2, "anime"),
    Pregunta("¿Qué anime tiene a Goku como protagonista?", ["One Piece", "Dragon Ball", "Bleach", "Naruto"], 1, "anime"),
    Pregunta("¿Quién es el «Rey de los Piratas» en One Piece?", ["Shanks", "Barbablanca", "Gol D. Roger", "Kaido"], 2, "anime"),
    Pregunta("¿Cómo se llama el shinigami que acompaña a Light en Death Note?", ["Rem", "Ryuk", "Sidoh", "Gelus"], 1, "anime"),
    Pregunta("¿Qué anime trata de alquimistas que buscan la Piedra Filosofal?", ["Bleach", "Fullmetal Alchemist", "Steins Gate", "Evangelion"], 1, "anime"),
    Pregunta("¿Cómo se llama el titán de Eren en Attack on Titan?", ["Titán Colosal", "Titán Acorazado", "Titán de Ataque", "Titán Hembra"], 2, "anime"),
    Pregunta("¿Quién es el protagonista de «My Hero Academia»?", ["Bakugo", "Izuku Midoriya", "Todoroki", "All Might"], 1, "anime"),
    Pregunta("¿Cómo se llama el demonio zorro de Naruto?", ["Shukaku", "Kurama", "Gyuki", "Matatabi"], 1, "anime"),
    Pregunta("¿Qué anime tiene a Tanjiro como protagonista?", ["Jujutsu Kaisen", "Demon Slayer", "Chainsaw Man", "Tokyo Ghoul"], 1, "anime"),
    Pregunta("¿Cómo se llama el espadachín de pelo verde en One Piece?", ["Sanji", "Usopp", "Zoro", "Brook"], 2, "anime"),
    Pregunta("¿En qué anime aparece el «Kamehameha»?", ["Dragon Ball", "Yu Yu Hakusho", "Saint Seiya", "Ranma"], 0, "anime"),
    Pregunta("¿Cómo se llama la organización de villanos de My Hero Academia?", ["Akatsuki", "Liga de Villanos", "Escuadrón Oscuro", "Los Siete"], 1, "anime"),
    Pregunta("¿Quién es el héroe de «One Punch Man»?", ["Genos", "Saitama", "King", "Silver Fang"], 1, "anime"),
    Pregunta("¿Cómo se llama el hermano de Edward en Fullmetal Alchemist?", ["Alphonse", "Roy", "Winry", "Hohenheim"], 0, "anime"),
    Pregunta("¿Qué anime tiene a los Titanes comiendo humanos?", ["Attack on Titan", "Berserk", "Claymore", "Terra Formars"], 0, "anime"),
    Pregunta("¿Quién es el rival de Naruto en su equipo 7?", ["Kakashi", "Sasuke Uchiha", "Sakura", "Neji"], 1, "anime"),
    Pregunta("¿Qué fruta comió Luffy?", ["Mera Mera", "Gomu Gomu", "Hito Hito", "Bara Bara"], 1, "anime"),
    Pregunta("¿Cómo se llama el protagonista de «Jujutsu Kaisen»?", ["Yuji Itadori", "Megumi", "Gojo", "Sukuna"], 0, "anime"),
    Pregunta("¿Qué anime es conocido por el «Bankai»?", ["Naruto", "Bleach", "Fairy Tail", "Black Clover"], 1, "anime"),
    # --- deporte ---
    Pregunta("¿Qué país ganó el Mundial 2022?", ["Brasil", "Francia", "Argentina", "Alemania"], 2, "deporte"),
    Pregunta("¿Cuántos jugadores tiene un equipo de fútbol en cancha?", ["9", "10", "11", "12"], 2, "deporte"),
    Pregunta("¿Qué selección ganó la primera Copa del Mundo?", ["Brasil", "Uruguay", "Italia", "Argentina"], 1, "deporte"),
    Pregunta("¿Cuántos minutos dura un partido de fútbol reglamentario?", ["80", "90", "100", "120"], 1, "deporte"),
    Pregunta("¿Quién es el máximo goleador histórico del fútbol argentino?", ["Messi", "Batistuta", "Maradona", "Kempes"], 0, "deporte"),
    Pregunta("¿En qué deporte se usa un «smash»?", ["Tenis", "Básquet", "Vóley", "Handball"], 0, "deporte"),
    Pregunta("¿Cuántos anillos ganó Michael Jordan?", ["4", "5", "6", "7"], 2, "deporte"),
    Pregunta("¿Cada cuántos años se juega el Mundial de fútbol?", ["2", "3", "4", "5"], 2, "deporte"),
    Pregunta("¿Qué país ganó el Mundial 2023 de básquet?", ["EE.UU.", "Alemania", "España", "Serbia"], 1, "deporte"),
    Pregunta("¿En qué club jugó Maradona en Italia?", ["Milan", "Juventus", "Napoli", "Roma"], 2, "deporte"),
    # --- argentina ---
    Pregunta("¿Qué significa «Pudines» en este servidor?", ["Una marca de flan", "El apodo de la comunidad", "Un tipo de música", "Un juego"], 1, "argentina"),
    Pregunta("¿Qué animal es el símbolo de Argentina en el escudo?", ["Cóndor", "Sol", "Puma", "Yaguareté"], 0, "argentina"),
    Pregunta("¿Cuál es el río más caudaloso de Argentina?", ["Paraná", "Salado", "Uruguay", "Colorado"], 0, "argentina"),
    Pregunta("¿Cuál es la montaña más alta de Argentina?", ["Aconcagua", "Cerro Torre", "Fitz Roy", "Lanín"], 0, "argentina"),
    Pregunta("¿Qué provincia argentina es famosa por el vino?", ["Córdoba", "Mendoza", "Salta", "Jujuy"], 1, "argentina"),
    Pregunta("¿Qué se toma en el mate?", ["Té", "Café", "Yerba mate", "Chocolate"], 2, "argentina"),
    Pregunta("¿Cuál es la capital de Argentina?", ["Rosario", "Córdoba", "Buenos Aires", "La Plata"], 2, "argentina"),
    Pregunta("¿Qué comida es típica argentina?", ["Tacos", "Empanadas", "Sushi", "Paella"], 1, "argentina"),
    Pregunta("¿Qué día se celebra el Día de la Independencia?", ["9 de julio", "25 de mayo", "20 de junio", "12 de octubre"], 0, "argentina"),
    Pregunta("¿Qué equipo de fútbol es conocido como «la Academia»?", ["Boca", "River", "Racing", "Independiente"], 2, "argentina"),
    # --- general ---
    Pregunta("¿Cuál es el río más caudaloso del mundo?", ["Nilo", "Amazonas", "Paraná", "Misisipi"], 1),
    Pregunta("¿En qué año cayó el muro de Berlín?", ["1985", "1989", "1991", "1993"], 1),
    Pregunta("¿Qué planeta es conocido como el planeta rojo?", ["Venus", "Júpiter", "Marte", "Mercurio"], 2),
    Pregunta("¿Quién escribió «Cien años de soledad»?", ["Borges", "Cortázar", "García Márquez", "Vargas Llosa"], 2),
    Pregunta("¿Cuál es el animal terrestre más rápido?", ["León", "Guepardo", "Antílope", "Caballo"], 1),
    Pregunta("¿Cuál es la capital de Australia?", ["Sídney", "Melbourne", "Canberra", "Perth"], 2),
    Pregunta("¿Qué gas respiramos principalmente?", ["Oxígeno", "Nitrógeno", "Hidrógeno", "Helio"], 1),
    Pregunta("¿Quién pintó la Mona Lisa?", ["Miguel Ángel", "Rafael", "Da Vinci", "Botticelli"], 2),
    Pregunta("¿Cuántos colores tiene el arcoíris según la tradición?", ["5", "6", "7", "8"], 2),
    Pregunta("¿Cuál es el océano más grande?", ["Atlántico", "Índico", "Pacífico", "Ártico"], 2),
    Pregunta("¿Cuántos huesos tiene el cuerpo humano adulto?", ["186", "206", "226", "246"], 1),
    Pregunta("¿Cuál es el país más grande del mundo?", ["China", "Canadá", "Rusia", "EE.UU."], 2),
    Pregunta("¿Qué moneda se usa en Japón?", ["Yuan", "Won", "Yen", "Ringgit"], 2),
    Pregunta("¿Quién dirigió «El Padrino»?", ["Scorsese", "Coppola", "Spielberg", "Tarantino"], 1),
    Pregunta("¿Cuál es el metal más abundante en la corteza terrestre?", ["Hierro", "Aluminio", "Cobre", "Oro"], 1),
    Pregunta("¿Cuántos lados tiene un hexágono?", ["5", "6", "7", "8"], 1),
    Pregunta("¿Cuál es el desierto más grande del mundo?", ["Sahara", "Gobi", "Antártico", "Atacama"], 2),
    Pregunta("¿En qué continente está Egipto?", ["Asia", "África", "Europa", "Oceanía"], 1),
    Pregunta("¿Quién escribió «El principito»?", ["Saint-Exupéry", "Verne", "Hugo", "Camus"], 0),
    Pregunta("¿Cuál es el hueso más largo del cuerpo humano?", ["Tibia", "Fémur", "Húmero", "Peroné"], 1),
    Pregunta("¿Qué red social nació primero?", ["Facebook", "Twitter", "YouTube", "Instagram"], 0),
    Pregunta("¿Cuál es la montaña más alta del mundo?", ["K2", "Everest", "Aconcagua", "Kilimanjaro"], 1),
    Pregunta("¿Qué idioma se habla en Brasil?", ["Español", "Portugués", "Italiano", "Francés"], 1),
    Pregunta("¿Cuántos corazones tiene un pulpo?", ["1", "2", "3", "4"], 2),
    Pregunta("¿Qué película ganó el Óscar a mejor película en 2023?", ["Oppenheimer", "Barbie", "Todo en todas partes", "Los Fabelman"], 0),
    Pregunta("¿Cuál es la velocidad de la luz aproximada?", ["300 km/s", "3.000 km/s", "300.000 km/s", "3.000.000 km/s"], 2),
    Pregunta("¿Qué órgano bombea la sangre?", ["Pulmón", "Hígado", "Corazón", "Riñón"], 2),
    Pregunta("¿Cuántos continentes hay?", ["5", "6", "7", "8"], 2),
    Pregunta("¿Qué país inventó el papel?", ["Egipto", "China", "Grecia", "India"], 1),
    Pregunta("¿Cuál es el ave más grande del mundo?", ["Águila", "Avestruz", "Cóndor", "Albatros"], 1),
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
            "try { "
            "$es = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and "
            "$_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'es' } | Select-Object -First 1; "
            "if ($es) { $s.SelectVoice($es.VoiceInfo.Name) } "
            "} catch { }; "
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

    fuente = lambda: discord.FFmpegPCMAudio(  # noqa: E731
        str(wav), executable=ruta_ffmpeg() or "ffmpeg", options=f"-af {FILTRO_RADIO}"
    )
    try:
        voz.play(fuente(), after=_fin)
    except discord.ClientException:
        voz.stop()
        await asyncio.sleep(0.3)
        voz.play(fuente(), after=_fin)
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
    def __init__(
        self,
        canal: discord.abc.Messageable,
        voz,
        preguntas: list[Pregunta],
        borrar: bool = True,
        espera: int = ESPERA_BORRADO,
    ) -> None:
        self.canal = canal
        self.voz = voz
        self.preguntas = preguntas
        self.jugadores: dict[int, Jugador] = {}
        self.activa = True
        self.ultima_ronda: "Ronda | None" = None
        self.borrar = borrar
        self.espera = espera
        self.mensajes: list = []

    def jugador(self, quien) -> Jugador:
        jugador = self.jugadores.get(quien.id)
        if jugador is None:
            jugador = Jugador(nombre=getattr(quien, "display_name", str(quien)))
            self.jugadores[quien.id] = jugador
        return jugador

    async def correr(self) -> None:
        guild_id = getattr(getattr(self.canal, "guild", None), "id", None)
        if estado is not None and guild_id is not None:
            estado.ocupar(guild_id, "trivia")
        try:
            await self._correr_preguntas()
        finally:
            if estado is not None and guild_id is not None:
                estado.liberar(guild_id, "trivia")

    async def _correr_preguntas(self) -> None:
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
            self.mensajes.append(aviso)
            frase = pregunta.texto.strip()
            if not frase.endswith(("?", "!", ".", "…")):
                frase += "."
            dicho = f"Pregunta {numero}. {frase} "
            for posicion, opcion in enumerate(pregunta.opciones, 1):
                dicho += f"Opción {posicion}: {opcion}. "
            await hablar(self.voz, dicho)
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
            final = await self.canal.send("Nadie jugó. La próxima será.")
            self.mensajes.append(final)
            if self.borrar:
                asyncio.create_task(self.limpiar())
            return
        orden = sorted(self.jugadores.values(), key=lambda j: (-j.puntos, -j.aciertos))
        lineas = []
        medallas = ["🥇", "🥈", "🥉"]
        for posicion, jugador in enumerate(orden[:10], 1):
            marca = medallas[posicion - 1] if posicion <= 3 else f"{posicion}."
            lineas.append(f"{marca} **{jugador.nombre}** — {jugador.puntos} pts ({jugador.aciertos} aciertos)")
        final = await self.canal.send(
            "🏁 **Fin de la trivia**\n" + "\n".join(lineas),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.mensajes.append(final)
        await hablar(self.voz, f"Fin de la trivia. Gana {orden[0].nombre} con {orden[0].puntos} puntos.")
        if self.borrar:
            asyncio.create_task(self.limpiar())

    async def limpiar(self) -> None:
        """Borra todo lo que dejo la partida. Deja la tabla un rato para leerla."""
        if self.espera > 0:
            await asyncio.sleep(self.espera)
        for mensaje in reversed(self.mensajes):
            try:
                await mensaje.delete()
            except Exception:  # noqa: BLE001
                pass
        self.mensajes.clear()


TEMARIOS = ("mezcla", "musica", "anime", "deporte", "argentina", "general")


def armar(cantidad: int = 10, temario: str = "mezcla") -> list[Pregunta]:
    """Devuelve preguntas del temario pedido. Si no alcanzan, completa con otras."""
    cantidad = max(1, min(cantidad, MAXIMO))
    temario = (temario or "mezcla").strip().lower()
    if temario in ("música", "musica"):
        temario = "musica"
    if temario not in TEMARIOS:
        temario = "mezcla"
    if temario == "mezcla":
        return random.sample(PREGUNTAS, min(cantidad, len(PREGUNTAS)))
    elegidas = [p for p in PREGUNTAS if p.temario == temario]
    random.shuffle(elegidas)
    if len(elegidas) >= cantidad:
        return elegidas[:cantidad]
    resto = [p for p in PREGUNTAS if p.temario != temario]
    random.shuffle(resto)
    return (elegidas + resto)[:cantidad]
