import base64
import functools
import hashlib
import hmac
import importlib
import json
import logging
import math
import re
import secrets
import time
from collections import Counter
from datetime import datetime, date, timedelta, time as dtime
from html import escape
from pathlib import Path
from urllib.parse import quote

import altair as alt
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials

import datos
import historial
import pagos
import recompensas as rec


def al_corriente(modulo, version: int):
    """Streamlit puede quedarse con la versión anterior de un archivo en memoria; si pasa, lo vuelve a leer."""
    return modulo if getattr(modulo, "VERSION", 0) == version else importlib.reload(modulo)


datos = al_corriente(datos, 1)
historial = al_corriente(historial, 1)
pagos = al_corriente(pagos, 3)
try:
    import tarjetas
    tarjetas = al_corriente(tarjetas, 7)
except Exception:
    tarjetas = None  # si falta tarjetas.py la app funciona igual, solo sin la sección para compartir

log = logging.getLogger("sttoica")

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("America/Monterrey")
except Exception:
    TZ = None

# ------------------------------------------------------------------
# 1. CONFIGURACIÓN DEL SISTEMA
# ------------------------------------------------------------------
LOGO = Path(__file__).parent / "logo.png"
ICONO = Path(__file__).parent / "icono.png"  # el logo en círculo, para la pestaña del navegador
st.set_page_config(page_title="Sttoica Studio", page_icon=str(ICONO) if ICONO.exists() else "✨", layout="centered")

NOMBRE_SPREADSHEET = "Prueba Sttoica"

# Solo se usan para llenar la hoja Instructoras la primera vez.
# Después, todo se cambia desde la app: Administrador → Equipo.
HORARIOS = ["08:00 AM", "09:30 AM", "05:00 PM", "06:30 PM", "08:00 PM"]
INSTRUCTORAS = ["Aby", "Dulce", "Jennifer"]
CUPO_MAX = 8
HORAS_MIN_CANCELAR = 2
HORAS_MIN_ESPERA = 4   # la lista de espera solo avanza si faltan al menos estas horas
DIAS_SIN_VENIR = 14    # días sin asistir para avisarte que una alumna se está alejando
DIAS_ADELANTE = 30

# Espacio (px) entre el menú de la alumna y la orilla de abajo en el celular. Con 56 no lo tapa la marca
# roja de Streamlit; cuando la app esté en un hosting de paga, sin esa marca, cámbialo a 10.
SEPARACION_MENU = 56

# Tarifas normales; cada instructora puede tener las suyas en Equipo
TARIFAS = {
    "DICTADAS": 300.0,
    "EN EL ESTUDIO SIN RESERVA": 250.0,
    "NO FUE AL ESTUDIO": 200.0,
}

PAQUETES = {
    "4 clases": {"clases": 4, "dias": 30},
    "8 clases": {"clases": 8, "dias": 30},
    "12 clases": {"clases": 12, "dias": 45},
}

PASE_HORAS = 2  # tiempo para volver de Mercado Pago sin escribir otra vez matrícula y PIN
MAX_INTENTOS = 5
BLOQUEO_SEG = 60

ALUMNAS_COLS = ["ID", "Nombre", "Telefono", "Estatus_Pago", "Paquete", "Clases_Restantes", "Vencimiento", "PIN", "En_Tabla"]
RESERVAS_COLS = [
    "Fecha", "Hora", "Alumna", "Instructor", "Estatus", "Timestamp",
    "ID_Alumna", "Asistencia", "Pago_Registrado", "Origen"
]
# Columna de la hoja Instructoras donde va cada tarifa
COL_TARIFA = {"DICTADAS": "Tarifa_Dictada", "EN EL ESTUDIO SIN RESERVA": "Tarifa_Sin_Reserva",
              "NO FUE AL ESTUDIO": "Tarifa_No_Fue"}
INSTRUCTORAS_COLS = ["Nombre", "Estatus", "Horario"] + list(COL_TARIFA.values())
DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
DIAS_LARGOS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
# Orden fijo: pagos.py lee la columna G (PaymentID) y H (Estado) por posición
PAGOS_COLS = ["Fecha", "Matricula", "Concepto", "Monto", "Neto", "Metodo", "PaymentID", "Estado"]

# Paleta Sttoica
GUINDA = "#4A1525"
GUINDA_HOVER = "#631D31"
ROSA_PALO = "#B07A8A"
CREMA = "#F8F6F0"
CREMA_OSCURO = "#EFEBE1"
BORDE = "#DED7CB"
TEXTO = "#2C2A29"
TEXTO_SUAVE = "#7A726E"
VERDE = "#2E7D32"
ROJO = "#C62828"

# ------------------------------------------------------------------
# 2. ESTILOS CSS
# ------------------------------------------------------------------
st.markdown(f"""
<style>
:root {{ color-scheme: light !important; }}
.stApp {{ background-color: {CREMA} !important; color: {TEXTO} !important; font-family: 'Helvetica Neue', sans-serif; }}
#MainMenu {{visibility: hidden;}}
footer {{visibility: hidden;}}
header {{visibility: hidden;}}
div.block-container {{ padding-top: 1.5rem; max-width: 550px; margin: 0 auto; }}

html {{ -webkit-text-size-adjust: 100%; }}
input, select, textarea,
div[data-baseweb="input"] input,
div[data-baseweb="select"] input,
div[data-baseweb="select"] div {{ font-size: 16px !important; }}
button, a, label, [role="tab"], [role="radio"] {{ touch-action: manipulation; }}

/* NAVEGACIÓN TIPO CÁPSULA (aplica a todos los st.radio horizontales de la app) */
div[role="radiogroup"][role="radiogroup"] {{
    display: grid !important; grid-auto-flow: column !important;
    grid-auto-columns: minmax(0, 1fr) !important; gap: 8px !important; width: 100% !important;
}}
div[role="radiogroup"][role="radiogroup"] label {{
    background: #FFFFFF !important; background-color: #FFFFFF !important;
    border: 1px solid {BORDE} !important; border-radius: 999px !important;
    padding: 10px 6px !important; margin: 0 !important; min-width: 0 !important;
    display: flex !important; justify-content: center !important; align-items: center !important;
    box-shadow: 0 2px 6px rgba(0,0,0,0.05) !important; cursor: pointer !important;
    transition: all 0.15s ease-in-out !important;
}}
div[role="radiogroup"][role="radiogroup"] label:hover {{
    border-color: {GUINDA} !important; background-color: {CREMA_OSCURO} !important;
}}
/* ocultar el circulito del radio */
div[role="radiogroup"][role="radiogroup"] label div:not(:has(p)):not([data-testid="stMarkdownContainer"]),
div[role="radiogroup"][role="radiogroup"] label span:not(:has(p)):not(p span),
div[role="radiogroup"][role="radiogroup"] label svg {{
    display: none !important; width: 0 !important; height: 0 !important;
    margin: 0 !important; padding: 0 !important; border: 0 !important;
}}
div[role="radiogroup"][role="radiogroup"] label div[data-testid="stMarkdownContainer"] {{
    margin: 0 !important; padding: 0 !important; width: 100% !important;
}}
div[role="radiogroup"][role="radiogroup"] label p {{
    color: {GUINDA} !important; font-weight: 700 !important; font-size: 0.85rem !important;
    line-height: 1.2 !important; margin: 0 !important; text-align: center !important;
    white-space: nowrap !important;
}}
/* seleccionado: cápsula guinda con texto blanco */
div[role="radiogroup"][role="radiogroup"] label:has(input:checked),
div[role="radiogroup"][role="radiogroup"] label:has(input[aria-checked="true"]),
div[role="radiogroup"][role="radiogroup"] label[aria-checked="true"] {{
    background: {GUINDA} !important; background-color: {GUINDA} !important;
    border-color: {GUINDA} !important; box-shadow: 0 4px 10px rgba(74,21,37,0.28) !important;
}}
div[role="radiogroup"][role="radiogroup"] label:has(input:checked) p,
div[role="radiogroup"][role="radiogroup"] label:has(input[aria-checked="true"]) p,
div[role="radiogroup"][role="radiogroup"] label[aria-checked="true"] p {{
    color: #FFFFFF !important; font-weight: 800 !important;
}}

/* FILAS DE ASISTENCIA: botones en una sola línea también en celular */
[class*="st-key-fila_"] div[data-testid="stHorizontalBlock"] {{
    flex-wrap: nowrap !important; gap: 6px !important; align-items: center !important;
}}
[class*="st-key-fila_"] div[data-testid="stColumn"], [class*="st-key-fila_"] div[data-testid="column"] {{
    min-width: 0 !important;
}}
[class*="st-key-fila_"] div.stButton > button {{
    padding: 0.45rem 0 !important; border-radius: 10px !important; min-height: 0 !important;
    box-shadow: none !important;
}}

/* TIRA DE DÍAS: "Lun" arriba y "22" abajo */
.st-key-tira_dias div[role="radiogroup"][role="radiogroup"] {{ gap: 5px !important; }}
.st-key-tira_dias div[role="radiogroup"][role="radiogroup"] label {{ border-radius: 14px !important; padding: 8px 2px !important; }}
.st-key-tira_dias div[role="radiogroup"][role="radiogroup"] label p {{
    white-space: normal !important; word-spacing: 100vw; font-size: 0.8rem !important;
}}

/* Lo que el navegador llena solo (ID y PIN guardados) usa los colores de la app, para que siempre se lea */
input:-webkit-autofill, input:-webkit-autofill:hover, input:-webkit-autofill:focus, input:-webkit-autofill:active {{
    -webkit-box-shadow: 0 0 0 1000px {CREMA_OSCURO} inset !important; box-shadow: 0 0 0 1000px {CREMA_OSCURO} inset !important;
    -webkit-text-fill-color: {TEXTO} !important; caret-color: {TEXTO} !important;
}}

/* MENÚ DE LA ALUMNA: el icono va junto al nombre */
.st-key-nav_al p span {{
    font-size: 1.2rem !important; width: 1em; overflow: hidden; display: inline-block; line-height: 1 !important;
    vertical-align: middle !important; margin-right: 5px; color: inherit !important;
}}
.st-key-nav_al label:has(input:focus-visible) {{ outline: 3px solid {ROSA_PALO} !important; outline-offset: 2px; }}

/* AJUSTES PARA CELULAR */
@media (max-width: 480px) {{
    div.block-container {{ padding-left: 1rem !important; padding-right: 1rem !important; padding-top: 1rem !important; }}
    div[role="radiogroup"][role="radiogroup"] {{ gap: 5px !important; }}
    div[role="radiogroup"][role="radiogroup"] label {{ padding: 9px 2px !important; }}
    div[role="radiogroup"][role="radiogroup"] label p {{ font-size: 0.72rem !important; }}
    /* el menú de administrador tiene 6 secciones: en celular van en dos filas */
    .st-key-nav div[role="radiogroup"][role="radiogroup"] {{
        grid-auto-flow: row !important; grid-template-columns: repeat(3, minmax(0, 1fr)) !important;
    }}
}}
@media (max-width: 640px) {{
    /* en celular el menú de la alumna queda fijo abajo, con el icono arriba del nombre */
    .st-key-nav_al {{
        position: fixed !important; left: 10px; right: 10px; bottom: {SEPARACION_MENU}px; z-index: 980; width: auto !important;
        background: #FFFFFF; border: 1px solid {BORDE}; border-radius: 26px; padding: 5px; box-shadow: 0 8px 26px rgba(74,21,37,0.22);
    }}
    .st-key-nav_al [data-testid="stRadio"], .st-key-nav_al [data-testid="stElementContainer"] {{ width: 100% !important; }}
    .st-key-nav_al div[role="radiogroup"][role="radiogroup"] {{ gap: 2px !important; }}
    .st-key-nav_al div[role="radiogroup"][role="radiogroup"] label {{
        background: transparent !important; border: 0 !important; box-shadow: none !important;
        border-radius: 20px !important; padding: 6px 0 !important; min-height: 52px !important;
    }}
    .st-key-nav_al div[role="radiogroup"][role="radiogroup"] label p {{ color: {TEXTO_SUAVE} !important; font-size: 0.75rem !important; }}
    .st-key-nav_al p span {{ display: block !important; margin: 0 auto 2px !important; font-size: 1.45rem !important; }}
    .st-key-nav_al div[role="radiogroup"][role="radiogroup"] label:has(input:checked),
    .st-key-nav_al div[role="radiogroup"][role="radiogroup"] label[aria-checked="true"] {{
        background: {GUINDA} !important; box-shadow: none !important;
    }}
    .st-key-nav_al div[role="radiogroup"][role="radiogroup"] label:has(input:checked) p,
    .st-key-nav_al div[role="radiogroup"][role="radiogroup"] label[aria-checked="true"] p {{ color: #FFFFFF !important; }}
    .stApp:has(.st-key-nav_al) div.block-container {{ padding-bottom: {SEPARACION_MENU + 100}px !important; }}
}}
</style>
""", unsafe_allow_html=True)


# ------------------------------------------------------------------
# 3. UTILIDADES
# ------------------------------------------------------------------
def ahora() -> datetime:
    return datetime.now(TZ).replace(tzinfo=None) if TZ else datetime.now()


def hoy() -> date:
    return ahora().date()


def formato_moneda(valor: float) -> str:
    signo = "-" if valor < 0 else ""
    return f"{signo}${abs(valor):,.2f}"


def hora_a_time(h: str) -> dtime:
    t, ap = h.strip().split()
    hh, mm = (int(x) for x in t.split(":"))
    if ap.upper() == "PM" and hh != 12:
        hh += 12
    if ap.upper() == "AM" and hh == 12:
        hh = 0
    return dtime(hh, mm)


def orden_hora(h) -> dtime:
    """Para ordenar: las asistencias del historial pueden no traer hora, y van primero."""
    try:
        return hora_a_time(h)
    except (ValueError, AttributeError):
        return dtime.min


def slot_dt(fecha: str, hora: str):
    try:
        return datetime.combine(date.fromisoformat(str(fecha).strip()), hora_a_time(hora))
    except Exception:
        return None


def parse_fecha(v):
    s = str(v).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except Exception:
            pass
    return None


def parse_int(v):
    try:
        return int(float(str(v).strip()))
    except Exception:
        return None


def html(s: str):
    st.markdown(s, unsafe_allow_html=True)


def logo_html() -> str:
    """El logo en círculo para el encabezado; si falta logo.png, no pone nada."""
    if not LOGO.exists():
        return ""
    datos = base64.b64encode(LOGO.read_bytes()).decode()
    return (f"<div style='width:56px;height:56px;flex:none;border-radius:50%;background:{CREMA_OSCURO};border:1px solid {BORDE};"
            f"display:flex;align-items:center;justify-content:center;'>"
            f"<img src='data:image/png;base64,{datos}' alt='Logo de Sttoica Studio' style='height:32px;width:auto;'></div>")


def titulo(txt: str) -> str:
    return (f"<p style='font-size:0.8rem;color:{TEXTO_SUAVE};font-weight:700;"
            f"letter-spacing:1px;margin:14px 0 10px 0;'>{txt}</p>")


def tarjeta(contenido: str) -> str:
    return (f"<div style='background-color:#FFFFFF;border-radius:16px;padding:14px 18px;margin-bottom:10px;"
            f"border:1px solid {CREMA_OSCURO};box-shadow:0 2px 6px rgba(0,0,0,0.03);'>{contenido}</div>")


def mini_cards(items) -> str:
    cajas = "".join(
        f"<div style='flex:1;background:#FFFFFF;border:1px solid {CREMA_OSCURO};border-radius:16px;padding:12px 8px;text-align:center;"
        f"box-shadow:0 2px 6px rgba(0,0,0,0.03);'>"
        f"<p style='margin:0;font-size:0.68rem;color:{TEXTO_SUAVE};letter-spacing:0.5px;'>{etq}</p>"
        f"<p style='margin:4px 0 0 0;font-size:1.05rem;font-weight:800;color:{GUINDA};'>{val}</p></div>"
        for etq, val in items)
    return f"<div style='display:flex;gap:10px;margin-bottom:16px;'>{cajas}</div>"


BADGES = {
    "Activa": ("#E3F2E5", VERDE), "Pendiente": ("#FFF3E0", "#E65100"),
    "Vencida": ("#FDE7E7", ROJO), "Sin clases": ("#FDE7E7", ROJO),
    "Por vencer": ("#FFF8E1", "#B26A00"), "Asistió": ("#E3F2E5", VERDE),
    "No asistió": ("#FDE7E7", ROJO), "Por marcar": (CREMA_OSCURO, TEXTO_SUAVE),
    "En espera": ("#FFF8E1", "#B26A00"), "Sin paquete": ("#FDE7E7", ROJO),
    "De baja": (CREMA_OSCURO, TEXTO_SUAVE),
}


