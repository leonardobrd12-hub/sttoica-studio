"""
pagos.py — Cobros en línea con Mercado Pago (Checkout Pro) para Sttoica Studio.

Cómo funciona:
1. La alumna elige qué va a pagar y da clic en "Pagar".
2. Se crea una "preferencia" en Mercado Pago y se le muestra un botón
   que la lleva a la página de pago de Mercado Pago (tarjeta, OXXO, SPEI...).
3. Al terminar, Mercado Pago la regresa a la app con ?payment_id=... en la URL.
4. La app consulta ese pago directo a la API de Mercado Pago (no confía en la URL)
   y, si está aprobado, lo registra UNA sola vez en la hoja "Pagos".
5. Conciliación automática (reemplazo del webhook): cada vez que alguien abre la app
   (máximo una vez cada pocos minutos) se le pregunta a Mercado Pago por los pagos
   de los últimos días. Si hay alguno que no está en la hoja "Pagos" (por ejemplo,
   la alumna cerró la ventana sin regresar) o un OXXO/SPEI que ya se aprobó,
   se anota y se activa el paquete solo.

Streamlit Cloud no puede recibir webhooks (no acepta peticiones POST de fuera),
por eso se usa la conciliación en lugar de notification_url.

Solo usa `requests` (sin el SDK de Mercado Pago), así no hay que instalar nada extra.
"""

import logging
import threading
import time
import uuid
from datetime import datetime

import requests
import streamlit as st

VERSION = 3  # app_prueba.py revisa este número para no quedarse con una versión vieja en memoria
log = logging.getLogger("sttoica.pagos")
_ANOTAR = threading.Lock()  # un pago se anota de uno en uno: así el regreso y la conciliación no lo activan dos veces
API = "https://api.mercadopago.com"

# Cada cuántos segundos, como máximo, se revisa Mercado Pago en busca de pagos sin anotar.
CONCILIAR_CADA_SEG = 180
# Cuántos días hacia atrás se revisan.
CONCILIAR_DIAS = 7

try:
    from zoneinfo import ZoneInfo
    _TZ = ZoneInfo("America/Monterrey")
except Exception:
    _TZ = None

# Se comparte entre todas las sesiones del mismo servidor (vive mientras la app esté despierta).
_ULTIMA_CONCILIACION = {"t": 0.0}


def _ahora_txt() -> str:
    """Hora local del estudio (Streamlit Cloud corre en UTC)."""
    return datetime.now(_TZ).strftime("%Y-%m-%d %H:%M")


def _fecha_pago_txt(pago: dict) -> str:
    """Fecha del pago (aprobación o creación) en hora local; si no se puede leer, la hora actual."""
    crudo = pago.get("date_approved") or pago.get("date_created") or ""
    try:
        dt = datetime.fromisoformat(crudo.replace("Z", "+00:00"))
        if _TZ is not None:
            dt = dt.astimezone(_TZ)
        return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return _ahora_txt()


# ----------------------------------------------------------------------------
# Configuración (viene de .streamlit/secrets.toml, sección [mercadopago])
# ----------------------------------------------------------------------------
def _cfg():
    try:
        return st.secrets["mercadopago"]
    except Exception:
        st.error("Falta la sección [mercadopago] en secrets.toml.")
        st.stop()


def _headers(idempotencia=None):
    h = {
        "Authorization": f"Bearer {_cfg()['access_token']}",
        "Content-Type": "application/json",
    }
    if idempotencia:
        h["X-Idempotency-Key"] = idempotencia
    return h


# ----------------------------------------------------------------------------
# 1) Crear el link de pago
# ----------------------------------------------------------------------------
def crear_link_pago(concepto: str, monto: float, matricula: str, nombre: str = "", correo: str = "", pase: str = ""):
    """
    Crea la preferencia de pago y regresa (url_de_pago, referencia).
    `pase` se agrega a la dirección de regreso para que la alumna vuelva con su sesión abierta.
    """
    cfg = _cfg()
    app_url = cfg["app_url"].rstrip("/")
    regreso = f"{app_url}/?pase={pase}" if pase else app_url
    referencia = f"{matricula}|{concepto}|{uuid.uuid4().hex[:8]}"

    cuerpo = {
        "items": [{
            "title": f"Sttoica Studio - {concepto}",
            "quantity": 1,
            "unit_price": round(float(monto), 2),
            "currency_id": "MXN",
        }],
        "external_reference": referencia,
        "back_urls": {
            "success": regreso,
            "pending": regreso,
            "failure": regreso,
        },
        "auto_return": "approved",
        "statement_descriptor": "STTOICA",
    }
    if nombre or correo:
        cuerpo["payer"] = {k: v for k, v in {"name": nombre, "email": correo}.items() if v}

    r = requests.post(f"{API}/checkout/preferences", json=cuerpo,
                      headers=_headers(referencia), timeout=20)
    if r.status_code >= 300:
        raise RuntimeError(f"Mercado Pago respondió {r.status_code}: {r.text[:300]}")
    data = r.json()

    # En modo prueba se usa sandbox_init_point
    url = data.get("sandbox_init_point") if cfg.get("modo_prueba", False) else data.get("init_point")
    return url or data.get("init_point"), referencia


