"""
Tarjetas de Sttoica Studio para historias de Instagram (1080 x 1920).

- piezas_calendario: los días que la alumna vino en el mes ("Mi mes").
- piezas_foto: los diseños para poner sobre su foto, con los datos de su última clase.
- editor_html: arma la tarjeta en el navegador de la alumna. La foto no se sube ni se guarda en ningún lado.

Cada dato que puede ponerse o quitarse (clases totales, clases del mes, racha) va dibujado aparte, en todas sus
combinaciones, para que elegir sea inmediato en el celular.
"""
import base64
import calendar
import json
from io import BytesIO
from itertools import combinations
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

VERSION = 7  # app_prueba.py revisa este número para no quedarse con una versión vieja en memoria
ANCHO, ALTO = 1080, 1920
GUINDA, CREMA, ROSA = "#4A1525", "#F8F6F0", "#E7BBC5"
GUINDA_SUAVE, GRIS_ROSA, LINEA = "#6E4450", "#7D5F67", "#8A4A5B"

# Frase según las clases del mes: (desde cuántas clases, emoji, frase). Puedes cambiar números y frases.
# Si cambias un emoji, hay que agregarlo también a EmojisSttoica.ttf, que solo trae estos cinco.
FRASES = [(1, "🌱", "En marcha"), (4, "✨", "Entusiasta"), (7, "💪", "Constante"),
          (10, "🔥", "Imparable"), (14, "👑", "Legendaria")]
CARPETA = Path(__file__).parent
ZONA_ARCO = (150, 270, 780, 980)  # x, y, ancho y alto de la foto en el estilo Arco


ALTO_EDITOR, ALTO_MES = 1000, 860  # px que ocupa editor_html con foto y sin foto; si el navegador lo permite, se ajusta solo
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


class _Lienzo:
    """Un pedazo transparente de la tarjeta donde solo van textos. Se dibuja con las coordenadas de la tarjeta completa."""

    def __init__(self, x, y, ancho, alto):
        self.x, self.y = x, y
        self.img = Image.new("RGBA", (ancho, alto), (0, 0, 0, 0))
        self._regla = ImageDraw.Draw(Image.new("L", (1, 1)))

    def textlength(self, texto, font):
        return self._regla.textlength(texto, font=font)

    def text(self, xy, texto, font, fill, anchor):
        # Cada texto en su propia capa de color, para que las orillas no salgan oscuras
        molde = Image.new("L", self.img.size, 0)
        ImageDraw.Draw(molde).text((xy[0] - self.x, xy[1] - self.y), texto, font=font, fill=255, anchor=anchor)
        capa = Image.new("RGBA", self.img.size, fill)
        capa.putalpha(molde)
        self.img.alpha_composite(capa)


def _en_datos(img) -> str:
    """La imagen lista para ponerla en la página, sin perder calidad."""
    salida = BytesIO()
    img.save(salida, "WEBP", lossless=True, method=2)
    return "data:image/webp;base64," + base64.b64encode(salida.getvalue()).decode()


def _grupo(caja, usa, dibujar) -> dict:
    """
    Una zona de la tarjeta que cambia según los datos elegidos. caja: x, y, ancho y alto.
    usa: los datos de los que depende. dibujar(lienzo, ver) recibe el conjunto de los que se muestran.
    """
    variantes = {}
    for k in range(len(usa) + 1):
        for ver in combinations(usa, k):
            lienzo = _Lienzo(*caja)
            dibujar(lienzo, set(ver))
            variantes[",".join(ver)] = _en_datos(lienzo.img) if lienzo.img.getbbox() else ""
    return {"x": caja[0], "y": caja[1], "usa": list(usa), "v": variantes}


def _opciones(datos) -> list:
    """Los botones para elegir: [{clave, texto}]. La racha solo se ofrece si hay."""
    lista = [("total", "Clases totales"), ("mes", "Clases del mes"), ("racha", "Racha")]
    return [{"clave": c, "texto": t} for c, t in lista if datos.get(c)]