def badge(txt: str) -> str:
    bg, fg = BADGES.get(txt, (CREMA_OSCURO, GUINDA))
    return (f"<span style='background:{bg};color:{fg};padding:3px 10px;border-radius:999px;"
            f"font-size:0.72rem;font-weight:700;white-space:nowrap;'>{txt}</span>")


def barra_ocupacion(n: int, cupo: int) -> str:
    pct = min(100, int(n / cupo * 100)) if cupo else 0
    return (f"<div style='background:{CREMA_OSCURO};border-radius:999px;height:8px;margin-top:8px;'>"
            f"<div style='width:{pct}%;background:{GUINDA};height:8px;border-radius:999px;'></div></div>")


def barras_semanas(datos) -> str:
    """Barritas por semana; la última (la actual) va en guinda."""
    tope = max([n for _, n in datos] + [1])
    cols = ""
    for i, (_, n) in enumerate(datos):
        ultima = i == len(datos) - 1
        alto = max(4, int(n / tope * 70))
        cols += (f"<div style='flex:1;text-align:center;'>"
                 f"<div style='font-size:0.68rem;font-weight:700;color:{TEXTO_SUAVE};'>{n or '&nbsp;'}</div>"
                 f"<div style='height:{alto}px;border-radius:5px;"
                 f"background:{GUINDA if ultima else (ROSA_PALO if n else CREMA_OSCURO)};'></div></div>")
    ini, fin = datos[0][0], datos[-1][0]
    return (f"<div style='display:flex;gap:5px;align-items:flex-end;height:92px;'>{cols}</div>"
            f"<div style='display:flex;justify-content:space-between;font-size:0.7rem;color:{TEXTO_SUAVE};margin-top:6px;'>"
            f"<span>Semana del {ini.strftime('%d/%m')}</span><span>Esta semana</span></div>")


def link_whatsapp(telefono, mensaje: str):
    """Link a WhatsApp, o None si el teléfono no sirve. A 10 dígitos les pone lada de México."""
    tel = solo_digitos(telefono)
    if len(tel) == 10:
        tel = "52" + tel
    return f"https://wa.me/{tel}?text={quote(mensaje)}" if len(tel) >= 12 else None


def fecha_larga(d: date) -> str:
    return f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]}"


def grafica_barras(serie: pd.Series, color: str, fmt: str = "$,.0f"):
    data = serie.reset_index()
    data.columns = ["Etiqueta", "Monto"]
    data = data.sort_values("Monto", ascending=False)
    maximo = float(data["Monto"].max()) or 1.0
    base = alt.Chart(data).encode(
        y=alt.Y("Etiqueta:N", sort="-x", title=None,
                axis=alt.Axis(labelColor=GUINDA, labelFontSize=12, labelFontWeight=600, labelLimit=140,
                              ticks=False, domain=False, labelPadding=8)),
        x=alt.X("Monto:Q", title=None, axis=None, scale=alt.Scale(domain=[0, maximo * 1.3])),
        tooltip=[alt.Tooltip("Etiqueta:N", title="Concepto"), alt.Tooltip("Monto:Q", title="Total", format=fmt)],
    )
    barras = base.mark_bar(cornerRadiusEnd=8, size=24, color=color)
    textos = base.mark_text(align="left", dx=8, color=TEXTO, fontWeight="bold", fontSize=12).encode(
        text=alt.Text("Monto:Q", format=fmt))
    return ((barras + textos).properties(height=max(70, 46 * len(data)), background="#FFFFFF")
            .configure_view(stroke=None).configure_axis(grid=False))


def grafica_mensual(df: pd.DataFrame):
    d = (df[df["Tipo"].isin(["Ingreso", "Gasto"])]
         .groupby(["Mes", "Tipo"])["Monto_Num"].sum().reset_index())
    return (alt.Chart(d)
            .mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6)
            .encode(
                x=alt.X("Mes:N", title=None, axis=alt.Axis(labelColor=GUINDA, labelAngle=0, ticks=False, domain=False)),
                xOffset="Tipo:N",
                y=alt.Y("Monto_Num:Q", title=None,
                        axis=alt.Axis(labelColor=TEXTO_SUAVE, gridColor=CREMA_OSCURO, domain=False, ticks=False, format="$,.0f")),
                color=alt.Color("Tipo:N",
                                scale=alt.Scale(domain=["Ingreso", "Gasto"], range=["#7FB58A", GUINDA]),
                                legend=alt.Legend(orient="bottom", title=None, labelColor=TEXTO)),
                tooltip=[alt.Tooltip("Mes:N"), alt.Tooltip("Tipo:N"),
                         alt.Tooltip("Monto_Num:Q", title="Total", format="$,.2f")],
            )
            .properties(height=240, background="#FFFFFF")
            .configure_view(stroke=None))


# ------------------------------------------------------------------
# 4. GOOGLE SHEETS (HÍBRIDO: NUBE O LOCAL)
# ------------------------------------------------------------------
HOJAS = {
    "finanzas": {"titulo": None},  # la primera pestaña del archivo; sus encabezados están en el renglón 6
    "alumnas": {"titulo": "Alumnas", "columnas": ALUMNAS_COLS},
    "reservas": {"titulo": "Reservas", "columnas": RESERVAS_COLS},
    "pagos": {"titulo": "Pagos", "columnas": PAGOS_COLS},
    "instructoras": {"titulo": "Instructoras", "columnas": INSTRUCTORAS_COLS},
}


def credenciales():
    scope = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
    # 1. Modo Nube: Lee credenciales de Streamlit Secrets
    try:
        if "gcp_service_account" in st.secrets:
            return Credentials.from_service_account_info(dict(st.secrets["gcp_service_account"]), scopes=scope)
    except Exception:
        log.warning("No se pudieron usar las credenciales de Secrets; se intenta con credentials.json", exc_info=True)
    # 2. Modo Local: Si no está en Secrets, lee credentials.json
    with open("credentials.json", "r") as f:
        return Credentials.from_service_account_info(json.load(f), scopes=scope)


def preparar_hojas(hojas: dict, pestanas: dict) -> list:
    """Una sola vez, al abrir el archivo: llena Instructoras si está vacía y pasa los horarios de la versión anterior."""
    ws, filas = hojas["instructoras"], datos.leer("instructoras")
    header, completo = filas[0], {(d, h) for d in range(7) for h in HORARIOS}
    cambio = False
    if len(filas) < 2:
        base = {"Estatus": "Activa", "Horario": texto_horario(completo), **{COL_TARIFA[t]: m for t, m in TARIFAS.items()}}
        ws.append_rows([[{**base, "Nombre": n}.get(c, "") for c in header] for n in INSTRUCTORAS], value_input_option="RAW")
        cambio = True
    if "Horarios" not in pestanas:
        return ["instructoras"] if cambio else []

    vieja, semana = pestanas["Horarios"], {}
    for f in vieja.get_all_values()[1:]:
        if len(f) >= 3 and f[0].strip():
            semana.setdefault(f[0].strip(), {})[f[1].strip()] = f[2]
    col = header.index("Horario") + 1
    for i, f in enumerate(ws.get_all_values()[1:], start=2):
        nombre = f[header.index("Nombre")].strip()
        # Si su horario ya se cambió en Equipo, ese es el más reciente y se respeta
        if nombre in semana and leer_horario(f[col - 1]) == completo:
            turnos = {t for dia, horas in semana[nombre].items() for h in horas.split(",") for t in leer_horario(f"{dia} {h}")}
            ws.update_cell(i, col, texto_horario(turnos))
    vieja.update_title("Horarios (anterior)")  # se conserva como respaldo y ya no se vuelve a leer
    return ["instructoras"]


datos.configurar(credenciales, NOMBRE_SPREADSHEET, HOJAS, preparar_hojas)


def pagos_activos() -> bool:
    """True si hay sección [mercadopago] en secrets; si no, la app funciona igual pero sin cobros en línea."""
    try:
        return "mercadopago" in st.secrets
    except Exception:
        return False


def leer(nombre: str) -> list:
    return datos.leer(nombre)


def refrescar(*nombres):
    """Lee esas hojas directo de Google y espera. Se usa justo antes de guardar reservas, clases, paquetes o pagos."""
    datos.vivo(*nombres)


def terminar(mensaje: str):
    st.session_state["flash"] = mensaje
    st.rerun()


def en_orden(f):
    """Lo que mueve lugares, clases o dinero se hace de una cosa a la vez: así dos pestañas no usan la misma clase."""
    @functools.wraps(f)
    def g(*args, **kwargs):
        with datos.CANDADO:
            return f(*args, **kwargs)
    return g


VERSION_APP = Path(__file__).stat().st_mtime_ns


def por_hoja(*nombres):
    """Recuerda el resultado hasta que cambie alguna de esas hojas, cambie el día o se actualice la app."""
    def envolver(f):
        @functools.wraps(f)
        def g(*args):
            clave = (f.__name__, VERSION_APP, args, tuple(datos.version(n) for n in nombres), hoy())
            valor = datos.recordar(clave, lambda: f(*args))
            return valor.copy() if isinstance(valor, pd.DataFrame) else valor
        return g
    return envolver


def df_hoja(nombre: str, fila_header: int = 0) -> pd.DataFrame:
    def armar():
        rows = leer(nombre)
        if len(rows) <= fila_header:
            return pd.DataFrame()
        return pd.DataFrame(rows[fila_header + 1:], columns=rows[fila_header])
    return datos.recordar(("df", nombre, fila_header, datos.version(nombre)), armar).copy()


@por_hoja("finanzas")
def preparar_fin() -> pd.DataFrame:
    df = df_hoja("finanzas", 5)
    if not df.empty and "Monto" in df.columns:
        df["Monto_Num"] = pd.to_numeric(df["Monto"], errors="coerce").fillna(0)
    for col in ["Categoria", "Instructor"]:
        if col in df.columns:
            df[col] = df[col].astype(str).str.strip().str.capitalize()
    if "Fecha" in df.columns:
        df["Mes"] = df["Fecha"].astype(str).str[:7]
    return df


def estado_alumna(row) -> str:
    pago = str(row.get("Estatus_Pago", "")).strip().capitalize()
    venc = parse_fecha(row.get("Vencimiento", ""))
    rest = parse_int(row.get("Clases_Restantes", ""))
    if pago != "Pagado":
        return "Pendiente"
    if venc and venc < hoy():
        return "Vencida"
    # Sin número de clases o sin vencimiento no hay paquete: antes contaba como Activa
    # y podía reservar sin límite.
    if rest is None or venc is None:
        return "Sin paquete"
    if rest <= 0:
        return "Sin clases"
    return "Activa"


@por_hoja("alumnas")
def preparar_alumnas() -> pd.DataFrame:
    df = df_hoja("alumnas")
    if not df.empty:
        df["Estado"] = df.apply(estado_alumna, axis=1)
    return df


def minutos(h: str) -> int:
    t = hora_a_time(h)
    return t.hour * 60 + t.minute


def hora_txt(m: int) -> str:
    """480 -> '08:00 AM' (mismo formato que usa la hoja Reservas)"""
    hh, mm = divmod(m, 60)
    return f"{(hh % 12) or 12:02d}:{mm:02d} {'AM' if hh < 12 else 'PM'}"


HORAS_POSIBLES = [hora_txt(m) for m in range(6 * 60, 21 * 60 + 30, 30)]  # 6:00 AM a 9:00 PM


def leer_horario(txt) -> set:
    """'Lun 08:00 AM, Mié 05:00 PM' -> {(0, '08:00 AM'), (2, '05:00 PM')}. Ignora lo que no entiende."""
    claves = ["lun", "mar", "mi", "jue", "vie", "s", "dom"]  # 'mi' y 's' aceptan con y sin acento
    turnos = set()
    for dia, hh, mm, ap in re.findall(r"([A-Za-zÁÉÍÓÚáéíóú]+)\.?\s+(\d{1,2}):(\d{2})\s*([AaPp])\.?\s*[Mm]", str(txt)):
        d = next((i for i, c in enumerate(claves) if dia.lower().startswith(c)), None)
        if d is not None and 1 <= int(hh) <= 12 and int(mm) < 60:
            turnos.add((d, f"{int(hh):02d}:{mm} {ap.upper()}M"))
    return turnos


def texto_horario(turnos) -> str:
    return ", ".join(f"{DIAS[d]} {h}" for d, h in sorted(turnos, key=lambda t: (t[0], minutos(t[1]))))


@por_hoja("instructoras")
def equipo() -> list:
    """Todas las instructoras de la hoja, también las que están de baja."""
    lista, df = [], df_hoja("instructoras")
    for idx, r in df.iterrows():
        nombre = str(r.get("Nombre", "")).strip()
        if not nombre:
            continue
        tarifas = {}
        for tipo, normal in TARIFAS.items():
            try:
                tarifas[tipo] = max(0.0, float(str(r.get(COL_TARIFA[tipo], "")).replace("$", "").replace(",", "")))
            except ValueError:
                tarifas[tipo] = normal
        lista.append({"idx": idx, "nombre": nombre, "tarifas": tarifas,
                      "activa": str(r.get("Estatus", "")).strip().lower() == "activa",
                      "horario": leer_horario(r.get("Horario", ""))})
    return lista


def instructoras_activas() -> list:
    return [e["nombre"] for e in equipo() if e["activa"]]


def tarifa_de(nombre: str, tipo_clase: str) -> float:
    e = next((e for e in equipo() if e["nombre"] == nombre), None)
    return e["tarifas"][tipo_clase] if e else TARIFAS[tipo_clase]


def da_clase(nombre: str, fecha: date, hora: str) -> bool:
    return any(e["nombre"] == nombre and e["activa"] and (fecha.weekday(), hora) in e["horario"] for e in equipo())


def fila_por_header(nombre: str, datos: dict) -> list:
    header = leer(nombre)[0]
    return [datos.get(c, "") for c in header]


def actualizar_celdas(nombre: str, fila: int, valores: dict):
    """Espera a que Google confirme; el cambio se ve de inmediato en la app, sin volver a leer la hoja."""
    datos.actualizar(nombre, {fila: valores})


def fila_alumna(id_al: str):
    """Índice de la alumna en la hoja, leída en ese momento de Google. None si ya no está."""
    refrescar("alumnas")
    al = df_hoja("alumnas")
    if al.empty:
        return None
    m = al.index[al["ID"].str.strip().str.upper() == str(id_al).strip().upper()]
    return int(m[0]) if len(m) else None


LLAVE_RESERVA = ["Fecha", "Hora", "Alumna", "ID_Alumna", "Timestamp"]


def ubicar_reserva(idx, r):
    """Dónde está ahora esa reserva (pudieron borrar o mover renglones a mano). None si no se puede saber."""
    res = df_hoja("reservas")
    if res.empty:
        return None
    igual = (res[LLAVE_RESERVA] == [r[c] for c in LLAVE_RESERVA]).all(axis=1)
    if idx in res.index and igual.loc[idx]:
        return idx
    donde = res.index[igual]
    return donde[0] if len(donde) == 1 else None


def marcar_reserva(idx, r, valores: dict) -> bool:
    """Asistencias y avisos. Si hace rato que no se lee la hoja, primero confirma que sea el mismo renglón."""
    if datos.edad("reservas") > datos.FRESCO:
        refrescar("reservas")
    i = ubicar_reserva(idx, r)
    if i is None:
        st.error("Esa reserva cambió en la hoja. Recarga la página e intenta de nuevo.")
        return False
    actualizar_celdas("reservas", i + 2, valores)
    return True


def fila_finanza(tipo, tipo_clase, categoria, detalle, monto, instructor, n=0) -> list:
    t = ahora()
    id_mov = t.strftime("%Y%m%d%H%M%S") + (f"{n:02d}" if n else "")
    return [id_mov, t.strftime("%Y-%m-%d"), t.strftime("%H:%M:%S"), tipo, tipo_clase or "N/A",
            categoria, detalle, monto, instructor or "N/A", "", ""]


def siguiente_id(df: pd.DataFrame) -> str:
    nums = []
    if not df.empty:
        for v in df["ID"]:
            m = re.search(r"(\d+)$", str(v))
            if m:
                nums.append(int(m.group(1)))
    return f"STTOICA-{(max(nums) if nums else 0) + 1:02d}"


