"""
pagos.py — Cobros en línea con Mercado Pago (Checkout Pro) para Sttoica Studio.

Cómo funciona:
1. La alumna elige qué va a pagar y da clic en "Pagar".
2. Se crea una "preferencia" en Mercado Pago y se le muestra un botón
   que la lleva a la página de pago de Mercado Pago (tarjeta, OXXO, SPEI...).
3. Al terminar, Mercado Pago la regresa a la app con ?payment_id=... en la URL.
4. La app consulta ese pago directo a la API de Mercado Pago (no confía en la URL)
   y, si está aprobado, lo registra UNA sola vez en la hoja "Pagos".

Solo usa `requests` (sin el SDK de Mercado Pago), así no hay que instalar nada extra.
"""

import uuid
from datetime import datetime

import requests
import streamlit as st

API = "https://api.mercadopago.com"

try:
    from zoneinfo import ZoneInfo
    _TZ = ZoneInfo("America/Monterrey")
except Exception:
    _TZ = None


def _ahora_txt() -> str:
    """Hora local del estudio (Streamlit Cloud corre en UTC)."""
    return datetime.now(_TZ).strftime("%Y-%m-%d %H:%M")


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
def crear_link_pago(concepto: str, monto: float, matricula: str, nombre: str = "", correo: str = ""):
    """Crea la preferencia de pago y regresa (url_de_pago, referencia)."""
    cfg = _cfg()
    app_url = cfg["app_url"].rstrip("/")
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
            "success": app_url,
            "pending": app_url,
            "failure": app_url,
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
# 2) Consultar un pago directo a Mercado Pago
# ----------------------------------------------------------------------------
def consultar_pago(payment_id: str) -> dict:
    r = requests.get(f"{API}/v1/payments/{payment_id}", headers=_headers(), timeout=20)
    if r.status_code >= 300:
        raise RuntimeError(f"No se pudo consultar el pago {payment_id}: {r.status_code}")
    return r.json()


ESTADOS = {
    "approved": "Aprobado",
    "pending": "Pendiente",
    "in_process": "En revisión",
    "rejected": "Rechazado",
    "cancelled": "Cancelado",
    "refunded": "Reembolsado",
}


# ----------------------------------------------------------------------------
# 3) Procesar el regreso desde Mercado Pago (llamar al inicio de la app)
# ----------------------------------------------------------------------------
def procesar_regreso(hoja_pagos, al_aprobar=None):
    """
    Llama esto al principio de app_prueba.py, antes de dibujar las pestañas.
    `hoja_pagos` es la worksheet de gspread de la hoja "Pagos".
    `al_aprobar(matricula, concepto, monto, neto, payment_id)` se llama UNA sola vez
    por pago, en el momento en que queda Aprobado (para activar el paquete, etc.).
    """
    qp = st.query_params
    payment_id = qp.get("payment_id") or qp.get("collection_id")
    if not payment_id or payment_id == "null":
        return

    try:
        pago = consultar_pago(payment_id)
    except Exception as e:
        st.error(f"No pude verificar el pago: {e}")
        st.query_params.clear()
        return

    estado = pago.get("status", "")
    referencia = pago.get("external_reference") or ""
    partes = referencia.split("|")
    matricula = partes[0] if len(partes) > 0 else ""
    concepto = partes[1] if len(partes) > 1 else pago.get("description", "")
    monto = pago.get("transaction_amount", 0)
    neto = (pago.get("transaction_details") or {}).get("net_received_amount", "")

    if estado in ("approved", "pending", "in_process"):
        fila = [
            _ahora_txt(), matricula, concepto, monto,
            neto if estado == "approved" else "",
            pago.get("payment_method_id", ""), str(payment_id), ESTADOS.get(estado, estado),
        ]
        try:
            recien_aprobado = _registrar(hoja_pagos, fila)
        except Exception as e:
            st.error(f"Tu pago se hizo, pero no pude anotarlo ({e}). "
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
                    "Tu paquete se activará cuando Mercado Pago lo confirme.")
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


def _avisar(al_aprobar, matricula, concepto, monto, neto, payment_id) -> bool:
    """Llama al callback de la app; si falla, avisa en pantalla en vez de tronar."""
    if not al_aprobar:
        return True
    try:
        al_aprobar(matricula, concepto, monto, neto, str(payment_id))
        return True
    except Exception as e:
        st.warning(f"El pago {payment_id} quedó registrado, pero no se pudo activar el paquete "
                   f"automáticamente ({e}). Hay que activarlo a mano en Alumnas → Registrar pago.")
        return False


# ----------------------------------------------------------------------------
# 4) Actualizar pagos pendientes (botón para la dueña)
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
# 5) Interfaz: sección "Pagar" para la vista de alumna
# ----------------------------------------------------------------------------
def seccion_pagar(matricula: str, nombre: str = "", correo: str = "", conceptos: dict | None = None):
    """
    Dibuja la sección de pago. `conceptos` es un dict {"Mensualidad": 800, ...}.
    Si no se pasa, se usa [mercadopago.conceptos] de secrets.toml.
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
            url, _ = crear_link_pago(concepto, monto, matricula, nombre, correo)
            st.session_state[clave] = url
        except Exception as e:
            st.error(f"No se pudo crear el pago: {e}")

    if st.session_state.get(clave):
        st.link_button("Ir a pagar con Mercado Pago", st.session_state[clave],
                       type="primary", width="stretch")


# ----------------------------------------------------------------------------
# 6) Interfaz: tabla de pagos para la vista de dueña
# ----------------------------------------------------------------------------
def seccion_pagos_duena(hoja_pagos, al_aprobar=None):
    import pandas as pd

    st.subheader("Pagos en línea")
    if st.button("Actualizar pagos pendientes", key="mp_actualizar"):
        n = actualizar_pendientes(hoja_pagos, al_aprobar)
        st.success(f"{n} pago(s) actualizado(s).")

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
