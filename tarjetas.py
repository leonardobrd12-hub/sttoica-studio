"""
Tarjetas de Sttoica Studio para historias de Instagram (1080 x 1920).

- calendario_png: los días que la alumna vino en el mes.
- estilos_foto y editor_foto_html: la foto de la alumna con los datos de su última clase. La tarjeta se arma
  en su celular; la foto no se sube ni se guarda en ningún lado.
"""
import base64
import calendar
import json
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

VERSION = 6  # app_prueba.py revisa este número para no quedarse con una versión vieja en memoria
ANCHO, ALTO = 1080, 1920
GUINDA, CREMA, ROSA = "#4A1525", "#F8F6F0", "#E7BBC5"
GUINDA_SUAVE, GRIS_ROSA, LINEA = "#6E4450", "#7D5F67", "#8A4A5B"

# Frase según las clases del mes: (desde cuántas clases, emoji, frase). Puedes cambiar números y frases.
# Si cambias un emoji, hay que agregarlo también a EmojisSttoica.ttf, que solo trae estos cinco.
FRASES = [(1, "🌱", "En marcha"), (4, "✨", "Entusiasta"), (7, "💪", "Constante"),
          (10, "🔥", "Imparable"), (14, "👑", "Legendaria")]
CARPETA = Path(__file__).parent
ZONA_ARCO = (150, 270, 780, 980)  # x, y, ancho y alto de la foto en el estilo Arco


ALTO_COMPARTIR = 215  # px que ocupa boton_compartir_html en la página
# Una página web no puede entregarle la imagen a Instagram (eso solo lo hacen las apps instaladas): el botón abre la cámara
# de historias y la alumna elige la tarjeta de su galería. Solo sale en celulares.
AYUDA_INSTAGRAM = """
<div id="ig" hidden style="border-top:1px solid #DED7CB;margin-top:6px;padding-top:10px;text-align:center">
<p style="font:13px -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;color:#6E4450;margin:0 0 8px">¿No ves Instagram? En Compartir
elige <b>Guardar imagen</b> y luego toca aquí. Tu tarjeta será la más reciente de tu galería.</p>
<a href="instagram://story-camera" target="_blank" rel="noopener" style="display:block;box-sizing:border-box;width:100%;padding:12px 16px;
border-radius:999px;border:1px solid #4A1525;background:#fff;color:#4A1525;text-decoration:none;
font:700 16px -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif">Abrir Instagram</a></div>
<script>if (/iPhone|iPad|Android/i.test(navigator.userAgent)) document.getElementById("ig").hidden = false;</script>"""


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


def _logo(d, x, y, alto, color):
    """El logo en un solo color; x es la orilla izquierda, y la de abajo. Regresa su ancho (0 si falta logo.png)."""
    try:
        logo = Image.open(CARPETA / "logo.png").getchannel("A")
    except Exception:
        return 0
    logo = logo.resize((round(logo.width * alto / logo.height), alto), Image.LANCZOS)
    # d.bitmap pinta el color a través del logo, sin importar el fondo
    d.bitmap((x, y - alto), logo, fill=color)
    return logo.width


def _marca(d, x, y, tam, color):
    """Logo y STTOICA STUDIO con las letras separadas; y es la línea base."""
    ancho = _logo(d, x, y + round(tam * 0.65), tam * 2, color)  # centrado con las letras
    x += ancho + round(tam * 0.5) if ancho else 0
    f = _titular(tam)
    for ch in "STTOICA STUDIO":
        d.text((x, y), ch, font=f, fill=color, anchor="ls")
        x += d.textlength(ch, font=f) + tam * 0.18


def _emoji(d, x, y, emoji, tam, color):
    """Emoji de un solo color, centrado en x; y es la línea base."""
    try:
        d.text((x, y), emoji, font=ImageFont.truetype(str(CARPETA / "EmojisSttoica.ttf"), tam), fill=color, anchor="ms")
    except Exception:
        pass  # sin el archivo de emojis, sale solo la frase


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
    _emoji(d, 990 - d.textlength(frase, font=_sans(56, 800)) / 2, 1470, emoji, 112, GUINDA)
    d.text((990, 1562), frase, font=_sans(56, 800), fill=GUINDA, anchor="rs")
    _marca(d, 90, 1660, 40, GUINDA)
    return _png(img)


def _png_transparente(img) -> bytes:
    salida = BytesIO()
    img.save(salida, "PNG", compress_level=9)
    return salida.getvalue()


