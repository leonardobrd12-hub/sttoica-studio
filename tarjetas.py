"""
Tarjetas de Sttoica Studio para historias de Instagram (1080 x 1920).

- calendario_png: los días que la alumna vino en el mes.
- placa_png y editor_foto_html: la foto de la alumna con los datos de su última clase. La tarjeta se arma
  en su celular; la foto no se sube ni se guarda en ningún lado.
"""
import base64
import calendar
import json
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ANCHO, ALTO = 1080, 1920
GUINDA, CREMA, ROSA = "#4A1525", "#F8F6F0", "#E7BBC5"
GUINDA_SUAVE, GRIS_ROSA, LINEA = "#6E4450", "#7D5F67", "#8A4A5B"

# Frase según las clases del mes: (desde cuántas clases, emoji, frase). Puedes cambiar números y frases.
# Si cambias un emoji, hay que agregarlo también a EmojisSttoica.ttf, que solo trae estos cinco.
FRASES = [(1, "🌱", "En marcha"), (4, "✨", "Entusiasta"), (7, "💪", "Constante"),
          (10, "🔥", "Imparable"), (14, "👑", "Legendaria")]
CARPETA = Path(__file__).parent
PLACA_X, PLACA_Y, PLACA_ANCHO, PLACA_ALTO = 80, 1160, 920, 500  # recuadro de datos sobre la foto


def _sans(tam: int, peso: int = 400):
    try:
        f = ImageFont.truetype(str(CARPETA / "HankenGrotesk.ttf"), tam)
        f.set_variation_by_axes([peso])
        return f
    except Exception:
        return ImageFont.load_default(tam)


def _titular(tam: int):
    try:
        return ImageFont.truetype(str(CARPETA / "Marcellus-Regular.ttf"), tam)
    except Exception:
        return _sans(tam)


def frase_del_mes(clases: int):
    """(emoji, frase) que le toca por sus clases del mes."""
    return next(((e, f) for desde, e, f in reversed(FRASES) if clases >= desde), FRASES[0][1:])


def _ajustar(d, texto, hacer_fuente, tam, ancho):
    """La fuente más grande (hasta tam) con la que el texto cabe en ese ancho."""
    f = hacer_fuente(tam)
    while d.textlength(texto, font=f) > ancho and tam > 24:
        tam -= 4
        f = hacer_fuente(tam)
    return f


def _marca(d, x, y, tam, color):
    """STTOICA STUDIO con las letras separadas; y es la línea base."""
    f = _titular(tam)
    for ch in "STTOICA STUDIO":
        d.text((x, y), ch, font=f, fill=color, anchor="ls")
        x += d.textlength(ch, font=f) + tam * 0.18


def _png(img) -> bytes:
    salida = BytesIO()
    img.convert("RGB").save(salida, "PNG")
    return salida.getvalue()


def calendario_png(nombre: str, anio: int, mes: int, nombre_mes: str, fechas: list) -> bytes:
    """fechas: una por cada clase a la que asistió (si vino dos veces en un día, la fecha se repite)."""
    img = Image.new("RGB", (ANCHO, ALTO), CREMA)
    d = ImageDraw.Draw(img)
    del_mes = [f for f in fechas if (f.year, f.month) == (anio, mes)]
    vino, n = {f.day for f in del_mes}, len(del_mes)

    titulo = nombre_mes.capitalize()
    d.text((84, 408), titulo, font=_ajustar(d, titulo, _titular, 188, 910), fill=GUINDA, anchor="ls")
    frase = f"Así se movió {nombre} este mes"
    d.text((90, 524), frase, font=_ajustar(d, frase, _sans, 46, 900), fill=GUINDA_SUAVE, anchor="ls")

    semanas = calendar.Calendar(firstweekday=0).monthdayscalendar(anio, mes)
    paso = 130 if len(semanas) <= 5 else 110  # los meses de 6 semanas van un poco más juntos
    radio = 58 if len(semanas) <= 5 else 50
    centro = lambda c: 78 + 132 * c + 66  # noqa: E731
    for c, letra in enumerate("LMMJVSD"):
        d.text((centro(c), 626), letra, font=_sans(34, 600), fill=GUINDA_SUAVE, anchor="mm")
    # Los círculos se dibujan al triple y se reducen, para que el borde quede liso
    lado = radio * 2
    punto = Image.new("L", (lado * 3, lado * 3), 0)
    ImageDraw.Draw(punto).ellipse((0, 0, lado * 3 - 1, lado * 3 - 1), fill=255)
    punto = punto.resize((lado, lado), Image.LANCZOS)
    for fila, semana in enumerate(semanas):
        for c, dia in enumerate(semana):
            if not dia:
                continue
            x, y = centro(c), 722 + paso * fila
            if dia in vino:
                img.paste(GUINDA, (x - radio, y - radio), punto)
            d.text((x, y), str(dia), font=_sans(46, 800 if dia in vino else 400),
                   fill="#FFFFFF" if dia in vino else GRIS_ROSA, anchor="mm")

    f = _sans(230, 800)
    d.text((82, 1562), str(n), font=f, fill=GUINDA, anchor="ls")
    x = 82 + d.textlength(str(n), font=f) + 22
    d.text((x, 1504), "clase" if n == 1 else "clases", font=_sans(50, 600), fill=GUINDA, anchor="ls")
    d.text((x, 1562), "este mes", font=_sans(50, 600), fill=GUINDA, anchor="ls")
    emoji, frase = frase_del_mes(n)
    try:  # emoji de un solo color, en guinda como el resto de la tarjeta
        d.text((990 - d.textlength(frase, font=_sans(56, 800)) / 2, 1470), emoji, font=ImageFont.truetype(str(CARPETA / "EmojisSttoica.ttf"), 112), fill=GUINDA, anchor="ms")
    except Exception:
        pass  # sin el archivo de emojis, sale solo la frase
    d.text((990, 1562), frase, font=_sans(56, 800), fill=GUINDA, anchor="rs")
    _marca(d, 90, 1660, 40, GUINDA)
    return _png(img)


