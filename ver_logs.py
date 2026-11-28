"""Registros en vivo en el navegador. Anda aunque el bot este apagado.

Levanta un servidor chiquito en 127.0.0.1:8788 y abre la pagina. Lee los
archivos del disco, asi que no necesita que el bot este vivo.
"""

from __future__ import annotations

import json
import webbrowser
from pathlib import Path

from aiohttp import web

CARPETA = Path(__file__).resolve().parent
PUERTO = 8788

ARCHIVOS = (
    ("bot.log", "Bot"),
    ("supervisor.log", "Supervisor"),
    ("arranques.txt", "Arranques"),
    ("crasheo.txt", "Crash"),
    ("panel.log", "Panel"),
)

PERMITIDOS = {nombre for nombre, _ in ARCHIVOS}

LINEAS = 400
PEDAZO = 192 * 1024

PAGINA = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>Registros del Bot Pudin</title>
<style>
  :root {
    --fondo:#101216; --panel:#181b21; --panel2:#1f232b; --borde:#2a2f39;
    --texto:#e8eaee; --tenue:#8b93a1; --caramelo:#f6c48a; --verde:#3ecf8e;
    --amarillo:#f5a623; --rojo:#e5484d;
  }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--fondo); color:var(--texto);
         font-family:'Segoe UI',system-ui,sans-serif; height:100vh; display:flex; flex-direction:column; }
  header { display:flex; align-items:center; gap:14px; padding:14px 16px 8px; }
  h1 { font-size:13px; letter-spacing:.14em; color:var(--tenue); margin:0; font-weight:700; }
  .latido { margin-left:auto; font-size:12px; color:var(--tenue); }
  .latido b { color:var(--verde); }
  nav { display:flex; gap:6px; padding:0 16px; flex-wrap:wrap; }
  nav button { font:600 12px 'Segoe UI',sans-serif; padding:7px 12px; cursor:pointer;
    background:var(--panel); color:var(--texto); border:0; }
  nav button.activo { background:var(--panel2); color:var(--caramelo); }
  main { flex:1; margin:8px 16px 0; background:var(--panel); border:1px solid var(--borde);
         display:flex; overflow:hidden; }
  pre { margin:0; padding:10px 12px; overflow:auto; flex:1;
        font-family:Consolas,monospace; font-size:12.5px; line-height:1.45; white-space:pre; }
  footer { display:flex; gap:8px; padding:10px 16px 14px; }
  footer button { font:600 12px 'Segoe UI',sans-serif; padding:7px 12px; cursor:pointer;
    background:var(--panel2); color:var(--texto); border:0; }
  .rojo { color:#ff8b8e; } .amarillo { color:#ffc46b; } .caramelo { color:var(--caramelo); }
  .verde { color:var(--verde); } .vacio { color:var(--tenue); font-style:italic; }
</style>
</head>
<body>
<header>
  <h1>REGISTROS EN VIVO</h1>
  <span class="latido" id="latido">esperando…</span>
</header>
<nav id="pestanas"></nav>
<main><pre id="salida"></pre></main>
<footer>
  <button id="pausa">Pausar</button>
  <button id="copiar">Copiar todo</button>
  <button id="abajo">Ir al final</button>
  <button id="limpiar">Vaciar archivo</button>
</footer>
<script>
const ARCHIVOS = __ARCHIVOS__;
let actual = ARCHIVOS[0][0], pausado = false, ultimo = "";

const pestanas = document.getElementById('pestanas');
for (const [archivo, rotulo] of ARCHIVOS) {
  const b = document.createElement('button');
  b.textContent = rotulo;
  b.dataset.archivo = archivo;
  b.onclick = () => { actual = archivo; marcar(); ultimo = ''; revisar(); };
  pestanas.appendChild(b);
}
function marcar() {
  for (const b of pestanas.children) b.className = b.dataset.archivo === actual ? 'activo' : '';
}
marcar();

function escapar(t) {
  return t.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}
function pintarLinea(linea) {
  const bajo = linea.toLowerCase();
  let clase = '';
  if (bajo.includes('ya hay otro bot pudin')) clase = 'amarillo';
  else if (bajo.includes('traceback') || bajo.includes('fatal') || bajo.includes('crash')) clase = 'rojo';
  else if (bajo.includes('reinici') || bajo.includes('lance el bot')) clase = 'caramelo';
  else if (bajo.includes('conectado') || bajo.includes('listo')) clase = 'verde';
  return clase ? '<span class="' + clase + '">' + escapar(linea) + '</span>' : escapar(linea);
}

async function revisar() {
  if (pausado) return;
  try {
    const r = await fetch('datos?archivo=' + encodeURIComponent(actual), {cache:'no-store'});
    const datos = await r.json();
    const salida = document.getElementById('salida');
    const texto = datos.lineas.join('\\n');
    if (texto !== ultimo) {
      const pegadoAbajo = salida.scrollTop + salida.clientHeight >= salida.scrollHeight - 40;
      salida.innerHTML = datos.lineas.length
        ? datos.lineas.map(pintarLinea).join('\\n')
        : '<span class="vacio">' + (datos.existe ? 'archivo vacío' : 'todavía no existe este archivo') + '</span>';
      if (pegadoAbajo) salida.scrollTop = salida.scrollHeight;
      ultimo = texto;
    }
    document.getElementById('latido').innerHTML =
      '<b>●</b> en vivo · ' + datos.lineas.length + ' líneas · ' + new Date().toLocaleTimeString('es-AR');
  } catch (e) {
    document.getElementById('latido').textContent = 'sin conexión con el visor';
  }
}

document.getElementById('pausa').onclick = (e) => {
  pausado = !pausado;
  e.target.textContent = pausado ? 'Seguir' : 'Pausar';
};
document.getElementById('copiar').onclick = async () => {
  await navigator.clipboard.writeText(document.getElementById('salida').innerText);
  document.getElementById('latido').textContent = 'copiado al portapapeles';
};
document.getElementById('abajo').onclick = () => {
  const s = document.getElementById('salida');
  s.scrollTop = s.scrollHeight;
};
document.getElementById('limpiar').onclick = async () => {
  if (!confirm('¿Vaciar ' + actual + '? Se pierde lo que tiene adentro.')) return;
  await fetch('limpiar?archivo=' + encodeURIComponent(actual), {method:'POST'});
  ultimo = ''; revisar();
};
setInterval(revisar, 1000);
revisar();
</script>
</body>
</html>
"""


def ultimas(nombre: str) -> tuple[list[str], bool]:
    """Las ultimas lineas del archivo y si existe."""
    ruta = CARPETA / Path(nombre).name
    if not ruta.exists():
        return [], False
    try:
        with ruta.open("rb") as archivo:
            archivo.seek(0, 2)
            tam = archivo.tell()
            archivo.seek(max(0, tam - PEDAZO))
            texto = archivo.read().decode("utf-8", "replace")
    except OSError:
        return [], True
    return texto.splitlines()[-LINEAS:], True


async def pagina(_peticion: web.Request) -> web.Response:
    return web.Response(
        text=PAGINA.replace("__ARCHIVOS__", json.dumps(ARCHIVOS)),
        content_type="text/html",
    )


async def datos(peticion: web.Request) -> web.Response:
    nombre = Path(peticion.query.get("archivo", ARCHIVOS[0][0])).name
    if nombre not in PERMITIDOS:
        return web.json_response({"existe": False, "lineas": [], "error": "archivo no permitido"})
    lineas, existe = ultimas(nombre)
    return web.json_response({"archivo": nombre, "existe": existe, "lineas": lineas})


async def limpiar(peticion: web.Request) -> web.Response:
    nombre = Path(peticion.query.get("archivo", "")).name
    if nombre not in PERMITIDOS:
        return web.json_response({"ok": False, "error": "archivo no permitido"}, status=400)
    ruta = CARPETA / nombre
    try:
        ruta.write_text("", encoding="utf-8")
        return web.json_response({"ok": True})
    except OSError as error:
        return web.json_response({"ok": False, "error": str(error)}, status=500)


def main() -> None:
    app = web.Application()
    app.router.add_get("/", pagina)
    app.router.add_get("/datos", datos)
    app.router.add_post("/limpiar", limpiar)
    print(f"  Registros en vivo: http://127.0.0.1:{PUERTO}")
    try:
        webbrowser.open(f"http://127.0.0.1:{PUERTO}/")
    except Exception:  # noqa: BLE001
        pass
    web.run_app(app, host="127.0.0.1", port=PUERTO, print=None)


if __name__ == "__main__":
    main()