def _principal(datos, orden, ver):
    """El primer dato elegido va en grande y los demás en una línea: (número, etiqueta, [resto])."""
    formas = {"total": ("clase con Sttoica", "clases con Sttoica", "{} en total"),
              "mes": ("clase este mes", "clases este mes", "{} este mes"),
              "racha": ("semana seguida", "semanas seguidas", "{}")}
    elegidos = [c for c in orden if c in ver]
    if not elegidos:
        return None, "", []
    n = datos[elegidos[0]]
    resto = [_semanas(datos[c]) if c == "racha" else formas[c][2].format(datos[c]) for c in elegidos[1:]]
    return n, formas[elegidos[0]][n != 1], resto


def piezas_calendario(nombre: str, anio: int, mes: int, nombre_mes: str, dias, total: int = 0, racha: int = 0) -> dict:
    """dias: el número de día de cada clase del mes (si vino dos veces en un día, se repite). total y racha: 0 = no se ofrecen."""
    img = Image.new("RGB", (ANCHO, ALTO), CREMA)
    d = ImageDraw.Draw(img)
    vino, n = set(dias), len(dias)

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

    datos = {"total": total, "mes": n, "racha": racha}
    emoji, frase = frase_del_mes(n)

    def cifras(z, ver):
        numero, etiqueta, resto = _principal(datos, ("mes", "total", "racha"), ver)
        base = 1502 if resto else 1562
        if numero is not None:
            f = _sans(190 if resto else 230, 800)
            z.text((82, base), str(numero), font=f, fill=GUINDA, anchor="ls")
            x = 82 + z.textlength(str(numero), font=f) + 22
            arriba, abajo = etiqueta.split(" ", 1)
            z.text((x, base - 58), arriba, font=_sans(50, 600), fill=GUINDA, anchor="ls")
            z.text((x, base), abajo, font=_sans(50, 600), fill=GUINDA, anchor="ls")
        if resto:
            linea = ", ".join(resto)
            z.text((90, 1584), linea, font=_ajustar(z, linea, lambda t: _sans(t, 500), 44, 900), fill=GUINDA_SUAVE, anchor="ls")
        _emoji(z, 990 - z.textlength(frase, font=_sans(56, 800)) / 2, base - 92, emoji, 96 if resto else 112, GUINDA)
        z.text((990, base), frase, font=_sans(56, 800), fill=GUINDA, anchor="rs")

    _marca(d, 90, 1660, 40, GUINDA)
    opciones = _opciones(datos)
    return {"opciones": opciones, "inicial": ["mes"], "estilos": [
        {"nombre": "Mi mes", "zona": [0, 0, ANCHO, ALTO], "capa": _en_datos(img),
         "grupos": [_grupo((70, 1310, 940, 300), [o["clave"] for o in opciones], cifras)]}]}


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


def _titulo_clase(total, ver) -> str:
    return f"Clase {total}, hecha." if "total" in ver else "¡Clase hecha!"