def _semanas(racha: int) -> str:
    return "1 semana seguida" if racha == 1 else f"{racha} semanas seguidas"


def _degradado(puntos, color):
    """Capa de un color cuya opacidad cambia de arriba a abajo. puntos: [(altura de 0 a 1, opacidad de 0 a 1)]."""
    columna = Image.new("L", (1, ALTO))
    for y in range(ALTO):
        t = y / (ALTO - 1)
        for (t0, a0), (t1, a1) in zip(puntos, puntos[1:]):
            if t0 <= t <= t1:
                columna.putpixel((0, y), round(255 * (a0 + (a1 - a0) * (t - t0) / (t1 - t0))))
                break
    img = Image.new("RGBA", (ANCHO, ALTO), color)
    img.putalpha(columna.resize((ANCHO, ALTO)))
    return img


def _estilo_recuadro(total, este_mes, racha, fecha, nombre):
    x, y, ancho, alto = 80, 1160, 920, 500
    molde = Image.new("L", (ancho * 2, alto * 2), 0)
    ImageDraw.Draw(molde).rounded_rectangle((0, 0, ancho * 2 - 1, alto * 2 - 1), radius=96, fill=255)
    placa = Image.new("RGB", (ancho, alto), GUINDA)
    d = ImageDraw.Draw(placa)
    _marca(d, 56, 92, 38, CREMA)
    d.text((ancho - 56, 92), fecha["corta"], font=_sans(32), fill=ROSA, anchor="rs")
    titulo = f"Clase {total}, hecha."
    d.text((54, 224), titulo, font=_ajustar(d, titulo, lambda t: _sans(t, 800), 96, ancho - 112), fill=CREMA, anchor="ls")
    d.line((56, 276, ancho - 56, 276), fill=LINEA, width=3)
    datos = [(str(este_mes), "este mes")]
    if racha:
        datos.append((str(racha), "semana seguida" if racha == 1 else "semanas seguidas"))
    for (valor, etiqueta), cx in zip(datos, (56, 266)):
        d.text((cx, 368), valor, font=_sans(62, 800), fill=CREMA, anchor="ls")
        d.text((cx, 420), etiqueta, font=_sans(34), fill=ROSA, anchor="ls")
    emoji, frase = frase_del_mes(este_mes)  # la misma frase que sale en "Mi mes"
    fuente = _ajustar(d, frase, lambda t: _sans(t, 800), 46, 268)
    d.text((596, 420), frase, font=fuente, fill=CREMA, anchor="ls")
    _emoji(d, 596 + d.textlength(frase, font=fuente) / 2, 364, emoji, 76, ROSA)
    img = Image.new("RGBA", (ANCHO, ALTO), (0, 0, 0, 0))
    img.paste(placa, (x, y), molde.resize((ancho, alto), Image.LANCZOS))
    return img