def placa_png(total: int, este_mes: int, racha: int, fecha_txt: str) -> bytes:
    """El recuadro guinda con los datos de la clase, con fondo transparente para ponerlo sobre la foto."""
    ancho, alto = PLACA_ANCHO, PLACA_ALTO
    molde = Image.new("L", (ancho * 2, alto * 2), 0)
    ImageDraw.Draw(molde).rounded_rectangle((0, 0, ancho * 2 - 1, alto * 2 - 1), radius=96, fill=255)
    img = Image.new("RGB", (ancho, alto), GUINDA)
    d = ImageDraw.Draw(img)

    _marca(d, 56, 92, 38, CREMA)
    d.text((ancho - 56, 92), fecha_txt, font=_sans(32), fill=ROSA, anchor="rs")
    titulo = f"Clase {total}, hecha."
    d.text((54, 224), titulo, font=_ajustar(d, titulo, lambda t: _sans(t, 800), 96, ancho - 112), fill=CREMA, anchor="ls")
    d.line((56, 276, ancho - 56, 276), fill=LINEA, width=3)
    datos = [(str(este_mes), "este mes"), (str(racha), "semana seguida" if racha == 1 else "semanas seguidas")]
    if not racha:
        datos[1] = ("", "")
    for (valor, etiqueta), cx, cw in zip(datos, (56, 266), (190, 310)):
        d.text((cx, 368), valor, font=_ajustar(d, valor, lambda t: _sans(t, 800), 62, cw), fill=CREMA, anchor="ls")
        d.text((cx, 420), etiqueta, font=_sans(34), fill=ROSA, anchor="ls")
    emoji, frase = frase_del_mes(este_mes)  # la misma frase que sale en "Mi mes"
    fuente = _ajustar(d, frase, lambda t: _sans(t, 800), 46, 268)
    d.text((596, 420), frase, font=fuente, fill=CREMA, anchor="ls")
    try:
        d.text((596 + d.textlength(frase, font=fuente) / 2, 364), emoji,
               font=ImageFont.truetype(str(CARPETA / "EmojisSttoica.ttf"), 76), fill=ROSA, anchor="ms")
    except Exception:
        pass
    img.putalpha(molde.resize((ancho, alto), Image.LANCZOS))
    salida = BytesIO()
    img.save(salida, "PNG", optimize=True)
    return salida.getvalue()


ALTO_EDITOR = 710  # px que ocupa editor_foto_html en la página


def editor_foto_html(placa: bytes, nombre_archivo: str, titulo: str) -> str:
    """
    Toma o elige la foto, la acomoda y arma la tarjeta en el navegador de la alumna.
    La foto nunca sale de su celular: por eso es rápido y no hay nada que guardar.
    """
    cambios = {"__PLACA__": base64.b64encode(placa).decode(), "__NOMBRE__": json.dumps(nombre_archivo),
               "__TITULO__": json.dumps(titulo), "__X__": str(PLACA_X), "__Y__": str(PLACA_Y)}
    pagina = EDITOR
    for clave, valor in cambios.items():
        pagina = pagina.replace(clave, valor)
    return pagina