# ----------------------------------------------------------------------------
# 2) Consultar pagos directo a Mercado Pago
# ----------------------------------------------------------------------------
def consultar_pago(payment_id: str) -> dict:
    r = requests.get(f"{API}/v1/payments/{payment_id}", headers=_headers(), timeout=20)
    if r.status_code >= 300:
        raise RuntimeError(f"No se pudo consultar el pago {payment_id}: {r.status_code}")
    return r.json()


def buscar_pagos_recientes(dias: int = CONCILIAR_DIAS, limite: int = 100) -> list:
    """Pagos de los últimos `dias` días en la cuenta, del más nuevo al más viejo."""
    params = {
        "sort": "date_created",
        "criteria": "desc",
        "range": "date_created",
        "begin_date": f"NOW-{int(dias)}DAYS",
        "end_date": "NOW",
        "limit": int(limite),
    }
    r = requests.get(f"{API}/v1/payments/search", params=params, headers=_headers(), timeout=20)
    if r.status_code >= 300:
        raise RuntimeError(f"No se pudieron buscar los pagos: {r.status_code}")
    return r.json().get("results", []) or []


ESTADOS = {
    "approved": "Aprobado",
    "pending": "Pendiente",
    "in_process": "En revisión",
    "rejected": "Rechazado",
    "cancelled": "Cancelado",
    "refunded": "Reembolsado",
}


def _datos_de(pago: dict):
    """Saca (matricula, concepto, monto, neto) de un pago de Mercado Pago."""
    referencia = pago.get("external_reference") or ""
    partes = referencia.split("|")
    matricula = partes[0] if len(partes) > 0 else ""
    concepto = partes[1] if len(partes) > 1 else pago.get("description", "")
    monto = pago.get("transaction_amount", 0)
    neto = (pago.get("transaction_details") or {}).get("net_received_amount", "")
    return matricula, concepto, monto, neto


def _fila_de_pago(pago: dict, fecha: str) -> list:
    estado = pago.get("status", "")
    matricula, concepto, monto, neto = _datos_de(pago)
    return [
        fecha, matricula, concepto, monto,
        neto if estado == "approved" else "",
        pago.get("payment_method_id", ""), str(pago.get("id", "")), ESTADOS.get(estado, estado),
    ]


# ----------------------------------------------------------------------------
# 3) Procesar el regreso desde Mercado Pago (llamar al inicio de la app)
# ----------------------------------------------------------------------------
def procesar_regreso(hoja_pagos, al_aprobar=None, por_detras=None):
    """
    Llama esto al principio de app_prueba.py, antes de dibujar las pestañas.
    `hoja_pagos` es la worksheet de gspread de la hoja "Pagos".
    `al_aprobar(matricula, concepto, monto, neto, payment_id)` se llama UNA sola vez
    por pago, en el momento en que queda Aprobado (para activar el paquete, etc.).

    Además, después de revisar el regreso, corre la conciliación automática
    (máximo una vez cada CONCILIAR_CADA_SEG segundos). Con `por_detras(funcion, *args)` la conciliación
    corre aparte y la alumna no la espera; el pago con el que ella regresa sí se confirma en ese momento.
    """
    try:
        _procesar_regreso_url(hoja_pagos, al_aprobar)
    finally:
        conciliar_si_toca(hoja_pagos, al_aprobar, por_detras)


def _procesar_regreso_url(hoja_pagos, al_aprobar=None):
    qp = st.query_params
    payment_id = qp.get("payment_id") or qp.get("collection_id")
    if not payment_id or payment_id == "null":
        return

    try:
        pago = consultar_pago(payment_id)
    except Exception:
        log.exception("No se pudo verificar el pago %s", payment_id)
        st.error("No pudimos verificar tu pago en este momento. Si ya pagaste, tu paquete se activará solo en unos minutos.")
        st.query_params.clear()
        return

    estado = pago.get("status", "")
    matricula, concepto, monto, neto = _datos_de(pago)

    if estado in ("approved", "pending", "in_process"):
        fila = _fila_de_pago(pago, _ahora_txt())
        fila[6] = str(payment_id)
        try:
            recien_aprobado = _registrar(hoja_pagos, fila)
        except Exception:
            log.exception("No se pudo anotar el pago %s", payment_id)
            st.error("Tu pago se hizo, pero no pudimos anotarlo. "
                     f"Avisa al estudio con tu número de pago: {payment_id}")
            st.query_params.clear()
            return
        if estado == "approved":
            st.success(f"¡Pago aprobado! {concepto} por ${monto:,.2f} MXN. Gracias 💜")
            if recien_aprobado:
                _avisar(al_aprobar, matricula, concepto, monto, neto, payment_id)
                st.balloons()
        else:
            st.info("Tu pago quedó pendiente (por ejemplo, OXXO o SPEI). "
                    "Tu paquete se activará solo cuando Mercado Pago lo confirme.")
    else:
        st.error(f"El pago no se completó ({ESTADOS.get(estado, estado)}). Puedes intentarlo de nuevo.")

    st.query_params.clear()