def _estilo_recuadro(total, este_mes, racha, fecha, nombre, usa):
    x, y, ancho, alto = 80, 1160, 920, 500
    molde = Image.new("L", (ancho * 2, alto * 2), 0)
    ImageDraw.Draw(molde).rounded_rectangle((0, 0, ancho * 2 - 1, alto * 2 - 1), radius=96, fill=255)
    placa = Image.new("RGB", (ancho, alto), GUINDA)
    d = ImageDraw.Draw(placa)
    _marca(d, 56, 92, 38, CREMA)
    d.text((ancho - 56, 92), fecha["corta"], font=_sans(32), fill=ROSA, anchor="rs")
    d.line((56, 276, ancho - 56, 276), fill=LINEA, width=3)
    emoji, frase = frase_del_mes(este_mes)  # la misma frase que sale en "Mi mes"
    fuente = _ajustar(d, frase, lambda t: _sans(t, 800), 46, 268)
    d.text((596, 420), frase, font=fuente, fill=CREMA, anchor="ls")
    _emoji(d, 596 + d.textlength(frase, font=fuente) / 2, 364, emoji, 76, ROSA)
    img = Image.new("RGBA", (ANCHO, ALTO), (0, 0, 0, 0))
    img.paste(placa, (x, y), molde.resize((ancho, alto), Image.LANCZOS))

    def titulo(z, ver):
        t = _titulo_clase(total, ver)
        z.text((x + 54, y + 224), t, font=_ajustar(z, t, lambda n: _sans(n, 800), 96, ancho - 112), fill=CREMA, anchor="ls")

    def cifras(z, ver):
        datos = [(este_mes, "este mes")] if "mes" in ver else []
        if "racha" in ver:
            datos.append((racha, "semana seguida" if racha == 1 else "semanas seguidas"))
        for (valor, etiqueta), cx in zip(datos, (x + 56, x + 266)):
            z.text((cx, y + 368), str(valor), font=_sans(62, 800), fill=CREMA, anchor="ls")
            z.text((cx, y + 420), etiqueta, font=_sans(34), fill=ROSA, anchor="ls")

    return img, [_grupo((x + 40, y + 130, 840, 130), usa(["total"]), titulo),
                 _grupo((x + 40, y + 300, 550, 140), usa(["mes", "racha"]), cifras)]


def _estilo_arco(total, este_mes, racha, fecha, nombre, usa):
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
    emoji, frase = frase_del_mes(este_mes)
    d.text((958, 1576), frase, font=_sans(46, 800), fill=GUINDA, anchor="rs")
    _emoji(d, 958 - d.textlength(frase, font=_sans(46, 800)) / 2, 1512, emoji, 84, GUINDA)
    _marca(d, 122, 1650, 38, GUINDA)
    d.text((958, 1650), fecha["corta"], font=_sans(34), fill=GUINDA_SUAVE, anchor="rs")
    img.putalpha(ImageOps.invert(arco(0)))  # hueco por donde se ve la foto

    def titulo(z, ver):
        t = _titulo_clase(total, ver)
        z.text((122, 1414), t, font=_ajustar(z, t, _titular, 104, 740), fill=GUINDA, anchor="ls")

    def cifras(z, ver):
        lineas = [f"{este_mes} {'clase' if este_mes == 1 else 'clases'} este mes"] if "mes" in ver else []
        lineas += [_semanas(racha)] if "racha" in ver else []
        for i, linea in enumerate(lineas):
            z.text((122, 1500 + 56 * i), linea, font=_sans(42, 500), fill=GUINDA_SUAVE, anchor="ls")

    return img, [_grupo((110, 1310, 780, 140), usa(["total"]), titulo),
                 _grupo((110, 1455, 560, 120), usa(["mes", "racha"]), cifras)]


def _estilo_portada(total, este_mes, racha, fecha, nombre, usa):
    img = _degradado([(0, .72), (.3, 0), (.5, 0), (.72, .82), (1, .9)], "#2B0912")
    d = ImageDraw.Draw(img)
    d.text((68, 238), f"Edición de {fecha['mes']}", font=_sans(36, 600), fill=CREMA, anchor="ls")
    d.text((60, 438), "STTOICA", font=_ajustar(d, "STTOICA", _titular, 236, 956), fill=CREMA, anchor="ls")
    titulo = f"{nombre}, {frase_del_mes(este_mes)[1].lower()}"
    d.text((68, 1330), titulo, font=_ajustar(d, titulo, _titular, 118, 944), fill=CREMA, anchor="ls")
    d.line((68, 1390, 1012, 1390), fill=ROSA, width=3)
    _logo(d, 902, 1652, 130, CREMA)

    def numero(z, ver):
        if ver:
            z.text((1012, 238), f"Núm. {total}", font=_sans(36, 600), fill=CREMA, anchor="rs")

    def cifras(z, ver):
        datos = [("1 clase" if este_mes == 1 else f"{este_mes} clases", f"en {fecha['mes']}")] if "mes" in ver else []
        if "racha" in ver:
            datos.append(("1 semana", "seguida") if racha == 1 else (f"{racha} semanas", "seguidas"))
        for (valor, etiqueta), cx in zip(datos, (68, 564)):
            z.text((cx, 1466), valor, font=_sans(44, 800), fill=CREMA, anchor="ls")
            z.text((cx, 1520), etiqueta, font=_sans(44), fill=CREMA, anchor="ls")

    def cierre(z, ver):
        z.text((68, 1626), _titulo_clase(total, ver), font=_sans(44, 800), fill=ROSA, anchor="ls")

    return img, [_grupo((700, 190, 330, 70), usa(["total"]), numero),
                 _grupo((60, 1420, 960, 120), usa(["mes", "racha"]), cifras),
                 _grupo((60, 1580, 760, 65), usa(["total"]), cierre)]