def solo_digitos(v) -> str:
    return re.sub(r"\D", "", str(v))


def pin_de(row) -> str:
    """PIN de la alumna: columna PIN, o los últimos 4 dígitos del teléfono si está vacía."""
    pin = solo_digitos(row.get("PIN", ""))
    if pin:
        return pin
    return solo_digitos(row.get("Telefono", ""))[-4:]


def ajustar_clases(id_alumna: str, nombre: str, delta: int):
    """Suma o resta clases. Quien la llama ya leyó "alumnas" en vivo y tiene el turno (en_orden)."""
    al = df_hoja("alumnas")
    if al.empty:
        return
    m = al["ID"].str.strip().str.upper() == str(id_alumna).strip().upper() if str(id_alumna).strip() else al["Nombre"] == nombre
    if not m.any():
        return
    idx = al[m].index[0]
    actual = parse_int(al.loc[idx, "Clases_Restantes"])
    if actual is None:
        return
    actualizar_celdas("alumnas", idx + 2, {"Clases_Restantes": max(0, actual + delta)})


@en_orden
def activar_pago_en_linea(matricula, concepto, monto, neto, payment_id):
    """
    pagos.py llama esto UNA sola vez cuando un pago de Mercado Pago queda Aprobado.
    Si el concepto es un paquete (misma lógica que "Registrar pago / renovar paquete"):
    marca a la alumna como Pagado, suma las clases y pone el nuevo vencimiento.
    Siempre anota el ingreso en Finanzas y, si hay, la comisión de Mercado Pago como gasto.
    """
    refrescar("alumnas")
    al = preparar_alumnas()
    if al.empty:
        raise RuntimeError("no hay alumnas registradas")
    m = al["ID"].str.strip().str.upper() == str(matricula).strip().upper()
    if not m.any():
        raise RuntimeError(f"no encontré la matrícula {matricula}")
    idx = al[m].index[0]
    a = al.loc[idx]
    nombre = str(a["Nombre"])
    monto = float(monto or 0)
    detalle = f"Mercado Pago {nombre} #{payment_id}"

    if concepto in PAQUETES:
        pq = PAQUETES[concepto]
        rest = parse_int(a.get("Clases_Restantes", "")) or 0
        conserva = rest
        actualizar_celdas("alumnas", idx + 2, {
            "Estatus_Pago": "Pagado", "Paquete": concepto,
            "Clases_Restantes": pq["clases"] + conserva,
            "Vencimiento": str(hoy() + timedelta(days=pq["dias"]))})
        filas = [fila_finanza("Ingreso", f"Paquete {concepto}", "Paquete de clases", detalle, monto, "Estudio")]
    else:
        filas = [fila_finanza("Ingreso", concepto, "Ingreso General", detalle, monto, "Estudio")]

    try:
        comision = round(monto - float(neto), 2)
    except (TypeError, ValueError):
        comision = 0
    if comision > 0:
        filas.append(fila_finanza("Gasto", "Comisión", "Comisiones", f"Comisión Mercado Pago #{payment_id}",
                                  comision, "N/A", n=1))

    datos.agregar_filas("finanzas", filas)


def ocupacion(res: pd.DataFrame, fecha, hora, instructor) -> int:
    if res.empty:
        return 0
    m = ((res["Fecha"] == str(fecha)) & (res["Hora"] == hora) &
         (res["Instructor"] == instructor) & (res["Estatus"] == "Confirmada"))
    return int(m.sum())


def reservas_de(res: pd.DataFrame, id_al: str, nombre: str) -> pd.DataFrame:
    if res.empty:
        return res
    ids = res["ID_Alumna"].str.strip().str.upper()
    return res[(ids == id_al.upper()) | ((ids == "") & (res["Alumna"] == nombre))]


def en_espera(res: pd.DataFrame, fecha, hora, instructor) -> pd.DataFrame:
    if res.empty:
        return res
    return res[(res["Fecha"] == str(fecha)) & (res["Hora"] == hora) &
               (res["Instructor"] == instructor) & (res["Estatus"] == "En espera")]


def misma_hora(res, id_al, nombre, fecha, hora, estatus) -> bool:
    mias = reservas_de(res, id_al, nombre)
    if mias.empty:
        return False
    return bool(((mias["Fecha"] == str(fecha)) & (mias["Hora"] == hora) & mias["Estatus"].isin(estatus)).any())


@en_orden
def reservar(id_al, nombre, fecha, hora, instructora):
    """Reserva un lugar o, si la clase está llena, apunta en la lista de espera. Regresa (ok, mensaje)."""
    refrescar("reservas", "alumnas", "instructoras")
    res, al = df_hoja("reservas"), preparar_alumnas()
    yo = al[al["ID"].str.strip().str.upper() == id_al.upper()]
    if yo.empty or yo.iloc[0]["Estado"] != "Activa":
        return False, "Tu paquete no está activo. Revisa la sección Cuenta."
    dt = slot_dt(str(fecha), hora)
    if not dt or dt <= ahora():
        return False, "Esa clase ya empezó. Elige otro horario."
    if not da_clase(instructora, dt.date(), hora):
        return False, "Esa clase ya no está en el horario. Elige otra."
    if misma_hora(res, id_al, nombre, fecha, hora, ["Confirmada", "En espera"]):
        return False, "Ya tienes una clase o lista de espera a esa misma hora."

    llena = ocupacion(res, fecha, hora, instructora) >= CUPO_MAX
    if llena and dt - ahora() < timedelta(hours=HORAS_MIN_ESPERA):
        return False, "Esa clase se acaba de llenar. Elige otro horario."
    fila = fila_por_header("reservas", {
        "Fecha": str(fecha), "Hora": hora, "Alumna": nombre, "Instructor": instructora,
        "Estatus": "En espera" if llena else "Confirmada",
        "Timestamp": ahora().strftime("%Y-%m-%d %H:%M:%S"), "ID_Alumna": id_al})
    datos.agregar_filas("reservas", [fila])
    if llena:
        return True, "Quedaste en la lista de espera. No se te descuenta clase hasta que entres."

    # Verificación posterior: si dos alumnas reservaron al mismo tiempo, gana quien
    # quedó primero en la hoja; la otra reserva se cancela automáticamente.
    refrescar("reservas")
    res2 = df_hoja("reservas")
    mismo = res2[(res2["Fecha"] == str(fecha)) & (res2["Hora"] == hora) &
                 (res2["Instructor"] == instructora) & (res2["Estatus"] == "Confirmada")]
    propias = mismo[mismo["ID_Alumna"].str.strip().str.upper() == id_al.upper()]
    if not propias.empty and list(mismo.index).index(propias.index[-1]) + 1 > CUPO_MAX:
        actualizar_celdas("reservas", propias.index[-1] + 2, {"Estatus": "Cancelada"})
        return False, "Alguien tomó el último lugar al mismo tiempo. No se te descontó ninguna clase."
    ajustar_clases(id_al, nombre, -1)
    return True, "¡Clase agendada con éxito!"


@en_orden
def avanzar_espera(fecha, hora, instructora) -> list:
    """
    Mete a las primeras de la lista de espera en los lugares libres. Regresa sus nombres.
    Quien la llama acaba de leer reservas, alumnas e instructoras en vivo.
    """
    dt = slot_dt(str(fecha), hora)
    if not dt or dt - ahora() < timedelta(hours=HORAS_MIN_ESPERA):
        return []
    if not da_clase(instructora, dt.date(), hora):
        return []  # está de baja o ya no da esa clase: no entra nadie más
    res = df_hoja("reservas")
    libres = CUPO_MAX - ocupacion(res, fecha, hora, instructora)
    entraron = []
    for idx, r in en_espera(res, fecha, hora, instructora).iterrows():
        if len(entraron) >= libres:
            break
        al = preparar_alumnas()
        yo = al[al["ID"].str.strip().str.upper() == r["ID_Alumna"].strip().upper()]
        # Se salta a quien ya no tiene paquete activo o ya tiene otra clase a esa hora
        if yo.empty or yo.iloc[0]["Estado"] != "Activa":
            continue
        if misma_hora(res, r["ID_Alumna"].strip(), r["Alumna"], fecha, hora, ["Confirmada"]):
            continue
        actualizar_celdas("reservas", idx + 2, {"Estatus": "Confirmada", "Origen": "Por avisar"})
        ajustar_clases(r["ID_Alumna"], r["Alumna"], -1)
        entraron.append(r["Alumna"])
    return entraron


# Estas asistencias nunca descontaron una clase: si se cancelan, no hay nada que devolver
SIN_DESCUENTO = ("Sin descuento", historial.ORIGEN)


@en_orden
def cancelar_reserva(idx, r):
    """Cancela, devuelve la clase y mete a la siguiente de la lista de espera. Regresa (ok, mensaje o quiénes entraron)."""
    refrescar("reservas", "alumnas", "instructoras")
    i = ubicar_reserva(idx, r)
    if i is None or df_hoja("reservas").loc[i, "Estatus"] != r["Estatus"]:
        return False, "Esa reserva acaba de cambiar. Revisa la lista e intenta de nuevo."
    actualizar_celdas("reservas", i + 2, {"Estatus": "Cancelada"})
    if r["Estatus"] != "Confirmada":
        return True, []
    if r.get("Origen", "") not in SIN_DESCUENTO:
        ajustar_clases(r["ID_Alumna"], r["Alumna"], +1)
    return True, avanzar_espera(r["Fecha"], r["Hora"], r["Instructor"])


@por_hoja("reservas")
def asistencias_todas() -> dict:
    """{matrícula, o ("nombre", nombre) si la reserva no trae matrícula: ([(fecha, hora, instructora)], [fechas por marcar])}"""
    res, todas = df_hoja("reservas"), {}
    if res.empty:
        return todas
    res = res[res["Estatus"] == "Confirmada"]
    for f, h, i, asis, ida, nom in zip(res["Fecha"], res["Hora"], res["Instructor"], res["Asistencia"], res["ID_Alumna"], res["Alumna"]):
        dia = parse_fecha(f)
        if not dia or dia > hoy() or asis not in ("Asistió", ""):
            continue
        asistidas, por_marcar = todas.setdefault(ida.strip().upper() or ("nombre", nom), ([], []))
        if asis:
            asistidas.append((dia, h, i))
        else:
            por_marcar.append(dia)
    return todas


@por_hoja("reservas")
def constancia(id_al: str, nombre: str) -> dict:
    """Asistencias y racha de una alumna."""
    a1, p1 = asistencias_todas().get(id_al.strip().upper(), ([], []))
    a2, p2 = asistencias_todas().get(("nombre", nombre), ([], []))
    asistidas = a1 + a2
    fechas = [a[0] for a in asistidas]
    return {"asistidas": asistidas, "fechas": fechas, **rec.calcular_racha(fechas, p1 + p2, hoy())}


@por_hoja("reservas", "alumnas")
def tabla_del_mes() -> list:
    """[(clases, nombre corto, matrícula)], de más a menos, sin quienes prefieren no aparecer."""
    tabla = []
    for _, a in df_hoja("alumnas").iterrows():
        if str(a.get("En_Tabla", "")).strip().lower() == "no":
            continue
        ida = str(a["ID"]).strip()
        n = rec.clases_del_mes(constancia(ida, str(a["Nombre"]))["fechas"], hoy())
        if n:
            tabla.append((n, rec.nombre_corto(a["Nombre"]), ida.upper()))
    return sorted(tabla, key=lambda t: (-t[0], t[1]))


# ------------------------------------------------------------------
# 5. CONTROL DE ACCESO
# ------------------------------------------------------------------
@st.cache_resource
def intentos() -> dict:
    """{cuenta: (fallos, bloqueada hasta)}. Se comparte entre todas las sesiones: recargar la página no lo reinicia."""
    return {}


def segundos_bloqueo(cuenta: str) -> int:
    return max(0, math.ceil(intentos().get(cuenta, (0, 0))[1] - time.time()))


def anotar_intento(cuenta: str, bien: bool):
    todos = intentos()
    if bien:
        todos.pop(cuenta, None)
        return
    if len(todos) > 5000:  # que nadie llene la memoria probando matrículas inventadas
        for c in [c for c, (_, hasta) in list(todos.items()) if hasta < time.time()]:
            todos.pop(c, None)
    fallos = todos.get(cuenta, (0, 0))[0] + 1
    todos[cuenta] = (0, time.time() + BLOQUEO_SEG) if fallos >= MAX_INTENTOS else (fallos, 0)


CUENTA_DUENA = "*duena*"


def acceso_admin() -> bool:
    if st.session_state.get("admin_ok"):
        return True

    clave = None
    try:
        if "admin_password" in st.secrets:
            clave = str(st.secrets["admin_password"])
        elif "gcp_service_account" in st.secrets and "admin_password" in st.secrets["gcp_service_account"]:
            clave = str(st.secrets["gcp_service_account"]["admin_password"])
    except Exception:
        pass

    if not clave:
        st.error("Falta configurar `admin_password` en los secrets de la app "
                 "(Streamlit Cloud: Settings → Secrets; local: .streamlit/secrets.toml).")
        return False

    if segundos_bloqueo(CUENTA_DUENA):
        st.error(f"Demasiados intentos. Espera {segundos_bloqueo(CUENTA_DUENA)} segundos.")
        return False

    pwd = st.text_input("Ingresa tu contraseña de Dueño:", type="password")
    if pwd:
        if hmac.compare_digest(pwd.encode(), clave.encode()):
            anotar_intento(CUENTA_DUENA, True)
            st.session_state["admin_ok"] = True
            st.session_state.pop("pwd_fallida", None)
            st.rerun()
        # Streamlit repite la página con el mismo texto: una contraseña equivocada solo cuenta una vez
        huella = hashlib.sha256(pwd.encode()).hexdigest()
        if st.session_state.get("pwd_fallida") != huella:
            st.session_state["pwd_fallida"] = huella
            anotar_intento(CUENTA_DUENA, False)
        st.error("Contraseña incorrecta.")
    else:
        st.warning("🔒 Ingresa la contraseña de administrador para ver el panel completo.")
    return False


# ------------------------------------------------------------------
# 6. VISTA ALUMNA
# ------------------------------------------------------------------
def login_alumna():
    html(tarjeta(f"<p style='font-size:0.85rem;color:{GUINDA};font-weight:700;letter-spacing:1px;margin:0;'>"
                 "PORTAL DE RESERVAS STTOICA</p>"))
    with st.form("form_entrar"):
        matricula = st.text_input("Tu ID o matrícula (Ej. STTOICA-01)").strip()
        pin = st.text_input("Tu PIN (por defecto, los últimos 4 dígitos de tu teléfono)",
                            type="password", max_chars=8).strip()
        entrar = st.form_submit_button("Entrar", width="stretch")
    if not entrar:
        return
    cuenta = matricula.upper()[:40]
    if not cuenta:
        st.warning("Escribe tu matrícula y tu PIN.")
        return
    if segundos_bloqueo(cuenta):
        st.error(f"Demasiados intentos. Espera {segundos_bloqueo(cuenta)} segundos.")
        return
    df_al = preparar_alumnas()
    if df_al.empty or "ID" not in df_al.columns:
        st.warning("⚠️ El sistema de matrículas se está configurando. Vuelve a intentarlo en un momento.")
        return
    match = df_al[df_al["ID"].str.strip().str.upper() == cuenta]
    esperado = pin_de(match.iloc[0]) if not match.empty else ""
    bien = bool(esperado) and hmac.compare_digest(solo_digitos(pin).encode(), esperado.encode())
    anotar_intento(cuenta, bien)
    if bien:
        st.session_state["al_id"] = str(match.iloc[0]["ID"]).strip()
        st.rerun()
    st.warning("⚠️ ID o PIN incorrectos. Verifica tus datos o comunícate al estudio.")


@st.cache_resource
def pases_usados() -> dict:
    """{código del pase: cuándo vence}. Cada pase sirve una sola vez."""
    return {}


def firma_pase(datos: str) -> str:
    clave = str(st.secrets["mercadopago"]["access_token"]).encode()
    return hmac.new(clave, f"pase|{datos}".encode(), hashlib.sha256).hexdigest()


def crear_pase(id_al: str) -> str:
    """Pase firmado, de un solo uso y con vencimiento. Sin la firma nadie puede inventar uno para entrar como otra alumna."""
    matricula = base64.urlsafe_b64encode(str(id_al).strip().encode()).decode().rstrip("=")
    datos = f"{matricula}.{int(time.time() + PASE_HORAS * 3600)}.{secrets.token_hex(8)}"
    return f"{datos}.{firma_pase(datos)}"