def _fila_de(hoja, payment_id: str):
    """Número de fila (1 = encabezados) donde está ese payment_id, o None."""
    ids = hoja.col_values(7)  # columna G = PaymentID
    return ids.index(payment_id) + 1 if payment_id in ids else None


def _registrar(hoja, fila: list) -> bool:
    """
    Anota el pago sin duplicarlo. Regresa True solo si en ESTA llamada el pago
    quedó Aprobado (fila nueva aprobada, o una que estaba Pendiente y ya se aprobó).
    """
    payment_id, nuevo = fila[6], fila[7]
    with _ANOTAR:
        i = _fila_de(hoja, payment_id)
        if i is None:
            hoja.append_row(fila, value_input_option="USER_ENTERED")
            return nuevo == "Aprobado"
        anterior = hoja.cell(i, 8).value
        if nuevo == "Aprobado" and anterior != "Aprobado":
            hoja.update_cell(i, 8, nuevo)
            if fila[4] != "":
                hoja.update_cell(i, 5, fila[4])
            return True
        return False


def _avisar(al_aprobar, matricula, concepto, monto, neto, payment_id, mostrar=True) -> bool:
    """Llama al callback de la app; si falla, avisa en pantalla (si mostrar=True) en vez de tronar."""
    if not al_aprobar:
        return True
    try:
        al_aprobar(matricula, concepto, monto, neto, str(payment_id))
        return True
    except Exception:
        log.exception("No se pudo activar el paquete del pago %s", payment_id)
        if mostrar:
            st.warning(f"El pago {payment_id} quedó registrado, pero no se pudo activar el paquete "
                       f"automáticamente. Hay que activarlo a mano en Alumnas → Registrar pago.")
        return False


# ----------------------------------------------------------------------------
# 4) Conciliación automática (reemplaza al webhook)
# ----------------------------------------------------------------------------
def conciliar(hoja_pagos, al_aprobar=None, dias: int = CONCILIAR_DIAS, mostrar=False) -> int:
    """
    Busca en Mercado Pago los pagos recientes de la app (los que traen la referencia
    "matricula|concepto|xxxx") y anota los que falten o hayan cambiado a Aprobado.
    Regresa cuántos pagos se anotaron o actualizaron.
    """
    resultados = buscar_pagos_recientes(dias)
    filas = hoja_pagos.get_all_values()
    en_hoja = {f[6]: f[7] for f in filas[1:] if len(f) >= 8}

    cambios = 0
    # Del más viejo al más nuevo, para que la hoja quede en orden
    for pago in reversed(resultados):
        referencia = pago.get("external_reference") or ""
        if referencia.count("|") < 2:
            continue  # no es un pago creado por esta app
        estado = pago.get("status", "")
        if estado not in ("approved", "pending", "in_process"):
            continue
        pid = str(pago.get("id", ""))
        nuevo = ESTADOS.get(estado, estado)
        anterior = en_hoja.get(pid)
        if anterior == "Aprobado" or anterior == nuevo:
            continue

        fila = _fila_de_pago(pago, _fecha_pago_txt(pago))
        try:
            recien_aprobado = _registrar(hoja_pagos, fila)
        except Exception:
            log.exception("No se pudo anotar el pago %s", pid)
            if mostrar:
                st.warning(f"No pude anotar el pago {pid}. Intenta de nuevo en unos minutos.")
            continue
        en_hoja[pid] = nuevo
        cambios += 1
        if recien_aprobado:
            matricula, concepto, monto, neto = _datos_de(pago)
            _avisar(al_aprobar, matricula, concepto, monto, neto, pid, mostrar=mostrar)
    return cambios


def conciliar_si_toca(hoja_pagos, al_aprobar=None, por_detras=None):
    """Corre la conciliación en silencio si ya pasó el tiempo mínimo desde la última vez."""
    ahora = time.time()
    if ahora - _ULTIMA_CONCILIACION["t"] < CONCILIAR_CADA_SEG:
        return
    _ULTIMA_CONCILIACION["t"] = ahora
    if por_detras:
        try:
            _headers()  # se lee aquí para que falte lo que falte se note en la página y no en la tarea de atrás
        except Exception:
            return
        por_detras(conciliar, hoja_pagos, al_aprobar)
        return
    try:
        conciliar(hoja_pagos, al_aprobar, mostrar=False)
    except Exception:
        log.exception("Falló la conciliación")  # nunca romper la app de la alumna por esto; se reintenta en la siguiente vuelta