def _estilo_arco(total, este_mes, racha, fecha, nombre):
    img = Image.new("RGB", (ANCHO, ALTO), CREMA)
    d = ImageDraw.Draw(img)
    x, y, w, h = ZONA_ARCO

    def arco(margen):  # figura del arco al doble, para que el borde quede liso
        m = Image.new("L", (ANCHO * 2, ALTO * 2), 0)
        dm = ImageDraw.Draw(m)
        x0, y0, x1, y1 = (x - margen) * 2, (y - margen) * 2, (x + w + margen) * 2, (y + h + margen) * 2
        dm.pieslice((x0, y0, x1, y0 + (x1 - x0)), 180, 360, fill=255)
        dm.rectangle((x0, y0 + (x1 - x0) // 2, x1, y1), fill=255)
        return m.resize((ANCHO, ALTO), Image.LANCZOS)

    img.paste(GUINDA, (0, 0), arco(30))
    img.paste(CREMA, (0, 0), arco(25))
    titulo = f"Clase {total}, hecha."
    d.text((122, 1414), titulo, font=_ajustar(d, titulo, _titular, 104, 740), fill=GUINDA, anchor="ls")
    d.text((122, 1500), f"{este_mes} {'clase' if este_mes == 1 else 'clases'} este mes", font=_sans(42, 500), fill=GUINDA_SUAVE, anchor="ls")
    if racha:
        d.text((122, 1556), _semanas(racha), font=_sans(42, 500), fill=GUINDA_SUAVE, anchor="ls")
    emoji, frase = frase_del_mes(este_mes)
    d.text((958, 1576), frase, font=_sans(46, 800), fill=GUINDA, anchor="rs")
    _emoji(d, 958 - d.textlength(frase, font=_sans(46, 800)) / 2, 1512, emoji, 84, GUINDA)
    _marca(d, 122, 1650, 38, GUINDA)
    d.text((958, 1650), fecha["corta"], font=_sans(34), fill=GUINDA_SUAVE, anchor="rs")
    img.putalpha(ImageOps.invert(arco(0)))  # hueco por donde se ve la foto
    return img


def _estilo_portada(total, este_mes, racha, fecha, nombre):
    img = _degradado([(0, .72), (.3, 0), (.5, 0), (.72, .82), (1, .9)], "#2B0912")
    d = ImageDraw.Draw(img)
    d.text((68, 238), f"Edición de {fecha['mes']}", font=_sans(36, 600), fill=CREMA, anchor="ls")
    d.text((1012, 238), f"Núm. {total}", font=_sans(36, 600), fill=CREMA, anchor="rs")
    d.text((60, 438), "STTOICA", font=_ajustar(d, "STTOICA", _titular, 236, 956), fill=CREMA, anchor="ls")
    titulo = f"{nombre}, {frase_del_mes(este_mes)[1].lower()}"
    d.text((68, 1330), titulo, font=_ajustar(d, titulo, _titular, 118, 944), fill=CREMA, anchor="ls")
    d.line((68, 1390, 1012, 1390), fill=ROSA, width=3)
    d.text((68, 1466), "1 clase" if este_mes == 1 else f"{este_mes} clases", font=_sans(44, 800), fill=CREMA, anchor="ls")
    d.text((68, 1520), f"en {fecha['mes']}", font=_sans(44), fill=CREMA, anchor="ls")
    if racha:
        d.text((564, 1466), "1 semana" if racha == 1 else f"{racha} semanas", font=_sans(44, 800), fill=CREMA, anchor="ls")
        d.text((564, 1520), "seguida" if racha == 1 else "seguidas", font=_sans(44), fill=CREMA, anchor="ls")
    d.text((68, 1626), f"Clase {total}, hecha.", font=_sans(44, 800), fill=ROSA, anchor="ls")
    _logo(d, 902, 1652, 130, CREMA)
    return img


def _estilo_numero(total, este_mes, racha, fecha, nombre):
    img = _degradado([(0, .6), (.26, 0), (.42, 0), (.72, .9), (1, 1)], GUINDA)
    d = ImageDraw.Draw(img)
    _marca(d, 80, 300, 44, CREMA)
    d.text((66, 1502), str(total), font=_ajustar(d, str(total), lambda t: _sans(t, 800), 430, 580), fill=CREMA, anchor="ls")
    d.text((80, 1576), "clase con Sttoica" if total == 1 else "clases con Sttoica", font=_sans(58, 800), fill=CREMA, anchor="ls")
    d.text((80, 1640), f"{este_mes} este mes" + (f", {_semanas(racha)}" if racha else ""), font=_sans(42, 500), fill=ROSA, anchor="ls")
    d.text((1000, 1640), fecha["mini"], font=_sans(42, 500), fill=ROSA, anchor="rs")
    emoji, frase = frase_del_mes(este_mes)
    d.text((1000, 1474), frase, font=_sans(58, 800), fill=CREMA, anchor="rs")
    _emoji(d, 1000 - d.textlength(frase, font=_sans(58, 800)) / 2, 1394, emoji, 116, ROSA)
    return img


def estilos_foto(total: int, este_mes: int, racha: int, fecha: dict, nombre: str) -> list:
    """
    Los diseños para poner sobre la foto: [{nombre, capa, zona}]. capa es un PNG transparente y zona,
    la parte de la tarjeta que cubre la foto. fecha: {"corta": "Mar 22 de diciembre", "mini": "22 dic", "mes": "diciembre"}.
    """
    completa = (0, 0, ANCHO, ALTO)
    lista = [("Recuadro", _estilo_recuadro, completa), ("Arco", _estilo_arco, ZONA_ARCO),
             ("Portada", _estilo_portada, completa), ("Número", _estilo_numero, completa)]
    return [{"nombre": n, "zona": zona, "capa": _png_transparente(hacer(total, este_mes, racha, fecha, nombre))}
            for n, hacer, zona in lista]


ALTO_EDITOR = 880  # px que ocupa editor_foto_html en la página


def editor_foto_html(estilos: list, nombre_archivo: str) -> str:
    """
    Toma o elige la foto, la acomoda y arma la tarjeta en el navegador de la alumna.
    La foto nunca sale de su celular: por eso es rápido y no hay nada que guardar.
    """
    datos = [{"nombre": e["nombre"], "zona": e["zona"], "capa": base64.b64encode(e["capa"]).decode()} for e in estilos]
    cambios = {"__ESTILOS__": json.dumps(datos), "__NOMBRE__": json.dumps(nombre_archivo)}
    pagina = EDITOR
    for clave, valor in cambios.items():
        pagina = pagina.replace(clave, valor)
    return pagina + AYUDA_INSTAGRAM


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
.e{display:flex;gap:6px;margin:0 0 10px}
.e button{flex:1;min-width:0;height:44px;padding:0 2px;border-radius:999px;border:1px solid #DED7CB;background:#fff;color:#4A1525;
font:inherit;font-size:13px;font-weight:700;cursor:pointer;-webkit-appearance:none}
.e button[aria-pressed=true]{background:#4A1525;color:#fff;border-color:#4A1525}
.e button:focus-visible{outline:3px solid #B07A8A;outline-offset:2px}
.z{display:flex;align-items:center;gap:12px;font-size:14px;height:44px;margin-bottom:4px}
.z input{flex:1;accent-color:#4A1525;height:44px}
#a{font-size:13px;color:#6E4450;min-height:36px;margin:0}
</style>
<input type="file" id="f" accept="image/*"><label class="b" for="f" id="l">Tomar o elegir foto</label>
<div class="e" id="e" role="group" aria-label="Diseño de la tarjeta"></div>
<canvas id="v" width="1080" height="1920" tabindex="0" aria-label="Vista previa de tu tarjeta. Con foto, muévela con el dedo o las flechas."></canvas>
<label class="z">Acercar <input type="range" id="z" min="1" max="3" step="any" value="1" disabled></label>
<button class="b" id="c" disabled>Compartir</button>
<button class="b c" id="d" disabled>Descargar imagen</button>
<p id="a" role="status">Tu foto no sale de tu celular: la tarjeta se arma aquí mismo.</p>
<script>
const $ = i => document.getElementById(i), v = $("v"), g = v.getContext("2d"), W = 1080, H = 1920;
const estilos = __ESTILOS__;
let estilo = estilos[0];
let foto = null, x = 0.5, y = 0.5, listo = null, espera = 0, turno = 0, pedido = false;
const di = t => { $("a").textContent = t; };
function pinta() {
  pedido = false;
  const [zx, zy, zw, zh] = estilo.zona;
  g.fillStyle = "#D9B9C1"; g.fillRect(0, 0, W, H);
  if (foto) {
    const e = Math.max(zw / foto.width, zh / foto.height) * $("z").value, w = zw / e, h = zh / e;
    g.drawImage(foto, (foto.width - w) * x, (foto.height - h) * y, w, h, zx, zy, zw, zh);
  }
  if (estilo.img.complete) g.drawImage(estilo.img, 0, 0);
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
estilos.forEach(s => {
  s.img = new Image();
  s.img.onload = () => { if (s === estilo) cambia(); };
  s.img.src = "data:image/png;base64," + s.capa;
  const b = document.createElement("button");
  b.type = "button"; b.textContent = s.nombre; b.setAttribute("aria-pressed", s === estilo);
  b.addEventListener("click", () => {
    estilo = s;
    [...$("e").children].forEach(o => o.setAttribute("aria-pressed", o === b));
    cambia();
  });
  $("e").appendChild(b);
});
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
  const [, , zw, zh] = estilo.zona;
  const e = Math.max(zw / foto.width, zh / foto.height) * $("z").value, f = W / v.clientWidth / e;
  const sx = foto.width - zw / e, sy = foto.height - zh / e;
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
  try { await navigator.share({files: [listo]}); }
  catch (e) { if (e.name !== "AbortError") di("No se pudo abrir Compartir. Descarga la imagen y súbela a tu historia."); }
});
$("d").addEventListener("click", () => {
  if (!listo) return;
  const a = document.createElement("a"), url = URL.createObjectURL(listo);
  a.href = url; a.download = listo.name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
});
</script>"""


def boton_compartir_html(imagen: bytes, nombre_archivo: str, tipo: str) -> str:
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
  try {{ await navigator.share({{files: [archivo]}}); }}
  catch (e) {{ if (e.name !== "AbortError") aviso.textContent = "No se pudo abrir Compartir. Descarga la imagen y súbela a tu historia."; }}
}});
</script>""" + AYUDA_INSTAGRAM
