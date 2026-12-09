"""Herramientas que la IA puede usar sobre el servidor.

Tres candados, todos en `ejecutar()`:

1. El servidor tiene que ser Pudines. La Secta del Vicio no se toca.
2. El que pide tiene que ser administrador de verdad en Discord. No alcanza
   con que la IA diga que si: el permiso se mira en el autor del mensaje.
3. Cada herramienta valida sus propios datos antes de tocar nada.

Nunca se confia en el texto que manda el modelo: nombres y argumentos se
resuelven contra los objetos reales del servidor.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from datetime import timedelta

import discord

log = logging.getLogger("pudin")

PUDINES_ID = 1575699459680112721

INSTRUCCIONES = """
Tenés herramientas para mirar y tocar el servidor de Discord. Usalas cuando el
pedido sea sobre el servidor (roles, canales, miembros, permisos, mensajes).

Reglas:
- Contestá en el mismo canal donde te hablan. Nunca mandes a nadie a otro canal
  ni le digas dónde preguntar.
- Mirá antes de tocar: si te piden cambiar algo, primero usá la herramienta de
  lectura que corresponda y confirmá que existe.
- Una cosa por vez. No inventes nombres: si no aparece, decilo.
- Después de actuar, contá en una o dos frases qué hiciste.
- Los canales de voz también tienen chat: si te piden borrar o mandar mensajes
  en uno, se puede igual que en un canal de texto.
- Si te piden algo para lo que no tenés herramienta, decilo en una sola frase:
  "eso no lo puedo hacer todavía". No des vueltas ni listes lo que sí podés.