# ----------------------------------------------------------------------------
# 5) Actualizar pagos pendientes (botón para la dueña)
# ----------------------------------------------------------------------------
def actualizar_pendientes(hoja_pagos, al_aprobar=None) -> int:
    """Revisa los pagos 'Pendiente' / 'En revisión' y actualiza su estado. Regresa cuántos cambiaron."""
    filas = hoja_pagos.get_all_values()
    cambios = 0
    for i, fila in enumerate(filas[1:], start=2):
        if len(fila) < 8 or fila[7] not in ("Pendiente", "En revisión"):
            continue
        try:
            pago = consultar_pago(fila[6])
        except Exception:
            continue
        nuevo = ESTADOS.get(pago.get("status", ""), pago.get("status", ""))
        if nuevo != fila[7]:
            hoja_pagos.update_cell(i, 8, nuevo)
            neto = (pago.get("transaction_details") or {}).get("net_received_amount", "")
            if neto != "":
                hoja_pagos.update_cell(i, 5, neto)
            if nuevo == "Aprobado":
                _avisar(al_aprobar, fila[1], fila[2], fila[3], neto, fila[6])
            cambios += 1
    return cambios


# ----------------------------------------------------------------------------
# 6) Interfaz: sección "Pagar" para la vista de alumna
# ----------------------------------------------------------------------------
def seccion_pagar(matricula: str, nombre: str = "", correo: str = "", conceptos: dict | None = None,
                  crear_pase=None):
    """
    Dibuja la sección de pago. `conceptos` es un dict {"Mensualidad": 800, ...}.
    Si no se pasa, se usa [mercadopago.conceptos] de secrets.toml.
    `crear_pase(matricula)` regresa el pase con el que la alumna vuelve a entrar después de pagar.
    """
    if conceptos is None:
        conceptos = dict(_cfg().get("conceptos", {"Mensualidad": 800}))

    st.subheader("Pagar en línea")
    concepto = st.selectbox("¿Qué vas a pagar?", list(conceptos.keys()), key="mp_concepto")
    monto = float(conceptos[concepto])
    st.markdown(f"**Total: ${monto:,.2f} MXN**")
    st.caption("Puedes pagar con tarjeta, OXXO, SPEI o saldo de Mercado Pago.")

    clave = f"mp_link_{matricula}_{concepto}"
    if st.button("Generar pago", key="mp_generar", width="stretch"):
        try:
            url, _ = crear_link_pago(concepto, monto, matricula, nombre, correo,
                                     pase=crear_pase(matricula) if crear_pase else "")
            st.session_state[clave] = url
        except Exception:
            log.exception("No se pudo crear el pago")
            st.error("No se pudo crear el pago. Intenta de nuevo en unos minutos o avísale al estudio.")

    if st.session_state.get(clave):
        st.link_button("Ir a pagar con Mercado Pago", st.session_state[clave],
                       type="primary", width="stretch")


# ----------------------------------------------------------------------------
# 7) Interfaz: tabla de pagos para la vista de dueña
# ----------------------------------------------------------------------------
def seccion_pagos_duena(hoja_pagos, al_aprobar=None):
    import pandas as pd

    st.subheader("Pagos en línea")
    if st.button("Buscar pagos nuevos en Mercado Pago", key="mp_actualizar"):
        try:
            n = conciliar(hoja_pagos, al_aprobar, mostrar=True)
            n += actualizar_pendientes(hoja_pagos, al_aprobar)
            _ULTIMA_CONCILIACION["t"] = time.time()
            st.success(f"{n} pago(s) anotado(s) o actualizado(s).")
        except Exception:
            log.exception("No se pudo revisar Mercado Pago")
            st.error("No pude revisar Mercado Pago. Intenta de nuevo en unos minutos.")

    filas = hoja_pagos.get_all_records()
    if not filas:
        st.info("Todavía no hay pagos en línea.")
        return
    df = pd.DataFrame(filas)
    aprobados = df[df["Estado"] == "Aprobado"]
    c1, c2 = st.columns(2)
    c1.metric("Cobrado", f"${pd.to_numeric(aprobados['Monto'], errors='coerce').sum():,.2f}")
    c2.metric("Te llega (neto)", f"${pd.to_numeric(aprobados['Neto'], errors='coerce').sum():,.2f}")
    st.dataframe(df.iloc[::-1], width="stretch", hide_index=True)
