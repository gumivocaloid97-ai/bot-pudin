"""Quien tiene el reproductor de voz de cada servidor.

La musica y la trivia comparten un solo voice_client: si las dos reproducen a
la vez, la que arranca segunda le corta el audio a la otra. Con este registro
la trivia toma el turno mientras dura la partida y la musica espera.
"""

_ocupados: dict[int, str] = {}


def ocupar(guild_id: int, quien: str) -> None:
    _ocupados[guild_id] = quien


def liberar(guild_id: int, quien: str) -> None:
    if _ocupados.get(guild_id) == quien:
        _ocupados.pop(guild_id, None)


def ocupado_por(guild_id: int) -> str | None:
    return _ocupados.get(guild_id)