EDITOR = """
<style>
*{box-sizing:border-box}
body{margin:0;font:16px -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;color:#2C2A29;text-align:center}
.b{display:block;width:100%;padding:13px 16px;border-radius:999px;border:1px solid #4A1525;font:inherit;font-weight:700;
background:#4A1525;color:#fff;cursor:pointer;margin:0 0 10px;-webkit-appearance:none}
.c{background:#fff;color:#4A1525;border-color:#DED7CB}
.b:disabled{opacity:.45;cursor:default}
input[type=file]{position:absolute;width:1px;height:1px;opacity:0}
input[type=file]:focus-visible+label,.b:focus-visible,canvas:focus-visible{outline:3px solid #B07A8A;outline-offset:2px}
canvas{display:block;width:236px;height:420px;margin:4px auto 10px;border-radius:14px;box-shadow:0 3px 14px rgba(0,0,0,.18);background:#D9B9C1}
canvas.lista{touch-action:none;cursor:grab}
.z{display:flex;align-items:center;gap:12px;font-size:14px;height:44px;margin-bottom:4px}
.z input{flex:1;accent-color:#4A1525;height:44px}
#a{font-size:13px;color:#6E4450;min-height:36px;margin:0}
</style>
<input type="file" id="f" accept="image/*"><label class="b" for="f" id="l">Tomar o elegir foto</label>
<canvas id="v" width="1080" height="1920" tabindex="0" aria-label="Vista previa de tu tarjeta. Con foto, muévela con el dedo o las flechas."></canvas>
<label class="z">Acercar <input type="range" id="z" min="1" max="3" step="any" value="1" disabled></label>
<button class="b" id="c" disabled>Compartir</button>
<button class="b c" id="d" disabled>Descargar imagen</button>
<p id="a" role="status">Tu foto no sale de tu celular: la tarjeta se arma aquí mismo.</p>
<script>
const $ = i => document.getElementById(i), v = $("v"), g = v.getContext("2d"), W = 1080, H = 1920;
const placa = new Image();
let foto = null, x = 0.5, y = 0.5, listo = null, espera = 0, turno = 0, pedido = false;
const di = t => { $("a").textContent = t; };
function pinta() {
  pedido = false;
  if (foto) {
    const e = Math.max(W / foto.width, H / foto.height) * $("z").value, w = W / e, h = H / e;
    g.drawImage(foto, (foto.width - w) * x, (foto.height - h) * y, w, h, 0, 0, W, H);
  } else { g.fillStyle = "#D9B9C1"; g.fillRect(0, 0, W, H); }
  g.drawImage(placa, __X__, __Y__);
}
// Deja lista la imagen final en cuanto la alumna suelta la foto: así Compartir abre al instante
function cambia() {
  if (!pedido) { pedido = true; requestAnimationFrame(pinta); }
  if (!foto) return;
  listo = null; $("c").disabled = $("d").disabled = true;
  const mio = ++turno;
  clearTimeout(espera);
  espera = setTimeout(() => { pinta(); v.toBlob(b => {
    if (mio !== turno || !b) return;
    listo = new File([b], __NOMBRE__, {type: "image/jpeg"});
    $("c").disabled = $("d").disabled = false;
  }, "image/jpeg", 0.92); }, 180);
}
placa.onload = cambia;
placa.src = "data:image/png;base64,__PLACA__";
$("f").addEventListener("change", () => {
  const archivo = $("f").files[0];
  if (!archivo) return;
  di("Preparando tu foto…");
  const url = URL.createObjectURL(archivo), img = new Image();
  img.onload = () => {
    // Copia más chica, para que moverla sea fluido aunque la foto sea enorme
    const k = Math.min(1, Math.max(W * 1.6 / img.naturalWidth, H * 1.6 / img.naturalHeight));
    foto = document.createElement("canvas");
    foto.width = Math.round(img.naturalWidth * k); foto.height = Math.round(img.naturalHeight * k);
    foto.getContext("2d").drawImage(img, 0, 0, foto.width, foto.height);
    URL.revokeObjectURL(url);
    x = y = 0.5; $("z").value = 1; $("z").disabled = false; v.className = "lista"; $("l").textContent = "Cambiar foto";
    di("Toca la foto y muévela con un dedo. Con dos dedos la acercas o alejas."); cambia();
  };
  img.onerror = () => { URL.revokeObjectURL(url); di("No se pudo abrir esa foto. Prueba con otra en JPG o PNG."); };
  img.src = url;
  $("f").value = "";
});
$("z").addEventListener("input", cambia);
const limita = n => Math.min(1, Math.max(0, n));
function mueve(dx, dy) {  // en pixeles de la vista previa
  const e = Math.max(W / foto.width, H / foto.height) * $("z").value, f = W / v.clientWidth / e;
  const sx = foto.width - W / e, sy = foto.height - H / e;
  if (sx > 1) x = limita(x - dx * f / sx);
  if (sy > 1) y = limita(y - dy * f / sy);
  cambia();
}
// Un dedo mueve la foto; dos dedos la acercan, la alejan y también la mueven
const dedos = new Map();
const medio = () => { const p = [...dedos.values()]; return [p.reduce((t, q) => t + q[0], 0) / p.length, p.reduce((t, q) => t + q[1], 0) / p.length]; };
const abertura = () => { const p = [...dedos.values()]; return p.length < 2 ? 0 : Math.hypot(p[0][0] - p[1][0], p[0][1] - p[1][1]); };
v.addEventListener("pointerdown", e => {
  if (!foto || dedos.size > 1) return;
  dedos.set(e.pointerId, [e.clientX, e.clientY]);
  try { v.setPointerCapture(e.pointerId); } catch (_) {}
});
v.addEventListener("pointermove", e => {
  if (!dedos.has(e.pointerId)) return;
  const m = medio(), d = abertura();
  dedos.set(e.pointerId, [e.clientX, e.clientY]);
  const n = medio(), d2 = abertura();
  if (d > 10 && d2 > 10) $("z").value = Math.min(3, Math.max(1, $("z").value * d2 / d));
  mueve(n[0] - m[0], n[1] - m[1]);
});
["pointerup", "pointercancel"].forEach(t => v.addEventListener(t, e => { dedos.delete(e.pointerId); }));
v.addEventListener("keydown", e => {
  const p = {ArrowLeft: [-8, 0], ArrowRight: [8, 0], ArrowUp: [0, -8], ArrowDown: [0, 8]}[e.key];
  if (p && foto) { e.preventDefault(); mueve(...p); }
});
$("c").addEventListener("click", async () => {
  if (!listo) return;
  if (!(navigator.canShare && navigator.canShare({files: [listo]}))) {
    di("Este navegador no permite compartir directo. Descarga la imagen y súbela a tu historia."); return;
  }
  try { await navigator.share({files: [listo], title: __TITULO__}); }
  catch (e) { if (e.name !== "AbortError") di("No se pudo abrir Compartir. Descarga la imagen y súbela a tu historia."); }
});
$("d").addEventListener("click", () => {
  if (!listo) return;
  const a = document.createElement("a"), url = URL.createObjectURL(listo);
  a.href = url; a.download = listo.name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
});
</script>"""