def entrar_con_pase():
    """Si la alumna vuelve de Mercado Pago con un pase válido, le abre su sesión."""
    pase = st.query_params.get("pase")
    if not pase:
        return
    del st.query_params["pase"]
    try:
        datos, firma = pase.rsplit(".", 1)
        matricula, vence, codigo = datos.split(".")
        if not hmac.compare_digest(firma.encode(), firma_pase(datos).encode()) or int(vence) < time.time():
            return
        id_al = base64.urlsafe_b64decode(matricula + "=" * (-len(matricula) % 4)).decode()
    except Exception:
        return  # pase dañado: entra con su matrícula y PIN, como siempre
    usados = pases_usados()
    for viejo in [c for c, v in list(usados.items()) if v < time.time()]:
        usados.pop(viejo, None)
    if codigo in usados:
        return
    usados[codigo] = int(vence)
    st.session_state["al_id"] = id_al


def salir_alumna():
    for k in ("al_id", "ultima_reserva", "por_confirmar"):
        st.session_state.pop(k, None)


ICONOS_ALUMNA = {"Inicio": "home", "Clases": "calendar_month", "Logros": "star", "Cuenta": "person"}


def vista_alumna():
    id_al = st.session_state.get("al_id", "")
    if not id_al:  # la entrada se muestra sin esperar a Google; los datos ya vienen en camino
        login_alumna()
        return
    df_al = preparar_alumnas()
    match = df_al[df_al["ID"].str.strip().str.upper() == id_al.upper()] if not df_al.empty else df_al
    if match.empty:
        salir_alumna()
        login_alumna()
        return

    info = match.iloc[0]
    res = df_hoja("reservas")
    seccion = st.radio("Sección", list(ICONOS_ALUMNA), horizontal=True, width="stretch", label_visibility="collapsed",
                       key="nav_al", format_func=lambda x: f":material/{ICONOS_ALUMNA[x]}: {x}")
    st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
    if seccion == "Inicio":
        alumna_inicio(info, res)
    elif seccion == "Clases":
        alumna_clases(info, res)
    elif seccion == "Logros":
        alumna_logros(info)
    else:
        alumna_cuenta(info)


def aviso_paquete(info, con_pago=True):
    """Explica por qué no puede reservar y le ofrece pagar ahí mismo."""
    mensajes = {
        "Pendiente": "Tienes un pago pendiente. Comunícate a recepción para activar tu paquete.",
        "Vencida": "Tu paquete de clases está vencido. Comunícate a recepción para renovarlo.",
        "Sin clases": "Ya usaste todas las clases de tu paquete. Comunícate a recepción para renovar.",
        "Sin paquete": "Todavía no tienes un paquete de clases. Comunícate a recepción para activarlo.",
    }
    st.error(mensajes.get(info["Estado"], "Acceso denegado."))
    if con_pago and pagos_activos():
        with st.expander("💳 Pagar en línea", expanded=True):
            pagos.seccion_pagar(str(info["ID"]).strip(), nombre=str(info["Nombre"]), crear_pase=crear_pase)


def ir_a_tarjetas():
    st.session_state["nav_al"] = "Logros"


def alumna_inicio(info, res):
    id_al, nombre = str(info["ID"]).strip(), str(info["Nombre"])
    primer = escape(nombre.split()[0]) if nombre.split() else "Alumna"
    r = constancia(id_al, nombre)
    asistidas, fechas = r["asistidas"], r["fechas"]
    emoji, nom_nivel, faltan = rec.nivel(r["racha"])

    if r["racha"] == 0:
        sub = "Tu racha empieza con tu próxima clase."
    elif r["esta_semana"]:
        sub = "Ya cumpliste esta semana."
    else:
        sub = "Ven a una clase esta semana para sumar otra."
    if faltan and r["racha"]:
        sub += f" Te {'falta 1 semana' if faltan == 1 else f'faltan {faltan} semanas'} para el siguiente nivel."
    html(f"<div style='background:{GUINDA};border-radius:20px;padding:22px;margin-bottom:14px;box-shadow:0 8px 18px rgba(74,21,37,0.25);'>"
         f"<p style='margin:0;font-size:0.95rem;color:{CREMA_OSCURO};'>Hola, {primer}</p>"
         f"<div style='display:flex;align-items:center;gap:14px;margin-top:8px;'><div style='font-size:2.4rem;line-height:1;'>{emoji}</div>"
         f"<div><p style='margin:0;font-size:1.5rem;font-weight:800;line-height:1.2;color:#FFFFFF;'>"
         f"{r['racha']} {'semana' if r['racha'] == 1 else 'semanas'} de racha</p>"
         f"<p style='margin:2px 0 0 0;font-size:0.8rem;color:{CREMA_OSCURO};'>Nivel {nom_nivel}</p></div></div>"
         f"<p style='margin:12px 0 0 0;font-size:0.82rem;color:{CREMA_OSCURO};'>{sub}</p></div>")

    if tarjetas and asistidas:
        st.button("📸 Crear mi tarjeta para Instagram", key="ir_tarjetas", type="primary", width="stretch", on_click=ir_a_tarjetas)

    restantes, vence = parse_int(info.get("Clases_Restantes", "")), parse_fecha(info.get("Vencimiento", ""))
    html(mini_cards([
        ("CLASES RESTANTES", restantes if restantes is not None else "—"),
        ("VENCE", vence.strftime("%d/%m/%Y") if vence else "—"),
        ("ESTE MES", rec.clases_del_mes(fechas, hoy())),
    ]))
    if info["Estado"] != "Activa":
        aviso_paquete(info)
    boton_confirmar_whatsapp(id_al, nombre)
    mis_proximas(id_al, nombre, res)


def boton_confirmar_whatsapp(id_al, nombre):
    ur = st.session_state.get("ultima_reserva")
    if not ur or ur["id"] != id_al:
        return
    st.success(f"Reserva confirmada: {ur['fecha']} a las {ur['hora']} con {ur['instructora']}.")
    try:
        numero = str(st.secrets.get("whatsapp_estudio", "")).strip()
    except Exception:
        numero = ""
    if numero:
        msg = (f"Hola, soy {nombre} ({id_al}). Confirmo mi clase del {ur['fecha']} "
               f"a las {ur['hora']} con {ur['instructora']}.")
        st.link_button("📲 Enviar confirmación por WhatsApp", f"https://wa.me/{numero}?text={quote(msg)}", width="stretch")


def mis_proximas(id_al, nombre, res):
    proximas = []
    mias = reservas_de(res, id_al, nombre)
    if not mias.empty:
        for idx, r in mias[mias["Estatus"].isin(["Confirmada", "En espera"])].iterrows():
            dt = slot_dt(r["Fecha"], r["Hora"])
            if dt and dt >= ahora():
                proximas.append((dt, idx, r))
        proximas.sort(key=lambda x: x[0])

    html(titulo("MIS PRÓXIMAS CLASES"))
    if not proximas:
        st.caption("Aún no tienes clases agendadas. Aparta la tuya en la sección Clases.")
    for dt, idx, r in proximas:
        espera = r["Estatus"] == "En espera"
        extra = ""
        if espera:
            lugar = list(en_espera(res, r["Fecha"], r["Hora"], r["Instructor"]).index).index(idx) + 1
            extra = f" · Lugar {lugar} en la lista"
        elif r.get("Origen", "") in ("Por avisar", "Avisada"):
            extra = " · Entraste desde la lista de espera"
        elif r.get("Origen", "") in ("Avisar cambio", "Cambio avisado"):
            extra = " · Cambió la instructora"
        html(tarjeta(
            f"<div style='display:flex;justify-content:space-between;align-items:center;gap:10px;'>"
            f"<div><p style='margin:0;font-weight:700;color:#1A1817;'>{fecha_larga(dt.date())}, {escape(r['Hora'])}</p>"
            f"<p style='margin:0;font-size:0.8rem;color:{TEXTO_SUAVE};'>Con {escape(r['Instructor'])}{extra}</p></div>"
            f"{badge('En espera') if espera else ''}</div>"))
        if espera:
            if st.button("Salir de la lista de espera", key=f"cx_{idx}", width="stretch"):
                ok, msg = cancelar_reserva(idx, r)
                terminar("Saliste de la lista de espera." if ok else msg)
        elif dt - ahora() >= timedelta(hours=HORAS_MIN_CANCELAR):
            if st.button("Cancelar esta clase", key=f"cx_{idx}", width="stretch"):
                ok, msg = cancelar_reserva(idx, r)
                if ok:
                    st.session_state.pop("ultima_reserva", None)
                terminar("Clase cancelada. Tu clase regresó a tu paquete." if ok else msg)
        else:
            st.caption(f"Solo se puede cancelar con {HORAS_MIN_CANCELAR} horas de anticipación.")