def _estilo_numero(total, este_mes, racha, fecha, nombre, usa):
    img = _degradado([(0, .6), (.26, 0), (.42, 0), (.72, .9), (1, 1)], GUINDA)
    d = ImageDraw.Draw(img)
    _marca(d, 80, 300, 44, CREMA)
    d.text((1000, 1640), fecha["mini"], font=_sans(42, 500), fill=ROSA, anchor="rs")
    emoji, frase = frase_del_mes(este_mes)
    d.text((1000, 1474), frase, font=_sans(58, 800), fill=CREMA, anchor="rs")
    _emoji(d, 1000 - d.textlength(frase, font=_sans(58, 800)) / 2, 1394, emoji, 116, ROSA)
    datos = {"total": total, "mes": este_mes, "racha": racha}

    def cifras(z, ver):
        numero, etiqueta, resto = _principal(datos, ("total", "mes", "racha"), ver)
        if numero is None:
            z.text((80, 1576), "¡Clase hecha!", font=_sans(84, 800), fill=CREMA, anchor="ls")
            return
        z.text((66, 1502), str(numero), font=_ajustar(z, str(numero), lambda t: _sans(t, 800), 430, 580), fill=CREMA, anchor="ls")
        z.text((80, 1576), etiqueta, font=_sans(58, 800), fill=CREMA, anchor="ls")
        z.text((80, 1640), ", ".join(resto), font=_sans(42, 500), fill=ROSA, anchor="ls")

    return img, [_grupo((50, 1170, 760, 500), usa(["total", "mes", "racha"]), cifras)]


def piezas_foto(total: int, este_mes: int, racha: int, fecha: dict, nombre: str) -> dict:
    """
    Los diseños para poner sobre la foto. zona es la parte de la tarjeta que cubre la foto y capa, lo que no cambia.
    fecha: {"corta": "Mar 22 de diciembre", "mini": "22 dic", "mes": "diciembre"}.
    """
    opciones = _opciones({"total": total, "mes": este_mes, "racha": racha})
    hay = [o["clave"] for o in opciones]
    completa = (0, 0, ANCHO, ALTO)
    estilos = []
    for titulo, hacer, zona in [("Recuadro", _estilo_recuadro, completa), ("Arco", _estilo_arco, ZONA_ARCO),
                                ("Portada", _estilo_portada, completa), ("Número", _estilo_numero, completa)]:
        img, grupos = hacer(total, este_mes, racha, fecha, nombre, lambda claves: [c for c in claves if c in hay])
        estilos.append({"nombre": titulo, "zona": zona, "capa": _en_datos(img), "grupos": grupos})
    return {"opciones": opciones, "inicial": hay, "estilos": estilos}


def editor_html(piezas: dict, nombre_archivo: str, clave: str, con_foto: bool = True) -> str:
    """
    Arma la tarjeta en el navegador de la alumna: elegir datos, diseño y foto es inmediato.
    La foto nunca sale de su celular. clave: su matrícula, para que lo elegido no se mezcle con lo de otra alumna.
    """
    cambios = {"__DATOS__": json.dumps(piezas), "__NOMBRE__": json.dumps(nombre_archivo), "__CLAVE__": json.dumps(clave),
               "__CON_FOTO__": json.dumps(con_foto)}
    pagina = EDITOR
    for marca, valor in cambios.items():
        pagina = pagina.replace(marca, valor.replace("</", "<\\/"))
    return pagina + AYUDA_INSTAGRAM + AJUSTE