def boton_compartir_html(imagen: bytes, nombre_archivo: str, tipo: str, titulo: str) -> str:
    """Botón que abre el menú Compartir del celular (Instagram, WhatsApp, guardar imagen)."""
    datos = base64.b64encode(imagen).decode()
    return f"""
<button id="c" style="width:100%;padding:13px 16px;border:none;border-radius:999px;background:{GUINDA};color:#fff;
font:700 16px -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;cursor:pointer">Compartir</button>
<div id="a" role="status" style="font:13px -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;color:{GUINDA_SUAVE};
margin-top:6px;text-align:center"></div>
<script>
const bin = atob("{datos}"), bytes = Uint8Array.from(bin, ch => ch.charCodeAt(0));
const archivo = new File([bytes], {json.dumps(nombre_archivo)}, {{type: {json.dumps(tipo)}}});
const aviso = document.getElementById("a");
document.getElementById("c").addEventListener("click", async () => {{
  if (!(navigator.canShare && navigator.canShare({{files: [archivo]}}))) {{
    aviso.textContent = "Este navegador no permite compartir directo. Descarga la imagen y súbela a tu historia.";
    return;
  }}
  try {{ await navigator.share({{files: [archivo], title: {json.dumps(titulo)}}}); }}
  catch (e) {{ if (e.name !== "AbortError") aviso.textContent = "No se pudo abrir Compartir. Descarga la imagen y súbela a tu historia."; }}
}});
</script>"""