- Si el pedido no es sobre el servidor, no uses herramientas: contestá normal.
"""


def puede(autor, guild) -> bool:
    """True si este autor puede pedir acciones del servidor."""
    if guild is None or getattr(guild, "id", None) != PUDINES_ID:
        return False
    permisos = getattr(autor, "guild_permissions", None)
    return bool(permisos is not None and permisos.administrator)


# ---------------------------------------------------------------- lectura


def _estado_servidor(guild, autor, args) -> str:
    return (
        f"{guild.name}: {guild.member_count} miembros, "
        f"{len(guild.text_channels)} canales de texto, "
        f"{len(guild.voice_channels)} de voz, "
        f"{len(guild.roles)} roles, "
        f"{guild.premium_subscription_count} boosts."
    )


def _listar_roles(guild, autor, args) -> str:
    filas = []
    for rol in sorted(guild.roles, key=lambda r: r.position, reverse=True):
        if rol.is_default():
            continue
        marcas = []
        if rol.permissions.administrator:
            marcas.append("admin")
        if rol.hoist:
            marcas.append("se muestra aparte")
        extra = f" ({', '.join(marcas)})" if marcas else ""
        filas.append(f"- {rol.name}: {len(rol.members)} miembros{extra}")
    return "\n".join(filas[:40]) or "No hay roles."


def _listar_canales(guild, autor, args) -> str:
    tipos = {discord.ChannelType.text: "texto", discord.ChannelType.voice: "voz"}
    filas = []
    for canal in guild.channels:
        tipo = tipos.get(getattr(canal, "type", None))
        if tipo is None:
            continue
        categoria = getattr(canal, "category", None)
        filas.append(f"- #{canal.name} ({tipo}, {categoria.name if categoria else 'sin categoría'})")
    return "\n".join(filas[:60]) or "No hay canales."


def _buscar_miembro(guild, autor, args) -> str:
    texto = str(args.get("texto", "")).strip().lower()
    if not texto:
        return "Falta el texto a buscar."
    encontrados = [
        m for m in guild.members
        if texto in m.name.lower() or texto in (m.display_name or "").lower()
    ][:10]
    if not encontrados:
        return f"No encontré a nadie que se parezca a «{texto}»."
    filas = []
    for miembro in encontrados:
        roles = [r.name for r in miembro.roles if not r.is_default()][:4]
        filas.append(f"- {miembro.display_name} (@{miembro.name}): {', '.join(roles) or 'sin roles'}")
    return "\n".join(filas)


def _ver_permisos(guild, autor, args) -> str:
    nombre = str(args.get("rol", "")).strip()
    rol = _rol(guild, nombre)
    if rol is None:
        return f"No existe el rol «{nombre}». Los que hay: {', '.join(r.name for r in guild.roles if not r.is_default())[:300]}"
    activos = [p.replace("_", " ") for p, valor in rol.permissions if valor]
    if not activos:
        return f"El rol {rol.name} no tiene permisos activos."
    return f"{rol.name} ({len(rol.members)} miembros): " + ", ".join(activos[:30])


# ---------------------------------------------------------------- acciones


async def _mandar_mensaje(guild, autor, args) -> str:
    nombre = str(args.get("canal", "")).strip().lstrip("#")
    texto = str(args.get("texto", "")).strip()
    if not texto:
        return "Falta el texto del mensaje."
    canal = _buscar(_canales_chat(guild), nombre)
    if canal is None:
        return f"No encontré el canal «{nombre}». Los que hay: {_nombres(_canales_chat(guild))}"
    if not canal.permissions_for(guild.me).send_messages:
        return f"No puedo escribir en #{canal.name}."
    enviado = await canal.send(
        texto[:2000], allowed_mentions=discord.AllowedMentions.none()
    )
    return f"Mensaje enviado en #{canal.name} (id {enviado.id})."


async def _crear_canal(guild, autor, args) -> str:
    nombre = str(args.get("nombre", "")).strip()
    tipo = str(args.get("tipo", "texto")).strip().lower()
    if not nombre:
        return "Falta el nombre del canal."
    if tipo not in ("texto", "voz"):
        return "El tipo tiene que ser 'texto' o 'voz'."
    if _canal(guild, nombre) is not None:
        return f"Ya existe un canal con el nombre «{nombre}»."
    if tipo == "voz":
        nuevo = await guild.create_voice_channel(nombre[:100])
    else:
        nuevo = await guild.create_text_channel(nombre[:100])
    return f"Canal {tipo} creado: #{nuevo.name}."


async def _borrar_mensajes(guild, autor, args) -> str:
    nombre = str(args.get("canal", "")).strip().lstrip("#")
    try:
        cantidad = int(args.get("cantidad", 50))
    except (TypeError, ValueError):
        cantidad = 50
    cantidad = max(1, min(cantidad, 100))
    canal = _buscar(_canales_chat(guild), nombre)
    if canal is None:
        return f"No encontré el canal «{nombre}». Los que hay: {_nombres(_canales_chat(guild))}"

    permisos = canal.permissions_for(guild.me)
    faltan = [
        etiqueta for etiqueta, ok in (
            ("Ver el canal", permisos.view_channel),
            ("Leer el historial", permisos.read_message_history),
            ("Borrar mensajes", permisos.manage_messages),
        ) if not ok
    ]
    if faltan:
        return (
            f"No puedo borrar en #{canal.name}: me falta «{', '.join(faltan)}». "
            "Se arregla en Discord: Ajustes del servidor > Roles > el rol del bot, "
            "o los permisos de ese canal."
        )

    motivo = f"pedido por {autor} via IA"
    try:
        borrados = await canal.purge(limit=cantidad, reason=motivo)
    except discord.HTTPException as error:
        # el borrado masivo no acepta mensajes de mas de 14 dias: de a uno
        borrados = []
        async for mensaje in canal.history(limit=cantidad):
            try:
                await mensaje.delete()
                borrados.append(mensaje)
            except discord.HTTPException:
                continue
        if not borrados:
            return f"Discord no me dejó borrar en #{canal.name}: {error.text or error.status}."
    return f"Borrados {len(borrados)} mensajes de #{canal.name}."


async def _renombrar_canal(guild, autor, args) -> str:
    nombre = str(args.get("canal", "")).strip().lstrip("#")
    nuevo = _nombre_limpio(args.get("nuevo", ""))
    canal = _buscar(list(guild.channels), nombre)
    if canal is None:
        return f"No encontré el canal «{nombre}»."
    if not nuevo:
        return "El nombre nuevo quedó vacío: pasame letras."
    if nuevo == canal.name:
        return f"#{canal.name} ya se llama así."
    antes = canal.name
    await canal.edit(name=nuevo, reason=f"pedido por {autor} via IA")
    return f"#{antes} ahora se llama #{nuevo}."


async def _limpiar_nombres(guild, autor, args) -> str:
    cambios = []
    fallas = []
    for canal in guild.channels:
        antes = canal.name
        limpio = _nombre_limpio(antes)
        if not limpio or limpio == antes:
            continue
        try:
            await canal.edit(name=limpio, reason=f"pedido por {autor} via IA")
            cambios.append(f"{antes} -> {limpio}")
        except discord.HTTPException as error:
            fallas.append(f"{antes}: {error.status}")
    if not cambios and not fallas:
        return "Los nombres ya estaban limpios."
    partes = [f"Renombré {len(cambios)} canales."]
    if cambios:
        partes.append("; ".join(cambios[:20]))
    if fallas:
        partes.append(f"Fallaron {len(fallas)}: " + "; ".join(fallas[:10]))
    return " ".join(partes)


async def _diagnostico_canal(guild, autor, args) -> str:
    nombre = str(args.get("canal", "")).strip().lstrip("#")
    canal = _buscar(_canales_chat(guild), nombre)
    if canal is None:
        return f"No encontré el canal «{nombre}». Los que hay: {_nombres(_canales_chat(guild))}"
    permisos = canal.permissions_for(guild.me)
    claves = [
        ("ver el canal", permisos.view_channel),
        ("leer historial", permisos.read_message_history),
        ("borrar mensajes", permisos.manage_messages),
        ("mandar mensajes", permisos.send_messages),
        ("gestionar canales", permisos.manage_channels),
        ("mencionar a todos", permisos.mention_everyone),
    ]
    estado = ", ".join(f"{'sí' if ok else 'NO'} {nombre_p}" for nombre_p, ok in claves)
    return f"En #{canal.name}: {estado}."


async def _mover_miembro(guild, autor, args) -> str:
    miembro = _miembro(guild, str(args.get("miembro", "")))
    if miembro is None:
        return f"No encontré al miembro «{args.get('miembro')}»."
    nombre = str(args.get("canal", "")).strip().lstrip("#")
    canal = _canal_voz(guild, nombre)
    if canal is None:
        return f"No encontré el canal de voz «{nombre}». Los que hay: {_nombres(guild.voice_channels)}"
    if miembro.voice is None:
        return f"{miembro.display_name} no está en ningún canal de voz."
    await miembro.move_to(canal, reason=f"pedido por {autor} via IA")
    return f"Moví a {miembro.display_name} a {canal.name}."


async def _silenciar(guild, autor, args) -> str:
    miembro = _miembro(guild, str(args.get("miembro", "")))
    if miembro is None:
        return f"No encontré al miembro «{args.get('miembro')}»."
    if miembro.id == autor.id:
        return "No te voy a silenciar a vos mismo."
    if miembro.guild_permissions.administrator:
        return f"{miembro.display_name} es administrador: no lo puedo silenciar."
    try:
        minutos = int(args.get("minutos", 10))
    except (TypeError, ValueError):
        minutos = 10
    minutos = max(1, min(minutos, 1440))
    hasta = discord.utils.utcnow() + timedelta(minutes=minutos)
    await miembro.timeout(hasta, reason=f"pedido por {autor} via IA")
    return f"Silencié a {miembro.display_name} por {minutos} minutos."


async def _dar_rol(guild, autor, args) -> str:
    miembro, rol, error = _miembro_y_rol(guild, args)
    if error:
        return error
    if rol in miembro.roles:
        return f"{miembro.display_name} ya tiene el rol {rol.name}."
    await miembro.add_roles(rol, reason=f"pedido por {autor} via IA")
    return f"Le di el rol {rol.name} a {miembro.display_name}."


async def _quitar_rol(guild, autor, args) -> str:
    miembro, rol, error = _miembro_y_rol(guild, args)
    if error:
        return error
    if rol not in miembro.roles:
        return f"{miembro.display_name} no tiene el rol {rol.name}."
    await miembro.remove_roles(rol, reason=f"pedido por {autor} via IA")
    return f"Le saqué el rol {rol.name} a {miembro.display_name}."


# ---------------------------------------------------------------- ayudantes


def _normalizar(texto) -> str:
    """Deja solo letras, numeros y espacios.

    Los nombres de canal suelen traer emojis, apostrofos o caracteres de ancho
    cero adelante (Discord los acepta), y comparar el nombre crudo nunca
    coincide con lo que escribe la persona.
    """
    limpio = unicodedata.normalize("NFKD", str(texto or ""))
    limpio = "".join(c for c in limpio if not unicodedata.combining(c))
    limpio = re.sub(r"[^\w\s]", " ", limpio)
    return re.sub(r"\s+", " ", limpio).strip().lower()


def _buscar(objetos, nombre, campos=("name",)):
    """Exacto primero, despues por "contiene". Compara normalizado."""
    buscado = _normalizar(nombre)
    if not buscado:
        return None
    for objeto in objetos:
        for campo in campos:
            if _normalizar(getattr(objeto, campo, "")) == buscado:
                return objeto
    for objeto in objetos:
        for campo in campos:
            if buscado in _normalizar(getattr(objeto, campo, "")):
                return objeto
    return None


def _nombre_limpio(nombre) -> str:
    """Nombre de canal sin emojis, caracteres invisibles ni apostrofos.

    Discord ya pasa espacios a guiones y todo a minusculas al renombrar, asi
    que dejamos el nombre listo para que quede igual que lo que se ve.
    """
    limpio = unicodedata.normalize("NFC", str(nombre or ""))
    limpio = "".join(c for c in limpio if unicodedata.category(c)[0] not in ("C", "S"))
    limpio = re.sub(r"[^\w\s-]", "", limpio)
    limpio = re.sub(r"[\s_]+", "-", limpio).strip("-").lower()
    return limpio[:100]


def _canales_chat(guild) -> list:
    """Canales con chat: texto, voz y escenario.

    Los canales de voz de Discord tienen su propio chat, y la gente escribe ahi
    todo el tiempo. Dejarlos afuera hacia que "sala de espera" no existiera.
    """
    canales = list(guild.text_channels)
    for extra in (getattr(guild, "voice_channels", []), getattr(guild, "stage_channels", [])):
        canales.extend(extra)
    return canales


def _nombres(objetos, tope=20) -> str:
    return ", ".join(f"#{o.name}" for o in objetos[:tope])


def _rol(guild, nombre: str):
    return _buscar(list(guild.roles), (nombre or "").lstrip("@"))


def _canal_voz(guild, nombre: str):
    return _buscar(list(guild.voice_channels), (nombre or "").lstrip("#"))


def _miembro(guild, texto: str):
    return _buscar(list(guild.members), (texto or "").lstrip("@"), ("name", "display_name"))


def _miembro_y_rol(guild, args):
    miembro = _miembro(guild, str(args.get("miembro", "")))
    if miembro is None:
        return None, None, f"No encontré al miembro «{args.get('miembro')}»."
    rol = _rol(guild, str(args.get("rol", "")))
    if rol is None:
        return None, None, f"No encontré el rol «{args.get('rol')}». Los que hay: {', '.join(r.name for r in guild.roles if not r.is_default())[:300]}"
    if rol.is_default() or rol.managed:
        return None, None, f"El rol {rol.name} no se puede asignar a mano."
    if rol >= guild.me.top_role:
        return None, None, f"No puedo tocar el rol {rol.name}: está por encima mío."
    return miembro, rol, None


def _esquema(nombre: str, descripcion: str, propiedades: dict, obligatorios: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": nombre,
            "description": descripcion,
            "parameters": {
                "type": "object",
                "properties": propiedades,
                "required": obligatorios,
            },
        },
    }


HERRAMIENTAS = [
    _esquema("estado_servidor", "Resumen del servidor: miembros, canales, roles, boosts.", {}, []),
    _esquema("listar_roles", "Lista los roles con cuántos miembros tiene cada uno.", {}, []),
    _esquema("listar_canales", "Lista los canales con su tipo y categoría.", {}, []),
    _esquema(
        "buscar_miembro", "Busca miembros por nombre o apodo.",
        {"texto": {"type": "string", "description": "Parte del nombre o apodo"}}, ["texto"],
    ),
    _esquema(
        "ver_permisos", "Muestra los permisos activos de un rol.",
        {"rol": {"type": "string", "description": "Nombre del rol"}}, ["rol"],
    ),
    _esquema(
        "mandar_mensaje", "Manda un mensaje a un canal de texto.",
        {
            "canal": {"type": "string", "description": "Nombre del canal, sin #"},
            "texto": {"type": "string", "description": "Contenido del mensaje"},
        },
        ["canal", "texto"],
    ),
    _esquema(
        "crear_canal", "Crea un canal de texto o de voz.",
        {
            "nombre": {"type": "string"},
            "tipo": {"type": "string", "enum": ["texto", "voz"]},
        },
        ["nombre"],
    ),
    _esquema(
        "borrar_mensajes", "Borra los últimos mensajes de un canal de texto.",
        {
            "canal": {"type": "string", "description": "Nombre del canal, sin #"},
            "cantidad": {"type": "integer", "description": "Cuántos borrar (1 a 100)"},
        },
        ["canal"],
    ),
    _esquema(
        "renombrar_canal", "Cambia el nombre de un canal, dejándolo limpio.",
        {"canal": {"type": "string"}, "nuevo": {"type": "string"}},
        ["canal", "nuevo"],
    ),
    _esquema(
        "limpiar_nombres",
        "Saca emojis, apóstrofos y caracteres invisibles del nombre de TODOS los canales.",
        {}, [],
    ),
    _esquema(
        "diagnostico_canal", "Muestra qué permisos tiene el bot en un canal.",
        {"canal": {"type": "string"}}, ["canal"],
    ),
    _esquema(
        "mover_miembro", "Mueve a alguien que ya está en voz a otro canal de voz.",
        {"miembro": {"type": "string"}, "canal": {"type": "string"}},
        ["miembro", "canal"],
    ),
    _esquema(
        "silenciar", "Silencia (timeout) a un miembro por unos minutos.",
        {
            "miembro": {"type": "string"},
            "minutos": {"type": "integer", "description": "1 a 1440"},
        },
        ["miembro"],
    ),
    _esquema(
        "dar_rol", "Le da un rol a un miembro.",
        {"miembro": {"type": "string"}, "rol": {"type": "string"}},
        ["miembro", "rol"],
    ),
    _esquema(
        "quitar_rol", "Le saca un rol a un miembro.",
        {"miembro": {"type": "string"}, "rol": {"type": "string"}},
        ["miembro", "rol"],
    ),
]

EJECUTORAS = {
    "estado_servidor": _estado_servidor,
    "listar_roles": _listar_roles,
    "listar_canales": _listar_canales,
    "buscar_miembro": _buscar_miembro,
    "ver_permisos": _ver_permisos,
    "mandar_mensaje": _mandar_mensaje,
    "crear_canal": _crear_canal,
    "borrar_mensajes": _borrar_mensajes,
    "renombrar_canal": _renombrar_canal,
    "limpiar_nombres": _limpiar_nombres,
    "diagnostico_canal": _diagnostico_canal,
    "mover_miembro": _mover_miembro,
    "silenciar": _silenciar,
    "dar_rol": _dar_rol,
    "quitar_rol": _quitar_rol,
}

MUTANTES = frozenset({
    "mandar_mensaje", "crear_canal", "dar_rol", "quitar_rol",
    "borrar_mensajes", "mover_miembro", "silenciar",
    "renombrar_canal", "limpiar_nombres",
})


async def ejecutar(nombre: str, guild, autor, argumentos: dict | None = None) -> str:
    """Corre una herramienta. Devuelve texto para que lo lea el modelo."""
    if not puede(autor, guild):
        log.warning("IA: %s pidió %s sin ser admin de Pudines", autor, nombre)
        return "No autorizado: solo un administrador de Pudines puede hacer esto."

    ejecutora = EJECUTORAS.get(nombre)
    if ejecutora is None:
        return f"No existe la herramienta «{nombre}»."

    argumentos = argumentos if isinstance(argumentos, dict) else {}
    if nombre in MUTANTES:
        log.info("IA: %s ejecuta %s %s", autor, nombre, argumentos)

    try:
        resultado = ejecutora(guild, autor, argumentos)
        if hasattr(resultado, "__await__"):
            resultado = await resultado
        return str(resultado)[:2000]
    except discord.Forbidden:
        return f"Discord no me dejó hacer {nombre}: me faltan permisos."
    except discord.HTTPException as error:
        return f"Discord rechazó {nombre}: {error.text or error.status}."
    except Exception as error:  # noqa: BLE001
        log.error("IA: falló %s: %s", nombre, error)
        return f"Falló {nombre}: {error}"