# Si el navegador lo permite, el recuadro toma justo el alto que necesita
AJUSTE = """<script>try {
  const marco = window.frameElement, mide = () => { marco.style.height = document.body.scrollHeight + 4 + "px"; };
  if (marco) { new ResizeObserver(mide).observe(document.body); mide(); }
} catch (_) {}</script>"""


EDITOR = """
<style>
*{box-sizing:border-box}
[hidden]{display:none!important}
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
.r{text-align:left;margin:0 0 12px}
.r p{margin:0 0 8px;font-size:15px}
.r div{display:flex;flex-wrap:wrap;gap:6px}
.r button{flex:1 1 0;min-width:0;min-height:46px;padding:4px 6px;line-height:1.2;border-radius:16px;border:1px solid #DED7CB;background:#fff;color:#4A1525;font:inherit;
font-size:13.5px;cursor:pointer;-webkit-appearance:none;touch-action:manipulation}
.r button[aria-pressed=true]{background:#F0DCE1;border-color:#4A1525;font-weight:700}
.r button[aria-pressed=true]::before{content:"✓ "}
.r button:focus-visible{outline:3px solid #B07A8A;outline-offset:2px}
.t{display:flex;gap:8px;position:relative}
.t #l{flex:1}
.t #q{flex:none;width:48px;padding:0;font-size:19px}
#h{text-align:left;background:#F1ECE4;border-radius:18px;padding:12px 16px;margin:0 0 10px;font-size:14.5px;line-height:1.4;color:#2C2A29}
#h ol{margin:0;padding-left:20px}
#h li+li{margin-top:5px}
#a{font-size:13px;color:#6E4450;min-height:36px;margin:0}
</style>
<div class="r" id="r" hidden><p id="rt">Elige qué mostrar</p><div id="rb" role="group" aria-labelledby="rt"></div></div>
<div class="t" id="t"><input type="file" id="f" accept="image/*"><label class="b" for="f" id="l">Tomar o elegir foto</label>
<button type="button" class="b c" id="q" aria-expanded="false" aria-controls="h" aria-label="Ayuda para poner tu foto">?</button></div>
<div id="h" hidden><ol><li>Toca <b>Tomar o elegir foto</b> y usa la cámara o tu galería.</li>
<li>Muévela con un dedo. Con dos dedos la acercas o alejas.</li>
<li>Elige el diseño y los datos que quieres mostrar.</li>
<li>Toca <b>Compartir</b> y elige Instagram.</li></ol></div>
<div class="e" id="e" role="group" aria-label="Diseño de la tarjeta"></div>
<canvas id="v" width="1080" height="1920" tabindex="0" aria-label="Vista previa de tu tarjeta. Con foto, muévela con el dedo o las flechas."></canvas>
<label class="z" id="zl">Acercar <input type="range" id="z" min="1" max="3" step="any" value="1" disabled></label>
<button class="b" id="c" disabled>Compartir</button>
<button class="b c" id="d" disabled>Descargar imagen</button>
<p id="a" role="status">Tu foto no sale de tu celular: la tarjeta se arma aquí mismo.</p>
<script>
const $ = i => document.getElementById(i), v = $("v"), g = v.getContext("2d"), W = 1080, H = 1920;
const datos = __DATOS__, estilos = datos.estilos, conFoto = __CON_FOTO__, clave = __CLAVE__;
// Lo elegido y la foto se recuerdan mientras la app siga abierta, solo en este celular
let memoria = {};
try { const p = window.parent; if (!p.__tarjeta || p.__tarjeta.clave !== clave) p.__tarjeta = {clave}; memoria = p.__tarjeta; } catch (_) {}
const cajon = conFoto ? "verFoto" : "verMes";
let ver = new Set(memoria[cajon] || datos.inicial);
const imagen = src => { if (!src) return null; const i = new Image(); i.onload = () => cambia(); i.src = src; return i; };
const dibuja = (i, x, y) => { if (i && i.complete && i.naturalWidth) g.drawImage(i, x, y); };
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
  dibuja(estilo.img, 0, 0);
  estilo.grupos.forEach(p => dibuja(p.i[p.usa.filter(c => ver.has(c)).join(",")], p.x, p.y));
}
// Deja lista la imagen final en cuanto la alumna suelta la foto: así Compartir abre al instante
function cambia() {
  if (!pedido) { pedido = true; requestAnimationFrame(pinta); }
  if (conFoto && !foto) return;
  if (foto) { memoria.lugar = [x, y]; memoria.zoom = $("z").value; }
  listo = null; $("c").disabled = $("d").disabled = true;
  const mio = ++turno;
  clearTimeout(espera);
  espera = setTimeout(() => { pinta(); v.toBlob(b => {
    if (mio !== turno || !b) return;
    listo = new File([b], __NOMBRE__, {type: b.type});
    $("c").disabled = $("d").disabled = false;
  }, conFoto ? "image/jpeg" : "image/png", 0.92); }, 180);
}
estilos.forEach(s => {
  s.img = imagen(s.capa);
  s.grupos.forEach(p => { p.i = {}; Object.entries(p.v).forEach(([k, src]) => { p.i[k] = imagen(src); }); });
  const b = document.createElement("button");
  b.type = "button"; b.textContent = s.nombre; b.setAttribute("aria-pressed", s === estilo);
  b.addEventListener("click", () => {
    estilo = s; memoria.estilo = s.nombre;
    [...$("e").children].forEach(o => o.setAttribute("aria-pressed", o === b));
    cambia();
  });
  $("e").appendChild(b);
});
if (conFoto && memoria.estilo) { const i = estilos.findIndex(s => s.nombre === memoria.estilo); if (i > 0) $("e").children[i].click(); }
if (!conFoto) { $("t").hidden = $("zl").hidden = true; v.setAttribute("aria-label", "Vista previa de tu tarjeta"); di(""); }
$("e").hidden = estilos.length < 2;
$("q").addEventListener("click", () => {
  const abrir = $("h").hidden;
  $("h").hidden = !abrir; $("q").setAttribute("aria-expanded", abrir); $("q").textContent = abrir ? "×" : "?";
  $("q").setAttribute("aria-label", abrir ? "Cerrar ayuda" : "Ayuda para poner tu foto");
});
datos.opciones.forEach(o => {
  const b = document.createElement("button");
  b.type = "button"; b.textContent = o.texto; b.setAttribute("aria-pressed", ver.has(o.clave));
  b.addEventListener("click", () => {
    if (ver.has(o.clave)) ver.delete(o.clave); else ver.add(o.clave);
    memoria[cajon] = [...ver]; b.setAttribute("aria-pressed", ver.has(o.clave)); cambia();
  });
  $("rb").appendChild(b);
});
$("r").hidden = !datos.opciones.length;
cambia();
function conLaFoto() {
  $("z").disabled = false; v.className = "lista"; $("l").textContent = "Cambiar foto";
  di("Muévela con un dedo; con dos la acercas."); cambia();
}
if (conFoto && memoria.foto) {  // regresó de otra tarjeta: su foto sigue aquí
  const i = new Image();
  i.onload = () => {
    foto = document.createElement("canvas"); foto.width = i.naturalWidth; foto.height = i.naturalHeight;
    foto.getContext("2d").drawImage(i, 0, 0);
    [x, y] = memoria.lugar || [0.5, 0.5]; $("z").value = memoria.zoom || 1; conLaFoto();
  };
  i.src = memoria.foto;
}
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
    x = y = 0.5; $("z").value = 1; conLaFoto();
    try { memoria.foto = foto.toDataURL("image/jpeg", 0.9); } catch (_) {}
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
