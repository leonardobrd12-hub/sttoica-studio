import hmac
import json
import re
import time
from datetime import datetime, date, timedelta, time as dtime
from html import escape
from urllib.parse import quote

import altair as alt
import gspread
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials
from gspread.utils import rowcol_to_a1

import pagos
import recompensas as rec

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("America/Monterrey")
except Exception:
    TZ = None

# ------------------------------------------------------------------
# 1. CONFIGURACIÓN DEL SISTEMA
# ------------------------------------------------------------------
st.set_page_config(page_title="Sttoica Studio", page_icon="✨", layout="centered")

NOMBRE_SPREADSHEET = "Prueba Sttoica"

# Horario de arranque: se usa solo con las instructoras que aún no tienen el suyo en Clases → Horarios
HORARIOS = ["08:00 AM", "09:30 AM", "05:00 PM", "06:30 PM", "08:00 PM"]
INSTRUCTORAS = ["Aby", "Dulce", "Jennifer"]
CUPO_MAX = 8
HORAS_MIN_CANCELAR = 2
HORAS_MIN_ESPERA = 4   # la lista de espera solo avanza si faltan al menos estas horas
DIAS_SIN_VENIR = 14    # días sin asistir para avisarte que una alumna se está alejando
DIAS_ADELANTE = 30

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

MAX_INTENTOS = 5
BLOQUEO_SEG = 60

ALUMNAS_COLS = ["ID", "Nombre", "Telefono", "Estatus_Pago", "Paquete", "Clases_Restantes", "Vencimiento", "PIN", "En_Tabla"]
RESERVAS_COLS = [
    "Fecha", "Hora", "Alumna", "Instructor", "Estatus", "Timestamp",
    "ID_Alumna", "Asistencia", "Pago_Registrado", "Origen"
]
DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
HORARIOS_COLS = ["Instructora", "Dia", "Horas"]  # una fila por instructora y día; Horas separadas por coma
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
div[role="radiogroup"][role="radiogroup"] label span:not(:has(p)),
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

