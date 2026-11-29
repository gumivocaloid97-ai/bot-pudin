"""Plugin de ejemplo: copialo y armá el tuyo.

Todo archivo .py que pongas en esta carpeta se carga solo cuando arranca el bot
(o cuando apretás "Recargar plugins" en el panel).

Reglas:
  - Tiene que haber una función `cargar(entorno)`.
  - Los comandos se registran en `entorno.tree` como cualquier slash command.
  - Si algo falla, el bot lo anota y sigue andando.
  - Los mensajes al canal de registro van con `await entorno.avisar(...)`.

Probá: /ejemplo y /dado
"""

DESCRIPCION = "Comandos de muestra para copiar y armar los tuyos"


def cargar(entorno) -> None:
    import random

    arbol = entorno.tree

    @arbol.command(name="ejemplo", description="Comando de muestra que viene con el bot")
    async def ejemplo(interaction) -> None:
        await interaction.response.send_message(
            "Este comando sale de `comandos/ejemplo.py`. Copiá ese archivo y armá el tuyo. 🍮"
        )

    @arbol.command(name="dado", description="Tira un dado de los de verdad")
    async def dado(interaction) -> None:
        await interaction.response.send_message(f"🎲 Salió un **{random.randint(1, 6)}**.")

    entorno.log.info("plugin de ejemplo listo (%s)", entorno.nombre)
