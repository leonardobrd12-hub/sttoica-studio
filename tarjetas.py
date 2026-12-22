"""
Tarjetas de Sttoica Studio para historias de Instagram (1080 x 1920).

- calendario_png: los días que la alumna vino en el mes.
- foto_jpg: la foto de la alumna con los datos de su última clase.

La foto se usa solo en memoria para armar la imagen: no se guarda en ningún lado.
"""
import base64
import calendar
import json
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ANCHO, ALTO = 1080, 1920
GUINDA, CREMA, ROSA = "#4A1525", "#F8F6F0", "#E7BBC5"
GUINDA_SUAVE, GRIS_ROSA, LINEA = "#6E4450", "#7D5F67", "#8A4A5B"

# Frase según las clases del mes: (desde cuántas clases, emoji, frase). Puedes cambiar números y frases.
# Si cambias un emoji, hay que agregarlo también a EmojisSttoica.ttf, que solo trae estos cinco.
FRASES = [(1, "🌱", "En marcha"), (4, "✨", "Entusiasta"), (7, "💪", "Constante"),
          (10, "🔥", "Imparable"), (14, "👑", "Legendaria")]
CARPETA = Path(__file__).parent
MAX_PIXELES = 60_000_000  # fotos más grandes que esto no se abren, para no saturar la app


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


def abrir_foto(archivo):
    """Abre la foto derecha (los celulares guardan el giro aparte) y en un tamaño manejable."""
    img = Image.open(archivo)
    if img.width * img.height > MAX_PIXELES:
        raise ValueError("foto demasiado grande")
    img.draft("RGB", (ANCHO * 2, ALTO * 2))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((ANCHO * 3, ALTO * 3))
    return img


def foto_jpg(foto, zoom: float, horizontal: int, vertical: int, total: int, este_mes: int, racha: int,
             instructora: str, fecha_txt: str) -> bytes:
    """horizontal y vertical: 0 a 100, qué parte de la foto se ve. zoom: 1 = lo más abierta posible."""
    escala = max(ANCHO / foto.width, ALTO / foto.height) * zoom
    w, h = ANCHO / escala, ALTO / escala
    x0, y0 = (foto.width - w) * horizontal / 100, (foto.height - h) * vertical / 100
    img = foto.resize((ANCHO, ALTO), Image.LANCZOS, box=(x0, y0, x0 + w, y0 + h))

    x, y, ancho, alto = 80, 1160, 920, 500
    placa = Image.new("L", (ancho * 2, alto * 2), 0)
    ImageDraw.Draw(placa).rounded_rectangle((0, 0, ancho * 2 - 1, alto * 2 - 1), radius=96, fill=255)
    img.paste(GUINDA, (x, y), placa.resize((ancho, alto), Image.LANCZOS))
    d = ImageDraw.Draw(img)

    _marca(d, x + 56, y + 92, 38, CREMA)
    d.text((x + ancho - 56, y + 92), fecha_txt, font=_sans(32), fill=ROSA, anchor="rs")
    titulo = f"Clase {total}, hecha."
    d.text((x + 54, y + 224), titulo, font=_ajustar(d, titulo, lambda t: _sans(t, 800), 96, ancho - 112), fill=CREMA, anchor="ls")
    d.line((x + 56, y + 276, x + ancho - 56, y + 276), fill=LINEA, width=3)
    datos = [(str(este_mes), "este mes"), (str(racha), "semana seguida" if racha == 1 else "semanas seguidas"),
             (instructora, "mi instructora")]
    if not racha:
        datos[1] = ("", "")
    # Columnas: la de en medio es más ancha porque lleva el texto más largo
    for (valor, etiqueta), cx, cw in zip(datos, (56, 266, 596), (190, 310, 268)):
        d.text((x + cx, y + 368), valor, font=_ajustar(d, valor, lambda t: _sans(t, 800), 62, cw), fill=CREMA, anchor="ls")
        d.text((x + cx, y + 420), etiqueta, font=_sans(34), fill=ROSA, anchor="ls")
    salida = BytesIO()
    img.save(salida, "JPEG", quality=92)  # en fotos pesa mucho menos que PNG
    return salida.getvalue()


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