def alumna_clases(info, res):
    id_al, nombre = str(info["ID"]).strip(), str(info["Nombre"])
    if info["Estado"] != "Activa":
        aviso_paquete(info)
        return
    boton_confirmar_whatsapp(id_al, nombre)

    ultimo = hoy() + timedelta(days=DIAS_ADELANTE)
    inicios = [hoy() + timedelta(days=7 * i) for i in range(DIAS_ADELANTE // 7 + 1)]
    c1, c2 = st.columns(2)
    inicio = c1.selectbox("Semana", inicios, format_func=lambda d: "Próximos 7 días" if d == hoy()
                          else f"Desde el {d.day} de {MESES[d.month - 1]}")
    quien = c2.selectbox("Instructora", ["Todas"] + instructoras_activas())
    dias = [d for d in (inicio + timedelta(days=i) for i in range(7)) if d <= ultimo]
    with st.container(key="tira_dias"):
        fecha = st.radio("Día", dias, horizontal=True, width="stretch", label_visibility="collapsed", key=f"dia_{inicio}",
                         format_func=lambda d: f"{DIAS[d.weekday()]} {d.day}")

    html(titulo(fecha_larga(fecha).upper()))
    turnos = {}  # {hora: [instructoras que dan clase a esa hora ese día]}
    for e in equipo():
        if e["activa"] and quien in ("Todas", e["nombre"]):
            for d, h in e["horario"]:
                if d == fecha.weekday():
                    turnos.setdefault(h, []).append(e["nombre"])
    if not turnos:
        st.info("No hay clases ese día. Elige otra fecha." if quien == "Todas"
                else f"{quien} no da clase ese día. Elige otra fecha u otra instructora.")
        return
    horas = sorted((h for h in turnos if slot_dt(str(fecha), h) > ahora()), key=minutos)
    if not horas:
        st.info("Ya no hay más clases ese día. Elige otra fecha.")
        return
    if not res.empty:
        res = res[res["Fecha"] == str(fecha)]  # de aquí en adelante solo importa ese día
    for h in horas:
        dt = slot_dt(str(fecha), h)
        html(f"<p style='margin:12px 0 2px 0;font-weight:800;color:{GUINDA};'>{h}</p>")
        for instr in turnos[h]:
            lugares = max(0, CUPO_MAX - ocupacion(res, fecha, h, instr))
            mias = reservas_de(res, id_al, nombre)
            if not mias.empty:
                mias = mias[(mias["Fecha"] == str(fecha)) & (mias["Hora"] == h) & (mias["Instructor"] == instr) &
                            mias["Estatus"].isin(["Confirmada", "En espera"])]
            clave = f"{fecha}_{h}_{instr}"
            limpia = re.sub(r"\W", "", clave)
            fila = st.container(key=f"fila_cl_{limpia}")
            izq, der = fila.columns([3, 2])
            if lugares == 0:
                n = len(en_espera(res, fecha, h, instr))
                detalle = "Clase llena" + (f" · {n} en espera" if n else "")
            else:
                detalle = "Queda 1 lugar" if lugares == 1 else f"Quedan {lugares} lugares"
            izq.markdown(f"<p style='margin:0;font-weight:600;color:#1A1817;'>{escape(instr)}</p>"
                         f"<p style='margin:0;font-size:0.76rem;color:{ROJO if lugares <= 2 else TEXTO_SUAVE};'>{detalle}</p>",
                         unsafe_allow_html=True)
            if not mias.empty:
                der.button("En espera" if mias.iloc[0]["Estatus"] == "En espera" else "Reservada ✓",
                           key=f"b_{limpia}", disabled=True, width="stretch")
                continue
            if lugares == 0 and dt - ahora() < timedelta(hours=HORAS_MIN_ESPERA):
                der.button("Llena", key=f"b_{limpia}", disabled=True, width="stretch")
                continue
            confirmando = st.session_state.get("por_confirmar") == clave
            texto = "Confirmar" if confirmando else ("Lista de espera" if lugares == 0 else "Reservar")
            if der.button(texto, key=f"b_{limpia}", width="stretch", type="primary" if confirmando else "secondary"):
                if not confirmando:
                    st.session_state["por_confirmar"] = clave
                    st.rerun()
                st.session_state.pop("por_confirmar", None)
                ok, msg = reservar(id_al, nombre, fecha, h, instr)
                if not ok:
                    st.error(msg)
                else:
                    if "espera" not in msg:
                        st.session_state["ultima_reserva"] = {
                            "id": id_al, "fecha": fecha.strftime("%d/%m/%Y"), "hora": h, "instructora": instr}
                    terminar(msg)
            if confirmando and lugares and dt - ahora() < timedelta(hours=HORAS_MIN_CANCELAR):
                st.caption(f"Faltan menos de {HORAS_MIN_CANCELAR} horas: si confirmas, ya no podrás cancelarla.")


def version_tarjetas() -> str:
    """Cambia si se actualiza tarjetas.py o el logo; así no se siguen mostrando diseños viejos guardados en memoria."""
    logo = LOGO.stat() if LOGO.exists() else None
    return f"{tarjetas.VERSION}-{logo.st_size if logo else 0}-{logo.st_mtime_ns if logo else 0}"


@st.cache_data(show_spinner=False, max_entries=60)
def capas_foto(total, este_mes, racha, fecha, nombre, version):
    """Se guardan en memoria para que la sección abra rápido. No incluyen ninguna foto. version: ver version_tarjetas."""
    return tarjetas.piezas_foto(total, este_mes, racha, fecha, nombre)


@st.cache_data(show_spinner=False, max_entries=120)
def capas_mes(nombre, anio, mes, dias, total, racha, version):
    """La tarjeta "Mi mes" ya dibujada. dias: un número por cada clase de ese mes."""
    return tarjetas.piezas_calendario(nombre, anio, mes, MESES[mes - 1], dias, total, racha)


@st.fragment  # cambiar de tarjeta o de mes solo vuelve a cargar esta parte, no toda la página
def compartir_logros(id_al, nombre):
    try:
        elegir_tarjeta(id_al, nombre)
    except Exception:
        log.exception("Falló la sección de tarjetas")
        st.info("No pudimos preparar tu tarjeta en este momento. Recarga la página en unos segundos.")


def elegir_tarjeta(id_al, nombre):
    import streamlit.components.v1 as components

    c = constancia(id_al, nombre)
    asistidas, fechas = c["asistidas"], c["fechas"]
    html(titulo("COMPARTE TUS LOGROS EN INSTAGRAM"))
    if not asistidas:
        st.caption("Aquí podrás crear tu tarjeta para historias con tu primera asistencia.")
        return
    primer = (nombre.split() or ["Alumna"])[0].capitalize()
    cual = st.radio("Tarjeta", ["Mi mes", "Con mi foto"], horizontal=True, width="stretch",
                    label_visibility="collapsed", key="tarjeta_cual")

    if cual == "Mi mes":
        meses = sorted({(f.year, f.month) for f in fechas}, reverse=True)
        anio, mes = st.selectbox("Mes", meses, format_func=lambda m: f"{MESES[m[1] - 1].capitalize()} {m[0]}", key="tarjeta_mes")
        dias = tuple(sorted(f.day for f in fechas if (f.year, f.month) == (anio, mes)))
        # El total y la racha son los de hoy: en un mes pasado no corresponden y no se ofrecen
        actuales = (len(fechas), c["racha"]) if (anio, mes) == (hoy().year, hoy().month) else (0, 0)
        piezas = capas_mes(primer, anio, mes, dias, *actuales, version_tarjetas())
        components.html(tarjetas.editor_html(piezas, f"sttoica_{MESES[mes - 1]}_{anio}.png", id_al, con_foto=False),
                        height=tarjetas.ALTO_MES)
        return

    ultima = max(asistidas, key=lambda a: (a[0], orden_hora(a[1])))
    dia, mes = ultima[0], MESES[ultima[0].month - 1]
    fecha = {"corta": f"{DIAS[dia.weekday()]} {dia.day} de {mes}", "mini": f"{dia.day} {mes[:3]}", "mes": mes}
    # Las clases se cuentan en el mes de la última clase, para que coincidan con la fecha de la tarjeta
    piezas = capas_foto(len(fechas), rec.clases_del_mes(fechas, dia), c["racha"], fecha, primer, version_tarjetas())
    components.html(tarjetas.editor_html(piezas, f"sttoica_clase_{len(fechas)}.jpg", id_al), height=tarjetas.ALTO_EDITOR)


def alumna_logros(info):
    id_al, nombre = str(info["ID"]).strip(), str(info["Nombre"])
    r = constancia(id_al, nombre)
    asistidas, fechas = r["asistidas"], r["fechas"]

    # Va primero porque es lo que más les gusta a las alumnas
    if tarjetas:
        compartir_logros(id_al, nombre)

    html(titulo(f"RETO DE {MESES[hoy().month - 1].upper()}"))
    mes = rec.clases_del_mes(fechas, hoy())
    falta = rec.META_RETO - mes
    texto = "¡Reto cumplido!" if falta <= 0 else ("Te falta 1 clase" if falta == 1 else f"Te faltan {falta} clases")
    html(tarjeta(f"<div style='display:flex;justify-content:space-between;'><p style='margin:0;font-weight:700;color:#1A1817;'>"
                 f"{rec.META_RETO} clases en el mes</p><p style='margin:0;font-weight:800;color:{GUINDA};'>{mes}/{rec.META_RETO}</p></div>"
                 f"{barra_ocupacion(mes, rec.META_RETO)}<p style='margin:8px 0 0 0;font-size:0.8rem;color:{TEXTO_SUAVE};'>{texto}</p>"))

    html(titulo("MI CONSTANCIA"))
    html(mini_cards([("RACHA", f"{r['racha']} sem"), ("MEJOR RACHA", f"{r['mejor']} sem"), ("CLASES TOTALES", len(fechas))]))
    if fechas:
        html(tarjeta(barras_semanas(rec.por_semana(fechas, hoy()))))
    else:
        st.caption("Tu gráfica de clases por semana aparece con tu primera asistencia.")
    st.caption(f"Cada {rec.SEMANAS_POR_DESCANSO} semanas de racha ganas un descanso: si una semana no puedes venir, tu racha sigue. "
               + ("Tienes 1 descanso guardado." if r["descansos"] == 1 else f"Tienes {r['descansos']} descansos guardados."))

    html(titulo("INSIGNIAS"))
    cajas = ""
    for emoji, nom, avance, meta in rec.insignias(asistidas, r["mejor"], instructoras_activas() or INSTRUCTORAS):
        lograda = avance >= meta
        cajas += (f"<div style='background:{'#FFFFFF' if lograda else CREMA_OSCURO};border:1px solid {ROSA_PALO if lograda else BORDE};"
                  f"border-radius:16px;padding:12px;display:flex;align-items:center;gap:10px;'>"
                  f"<div style='font-size:1.5rem;{'' if lograda else 'filter:grayscale(1);opacity:0.45;'}'>{emoji}</div>"
                  f"<div><p style='margin:0;font-size:0.8rem;font-weight:700;line-height:1.25;color:{GUINDA if lograda else TEXTO_SUAVE};'>{nom}</p>"
                  f"<p style='margin:0;font-size:0.72rem;color:{TEXTO_SUAVE};'>{'Lograda' if lograda else f'{avance} de {meta}'}</p></div></div>")
    html(f"<div style='display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:10px;'>{cajas}</div>")

    html(titulo(f"TABLA DE {MESES[hoy().month - 1].upper()}"))
    tabla = [(n, nom, ida == id_al.upper()) for n, nom, ida in tabla_del_mes()]
    if not tabla:
        st.caption("La tabla se llena con la primera asistencia del mes.")
    filas = ""
    for n, nom, soy in tabla:
        lugar = 1 + sum(1 for t in tabla if t[0] > n)  # empates comparten lugar
        if lugar > 5 and not soy:
            continue
        filas += (f"<div style='display:flex;align-items:center;gap:12px;padding:9px 10px;border-radius:10px;"
                  f"{f'background:{CREMA_OSCURO};' if soy else ''}'><span style='width:24px;font-weight:800;color:{GUINDA};'>{lugar}</span>"
                  f"<span style='flex:1;font-weight:{700 if soy else 500};color:{TEXTO};'>{escape(nom)}{' (tú)' if soy else ''}</span>"
                  f"<span style='font-size:0.82rem;color:{TEXTO_SUAVE};'>{n} {'clase' if n == 1 else 'clases'}</span></div>")
    if filas:
        html(tarjeta(filas))


def alumna_cuenta(info):
    id_al, nombre = str(info["ID"]).strip(), str(info["Nombre"])
    restantes, vence = parse_int(info.get("Clases_Restantes", "")), parse_fecha(info.get("Vencimiento", ""))
    html(tarjeta(
        f"<div style='display:flex;justify-content:space-between;align-items:center;gap:10px;'>"
        f"<div><p style='margin:0;font-weight:700;font-size:1.05rem;color:#1A1817;'>{escape(nombre)}</p>"
        f"<p style='margin:0;font-size:0.8rem;color:{TEXTO_SUAVE};'>{escape(id_al)} · {escape(str(info.get('Paquete', '')) or 'Sin paquete')}</p>"
        f"<p style='margin:0;font-size:0.8rem;color:{TEXTO_SUAVE};'>Clases: {restantes if restantes is not None else '—'} · "
        f"Vence: {vence.strftime('%d/%m/%Y') if vence else '—'}</p></div>{badge(info['Estado'])}</div>"))
    if info["Estado"] != "Activa":
        aviso_paquete(info)
    elif pagos_activos():
        with st.expander("💳 Pagar en línea"):
            pagos.seccion_pagar(id_al, nombre=nombre, crear_pase=crear_pase)

    visible = str(info.get("En_Tabla", "")).strip().lower() != "no"
    nuevo = st.toggle("Aparecer en la tabla del mes", value=visible,
                      help="Las demás alumnas ven tu primer nombre, tu inicial y tus clases del mes.")
    if nuevo != visible:
        idx = fila_alumna(id_al)
        if idx is not None:
            actualizar_celdas("alumnas", idx + 2, {"En_Tabla": "Sí" if nuevo else "No"})
        terminar("Listo, cambio guardado.")

    html(titulo("MIS ÚLTIMAS CLASES"))
    asistidas = constancia(id_al, nombre)["asistidas"]
    if not asistidas:
        st.caption("Aquí verás las clases a las que has asistido.")
    else:
        ultimas = sorted(asistidas, key=lambda a: (a[0], orden_hora(a[1])), reverse=True)[:8]
        html(tarjeta("".join(
            f"<div style='display:flex;justify-content:space-between;padding:6px 0;font-size:0.88rem;color:{TEXTO};'>"
            f"<span>{fecha_larga(f)}{f', {escape(h)}' if h else ''}</span><span style='color:{TEXTO_SUAVE};'>{escape(i)}</span></div>"
            for f, h, i in ultimas)))
    if st.button("Cerrar sesión", width="stretch"):
        salir_alumna()
        st.rerun()


# ------------------------------------------------------------------
# 7. VISTA ADMINISTRADOR
# ------------------------------------------------------------------
def tab_inicio(fin, al, res):
    mes = hoy().strftime("%Y-%m")
    ing_mes = gas_mes = 0.0
    tiene_fin = not fin.empty and {"Monto_Num", "Tipo", "Mes"} <= set(fin.columns)
    if tiene_fin:
        fm = fin[fin["Mes"] == mes]
        ing_mes = fm[fm["Tipo"] == "Ingreso"]["Monto_Num"].sum()
        gas_mes = fm[fm["Tipo"] == "Gasto"]["Monto_Num"].sum()

    clases_hoy = 0 if res.empty else int(((res["Fecha"] == str(hoy())) & (res["Estatus"] == "Confirmada")).sum())
    activas = 0 if al.empty else int((al["Estado"] == "Activa").sum())
    html(mini_cards([("CLASES HOY", clases_hoy), ("ALUMNAS ACTIVAS", activas), ("GASTO DEL MES", formato_moneda(gas_mes))]))

    if tiene_fin:
        total_ing = fin[fin["Tipo"] == "Ingreso"]["Monto_Num"].sum()
        total_gas = fin[fin["Tipo"] == "Gasto"]["Monto_Num"].sum()
        html(f"""<div style="background-color:{GUINDA};border-radius:20px;padding:25px;color:white;display:flex;justify-content:space-between;align-items:center;box-shadow:0 8px 18px rgba(74,21,37,0.25);margin-bottom:20px;">
<div><p style="margin:0;font-size:0.75rem;color:{CREMA_OSCURO};letter-spacing:1.5px;text-transform:uppercase;">Balance Actual</p>
<h1 style="margin:5px 0 0 0;font-size:2.1rem;font-weight:800;color:#FFFFFF;">{formato_moneda(total_ing - total_gas)}</h1>
<p style="margin:6px 0 0 0;font-size:0.72rem;color:{CREMA_OSCURO};">Este mes: {formato_moneda(ing_mes - gas_mes)}</p></div>
<div style="text-align:right;"><p style="margin:0;font-size:0.75rem;color:{CREMA_OSCURO};">Ingresos</p>
<p style="margin:0;font-size:0.95rem;color:#A5D6A7;font-weight:bold;">+${total_ing:,.2f}</p>
<p style="margin:8px 0 0 0;font-size:0.75rem;color:{CREMA_OSCURO};">Gastos</p>
<p style="margin:0;font-size:0.95rem;color:#EF9A9A;font-weight:bold;">-${total_gas:,.2f}</p></div></div>""")

    semana_estudio()

    alertas = []
    if not al.empty:
        for _, a in al.iterrows():
            est, nom = a["Estado"], escape(str(a["Nombre"]))
            venc = parse_fecha(a.get("Vencimiento", ""))
            rest = parse_int(a.get("Clases_Restantes", ""))
            if est == "Pendiente":
                alertas.append((nom, "Pago pendiente", "Pendiente"))
            elif est == "Vencida":
                alertas.append((nom, f"Venció el {venc.strftime('%d/%m/%Y')}" if venc else "Paquete vencido", "Vencida"))
            elif est == "Sin paquete":
                alertas.append((nom, "Aparece pagada, pero sin paquete: no puede reservar", "Sin paquete"))
            elif est == "Sin clases":
                alertas.append((nom, "Sin clases disponibles", "Sin clases"))
            elif venc and (venc - hoy()).days <= 7:
                alertas.append((nom, f"Vence el {venc.strftime('%d/%m/%Y')}", "Por vencer"))
            elif rest is not None and rest <= 1:
                alertas.append((nom, f"Le queda {rest} clase", "Por vencer"))
    html(titulo("ALUMNAS QUE REQUIEREN ATENCIÓN"))
    if not alertas:
        st.caption("Todo en orden: no hay pagos pendientes ni paquetes por vencer. ✨")
    for nom, detalle, est in alertas[:8]:
        html(tarjeta(f"<div style='display:flex;justify-content:space-between;align-items:center;gap:10px;'>"
                     f"<div><p style='margin:0;font-weight:700;color:#1A1817;font-size:0.95rem;'>{nom}</p>"
                     f"<p style='margin:0;font-size:0.75rem;color:{TEXTO_SUAVE};'>{detalle}</p></div>{badge(est)}</div>"))
    if len(alertas) > 8:
        st.caption(f"y {len(alertas) - 8} más en la pestaña Alumnas.")

    if tiene_fin and "Tipo" in fin.columns:
        html(titulo("MOVIMIENTOS RECIENTES"))
        for _, row in fin.tail(4).iloc[::-1].iterrows():
            es_ing = row["Tipo"] == "Ingreso"
            color = VERDE if es_ing else ROJO
            inst = row.get("Instructor", "")
            valido = inst not in ["N/a", "N/A", "", "None", "nan", "Estudio"]
            sub = f"{inst} • {row.get('Fecha', '')}" if valido else row.get("Fecha", "")
            html(tarjeta(
                f"<div style='display:flex;justify-content:space-between;align-items:center;'>"
                f"<div style='display:flex;align-items:center;gap:14px;'>"
                f"<div style='background-color:{CREMA};border-radius:50%;width:44px;height:44px;display:flex;justify-content:center;align-items:center;font-size:1.2rem;'>{'💵' if es_ing else '🛒'}</div>"
                f"<div><p style='margin:0;font-weight:700;color:#1A1817;font-size:0.95rem;'>{escape(str(row.get('Categoria', 'N/A')))}</p>"
                f"<p style='margin:0;font-size:0.75rem;color:{TEXTO_SUAVE};'>{escape(str(sub))}</p></div></div>"
                f"<p style='margin:0;font-weight:700;color:{color};'>{'+' if es_ing else '-'}${float(row['Monto_Num']):,.2f}</p></div>"))
    elif not tiene_fin:
        st.info("No hay movimientos registrados.")


@por_hoja("reservas", "alumnas")
def cuentas_semana():
    """(reservas de la semana, clases con gente, ocupación, gráfica, [(días sin venir, alumna)]). None si no hay reservas."""
    res, al = df_hoja("reservas"), preparar_alumnas()
    if res.empty:
        return None
    conf = res[res["Estatus"] == "Confirmada"].copy()
    conf["F"] = conf["Fecha"].map(parse_fecha)
    conf = conf[conf["F"].notna()]
    ini = rec.lunes(hoy())
    sem = conf[(conf["F"] >= ini) & (conf["F"] < ini + timedelta(days=7))]
    clases = sem.groupby(["Fecha", "Hora", "Instructor"]).ngroups if len(sem) else 0
    ocup = f"{len(sem) / (clases * CUPO_MAX):.0%}" if clases else "—"
    lejos = []
    for _, a in al.iterrows():
        if a["Estado"] != "Activa":
            continue
        mias = reservas_de(conf, str(a["ID"]).strip(), str(a["Nombre"]))
        if mias.empty or (mias["F"] >= hoy()).any():
            continue  # nunca ha reservado, o ya tiene clase próxima
        # Una clase pasada sin marcar cuenta como visita, para no alarmar de más
        vino = mias[mias["Asistencia"] != "No asistió"]
        dias = (hoy() - (vino["F"].max() if not vino.empty else mias["F"].min())).days
        if dias >= DIAS_SIN_VENIR:
            lejos.append((dias, a))
    return len(sem), clases, ocup, barras_semanas(rec.por_semana(list(conf["F"]), hoy(), 8)), sorted(lejos, key=lambda x: -x[0])


def semana_estudio():
    """Reservas por semana, ocupación y alumnas que se están alejando."""
    cuentas = cuentas_semana()
    if cuentas is None:
        return
    reservas, clases, ocup, grafica, lejos = cuentas
    html(titulo("LA SEMANA EN EL ESTUDIO"))
    html(mini_cards([("RESERVAS", reservas), ("CLASES CON GENTE", clases), ("OCUPACIÓN", ocup)]))
    html(tarjeta(f"<p style='margin:0 0 6px 0;font-size:0.8rem;font-weight:700;color:{GUINDA};'>Reservas por semana</p>" + grafica))
    if not lejos:
        return
    html(titulo("HACE TIEMPO QUE NO VIENEN"))
    for dias, a in lejos[:6]:
        nom = str(a["Nombre"])
        fila = st.container(key=f"fila_lejos_{re.sub(r'[^A-Za-z0-9]', '', str(a['ID']))}")
        izq, der = fila.columns([3, 2])
        izq.markdown(f"<p style='margin:0;font-weight:700;color:#1A1817;'>{escape(nom)}</p>"
                     f"<p style='margin:0;font-size:0.76rem;color:{TEXTO_SUAVE};'>{dias} días sin venir</p>",
                     unsafe_allow_html=True)
        link = link_whatsapp(a.get("Telefono", ""), f"Hola {nom.split()[0]}, te extrañamos en Sttoica Studio. "
                             "¿Te aparto un lugar esta semana?")
        if link:
            der.link_button("Escribirle", link, width="stretch")


def avisos_espera(al, res):
    """Alumnas que entraron desde la lista de espera y todavía no saben."""
    if res.empty or "Origen" not in res.columns:
        return
    pend = [(i, r) for i, r in res[(res["Origen"] == "Por avisar") & (res["Estatus"] == "Confirmada")].iterrows()
            if (slot_dt(r["Fecha"], r["Hora"]) or ahora()) > ahora()]
    if not pend:
        return
    html(titulo("ENTRARON DESDE LA LISTA DE ESPERA"))
    for idx, r in pend:
        m = al[al["ID"].str.strip().str.upper() == r["ID_Alumna"].strip().upper()]
        cuando = f"{fecha_larga(parse_fecha(r['Fecha']))}, {r['Hora']}"
        html(tarjeta(f"<p style='margin:0;font-weight:700;color:#1A1817;'>{escape(r['Alumna'])}</p>"
                     f"<p style='margin:0;font-size:0.8rem;color:{TEXTO_SUAVE};'>{cuando} con {escape(r['Instructor'])}</p>"))
        c1, c2 = st.columns(2)
        link = link_whatsapp(m.iloc[0].get("Telefono", ""), f"Hola {r['Alumna'].split()[0]}, se liberó un lugar y ya estás dentro: "
                             f"{cuando} con {r['Instructor']}. Si no puedes venir, cancélala en la app con "
                             f"{HORAS_MIN_CANCELAR} horas de anticipación.") if not m.empty else None
        if link:
            c1.link_button("📲 Avisarle", link, width="stretch")
        if c2.button("Ya le avisé", key=f"avis_{idx}", width="stretch"):
            if marcar_reserva(idx, r, {"Origen": "Avisada"}):
                terminar("Aviso marcado.")


def avisos_equipo(al, res):
    """Alumnas a las que se les cambió la instructora o se les canceló la clase desde Equipo."""
    if res.empty or "Origen" not in res.columns:
        return
    pend = [(i, r) for i, r in res[res["Origen"].isin(["Avisar cambio", "Avisar cancelación"])].iterrows()
            if (slot_dt(r["Fecha"], r["Hora"]) or ahora()) > ahora()]
    if not pend:
        return
    html(titulo("AVISAR CAMBIOS EN SUS CLASES"))
    for idx, r in pend:
        cambio = r["Origen"] == "Avisar cambio"
        m = al[al["ID"].str.strip().str.upper() == r["ID_Alumna"].strip().upper()] if not al.empty else al
        cuando = f"{fecha_larga(parse_fecha(r['Fecha']))}, {r['Hora']}"
        detalle = f"Ahora es con {r['Instructor']}" if cambio else f"Se canceló su clase con {r['Instructor']}"
        html(tarjeta(f"<p style='margin:0;font-weight:700;color:#1A1817;'>{escape(r['Alumna'])}</p>"
                     f"<p style='margin:0;font-size:0.8rem;color:{TEXTO_SUAVE};'>{cuando} · {escape(detalle)}</p>"))
        saludo = f"Hola {(r['Alumna'].split() or [''])[0]}, "
        texto = (f"{saludo}tu clase del {cuando} ahora será con {r['Instructor']}. Tu lugar sigue igual." if cambio else
                 f"{saludo}lamentamos avisarte que se canceló la clase del {cuando} con {r['Instructor']}. "
                 "No se te descontó ninguna clase y puedes reservar otro horario en la app.")
        link = link_whatsapp(m.iloc[0].get("Telefono", ""), texto) if not m.empty else None
        c1, c2 = st.columns(2)
        if link:
            c1.link_button("📲 Avisarle", link, width="stretch")
        if c2.button("Ya le avisé", key=f"avisq_{idx}", width="stretch"):
            if marcar_reserva(idx, r, {"Origen": "Cambio avisado" if cambio else "Cancelación avisada"}):
                terminar("Aviso marcado.")


def tab_horarios(res):
    turnos = {e["nombre"]: e["horario"] for e in equipo() if e["activa"]}
    fuera = []
    if not res.empty:
        vivas = res[res["Estatus"].isin(["Confirmada", "En espera"])]
        for (f, h, i), g in vivas.groupby(["Fecha", "Hora", "Instructor"]):
            dt = slot_dt(f, h)
            if dt and dt > ahora() and h not in [x for d, x in turnos.get(i, set()) if d == dt.weekday()]:
                fuera.append((dt, h, i, len(g)))
    if fuera:
        st.warning("Estas clases ya no están en el horario, pero tienen alumnas apuntadas. No se cancelaron solas: "
                   "si no se van a dar, avísales y cancélalas en Asistencia.")
        html(tarjeta("".join(
            f"<p style='margin:0;padding:5px 0;font-size:0.88rem;color:{TEXTO};'>{fecha_larga(dt.date())}, {escape(h)} con {escape(i)}: "
            f"{n} {'alumna' if n == 1 else 'alumnas'}</p>" for dt, h, i, n in sorted(fuera))))

    html(titulo("LA SEMANA DE CLASES"))
    filas = ""
    for d, nombre in enumerate(DIAS_LARGOS):
        horas = sorted({h for ts in turnos.values() for x, h in ts if x == d}, key=minutos)
        detalle = "".join(
            f"<div style='display:flex;gap:10px;font-size:0.85rem;color:{TEXTO};padding:2px 0;'>"
            f"<span style='width:74px;flex:none;color:{TEXTO_SUAVE};'>{h}</span>"
            f"<span>{', '.join(escape(i) for i, ts in turnos.items() if (d, h) in ts)}</span></div>" for h in horas)
        filas += (f"<div style='padding:8px 0;'><p style='margin:0 0 2px 0;font-weight:700;color:{GUINDA};'>{nombre}</p>"
                  + (detalle or f"<span style='font-size:0.85rem;color:{TEXTO_SUAVE};'>Sin clases</span>") + "</div>")
    html(tarjeta(filas))
    st.caption("Para cambiar el horario de una instructora, entra a Equipo.")


def tab_clases(al, res):
    vista = st.radio("Vista", ["Asistencia", "Horarios"], horizontal=True, width="stretch",
                     label_visibility="collapsed", key="nav_clases")
    if vista == "Horarios":
        tab_horarios(res)
    else:
        tab_asistencia(al, res)


@en_orden
def registrar_asistencias(elegidas, fecha, hora, instructora, descontar):
    """Anota como "Asistió" a alumnas que no reservaron. elegidas: matrículas. Regresa (listas, repetidas, sin_descuento)."""
    refrescar("reservas", "alumnas")
    res, al = df_hoja("reservas"), df_hoja("alumnas")
    filas, cobrar, repetidas, sin_desc = [], [], [], []
    for _, a in al[al["ID"].str.strip().isin(elegidas)].iterrows():
        id_al, nombre = str(a["ID"]).strip(), str(a["Nombre"])
        if misma_hora(res, id_al, nombre, fecha, hora, ["Confirmada"]):
            repetidas.append(nombre)
            continue
        cobra = descontar and (parse_int(a.get("Clases_Restantes", "")) or 0) > 0
        if cobra:
            cobrar.append((id_al, nombre))
        elif descontar:
            sin_desc.append(nombre)
        filas.append(fila_por_header("reservas", {
            "Fecha": str(fecha), "Hora": hora, "Alumna": nombre, "Instructor": instructora, "Estatus": "Confirmada",
            "Timestamp": ahora().strftime("%Y-%m-%d %H:%M:%S"), "ID_Alumna": id_al, "Asistencia": "Asistió",
            # "Sin descuento": si luego se cancela, no hay clase que devolver
            "Origen": "Agregada" if cobra else "Sin descuento"}))
    if filas:
        datos.agregar_filas("reservas", filas)
    for id_al, nombre in cobrar:
        ajustar_clases(id_al, nombre, -1)
    return len(filas), repetidas, sin_desc


def agregar_asistencia(al):
    with st.expander("➕ Agregar asistencia sin reserva"):
        nombres = [e["nombre"] for e in equipo()]
        if al.empty or not nombres:
            st.caption("Primero registra alumnas e instructoras.")
            return
        opciones = {f"{a['Nombre']} · {a['ID']}": str(a["ID"]).strip() for _, a in al.iterrows()}
        with st.form("form_asistencia", clear_on_submit=True):
            quienes = st.multiselect("Alumnas", list(opciones), key="asis_alumnas", placeholder="Elige una o varias")
            fecha = st.date_input("Fecha de la clase", value=hoy(), max_value=hoy(), key="asis_fecha")
            horas = sorted(set(HORAS_POSIBLES) | {h for e in equipo() for _, h in e["horario"]}, key=minutos)
            hora = st.selectbox("Hora", horas, index=horas.index("08:00 AM"), key="asis_hora")
            instr = st.selectbox("Instructora", nombres, key="asis_instr")
            descontar = st.checkbox("Descontar una clase de su paquete", value=True, key="asis_descontar")
            enviar = st.form_submit_button("Guardar asistencia", width="stretch")
        if not enviar:
            return
        if not quienes:
            st.error("Elige al menos una alumna.")
        elif slot_dt(str(fecha), hora) > ahora():
            st.error("Esa clase todavía no empieza. Elige una hora que ya haya pasado.")
        else:
            n, repetidas, sin_desc = registrar_asistencias([opciones[q] for q in quienes], fecha, hora, instr, descontar)
            msg = f"{n} asistencia(s) agregada(s)."
            if repetidas:
                msg += f" Ya tenían clase a esa hora: {', '.join(repetidas)}."
            if sin_desc:
                msg += f" Sin clases que descontar: {', '.join(sin_desc)}."
            terminar(msg)


def tab_asistencia(al, res):
    avisos_espera(al, res)
    avisos_equipo(al, res)
    agregar_asistencia(al)
    html(titulo("CONTROL DE ASISTENCIA Y RESERVAS"))
    fecha = st.date_input("Ver clases del día:", value=hoy(), key="filtro_fecha")
    if res.empty:
        st.info("Aún no hay reservas registradas en el sistema.")
        return

    dia = res[(res["Fecha"] == str(fecha)) & ~res["Estatus"].isin(["Cancelada", "En espera"])]
    if dia.empty:
        st.info("No hay reservas para este día.")
        return

    asistieron = int((dia["Asistencia"] == "Asistió").sum())
    por_marcar = int((dia["Asistencia"] == "").sum())
    html(mini_cards([("AGENDADAS", len(dia)), ("ASISTIERON", asistieron), ("POR MARCAR", por_marcar)]))

    grupos = sorted(dia.groupby(["Hora", "Instructor"]), key=lambda g: (orden_hora(g[0][0]), g[0][1]))
    for (hora, instr), g in grupos:
        esperan = len(en_espera(res, fecha, hora, instr))
        html(tarjeta(
            f"<div style='display:flex;justify-content:space-between;align-items:center;'>"
            f"<p style='margin:0;font-weight:700;color:{GUINDA};'>{escape(' · '.join(x for x in (hora, instr) if x) or 'Sin hora')}</p>"
            f"<p style='margin:0;font-size:0.8rem;color:{TEXTO_SUAVE};'>{len(g)}/{CUPO_MAX} lugares{f' · {esperan} en espera' if esperan else ''}</p></div>"
            f"{barra_ocupacion(len(g), CUPO_MAX)}"))

        for idx, r in g.iterrows():
            fila_ui = st.container(key=f"fila_{idx}")
            c1, c2, c3, c4 = fila_ui.columns([5, 1, 1, 1])
            estado = r["Asistencia"] or "Por marcar"
            c1.markdown(f"<p style='margin:6px 0;color:#1A1817;font-weight:600;'>{escape(r['Alumna'])} &nbsp;{badge(estado)}</p>",
                        unsafe_allow_html=True)
            if c2.button("✔", key=f"ok_{idx}", help="Asistió"):
                if marcar_reserva(idx, r, {"Asistencia": "Asistió"}):
                    terminar(f"{r['Alumna']}: Asistió")
            if c3.button("✖", key=f"no_{idx}", help="No asistió"):
                if marcar_reserva(idx, r, {"Asistencia": "No asistió"}):
                    terminar(f"{r['Alumna']}: No asistió")
            if c4.button("🚫", key=f"cx_adm_{idx}", help="Cancelar reserva"):
                ok, entro = cancelar_reserva(idx, r)
                if not ok:
                    terminar(entro)
                terminar("Reserva cancelada." + (f" Entró {', '.join(entro)} desde la lista de espera." if entro else ""))

    st.markdown("<br>", unsafe_allow_html=True)
    st.caption("Al registrar sueldos se paga una vez por clase, según la tarifa de cada instructora en Equipo: "
               "la de clase dictada si asistió alguien, o la de «no fue al estudio» si nadie asistió.")
    if st.button("💸 Registrar sueldos de este día", width="stretch"):
        registrar_sueldos(fecha)


@en_orden
def registrar_sueldos(fecha):
    refrescar("reservas")
    res = df_hoja("reservas")
    # Las asistencias del historial son de antes de la app: esas clases ya se pagaron
    dia = res[(res["Fecha"] == str(fecha)) & ~res["Estatus"].isin(["Cancelada", "En espera"]) & (res["Origen"] != historial.ORIGEN)]
    filas, pagadas, omitidas, n = [], {}, 0, 0
    for (hora, instr), g in dia.groupby(["Hora", "Instructor"]):
        if (g["Pago_Registrado"] == "Sí").any():
            continue
        if (g["Asistencia"] == "").any():
            omitidas += 1
            continue
        tipo_clase = "DICTADAS" if (g["Asistencia"] == "Asistió").any() else "NO FUE AL ESTUDIO"
        n += 1
        tarifa = tarifa_de(instr, tipo_clase)
        filas.append(fila_finanza("Gasto", tipo_clase, "Sueldos", f"Sueldo {instr} {fecha} {hora}",
                                  tarifa, instr, n))
        pagadas.update({i + 2: {"Pago_Registrado": "Sí"} for i in g.index})
    if not filas:
        st.warning("No hay sueldos por registrar: ya se pagaron o faltan clases por marcar asistencia."
                   if omitidas else "No hay sueldos pendientes para este día.")
        return
    datos.agregar_filas("finanzas", filas)
    datos.actualizar("reservas", pagadas)
    total = sum(f[7] for f in filas)
    extra = f" ({omitidas} clase(s) sin completar)" if omitidas else ""
    terminar(f"Sueldos registrados: {len(filas)} clase(s), {formato_moneda(total)}{extra}")


def revisar_historial(contenido: bytes) -> dict:
    """Compara el Excel con lo que ya hay en la app. No guarda nada."""
    libro = datos.recordar(("excel", hashlib.sha256(contenido).hexdigest(), VERSION_APP), lambda: historial.leer_excel(contenido))
    return historial.revisar(libro, df_hoja("alumnas").to_dict("records"), df_hoja("reservas").to_dict("records"),
                             PAQUETES, [e["nombre"] for e in equipo()], hoy())


@en_orden
def subir_historial(contenido: bytes) -> str:
    """Vuelve a revisar con los datos de este momento y sube lo que está claro. No toca clases, pagos ni sueldos."""
    refrescar("alumnas", "reservas", "instructoras")
    rev = revisar_historial(contenido)
    ids, filas, n = {}, [], parse_int(siguiente_id(df_hoja("alumnas")).split("-")[1])
    for a in rev["nuevas"]:
        ids[a["clave"]] = (f"STTOICA-{n:02d}", a["Nombre"])
        filas.append(fila_por_header("alumnas", {**a, "ID": ids[a["clave"]][0]}))
        n += 1
    if filas:
        datos.agregar_filas("alumnas", filas)
    t, filas_r = ahora().strftime("%Y-%m-%d %H:%M:%S"), []
    for x in rev["asistencias"]:
        id_al, nombre = (x["matricula"], x["nombre"]) if x["matricula"] else ids[x["clave"]]
        filas_r.append(fila_por_header("reservas", {
            "Fecha": x["Fecha"], "Hora": x["Hora"], "Alumna": nombre, "Instructor": x["Instructor"], "Estatus": "Confirmada",
            "Timestamp": t, "ID_Alumna": id_al, "Asistencia": "Asistió", "Origen": historial.ORIGEN}))
    if filas_r:
        datos.agregar_filas("reservas", filas_r)
    return (f"Listo: {len(filas)} alumna(s) nueva(s) y {len(filas_r)} asistencia(s)."
            + (f" Quedaron {len(rev['dudas'])} dato(s) por revisar, que no se subieron." if rev["dudas"] else ""))


def seccion_importar():
    """Alumnas que ya venían al estudio antes de la app."""
    st.caption("Para alumnas que ya venían antes de la app: su racha y sus insignias cuentan desde que empezaron. "
               "El historial no descuenta clases ni genera sueldos.")
    try:
        import openpyxl  # noqa: F401
    except ImportError:
        st.warning("Falta openpyxl en requirements.txt para poder leer archivos de Excel.")
        return
    st.download_button("1. Descargar plantilla", datos.recordar(("plantilla", VERSION_APP), lambda: historial.plantilla(PAQUETES)),
                       "plantilla_alumnas_sttoica.xlsx", key="imp_plantilla", width="stretch")
    archivo = st.file_uploader("2. Sube tu archivo lleno", type=["xlsx"], key=f"imp_archivo_{st.session_state.get('imp_n', 0)}")
    if not archivo:
        return
    contenido = archivo.getvalue()
    try:
        rev = revisar_historial(contenido)
    except Exception:
        log.exception("No se pudo leer el Excel del historial")
        st.error("No se pudo leer el archivo. Revisa que sea la plantilla, guardada como .xlsx.")
        return

    html(mini_cards([("ALUMNAS NUEVAS", len(rev["nuevas"])), ("ASISTENCIAS", len(rev["asistencias"])),
                     ("YA ESTABAN", rev["ya_estaban"]), ("POR REVISAR", len(rev["dudas"]))]))
    for aviso in rev["avisos"]:
        st.info(aviso)
    cuantas = Counter(x["clave"] if not x["matricula"] else x["matricula"] for x in rev["asistencias"])
    vista = [{"Alumna": a["Nombre"], "Teléfono": a["Telefono"], "Paquete": a["Paquete"] or "Sin paquete",
              "Restantes": str(a["Clases_Restantes"]), "Vence": a["Vencimiento"], "Pago": a["Estatus_Pago"],
              "Asistencias": cuantas[a["clave"]]} for a in rev["nuevas"]]
    viejas = {x["matricula"]: x["nombre"] for x in rev["asistencias"] if x["matricula"]}
    vista += [{"Alumna": nom, "Teléfono": "", "Paquete": f"Ya está en la app ({m})", "Restantes": "", "Vence": "", "Pago": "",
               "Asistencias": cuantas[m]} for m, nom in viejas.items()]
    if vista:
        st.markdown("**Esto es lo que se va a subir**")
        st.dataframe(pd.DataFrame(vista), width="stretch", hide_index=True)
    if rev["dudas"]:
        st.markdown("**Por revisar** (no se sube; corrígelo en tu Excel y vuelve a subir el archivo)")
        st.dataframe(pd.DataFrame([{"Hoja": h, "Renglón": str(n), "Qué revisar": t} for h, n, t in rev["dudas"]]),
                     width="stretch", hide_index=True)
    if not vista:
        st.info("No hay nada nuevo por subir en este archivo.")
        return
    if st.button("3. Subir a la app", type="primary", key="imp_subir", width="stretch"):
        with st.spinner("Guardando..."):
            mensaje = subir_historial(contenido)
        st.session_state["imp_n"] = st.session_state.get("imp_n", 0) + 1  # deja limpio el cargador
        terminar(mensaje)


@en_orden
def renovar_paquete(id_al, paquete, monto):
    """Pago en el estudio: suma las clases que le quedaban y anota el ingreso. Regresa el nombre, o None si ya no está."""
    idx = fila_alumna(id_al)
    if idx is None:
        return None
    a, pq = df_hoja("alumnas").loc[idx], PAQUETES[paquete]
    conserva = parse_int(a.get("Clases_Restantes", "")) or 0
    actualizar_celdas("alumnas", idx + 2, {
        "Estatus_Pago": "Pagado", "Paquete": paquete,
        "Clases_Restantes": pq["clases"] + conserva,
        "Vencimiento": str(hoy() + timedelta(days=pq["dias"]))})
    datos.agregar_filas("finanzas", [
        fila_finanza("Ingreso", f"Paquete {paquete}", "Paquete de clases", f"Pago {a['Nombre']}", monto, "Estudio")])
    return a["Nombre"]


def tarjeta_alumna(a) -> str:
    rest, venc = parse_int(a.get("Clases_Restantes", "")), parse_fecha(a.get("Vencimiento", ""))
    detalle = [str(a["ID"]), str(a.get("Paquete", "")) or "Sin paquete"]
    detalle += [f"Quedan {rest}"] if rest is not None else []
    detalle += [f"Vence {venc.strftime('%d/%m/%Y')}"] if venc else []
    return tarjeta(
        f"<div style='display:flex;justify-content:space-between;align-items:center;gap:10px;'>"
        f"<div><p style='margin:0;font-weight:700;color:#1A1817;'>{escape(str(a['Nombre']))}</p>"
        f"<p style='margin:0;font-size:0.75rem;color:{TEXTO_SUAVE};'>{escape(' · '.join(detalle))}</p></div>"
        f"{badge(a['Estado'])}</div>")


ALUMNAS_A_LA_VISTA = 6  # cuántas se muestran antes del botón "Ver todas"


def directorio(al):
    """Lista de alumnas con buscador y filtro; al inicio solo se ven unas cuantas, para no bajar tanto."""
    html(titulo("DIRECTORIO DE ALUMNAS"))
    if al.empty:
        st.info("Aún no hay alumnas registradas.")
        return
    cuantas = Counter(al["Estado"])
    c1, c2 = st.columns([3, 2])
    buscar = historial.sencillo(c1.text_input("Buscar", placeholder="Nombre, matrícula o teléfono", key="dir_buscar"))
    estado = c2.selectbox("Mostrar", ["Todas"] + sorted(cuantas), key="dir_estado",
                          format_func=lambda e: f"{e} ({len(al) if e == 'Todas' else cuantas[e]})")
    ver = al if estado == "Todas" else al[al["Estado"] == estado]
    if buscar:
        digitos = solo_digitos(buscar)
        ver = ver[[buscar in historial.sencillo(f"{a['Nombre']} {a['ID']}")
                   or (len(digitos) >= 4 and digitos in solo_digitos(a.get("Telefono", ""))) for _, a in ver.iterrows()]]
    if ver.empty:
        st.caption("No hay alumnas con esa búsqueda.")
        return
    todas = st.session_state.get("dir_todas", False)
    html("".join(tarjeta_alumna(a) for _, a in (ver if todas else ver.head(ALUMNAS_A_LA_VISTA)).iterrows()))
    if len(ver) > ALUMNAS_A_LA_VISTA:
        if st.button("Ver menos" if todas else f"Ver todas ({len(ver)})", key="dir_mas", width="stretch"):
            st.session_state["dir_todas"] = not todas
            st.rerun()


def tab_alumnas(al):
    # Las opciones van arriba: el directorio crece con cada alumna
    html(titulo("¿QUÉ QUIERES HACER?"))
    opciones = {f"{r['Nombre']} · {r['ID']}": str(r["ID"]).strip() for _, r in al.iterrows()}

    if opciones:
        with st.expander("💳 Registrar pago / renovar paquete"):
            with st.form("form_pago", clear_on_submit=True):
                sel = st.selectbox("Alumna", list(opciones.keys()))
                paquete = st.selectbox("Paquete", list(PAQUETES.keys()))
                monto = st.number_input("Monto pagado ($ MXN)", min_value=0.0, step=50.0, value=0.0)
                enviar = st.form_submit_button("Registrar pago", width="stretch")
            if enviar:
                if monto <= 0:
                    st.error("Escribe el monto pagado.")
                else:
                    nombre = renovar_paquete(opciones[sel], paquete, monto)
                    terminar(f"Pago registrado para {nombre}" if nombre else "No encontré a esa alumna en la hoja. Recarga la página.")

    with st.expander("➕ Nueva alumna"):
        with st.form("form_nueva_alumna", clear_on_submit=True):
            nombre = st.text_input("Nombre completo")
            tel = st.text_input("Teléfono")
            pin_in = st.text_input("PIN (opcional; si lo dejas vacío se usan los últimos 4 dígitos del teléfono)", max_chars=8)
            paquete = st.selectbox("Paquete", list(PAQUETES.keys()))
            monto = st.number_input("Monto pagado ($ MXN). Deja 0 si aún no paga", min_value=0.0, step=50.0, value=0.0)
            enviar = st.form_submit_button("Guardar alumna", width="stretch")
        if enviar:
            pin_final = solo_digitos(pin_in) or solo_digitos(tel)[-4:]
            if not nombre.strip():
                st.error("Escribe el nombre de la alumna.")
            elif len(pin_final) < 4:
                st.error("Escribe un teléfono (mínimo 4 dígitos) o un PIN de al menos 4 dígitos.")
            else:
                refrescar("alumnas")
                nuevo_id = siguiente_id(df_hoja("alumnas"))
                nueva = {"ID": nuevo_id, "Nombre": nombre.strip(), "Telefono": tel.strip(),
                         "Estatus_Pago": "Pendiente", "PIN": pin_final}
                if monto > 0:
                    pq = PAQUETES[paquete]
                    nueva.update({"Estatus_Pago": "Pagado", "Paquete": paquete, "Clases_Restantes": pq["clases"],
                                  "Vencimiento": str(hoy() + timedelta(days=pq["dias"]))})
                    datos.agregar_filas("finanzas", [
                        fila_finanza("Ingreso", f"Paquete {paquete}", "Paquete de clases", f"Pago {nombre.strip()}", monto, "Estudio")])
                datos.agregar_filas("alumnas", [fila_por_header("alumnas", nueva)])
                terminar(f"Alumna registrada: ID {nuevo_id} · PIN {pin_final}")

    with st.expander("📥 Subir alumnas con su historial (Excel)", expanded=False):
        seccion_importar()

    if opciones:
        with st.expander("✏️ Cambiar estatus manualmente"):
            with st.form("form_estatus", clear_on_submit=True):
                sel = st.selectbox("Alumna ", list(opciones.keys()))
                nuevo = st.selectbox("Nuevo estatus", ["Pagado", "Pendiente", "Vencido"])
                enviar = st.form_submit_button("Actualizar estatus", width="stretch")
            if enviar:
                idx = fila_alumna(opciones[sel])
                if idx is None:
                    terminar("No encontré a esa alumna en la hoja. Recarga la página.")
                a = df_hoja("alumnas").loc[idx]
                actualizar_celdas("alumnas", idx + 2, {"Estatus_Pago": nuevo})
                falta = nuevo == "Pagado" and estado_alumna({**a.to_dict(), "Estatus_Pago": nuevo}) == "Sin paquete"
                terminar("Estatus actualizado. Para que pueda reservar, falta registrar su paquete." if falta
                         else "Estatus actualizado.")

        with st.expander("🔑 Cambiar PIN de una alumna"):
            with st.form("form_pin", clear_on_submit=True):
                sel = st.selectbox("Alumna", list(opciones.keys()), key="pin_alumna")
                nuevo_pin = st.text_input("Nuevo PIN (4 a 8 dígitos)", max_chars=8)
                enviar = st.form_submit_button("Guardar PIN", width="stretch")
            if enviar:
                p = solo_digitos(nuevo_pin)
                if len(p) < 4:
                    st.error("El PIN debe tener al menos 4 dígitos.")
                else:
                    idx = fila_alumna(opciones[sel])
                    if idx is None:
                        terminar("No encontré a esa alumna en la hoja. Recarga la página.")
                    actualizar_celdas("alumnas", idx + 2, {"PIN": p})
                    terminar(f"PIN actualizado: {p}")

    directorio(al)


def reservas_afectadas(res, nombre, quitados=None) -> pd.DataFrame:
    """Reservas futuras de una instructora. quitados: solo las de esos turnos {(día, hora)}; None = todas."""
    if res.empty:
        return res
    r = res[(res["Instructor"] == nombre) & res["Estatus"].isin(["Confirmada", "En espera"])]
    sirve = []
    for _, x in r.iterrows():
        dt = slot_dt(x["Fecha"], x["Hora"])
        sirve.append(bool(dt and dt > ahora() and (quitados is None or (dt.weekday(), x["Hora"]) in quitados)))
    return r[pd.Series(sirve, index=r.index, dtype=bool)]


def escribir_reservas(cambios: dict):
    """cambios: {índice: {columna: valor}}. Todo en una sola llamada a Google Sheets."""
    datos.actualizar("reservas", {i + 2: vals for i, vals in cambios.items()})


@en_orden
def pasar_reservas(nombre, quitados, destino):
    """Pasa las clases a otra instructora. Si en una clase no caben todas, no la mueve. Regresa (movidas, sin_lugar)."""
    refrescar("reservas")
    res = df_hoja("reservas")
    cambios, sin_lugar = {}, 0
    for (fecha, hora), g in reservas_afectadas(res, nombre, quitados).groupby(["Fecha", "Hora"]):
        if int((g["Estatus"] == "Confirmada").sum()) > CUPO_MAX - ocupacion(res, fecha, hora, destino):
            sin_lugar += len(g)
            continue
        cambios.update({i: {"Instructor": destino, "Origen": "Avisar cambio"} for i in g.index})
    escribir_reservas(cambios)
    return len(cambios), sin_lugar


@en_orden
def cancelar_reservas(nombre, quitados) -> int:
    """Cancela las clases y devuelve la clase a quien ya la tenía descontada (la lista de espera no descuenta)."""
    refrescar("reservas", "alumnas")
    g = reservas_afectadas(df_hoja("reservas"), nombre, quitados)
    escribir_reservas({i: {"Estatus": "Cancelada", "Origen": "Avisar cancelación"} for i in g.index})
    if len(g):
        conf = g[g["Estatus"] == "Confirmada"]
        # Se suma por alumna, para que quien tenía varias clases recupere todas
        for (id_al, alumna), n in conf.groupby(["ID_Alumna", "Alumna"]).size().items():
            ajustar_clases(id_al, alumna, int(n))
    return len(g)


def resumen_horario(turnos) -> str:
    """Junta los días que tienen las mismas horas: 'Lun, Mié: 08:00 AM, 05:00 PM'"""
    grupos = {}
    for d in range(7):
        horas = tuple(sorted((h for x, h in turnos if x == d), key=minutos))
        if horas:
            grupos.setdefault(horas, []).append(DIAS[d])
    return "<br>".join(f"<b>{'Todos los días' if len(ds) == 7 else ', '.join(ds)}:</b> {', '.join(hs)}"
                       for hs, ds in grupos.items()) or "Sin horario asignado"


def campos_equipo(clave, horario, tarifas):
    """Horario y tarifas dentro de un formulario. Regresa (turnos, valores de tarifa por columna)."""
    st.caption("Horario semanal: elige las horas de cada día. Deja vacío el día que no da clase.")
    turnos = set()
    for d, dia in enumerate(DIAS_LARGOS):
        suyas = sorted((h for x, h in horario if x == d), key=minutos)
        opciones = sorted(set(HORAS_POSIBLES) | set(suyas) | set(st.session_state.get("horas_extra", [])), key=minutos)
        turnos |= {(d, h) for h in st.multiselect(dia, opciones, default=suyas, key=f"{clave}_d{d}",
                                                  placeholder="No da clase")}
    if st.checkbox("Usar el horario del lunes también de martes a viernes", key=f"{clave}_copiar"):
        lunes = {h for d, h in turnos if d == 0}
        turnos = {(d, h) for d, h in turnos if d in (0, 5, 6)} | {(d, h) for d in range(1, 5) for h in lunes}
    st.caption("Pago por clase ($ MXN)")
    etiquetas = {"DICTADAS": "Clase dictada", "EN EL ESTUDIO SIN RESERVA": "En el estudio, sin reservas",
                 "NO FUE AL ESTUDIO": "No fue al estudio"}
    montos = {COL_TARIFA[t]: st.number_input(etiquetas[t], min_value=0.0, step=10.0, value=float(m), key=f"{clave}_{COL_TARIFA[t]}")
              for t, m in tarifas.items()}
    return turnos, montos


def decidir_reservas(pend, res):
    """Paso intermedio: baja de una instructora, o un cambio de horario con alumnas ya apuntadas."""
    nombre, baja = pend["nombre"], pend["baja"]
    e = next((x for x in equipo() if x["nombre"] == nombre), None)
    if e is None:
        st.session_state.pop("eq_pend", None)
        st.rerun()
    quitados = None if baja else pend["quitados"]
    g = reservas_afectadas(res, nombre, quitados)
    html(titulo(f"DAR DE BAJA A {escape(nombre).upper()}" if baja else f"CAMBIAR EL HORARIO DE {escape(nombre).upper()}"))

    accion, destino = None, None
    if g.empty:
        st.info("No tiene reservas pendientes. " + ("Dejará de aparecer para reservar, pero se conserva su historial." if baja else ""))
    else:
        st.warning(f"Hay {len(g)} reserva(s) en las clases que se quitan.")
        clases = sorted(g.groupby(["Fecha", "Hora"]), key=lambda x: slot_dt(*x[0]))
        html(tarjeta("".join(
            f"<p style='margin:0 0 6px 0;font-size:0.85rem;color:{TEXTO};'><b>{fecha_larga(parse_fecha(f))}, {escape(h)}</b><br>"
            f"{escape(', '.join(x['Alumna'] + (' (en espera)' if x['Estatus'] == 'En espera' else '') for _, x in c.iterrows()))}</p>"
            for (f, h), c in clases)))
        otras = [n for n in instructoras_activas() if n != nombre]
        opciones = (["Pasarlas a otra instructora"] if otras else []) + ["Cancelarlas y devolver la clase"]
        if not baja:
            opciones.append("Dejarlas: esas clases sí se dan")
        accion = st.selectbox("¿Qué hacemos con esas reservas?", opciones, key="eq_accion")
        if accion.startswith("Pasarlas"):
            destino = st.selectbox("¿A quién se las pasamos?", otras, key="eq_destino")
            st.caption("Confirma antes que pueda darlas: se le asignan aunque estén fuera de su horario.")

    c1, c2 = st.columns(2)
    if c2.button("No cambiar nada", key="eq_no", width="stretch"):
        st.session_state.pop("eq_pend", None)
        st.rerun()
    if not c1.button("Confirmar baja" if baja else "Confirmar cambio", key="eq_si", type="primary", width="stretch"):
        return
    # Primero se cierra la agenda, para que nadie reserve mientras se acomodan las demás
    actualizar_celdas("instructoras", e["idx"] + 2, {"Estatus": "De baja"} if baja else pend["valores"])
    msg = f"{nombre} quedó de baja." if baja else f"Horario de {nombre} actualizado."
    if destino:
        n, sin_lugar = pasar_reservas(nombre, quitados, destino)
        msg += f" {n} reserva(s) pasaron a {destino}."
        if sin_lugar:
            msg += f" {sin_lugar} no cupieron y siguen con {nombre}."
    elif accion and accion.startswith("Cancelarlas"):
        msg += f" {cancelar_reservas(nombre, quitados)} reserva(s) cancelada(s)."
    if accion and not accion.startswith("Dejarlas"):
        msg += " Avísales desde Clases."
    st.session_state.pop("eq_pend", None)
    terminar(msg)


def tab_equipo(res):
    if "eq_pend" in st.session_state:
        decidir_reservas(st.session_state["eq_pend"], res)
        return

    lista = sorted(equipo(), key=lambda e: not e["activa"])
    html(titulo("INSTRUCTORAS"))
    for e in lista:
        t = e["tarifas"]
        html(tarjeta(
            f"<div style='display:flex;justify-content:space-between;align-items:center;gap:10px;'>"
            f"<p style='margin:0;font-weight:700;color:#1A1817;'>{escape(e['nombre'])}</p>"
            f"{badge('Activa' if e['activa'] else 'De baja')}</div>"
            f"<p style='margin:6px 0 0 0;font-size:0.8rem;color:{TEXTO_SUAVE};'>{resumen_horario(e['horario'])}</p>"
            f"<p style='margin:6px 0 0 0;font-size:0.75rem;color:{TEXTO_SUAVE};'>Pago por clase: "
            f"{formato_moneda(t['DICTADAS'])} dictada · {formato_moneda(t['EN EL ESTUDIO SIN RESERVA'])} sin reservas · "
            f"{formato_moneda(t['NO FUE AL ESTUDIO'])} si no fue</p>"))
        # Reservas que se quedaron con alguien de baja (por ejemplo, porque no cupieron con otra)
        if not e["activa"] and not reservas_afectadas(res, e["nombre"]).empty:
            st.warning(f"{e['nombre']} está de baja y todavía tiene reservas pendientes.")
            if st.button("Resolver sus reservas", key=f"eq_res_{e['idx']}", width="stretch"):
                st.session_state["eq_pend"] = {"nombre": e["nombre"], "baja": True}
                st.rerun()

    v = st.session_state.get("eq_version", 0)  # al guardar cambia, para que los campos muestren lo guardado
    with st.expander("🕐 Agregar otra hora a las listas"):
        nueva = st.time_input("Hora de la clase", value=dtime(7, 15), step=900, key="eq_hora")
        if st.button("Agregar hora", width="stretch"):
            h = hora_txt(nueva.hour * 60 + nueva.minute)
            st.session_state["horas_extra"] = sorted(set(st.session_state.get("horas_extra", [])) | {h})
            terminar(f"{h} ya está en las listas. Elígela en los días que quieras y guarda.")

    with st.expander("➕ Nueva instructora"):
        with st.form("form_nueva_instructora"):
            nombre = " ".join(st.text_input("Nombre", key="eq_nuevo_nombre").split())
            turnos, montos = campos_equipo("eq_nuevo", set(), TARIFAS)
            enviar = st.form_submit_button("Agregar instructora", width="stretch")
        if enviar:
            if not nombre:
                st.error("Escribe el nombre de la instructora.")
            elif nombre.lower() in [e["nombre"].lower() for e in lista]:
                st.error("Ya hay una instructora con ese nombre. Si está de baja, reactívala; si es otra persona, agrega su apellido.")
            elif nombre.lower() in ("todas", "estudio", "contador", "n/a"):
                st.error("Ese nombre lo usa la app para otra cosa. Escribe otro.")
            else:
                datos.agregar_filas("instructoras", [
                    fila_por_header("instructoras", {"Nombre": nombre, "Estatus": "Activa", "Horario": texto_horario(turnos), **montos})])
                for k in [k for k in st.session_state if str(k).startswith("eq_nuevo")]:
                    del st.session_state[k]
                terminar(f"{nombre} ya está en el equipo." + ("" if turnos else " Falta asignarle horario."))

    if not lista:
        return
    html(titulo("EDITAR HORARIO Y PAGO"))
    nombre = st.selectbox("Instructora", [e["nombre"] for e in lista], key="eq_sel")
    e = next(x for x in lista if x["nombre"] == nombre)
    if not e["activa"]:
        st.caption(f"{nombre} está de baja: no aparece para reservar.")
        if st.button(f"Reactivar a {nombre}", key="eq_alta", width="stretch"):
            actualizar_celdas("instructoras", e["idx"] + 2, {"Estatus": "Activa"})
            terminar(f"{nombre} está activa otra vez. Revisa su horario.")
        return
    with st.form(f"form_equipo_{e['idx']}"):
        turnos, montos = campos_equipo(f"eq_{e['idx']}_{v}", e["horario"], e["tarifas"])
        guardar = st.form_submit_button("Guardar cambios", width="stretch")
    if guardar:
        valores = {"Horario": texto_horario(turnos), **montos}
        quitados = e["horario"] - turnos
        refrescar("reservas")
        st.session_state["eq_version"] = v + 1
        if quitados and not reservas_afectadas(df_hoja("reservas"), nombre, quitados).empty:
            st.session_state["eq_pend"] = {"nombre": nombre, "baja": False, "quitados": quitados, "valores": valores}
            st.rerun()
        actualizar_celdas("instructoras", e["idx"] + 2, valores)
        terminar(f"Cambios de {nombre} guardados.")
    if st.button(f"Dar de baja a {nombre}", key="eq_baja", width="stretch"):
        st.session_state["eq_pend"] = {"nombre": nombre, "baja": True}
        st.rerun()


def tab_finanzas():
    html(tarjeta(f"<p style='font-size:0.85rem;color:{GUINDA};font-weight:700;letter-spacing:1px;margin:0;'>"
                 "NUEVO REGISTRO FINANCIERO</p>"))
    tipo = st.selectbox("Tipo de Movimiento", ["Gasto", "Ingreso"])
    categoria, instructor, tipo_clase, monto = "", "", "", 0.0
    aviso = (f"background-color:{CREMA_OSCURO};padding:12px;border-radius:10px;color:{GUINDA};"
             "font-weight:600;text-align:center;margin-top:10px;")

    if tipo == "Gasto":
        categoria = st.selectbox("Categoría", ["Renta", "Servicios", "Sueldos"])
        if categoria in ["Renta", "Servicios"]:
            monto = st.number_input("Monto ($ MXN)", min_value=0.0, step=50.0, value=1000.0)
        else:
            personal = st.selectbox("Personal", ["Instructoras", "Contador"])
            if personal == "Instructoras":
                instructor = st.selectbox("Nombre de Instructora", [e["nombre"] for e in equipo()])
                tipo_clase = st.selectbox("Estatus de Clase", list(TARIFAS.keys()))
                monto = tarifa_de(instructor, tipo_clase)
                html(f"<div style='{aviso}'>✨ Pago automático asignado: ${monto:,.2f} MXN</div>")
            else:
                instructor, tipo_clase, monto = "Contador", "Honorarios contables", 500.0
                html(f"<div style='{aviso}'>✨ Honorarios aplicados: $500.00 MXN</div>")
    else:
        categoria, instructor, tipo_clase = "Ingreso General", "Estudio", "Pago de cliente"
        monto = st.number_input("Monto del Ingreso ($ MXN)", min_value=0.0, step=50.0, value=500.0)

    st.markdown("<br>", unsafe_allow_html=True)
    if st.button("Guardar Movimiento", width="stretch"):
        datos.agregar_filas("finanzas", [fila_finanza(tipo, tipo_clase, categoria, f"App - {categoria}", monto, instructor)])
        terminar("¡Movimiento guardado con éxito!")

    if pagos_activos():
        html(f"<hr style='border-color:{CREMA_OSCURO};margin:20px 0;'>")
        pagos.seccion_pagos_duena(datos.HojaDirecta("pagos"), al_aprobar=activar_pago_en_linea)


@por_hoja("finanzas")
def grafica_por_mes():
    return grafica_mensual(preparar_fin())


@por_hoja("finanzas", "reservas")
def graficas_periodo(periodo: str) -> list:
    """[(título, gráfica)] de ese mes, o de todo."""
    fin, res, lista = preparar_fin(), df_hoja("reservas"), []
    df_p = fin if periodo == "Todos" else fin[fin["Mes"] == periodo]
    gastos, ingresos = df_p[df_p["Tipo"] == "Gasto"], df_p[df_p["Tipo"] == "Ingreso"]

    def seccion(texto, serie, color, fmt="$,.0f"):
        lista.append((texto, grafica_barras(serie, color, fmt)))

    if not gastos.empty and "Categoria" in gastos.columns:
        seccion("Distribución de gastos por categoría", gastos.groupby("Categoria")["Monto_Num"].sum(), GUINDA)
    if not ingresos.empty and "Categoria" in ingresos.columns:
        seccion("Ingresos por categoría", ingresos.groupby("Categoria")["Monto_Num"].sum(), "#7FB58A")
    if not gastos.empty and "Instructor" in gastos.columns:
        personal = gastos[~gastos["Instructor"].isin(["N/a", "N/A", "", "Estudio", "None", "Nan"])]
        if not personal.empty:
            seccion("Pagos acumulados por personal", personal.groupby("Instructor")["Monto_Num"].sum(), ROSA_PALO)

    if not res.empty:
        conf = res[~res["Estatus"].isin(["Cancelada", "En espera"])]
        if periodo != "Todos":
            conf = conf[conf["Fecha"].str[:7] == periodo]
        if not conf.empty:
            con_hora = conf[conf["Hora"] != ""]  # el historial puede no traer hora
            if not con_hora.empty:
                seccion("Horarios más populares (reservas)", con_hora.groupby("Hora").size(), GUINDA, ",.0f")
            if (conf["Instructor"] != "").any():
                seccion("Reservas por instructora", conf[conf["Instructor"] != ""].groupby("Instructor").size(), ROSA_PALO, ",.0f")
    return lista


def tab_datos(fin):
    if fin.empty or "Monto_Num" not in fin.columns:
        st.info("Aún no hay registros suficientes para mostrar gráficas y datos.")
        return

    html(titulo("ANÁLISIS VISUAL DE GASTOS E INGRESOS"))
    meses = sorted(fin["Mes"].unique(), reverse=True)
    periodo = st.selectbox("Periodo", ["Todos"] + meses)
    df_p = fin if periodo == "Todos" else fin[fin["Mes"] == periodo]

    if fin["Mes"].nunique() > 0:
        st.markdown(f"<p style='font-size:0.9rem;color:{GUINDA};font-weight:600;margin-bottom:6px;'>Ingresos vs Gastos por mes</p>",
                    unsafe_allow_html=True)
        st.altair_chart(grafica_por_mes(), width="stretch", theme=None)

    for texto, grafica in graficas_periodo(periodo):
        st.markdown(f"<p style='font-size:0.9rem;color:{GUINDA};font-weight:600;margin:15px 0 6px 0;'>{texto}</p>",
                    unsafe_allow_html=True)
        st.altair_chart(grafica, width="stretch", theme=None)

    html(f"<hr style='border-color:{CREMA_OSCURO};margin:20px 0;'>")
    html(titulo("HISTORIAL FINANCIERO Y FILTROS"))
    col1, col2 = st.columns(2)
    df_f = df_p.drop(columns=["Monto_Num", "Mes"], errors="ignore")
    with col1:
        if "Tipo" in df_f.columns:
            sel = st.selectbox("Filtrar Tipo", ["Todos"] + list(df_f["Tipo"].unique()))
            if sel != "Todos":
                df_f = df_f[df_f["Tipo"] == sel]
    with col2:
        if "Instructor" in df_f.columns:
            sel = st.selectbox("Filtrar Personal", ["Todos"] + list(df_f["Instructor"].unique()))
            if sel != "Todos":
                df_f = df_f[df_f["Instructor"] == sel]

    st.dataframe(df_f, width="stretch")
    st.markdown("<br>", unsafe_allow_html=True)
    st.download_button("📥 Descargar Reporte CSV", data=df_f.to_csv(index=False).encode("utf-8"),
                       file_name=f"reporte_sttoica_{hoy().strftime('%Y%m%d')}.csv", mime="text/csv", width="stretch")


def vista_admin():
    fin, al, res = preparar_fin(), preparar_alumnas(), df_hoja("reservas")
    secciones = ["Inicio", "Clases", "Alumnas", "Equipo", "Finanzas", "Datos"]
    seccion = st.radio("Sección", secciones, horizontal=True, width="stretch", label_visibility="collapsed", key="nav")
    st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
    if seccion == secciones[0]:
        tab_inicio(fin, al, res)
    elif seccion == secciones[1]:
        tab_clases(al, res)
    elif seccion == secciones[2]:
        tab_alumnas(al)
    elif seccion == secciones[3]:
        tab_equipo(res)
    elif seccion == secciones[4]:
        tab_finanzas()
    else:
        tab_datos(fin)

    st.markdown("<br>", unsafe_allow_html=True)
    if st.button("Cerrar sesión de administrador", width="stretch"):
        st.session_state["admin_ok"] = False
        st.rerun()


# ------------------------------------------------------------------
# 8. EJECUCIÓN PRINCIPAL
# ------------------------------------------------------------------
try:
    datos.precargar()  # mientras escriben su matrícula, los datos ya vienen en camino

    html(f"""<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:15px;">
<div><h2 style="margin:0;color:{GUINDA};font-size:1.7rem;font-weight:800;letter-spacing:1px;">STTOICA STUDIO</h2>
<p style="margin:0;color:{TEXTO_SUAVE};font-size:0.85rem;letter-spacing:2px;text-transform:uppercase;">Elevate your essence</p></div>
{logo_html()}</div>""")

    if "flash" in st.session_state:
        st.toast(st.session_state.pop("flash"), icon="✅")

    # Si la alumna viene regresando de Mercado Pago (?payment_id=...), verificar y anotar el pago
    if pagos_activos():
        entrar_con_pase()
        pagos.procesar_regreso(datos.HojaDirecta("pagos"), al_aprobar=activar_pago_en_linea, por_detras=datos.por_detras)

    modo = st.radio("¿Cómo deseas ingresar?", ["Soy Alumna", "Administrador"], horizontal=True, width="stretch", key="modo")
    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)

    if modo == "Soy Alumna":
        st.session_state["admin_ok"] = False  # al salir del modo admin, se vuelve a pedir contraseña
        vista_alumna()
    else:
        salir_alumna()
        if acceso_admin():
            vista_admin()

except Exception:
    log.exception("Error en la app")  # el detalle completo queda en Manage app → Logs
    st.error("No pudimos conectar en este momento. Espera unos segundos y recarga la página. "
             "Si sigue igual, avísale al estudio.")