/* AJUSTES PARA CELULAR */
@media (max-width: 480px) {{
    div.block-container {{ padding-left: 1rem !important; padding-right: 1rem !important; padding-top: 1rem !important; }}
    div[role="radiogroup"][role="radiogroup"] {{ gap: 5px !important; }}
    div[role="radiogroup"][role="radiogroup"] label {{ padding: 9px 2px !important; }}
    div[role="radiogroup"][role="radiogroup"] label p {{ font-size: 0.72rem !important; }}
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
    "En espera": ("#FFF8E1", "#B26A00"),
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
def asegurar_hoja(ss, nombre, columnas):
    try:
        ws = ss.worksheet(nombre)
    except gspread.WorksheetNotFound:
        ws = ss.add_worksheet(title=nombre, rows=300, cols=len(columnas) + 2)
        ws.append_row(columnas)
        return ws
    header = ws.row_values(1)
    faltan = [c for c in columnas if c not in header]
    if faltan:
        nuevo = header + faltan
        if ws.col_count < len(nuevo):
            ws.resize(cols=len(nuevo))
        ws.update(values=[nuevo], range_name="A1")
    return ws


@st.cache_resource
def hojas():
    scope = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
    creds = None

    # 1. Modo Nube: Lee credenciales de Streamlit Secrets
    try:
        if "gcp_service_account" in st.secrets:
            creds_dict = dict(st.secrets["gcp_service_account"])
            creds = Credentials.from_service_account_info(creds_dict, scopes=scope)
    except Exception:
        pass

    # 2. Modo Local: Si no está en Secrets, lee credentials.json
    if not creds:
        with open("credentials.json", "r") as f:
            creds_data = json.load(f)
        creds = Credentials.from_service_account_info(creds_data, scopes=scope)

    ss = gspread.authorize(creds).open(NOMBRE_SPREADSHEET)
    return {
        "finanzas": ss.sheet1,
        "alumnas": asegurar_hoja(ss, "Alumnas", ALUMNAS_COLS),    # agrega sola la columna En_Tabla
        "reservas": asegurar_hoja(ss, "Reservas", RESERVAS_COLS),  # agrega sola la columna Origen
        "horarios": asegurar_hoja(ss, "Horarios", HORARIOS_COLS),  # se crea sola si no existe
        "pagos": asegurar_hoja(ss, "Pagos", PAGOS_COLS),  # se crea sola si no existe
    }


def pagos_activos() -> bool:
    """True si hay sección [mercadopago] en secrets; si no, la app funciona igual pero sin cobros en línea."""
    try:
        return "mercadopago" in st.secrets
    except Exception:
        return False


@st.cache_data(ttl=20, show_spinner=False)
def leer(nombre: str):
    return hojas()[nombre].get_all_values()


def refrescar():
    leer.clear()


def terminar(mensaje: str):
    refrescar()
    st.session_state["flash"] = mensaje
    st.rerun()


def df_hoja(nombre: str, fila_header: int = 0) -> pd.DataFrame:
    rows = leer(nombre)
    if len(rows) <= fila_header:
        return pd.DataFrame()
    return pd.DataFrame(rows[fila_header + 1:], columns=rows[fila_header])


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
    if rest is not None and rest <= 0:
        return "Sin clases"
    return "Activa"


def preparar_alumnas() -> pd.DataFrame:
    df = df_hoja("alumnas")
    if not df.empty:
        df["Estado"] = df.apply(estado_alumna, axis=1)
    return df


def fila_por_header(nombre: str, datos: dict) -> list:
    header = leer(nombre)[0]
    return [datos.get(c, "") for c in header]


def actualizar_celdas(nombre: str, fila: int, valores: dict):
    header = leer(nombre)[0]
    lote = [{"range": rowcol_to_a1(fila, header.index(c) + 1), "values": [[v]]} for c, v in valores.items()]
    hojas()[nombre].batch_update(lote, value_input_option="RAW")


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


def activar_pago_en_linea(matricula, concepto, monto, neto, payment_id):
    """
    pagos.py llama esto UNA sola vez cuando un pago de Mercado Pago queda Aprobado.
    Si el concepto es un paquete (misma lógica que "Registrar pago / renovar paquete"):
    marca a la alumna como Pagado, suma las clases y pone el nuevo vencimiento.
    Siempre anota el ingreso en Finanzas y, si hay, la comisión de Mercado Pago como gasto.
    """
    refrescar()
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

    hojas()["finanzas"].append_rows(filas, value_input_option="RAW")
    refrescar()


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


def texto_hora(t: dtime) -> str:
    """time(17, 0) -> '05:00 PM' (mismo formato que usa la hoja Reservas)"""
    return f"{t.hour % 12 or 12:02d}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}"


def leer_horas(v) -> list:
    """'8:00 am, 05:00 PM' -> ['08:00 AM', '05:00 PM']. Ignora lo que no sea una hora."""
    horas = set()
    for parte in str(v).split(","):
        try:
            horas.add(hora_a_time(parte))
        except Exception:
            pass
    return [texto_hora(t) for t in sorted(horas)]


def horario_semanal() -> dict:
    """{instructora: {0..6: [horas]}}. Quien no tiene horario guardado usa HORARIOS todos los días."""
    df = df_hoja("horarios")
    semana = {}
    for instr in INSTRUCTORAS:
        suyas = df[df["Instructora"].str.strip() == instr] if not df.empty else df
        if suyas.empty:
            semana[instr] = {d: list(HORARIOS) for d in range(7)}
            continue
        semana[instr] = {d: [] for d in range(7)}
        for _, f in suyas.iterrows():
            if f["Dia"].strip() in DIAS:
                semana[instr][DIAS.index(f["Dia"].strip())] = leer_horas(f["Horas"])
    return semana


def hay_clase(fecha, hora, instructora) -> bool:
    f = parse_fecha(fecha)
    return bool(f) and hora in horario_semanal().get(instructora, {}).get(f.weekday(), [])


def guardar_horario(instructora, semana: dict):
    df = df_hoja("horarios")
    header = leer("horarios")[0]
    lote, nuevas = [], []
    for d, horas in semana.items():
        texto = ", ".join(sorted(horas, key=hora_a_time))
        filas = [] if df.empty else df[(df["Instructora"].str.strip() == instructora) & (df["Dia"].str.strip() == DIAS[d])].index
        for i in filas:
            lote.append({"range": rowcol_to_a1(i + 2, header.index("Horas") + 1), "values": [[texto]]})
        if not len(filas):
            nuevas.append(fila_por_header("horarios", {"Instructora": instructora, "Dia": DIAS[d], "Horas": texto}))
    if lote:
        hojas()["horarios"].batch_update(lote, value_input_option="RAW")
    if nuevas:
        hojas()["horarios"].append_rows(nuevas, value_input_option="RAW")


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


def reservar(id_al, nombre, fecha, hora, instructora):
    """Reserva un lugar o, si la clase está llena, apunta en la lista de espera. Regresa (ok, mensaje)."""
    refrescar()
    res, al = df_hoja("reservas"), preparar_alumnas()
    yo = al[al["ID"].str.strip().str.upper() == id_al.upper()]
    if yo.empty or yo.iloc[0]["Estado"] != "Activa":
        return False, "Tu paquete no está activo. Revisa la sección Cuenta."
    dt = slot_dt(str(fecha), hora)
    if not dt or dt <= ahora():
        return False, "Esa clase ya empezó. Elige otro horario."
    if not hay_clase(fecha, hora, instructora):
        return False, "El estudio acaba de cambiar ese horario. Elige otra clase."
    if misma_hora(res, id_al, nombre, fecha, hora, ["Confirmada", "En espera"]):
        return False, "Ya tienes una clase o lista de espera a esa misma hora."

    llena = ocupacion(res, fecha, hora, instructora) >= CUPO_MAX
    if llena and dt - ahora() < timedelta(hours=HORAS_MIN_ESPERA):
        return False, "Esa clase se acaba de llenar. Elige otro horario."
    fila = fila_por_header("reservas", {
        "Fecha": str(fecha), "Hora": hora, "Alumna": nombre, "Instructor": instructora,
        "Estatus": "En espera" if llena else "Confirmada",
        "Timestamp": ahora().strftime("%Y-%m-%d %H:%M:%S"), "ID_Alumna": id_al})
    hojas()["reservas"].append_row(fila, value_input_option="RAW")
    refrescar()
    if llena:
        return True, "Quedaste en la lista de espera. No se te descuenta clase hasta que entres."

    # Verificación posterior: si dos alumnas reservaron al mismo tiempo, gana quien
    # quedó primero en la hoja; la otra reserva se cancela automáticamente.
    res2 = df_hoja("reservas")
    mismo = res2[(res2["Fecha"] == str(fecha)) & (res2["Hora"] == hora) &
                 (res2["Instructor"] == instructora) & (res2["Estatus"] == "Confirmada")]
    propias = mismo[mismo["ID_Alumna"].str.strip().str.upper() == id_al.upper()]
    if not propias.empty and list(mismo.index).index(propias.index[-1]) + 1 > CUPO_MAX:
        actualizar_celdas("reservas", propias.index[-1] + 2, {"Estatus": "Cancelada"})
        refrescar()
        return False, "Alguien tomó el último lugar al mismo tiempo. No se te descontó ninguna clase."
    ajustar_clases(id_al, nombre, -1)
    refrescar()
    return True, "¡Clase agendada con éxito!"


def avanzar_espera(fecha, hora, instructora) -> list:
    """Mete a las primeras de la lista de espera en los lugares libres. Regresa sus nombres."""
    dt = slot_dt(str(fecha), hora)
    if not dt or dt - ahora() < timedelta(hours=HORAS_MIN_ESPERA):
        return []
    refrescar()
    if not hay_clase(fecha, hora, instructora):
        return []  # la dueña quitó ese horario: ya no entra nadie más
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
        refrescar()
        entraron.append(r["Alumna"])
    return entraron


def asistencias_de(res: pd.DataFrame, id_al: str, nombre: str):
    """([(fecha, hora, instructora)] asistidas, [fechas pasadas por marcar])"""
    asistidas, por_marcar = [], []
    mias = reservas_de(res, id_al, nombre)
    if mias.empty:
        return asistidas, por_marcar
    for _, r in mias[mias["Estatus"] == "Confirmada"].iterrows():
        f = parse_fecha(r["Fecha"])
        if not f or f > hoy():
            continue
        if r["Asistencia"] == "Asistió":
            asistidas.append((f, r["Hora"], r["Instructor"]))
        elif not r["Asistencia"]:
            por_marcar.append(f)
    return asistidas, por_marcar


# ------------------------------------------------------------------
# 5. CONTROL DE ACCESO
# ------------------------------------------------------------------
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

    restante = st.session_state.get("bloqueo_hasta", 0) - time.time()
    if restante > 0:
        st.error(f"Demasiados intentos. Espera {int(restante)} segundos.")
        return False

    pwd = st.text_input("Ingresa tu contraseña de Dueño:", type="password")
    if pwd:
        if hmac.compare_digest(pwd.encode(), clave.encode()):
            st.session_state["admin_ok"] = True
            st.session_state["intentos"] = 0
            st.rerun()
        else:
            st.session_state["intentos"] = st.session_state.get("intentos", 0) + 1
            if st.session_state["intentos"] >= MAX_INTENTOS:
                st.session_state["bloqueo_hasta"] = time.time() + BLOQUEO_SEG
                st.session_state["intentos"] = 0
            st.error("Contraseña incorrecta.")
    else:
        st.warning("🔒 Ingresa la contraseña de administrador para ver el panel completo.")
    return False


# ------------------------------------------------------------------
# 6. VISTA ALUMNA
# ------------------------------------------------------------------
def login_alumna(df_al):
    html(tarjeta(f"<p style='font-size:0.85rem;color:{GUINDA};font-weight:700;letter-spacing:1px;margin:0;'>"
                 "PORTAL DE RESERVAS STTOICA</p>"))
    restante = st.session_state.get("al_bloqueo", 0) - time.time()
    if restante > 0:
        st.error(f"Demasiados intentos. Espera {int(restante)} segundos.")
        return
    with st.form("form_entrar"):
        matricula = st.text_input("Tu ID o matrícula (Ej. STTOICA-01)").strip()
        pin = st.text_input("Tu PIN (por defecto, los últimos 4 dígitos de tu teléfono)",
                            type="password", max_chars=8).strip()
        entrar = st.form_submit_button("Entrar", width="stretch")
    if not entrar:
        return
    match = df_al[df_al["ID"].str.strip().str.upper() == matricula.upper()]
    esperado = pin_de(match.iloc[0]) if matricula and not match.empty else ""
    if esperado and hmac.compare_digest(solo_digitos(pin).encode(), esperado.encode()):
        st.session_state["al_intentos"] = 0
        st.session_state["al_id"] = str(match.iloc[0]["ID"]).strip()
        st.rerun()
    st.session_state["al_intentos"] = st.session_state.get("al_intentos", 0) + 1
    if st.session_state["al_intentos"] >= MAX_INTENTOS:
        st.session_state["al_bloqueo"] = time.time() + BLOQUEO_SEG
        st.session_state["al_intentos"] = 0
    st.warning("⚠️ ID o PIN incorrectos. Verifica tus datos o comunícate al estudio.")


def salir_alumna():
    for k in ("al_id", "ultima_reserva", "por_confirmar"):
        st.session_state.pop(k, None)


def vista_alumna():
    df_al = preparar_alumnas()
    if df_al.empty or "ID" not in df_al.columns:
        st.warning("⚠️ El sistema de matrículas se está configurando. Vuelve a intentarlo en un momento.")
        return
    id_al = st.session_state.get("al_id", "")
    match = df_al[df_al["ID"].str.strip().str.upper() == id_al.upper()] if id_al else df_al.iloc[0:0]
    if match.empty:
        salir_alumna()
        login_alumna(df_al)
        return

    info = match.iloc[0]
    res = df_hoja("reservas")
    secciones = ["Inicio", "Clases", "Logros", "Cuenta"]
    seccion = st.radio("Sección", secciones, horizontal=True, width="stretch", label_visibility="collapsed", key="nav_al")
    st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
    if seccion == "Inicio":
        alumna_inicio(info, res)
    elif seccion == "Clases":
        alumna_clases(info, res)
    elif seccion == "Logros":
        alumna_logros(info, res, df_al)
    else:
        alumna_cuenta(info, match.index[0], res)


def aviso_paquete(info, con_pago=True):
    """Explica por qué no puede reservar y le ofrece pagar ahí mismo."""
    mensajes = {
        "Pendiente": "Tienes un pago pendiente. Comunícate a recepción para activar tu paquete.",
        "Vencida": "Tu paquete de clases está vencido. Comunícate a recepción para renovarlo.",
        "Sin clases": "Ya usaste todas las clases de tu paquete. Comunícate a recepción para renovar.",
    }
    st.error(mensajes.get(info["Estado"], "Acceso denegado."))
    if con_pago and pagos_activos():
        with st.expander("💳 Pagar en línea", expanded=True):
            pagos.seccion_pagar(str(info["ID"]).strip(), nombre=str(info["Nombre"]))


def alumna_inicio(info, res):
    id_al, nombre = str(info["ID"]).strip(), str(info["Nombre"])
    primer = escape(nombre.split()[0]) if nombre.split() else "Alumna"
    asistidas, por_marcar = asistencias_de(res, id_al, nombre)
    fechas = [a[0] for a in asistidas]
    r = rec.calcular_racha(fechas, por_marcar, hoy())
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
        elif r.get("Origen", ""):
            extra = " · Entraste desde la lista de espera"
        html(tarjeta(
            f"<div style='display:flex;justify-content:space-between;align-items:center;gap:10px;'>"
            f"<div><p style='margin:0;font-weight:700;color:#1A1817;'>{fecha_larga(dt.date())}, {escape(r['Hora'])}</p>"
            f"<p style='margin:0;font-size:0.8rem;color:{TEXTO_SUAVE};'>Con {escape(r['Instructor'])}{extra}</p></div>"
            f"{badge('En espera') if espera else ''}</div>"))
        if espera:
            if st.button("Salir de la lista de espera", key=f"cx_{idx}", width="stretch"):
                actualizar_celdas("reservas", idx + 2, {"Estatus": "Cancelada"})
                terminar("Saliste de la lista de espera.")
        elif dt - ahora() >= timedelta(hours=HORAS_MIN_CANCELAR):
            if st.button("Cancelar esta clase", key=f"cx_{idx}", width="stretch"):
                actualizar_celdas("reservas", idx + 2, {"Estatus": "Cancelada"})
                ajustar_clases(id_al, nombre, +1)
                avanzar_espera(r["Fecha"], r["Hora"], r["Instructor"])
                st.session_state.pop("ultima_reserva", None)
                terminar("Clase cancelada. Tu clase regresó a tu paquete.")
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
    quien = c2.selectbox("Instructora", ["Todas"] + INSTRUCTORAS)
    dias = [d for d in (inicio + timedelta(days=i) for i in range(7)) if d <= ultimo]
    with st.container(key="tira_dias"):
        fecha = st.radio("Día", dias, horizontal=True, width="stretch", label_visibility="collapsed", key=f"dia_{inicio}",
                         format_func=lambda d: f"{DIAS[d.weekday()]} {d.day}")

    html(titulo(fecha_larga(fecha).upper()))
    semana = horario_semanal()
    instructoras = INSTRUCTORAS if quien == "Todas" else [quien]
    del_dia = {i: semana[i][fecha.weekday()] for i in instructoras}
    todas = sorted({h for hs in del_dia.values() for h in hs}, key=hora_a_time)
    horas = [h for h in todas if slot_dt(str(fecha), h) > ahora()]
    if not horas:
        st.info("Ya no hay más clases ese día. Elige otra fecha." if todas else
                ("No hay clases ese día. Elige otra fecha." if quien == "Todas" else
                 f"{quien} no da clases ese día. Elige otra fecha o instructora."))
        return
    for h in horas:
        dt = slot_dt(str(fecha), h)
        html(f"<p style='margin:12px 0 2px 0;font-weight:800;color:{GUINDA};'>{h}</p>")
        for instr in [i for i in instructoras if h in del_dia[i]]:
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


def alumna_logros(info, res, df_al):
    id_al, nombre = str(info["ID"]).strip(), str(info["Nombre"])
    asistidas, por_marcar = asistencias_de(res, id_al, nombre)
    fechas = [a[0] for a in asistidas]
    r = rec.calcular_racha(fechas, por_marcar, hoy())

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
    for emoji, nom, avance, meta in rec.insignias(asistidas, r["mejor"], INSTRUCTORAS):
        lograda = avance >= meta
        cajas += (f"<div style='background:{'#FFFFFF' if lograda else CREMA_OSCURO};border:1px solid {ROSA_PALO if lograda else BORDE};"
                  f"border-radius:16px;padding:12px;display:flex;align-items:center;gap:10px;'>"
                  f"<div style='font-size:1.5rem;{'' if lograda else 'filter:grayscale(1);opacity:0.45;'}'>{emoji}</div>"
                  f"<div><p style='margin:0;font-size:0.8rem;font-weight:700;line-height:1.25;color:{GUINDA if lograda else TEXTO_SUAVE};'>{nom}</p>"
                  f"<p style='margin:0;font-size:0.72rem;color:{TEXTO_SUAVE};'>{'Lograda' if lograda else f'{avance} de {meta}'}</p></div></div>")
    html(f"<div style='display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:10px;'>{cajas}</div>")

    html(titulo(f"TABLA DE {MESES[hoy().month - 1].upper()}"))
    tabla = []
    for _, a in df_al.iterrows():
        if str(a.get("En_Tabla", "")).strip().lower() == "no":
            continue
        ida = str(a["ID"]).strip()
        n = rec.clases_del_mes([x[0] for x in asistencias_de(res, ida, str(a["Nombre"]))[0]], hoy())
        if n:
            tabla.append((n, rec.nombre_corto(a["Nombre"]), ida.upper() == id_al.upper()))
    if not tabla:
        st.caption("La tabla se llena con la primera asistencia del mes.")
    tabla.sort(key=lambda t: (-t[0], t[1]))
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


def alumna_cuenta(info, idx, res):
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
            pagos.seccion_pagar(id_al, nombre=nombre)

    visible = str(info.get("En_Tabla", "")).strip().lower() != "no"
    nuevo = st.toggle("Aparecer en la tabla del mes", value=visible,
                      help="Las demás alumnas ven tu primer nombre, tu inicial y tus clases del mes.")
    if nuevo != visible:
        actualizar_celdas("alumnas", idx + 2, {"En_Tabla": "Sí" if nuevo else "No"})
        terminar("Listo, cambio guardado.")

    html(titulo("MIS ÚLTIMAS CLASES"))
    asistidas, _ = asistencias_de(res, id_al, nombre)
    if not asistidas:
        st.caption("Aquí verás las clases a las que has asistido.")
    else:
        ultimas = sorted(asistidas, key=lambda a: (a[0], hora_a_time(a[1])), reverse=True)[:8]
        html(tarjeta("".join(
            f"<div style='display:flex;justify-content:space-between;padding:6px 0;font-size:0.88rem;color:{TEXTO};'>"
            f"<span>{fecha_larga(f)}, {escape(h)}</span><span style='color:{TEXTO_SUAVE};'>{escape(i)}</span></div>"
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

    semana_estudio(al, res)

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


def semana_estudio(al, res):
    """Reservas por semana, ocupación y alumnas que se están alejando."""
    if res.empty:
        return
    conf = res[res["Estatus"] == "Confirmada"].copy()
    conf["F"] = conf["Fecha"].map(parse_fecha)
    conf = conf[conf["F"].notna()]
    ini = rec.lunes(hoy())
    sem = conf[(conf["F"] >= ini) & (conf["F"] < ini + timedelta(days=7))]
    clases = sem.groupby(["Fecha", "Hora", "Instructor"]).ngroups if len(sem) else 0
    ocup = f"{len(sem) / (clases * CUPO_MAX):.0%}" if clases else "—"
    html(titulo("LA SEMANA EN EL ESTUDIO"))
    html(mini_cards([("RESERVAS", len(sem)), ("CLASES CON GENTE", clases), ("OCUPACIÓN", ocup)]))
    html(tarjeta(f"<p style='margin:0 0 6px 0;font-size:0.8rem;font-weight:700;color:{GUINDA};'>Reservas por semana</p>"
                 + barras_semanas(rec.por_semana(list(conf["F"]), hoy(), 8))))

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
    if not lejos:
        return
    lejos.sort(key=lambda x: -x[0])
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
            actualizar_celdas("reservas", idx + 2, {"Origen": "Avisada"})
            terminar("Aviso marcado.")


def tab_horarios(res):
    semana = horario_semanal()
    html(titulo("HORARIO DE CADA INSTRUCTORA"))
    instr = st.selectbox("Instructora", INSTRUCTORAS, key="hor_instr")
    guardadas = {h for dias in semana.values() for hs in dias.values() for h in hs}
    opciones = sorted(guardadas | set(HORARIOS) | set(st.session_state.get("horas_extra", [])), key=hora_a_time)

    v = st.session_state.get("hor_version", 0)
    with st.expander("➕ Agregar otra hora a la lista"):
        nueva = st.time_input("Hora de la clase", value=dtime(7, 0), step=900, key="hor_nueva")
        if st.button("Agregar hora", width="stretch"):
            h = texto_hora(nueva)
            st.session_state["horas_extra"] = sorted(set(st.session_state.get("horas_extra", [])) | {h})
            terminar(f"{h} ya está en la lista. Elígela en los días que quieras y guarda.")

    with st.form(f"form_horario_{instr}"):
        elegidas = {d: st.multiselect(nombre, opciones, default=semana[instr][d], key=f"hor_{instr}_{d}_{v}",
                                      placeholder="Descansa")
                    for d, nombre in enumerate(DIAS_LARGOS)}
        copiar = st.checkbox("Usar el horario del lunes también de martes a viernes", key=f"hor_copiar_{instr}_{v}")
        enviar = st.form_submit_button(f"Guardar horario de {instr}", width="stretch")
    if enviar:
        if copiar:
            elegidas.update({d: elegidas[0] for d in range(1, 5)})
        refrescar()
        guardar_horario(instr, elegidas)
        st.session_state["hor_version"] = v + 1  # campos nuevos: muestran lo que quedó guardado
        terminar(f"Horario de {instr} guardado. Las alumnas ya lo ven.")

    fuera = []
    if not res.empty:
        vivas = res[res["Estatus"].isin(["Confirmada", "En espera"])]
        for (f, h, i), g in vivas.groupby(["Fecha", "Hora", "Instructor"]):
            dt = slot_dt(f, h)
            if dt and dt > ahora() and h not in semana.get(i, {}).get(dt.weekday(), []):
                fuera.append((dt, h, i, len(g)))
    if fuera:
        st.warning("Estas clases ya no están en el horario, pero tienen alumnas apuntadas. No se cancelaron solas: "
                   "si no se van a dar, avísales y cancélalas en Asistencia.")
        html(tarjeta("".join(
            f"<p style='margin:0;padding:5px 0;font-size:0.88rem;color:{TEXTO};'>{fecha_larga(dt.date())}, {escape(h)} con {escape(i)}: "
            f"{n} {'alumna' if n == 1 else 'alumnas'}</p>" for dt, h, i, n in sorted(fuera))))

    html(titulo("ASÍ QUEDA LA SEMANA"))
    filas = ""
    for d, nombre in enumerate(DIAS_LARGOS):
        horas = sorted({h for i in INSTRUCTORAS for h in semana[i][d]}, key=hora_a_time)
        detalle = "".join(
            f"<div style='display:flex;gap:10px;font-size:0.85rem;color:{TEXTO};padding:2px 0;'>"
            f"<span style='width:74px;flex:none;color:{TEXTO_SUAVE};'>{h}</span>"
            f"<span>{', '.join(escape(i) for i in INSTRUCTORAS if h in semana[i][d])}</span></div>" for h in horas)
        filas += (f"<div style='padding:8px 0;'><p style='margin:0 0 2px 0;font-weight:700;color:{GUINDA};'>{nombre}</p>"
                  + (detalle or f"<span style='font-size:0.85rem;color:{TEXTO_SUAVE};'>Sin clases</span>") + "</div>")
    html(tarjeta(filas))


def tab_clases(al, res):
    vista = st.radio("Vista", ["Asistencia", "Horarios"], horizontal=True, width="stretch",
                     label_visibility="collapsed", key="nav_clases")
    if vista == "Horarios":
        tab_horarios(res)
    else:
        tab_asistencia(al, res)


def tab_asistencia(al, res):
    avisos_espera(al, res)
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

    grupos = sorted(dia.groupby(["Hora", "Instructor"]), key=lambda g: (hora_a_time(g[0][0]), g[0][1]))
    for (hora, instr), g in grupos:
        esperan = len(en_espera(res, fecha, hora, instr))
        html(tarjeta(
            f"<div style='display:flex;justify-content:space-between;align-items:center;'>"
            f"<p style='margin:0;font-weight:700;color:{GUINDA};'>{escape(hora)} · {escape(instr)}</p>"
            f"<p style='margin:0;font-size:0.8rem;color:{TEXTO_SUAVE};'>{len(g)}/{CUPO_MAX} lugares{f' · {esperan} en espera' if esperan else ''}</p></div>"
            f"{barra_ocupacion(len(g), CUPO_MAX)}"))

        for idx, r in g.iterrows():
            fila_ui = st.container(key=f"fila_{idx}")
            c1, c2, c3, c4 = fila_ui.columns([5, 1, 1, 1])
            estado = r["Asistencia"] or "Por marcar"
            c1.markdown(f"<p style='margin:6px 0;color:#1A1817;font-weight:600;'>{escape(r['Alumna'])} &nbsp;{badge(estado)}</p>",
                        unsafe_allow_html=True)
            if c2.button("✔", key=f"ok_{idx}", help="Asistió"):
                actualizar_celdas("reservas", idx + 2, {"Asistencia": "Asistió"})
                terminar(f"{r['Alumna']}: Asistió")
            if c3.button("✖", key=f"no_{idx}", help="No asistió"):
                actualizar_celdas("reservas", idx + 2, {"Asistencia": "No asistió"})
                terminar(f"{r['Alumna']}: No asistió")
            if c4.button("🚫", key=f"cx_adm_{idx}", help="Cancelar reserva"):
                actualizar_celdas("reservas", idx + 2, {"Estatus": "Cancelada"})
                ajustar_clases(r["ID_Alumna"], r["Alumna"], +1)
                entro = avanzar_espera(r["Fecha"], r["Hora"], r["Instructor"])
                terminar("Reserva cancelada." + (f" Entró {', '.join(entro)} desde la lista de espera." if entro else ""))

    st.markdown("<br>", unsafe_allow_html=True)
    st.caption("Al registrar sueldos se paga una vez por clase: $300 si asistió alguien, $200 si nadie asistió.")
    if st.button("💸 Registrar sueldos de este día", width="stretch"):
        registrar_sueldos(dia, fecha)


def registrar_sueldos(dia: pd.DataFrame, fecha):
    filas, lote, omitidas, n = [], [], 0, 0
    header = leer("reservas")[0]
    col_pago = header.index("Pago_Registrado") + 1
    for (hora, instr), g in dia.groupby(["Hora", "Instructor"]):
        if (g["Pago_Registrado"] == "Sí").any():
            continue
        if (g["Asistencia"] == "").any():
            omitidas += 1
            continue
        tipo_clase = "DICTADAS" if (g["Asistencia"] == "Asistió").any() else "NO FUE AL ESTUDIO"
        n += 1
        filas.append(fila_finanza("Gasto", tipo_clase, "Sueldos", f"Sueldo {instr} {fecha} {hora}",
                                  TARIFAS[tipo_clase], instr, n))
        lote += [{"range": rowcol_to_a1(i + 2, col_pago), "values": [["Sí"]]} for i in g.index]
    if not filas:
        st.warning("No hay sueldos por registrar: ya se pagaron o faltan clases por marcar asistencia."
                   if omitidas else "No hay sueldos pendientes para este día.")
        return
    hojas()["finanzas"].append_rows(filas, value_input_option="RAW")
    hojas()["reservas"].batch_update(lote, value_input_option="RAW")
    total = sum(f[7] for f in filas)
    extra = f" ({omitidas} clase(s) sin completar)" if omitidas else ""
    terminar(f"Sueldos registrados: {len(filas)} clase(s), {formato_moneda(total)}{extra}")


def tab_alumnas(al):
    html(titulo("DIRECTORIO DE ALUMNAS"))
    if al.empty:
        st.info("Aún no hay alumnas registradas.")
    else:
        cards = ""
        for _, a in al.iterrows():
            rest = parse_int(a.get("Clases_Restantes", ""))
            venc = parse_fecha(a.get("Vencimiento", ""))
            cards += tarjeta(
                f"<div style='display:flex;justify-content:space-between;align-items:center;gap:10px;'>"
                f"<div><p style='margin:0;font-weight:700;color:#1A1817;'>{escape(str(a['Nombre']))}</p>"
                f"<p style='margin:0;font-size:0.75rem;color:{TEXTO_SUAVE};'>{escape(str(a['ID']))} · {escape(str(a.get('Paquete', '')) or 'Sin paquete')}</p>"
                f"<p style='margin:2px 0 0 0;font-size:0.75rem;color:{TEXTO_SUAVE};'>"
                f"Clases: {rest if rest is not None else '—'} · Vence: {venc.strftime('%d/%m/%Y') if venc else '—'}</p></div>"
                f"{badge(a['Estado'])}</div>")
        html(cards)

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
                nuevo_id = siguiente_id(al)
                datos = {"ID": nuevo_id, "Nombre": nombre.strip(), "Telefono": tel.strip(),
                         "Estatus_Pago": "Pendiente", "PIN": pin_final}
                if monto > 0:
                    pq = PAQUETES[paquete]
                    datos.update({"Estatus_Pago": "Pagado", "Paquete": paquete, "Clases_Restantes": pq["clases"],
                                  "Vencimiento": str(hoy() + timedelta(days=pq["dias"]))})
                    hojas()["finanzas"].append_row(
                        fila_finanza("Ingreso", f"Paquete {paquete}", "Paquete de clases", f"Pago {nombre.strip()}", monto, "Estudio"),
                        value_input_option="RAW")
                hojas()["alumnas"].append_row(fila_por_header("alumnas", datos), value_input_option="RAW")
                terminar(f"Alumna registrada: ID {nuevo_id} · PIN {pin_final}")

    if al.empty:
        return
    opciones = {f"{r['Nombre']} · {r['ID']}": idx for idx, r in al.iterrows()}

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
                idx = opciones[sel]
                a = al.loc[idx]
                pq = PAQUETES[paquete]
                rest = parse_int(a.get("Clases_Restantes", "")) or 0
                conserva = rest
                actualizar_celdas("alumnas", idx + 2, {
                    "Estatus_Pago": "Pagado", "Paquete": paquete,
                    "Clases_Restantes": pq["clases"] + conserva,
                    "Vencimiento": str(hoy() + timedelta(days=pq["dias"]))})
                hojas()["finanzas"].append_row(
                    fila_finanza("Ingreso", f"Paquete {paquete}", "Paquete de clases", f"Pago {a['Nombre']}", monto, "Estudio"),
                    value_input_option="RAW")
                terminar(f"Pago registrado para {a['Nombre']}")

    with st.expander("✏️ Cambiar estatus manualmente"):
        with st.form("form_estatus", clear_on_submit=True):
            sel = st.selectbox("Alumna ", list(opciones.keys()))
            nuevo = st.selectbox("Nuevo estatus", ["Pagado", "Pendiente", "Vencido"])
            enviar = st.form_submit_button("Actualizar estatus", width="stretch")
        if enviar:
            actualizar_celdas("alumnas", opciones[sel] + 2, {"Estatus_Pago": nuevo})
            terminar("Estatus actualizado.")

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
                actualizar_celdas("alumnas", opciones[sel] + 2, {"PIN": p})
                terminar(f"PIN actualizado: {p}")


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
                instructor = st.selectbox("Nombre de Instructora", INSTRUCTORAS)
                tipo_clase = st.selectbox("Estatus de Clase", list(TARIFAS.keys()))
                monto = TARIFAS[tipo_clase]
                html(f"<div style='{aviso}'>✨ Pago automático asignado: ${monto:,.2f} MXN</div>")
            else:
                instructor, tipo_clase, monto = "Contador", "Honorarios contables", 500.0
                html(f"<div style='{aviso}'>✨ Honorarios aplicados: $500.00 MXN</div>")
    else:
        categoria, instructor, tipo_clase = "Ingreso General", "Estudio", "Pago de cliente"
        monto = st.number_input("Monto del Ingreso ($ MXN)", min_value=0.0, step=50.0, value=500.0)

    st.markdown("<br>", unsafe_allow_html=True)
    if st.button("Guardar Movimiento", width="stretch"):
        hojas()["finanzas"].append_row(
            fila_finanza(tipo, tipo_clase, categoria, f"App - {categoria}", monto, instructor), value_input_option="RAW")
        terminar("¡Movimiento guardado con éxito!")

    if pagos_activos():
        html(f"<hr style='border-color:{CREMA_OSCURO};margin:20px 0;'>")
        pagos.seccion_pagos_duena(hojas()["pagos"], al_aprobar=activar_pago_en_linea)


def tab_datos(fin, res):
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
        st.altair_chart(grafica_mensual(fin), width="stretch", theme=None)

    gastos = df_p[df_p["Tipo"] == "Gasto"]
    ingresos = df_p[df_p["Tipo"] == "Ingreso"]

    def seccion(texto, serie, color, fmt="$,.0f"):
        st.markdown(f"<p style='font-size:0.9rem;color:{GUINDA};font-weight:600;margin:15px 0 6px 0;'>{texto}</p>",
                    unsafe_allow_html=True)
        st.altair_chart(grafica_barras(serie, color, fmt), width="stretch", theme=None)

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
            seccion("Horarios más populares (reservas)", conf.groupby("Hora").size(), GUINDA, ",.0f")
            seccion("Reservas por instructora", conf.groupby("Instructor").size(), ROSA_PALO, ",.0f")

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
    secciones = ["Inicio", "Clases", "Alumnas", "Finanzas", "Datos"]
    seccion = st.radio("Sección", secciones, horizontal=True, width="stretch", label_visibility="collapsed", key="nav")
    st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
    if seccion == secciones[0]:
        tab_inicio(fin, al, res)
    elif seccion == secciones[1]:
        tab_clases(al, res)
    elif seccion == secciones[2]:
        tab_alumnas(al)
    elif seccion == secciones[3]:
        tab_finanzas()
    else:
        tab_datos(fin, res)

    st.markdown("<br>", unsafe_allow_html=True)
    if st.button("Cerrar sesión de administrador", width="stretch"):
        st.session_state["admin_ok"] = False
        st.rerun()


# ------------------------------------------------------------------
# 8. EJECUCIÓN PRINCIPAL
# ------------------------------------------------------------------
try:
    hojas()

    html(f"""<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:15px;">
<div><h2 style="margin:0;color:{GUINDA};font-size:1.7rem;font-weight:800;letter-spacing:1px;">STTOICA STUDIO</h2>
<p style="margin:0;color:{TEXTO_SUAVE};font-size:0.85rem;letter-spacing:2px;text-transform:uppercase;">Elevate your essence</p></div>
<div style="background-color:{CREMA_OSCURO};border-radius:50%;width:45px;height:45px;display:flex;justify-content:center;align-items:center;font-size:1.3rem;border:1px solid {BORDE};">🧘‍♀️</div></div>""")

    if "flash" in st.session_state:
        st.toast(st.session_state.pop("flash"), icon="✅")

    # Si la alumna viene regresando de Mercado Pago (?payment_id=...), verificar y anotar el pago
    if pagos_activos():
        pagos.procesar_regreso(hojas()["pagos"], al_aprobar=activar_pago_en_linea)

    modo = st.radio("¿Cómo deseas ingresar?", ["Soy Alumna", "Administrador"], horizontal=True, width="stretch", key="modo")
    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)

    if modo == "Soy Alumna":
        st.session_state["admin_ok"] = False  # al salir del modo admin, se vuelve a pedir contraseña
        vista_alumna()
    else:
        salir_alumna()
        if acceso_admin():
            vista_admin()

except Exception as e:
    st.error(f"Error de conexión: {e}")
