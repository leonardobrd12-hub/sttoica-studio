"""
Lectura y escritura del Google Sheet de Sttoica, pensada para que la app no se detenga a esperar a Google.

- Todas las hojas se leen juntas en UNA llamada y se quedan en memoria, compartidas entre todas las sesiones.
- Al guardar se espera la confirmación de Google y el cambio se anota también en la memoria: ya no hay que releer.
- Pasados FRESCO segundos se vuelve a leer, pero por detrás: nadie espera.
- Antes de reservar, cancelar o tocar paquetes y pagos, la app llama a vivo() para leer directo de Google.

Todo lo que habla con el Sheet pasa por una sola fila (_cola), una cosa a la vez y en orden.
Aquí no hay Streamlit.
"""
import logging
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

VERSION = 1    # app_prueba.py revisa este número para no quedarse con una versión vieja en memoria
FRESCO = 60    # segundos: después de esto se actualiza por detrás
MAXIMO = 900   # segundos: más viejo que esto (la app estuvo sin uso), sí se espera a leerlo de nuevo

log = logging.getLogger("sttoica.datos")

# Lo que mueve clases, lugares o dinero se hace de una cosa a la vez. Nunca se toma dentro de la fila.
CANDADO = threading.RLock()

_cola = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sheet")
_aparte = ThreadPoolExecutor(max_workers=1, thread_name_prefix="aparte")
_interno = threading.RLock()
_conf = {}
_tablas = {}    # {clave: {"valores", "filas", "version", "hora", "sucia"}}
_hojas = {}     # {clave: worksheet}
_memo = OrderedDict()
_estado = {"libro": None, "refrescando": False, "contador": 0}


def configurar(credenciales, libro: str, hojas: dict, preparar=None):
    """
    credenciales: función que regresa las de Google.
    hojas: {clave: {"titulo": "Alumnas" o None si es la primera pestaña, "columnas": [...]}}. Las que tienen columnas
    se crean solas si no existen, y se les agregan los encabezados que falten.
    preparar({clave: worksheet}, {título: worksheet}): se ejecuta una vez al abrir; regresa las claves que cambió.
    """
    _conf.update(credenciales=credenciales, libro=libro, hojas=hojas, preparar=preparar)


def _en_fila(funcion, *args):
    """Ejecuta en la fila y espera el resultado."""
    if threading.current_thread().name.startswith("sheet"):
        return funcion(*args)
    return _cola.submit(funcion, *args).result()


def _reintentar(funcion, *args, **kwargs):
    """Repite si Google está saturado (429) o falla de su lado. Solo para lecturas: repetir un guardado podría duplicarlo."""
    for i in range(4):
        try:
            return funcion(*args, **kwargs)
        except Exception as e:
            codigo = getattr(getattr(e, "response", None), "status_code", None)
            if codigo not in (429, 500, 502, 503) or i == 3:
                raise
            time.sleep(2 ** i)


def _guardar(funcion, *args, **kwargs):
    """Un guardado solo se repite con 429: ahí Google avisa que NO lo hizo."""
    for i in range(4):
        try:
            return funcion(*args, **kwargs)
        except Exception as e:
            if getattr(getattr(e, "response", None), "status_code", None) != 429 or i == 3:
                raise
            time.sleep(2 ** i)


# ---------------------------------------------------------------- Conexión (solo dentro de la fila)
def _abrir():
    if _estado["libro"] is not None:
        return
    import gspread

    cliente = gspread.authorize(_conf["credenciales"]())
    try:
        cliente.set_timeout(30)
    except AttributeError:
        pass
    libro = _reintentar(cliente.open, _conf["libro"])
    pestanas = _reintentar(libro.worksheets)
    por_titulo = {w.title: w for w in pestanas}
    listas = {}
    for clave, h in _conf["hojas"].items():
        if h.get("titulo") is None:
            listas[clave] = pestanas[0]
        elif h["titulo"] in por_titulo:
            listas[clave] = por_titulo[h["titulo"]]
        else:
            ws = _guardar(libro.add_worksheet, title=h["titulo"], rows=300, cols=len(h["columnas"]) + 2)
            _guardar(ws.append_row, h["columnas"])
            listas[clave] = ws
    _hojas.clear()
    _hojas.update(listas)
    _estado["libro"] = libro
    try:
        _leer_de_google(list(_hojas))
        cambiaron = {c for c, h in _conf["hojas"].items() if h.get("columnas") and _completar_encabezados(c, h["columnas"])}
        if _conf["preparar"]:
            cambiaron |= set(_conf["preparar"](dict(_hojas), por_titulo) or [])
        if cambiaron:
            _leer_de_google(list(cambiaron))
    except Exception:
        _estado["libro"] = None  # la próxima vez se intenta completo otra vez
        raise


def _completar_encabezados(clave: str, columnas: list) -> bool:
    encabezados = list(_tablas[clave]["valores"][0]) if _tablas[clave]["valores"] else []
    faltan = [c for c in columnas if c not in encabezados]
    if not faltan:
        return False
    nuevo, ws = encabezados + faltan, _hojas[clave]
    if ws.col_count < len(nuevo):
        _guardar(ws.resize, cols=len(nuevo))
    _guardar(ws.update, values=[nuevo], range_name="A1")
    return True


# ---------------------------------------------------------------- Tablas en memoria
def _celda(v) -> str:
    """Como lo regresaría Google al leerlo."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _parejo(valores: list) -> list:
    """Sin celdas vacías al final de cada renglón, para poder comparar dos lecturas."""
    salida = []
    for f in valores:
        f = [_celda(v) for v in f]
        while f and f[-1] == "":
            f.pop()
        salida.append(f)
    while salida and not salida[-1]:
        salida.pop()
    return salida


def _poner(clave: str, valores: list, leida: bool):
    valores = _parejo(valores)
    with _interno:
        t = _tablas.get(clave)
        if t is None or t["valores"] != valores:
            _estado["contador"] += 1
            ancho = max((len(f) for f in valores), default=0)
            t = {"valores": valores, "filas": [f + [""] * (ancho - len(f)) for f in valores],
                 "version": _estado["contador"], "hora": t["hora"] if t else 0.0, "sucia": t["sucia"] if t else False}
        else:
            t = dict(t)
        if leida:
            t["hora"], t["sucia"] = time.time(), False
        _tablas[clave] = t


def _leer_de_google(claves: list):
    rangos = ["'" + _hojas[c].title.replace("'", "''") + "'" for c in claves]
    respuesta = _reintentar(_estado["libro"].values_batch_get, rangos)["valueRanges"]
    for c, r in zip(claves, respuesta):
        _poner(c, r.get("values", []), leida=True)


def _cargar(claves=None):
    if _estado["libro"] is None:
        _abrir()  # ya deja todo leído
        return
    try:
        _leer_de_google(list(claves or _hojas))
    except Exception as e:
        # Si borraron o cambiaron de nombre una pestaña, se vuelve a abrir el archivo
        if getattr(getattr(e, "response", None), "status_code", None) != 400:
            raise
        _estado["libro"] = None
        _abrir()


def _por_detras():
    with _interno:
        if _estado["refrescando"]:
            return
        _estado["refrescando"] = True

    def tarea():
        try:
            _cargar()
        except Exception:
            log.warning("No se pudo actualizar por detrás; se sigue con lo que había", exc_info=True)
        finally:
            _estado["refrescando"] = False
    _cola.submit(tarea)


def precargar():
    """Empieza a leer todo sin esperar (por ejemplo, mientras escriben su matrícula y PIN)."""
    if not _tablas or min(t["hora"] for t in _tablas.values()) < time.time() - FRESCO:
        _por_detras()


def _al_dia(clave: str) -> dict:
    t = _tablas.get(clave)
    edad = time.time() - t["hora"] if t else None
    if t is None or t["sucia"] or edad > MAXIMO:
        def traer():
            actual = _tablas.get(clave)  # quizá ya la trajo otra sesión mientras esta esperaba su turno
            if actual is None or actual["sucia"] or time.time() - actual["hora"] > MAXIMO:
                _cargar([clave] if actual and actual["sucia"] else None)
        _en_fila(traer)
        return _tablas[clave]
    if edad > FRESCO:
        _por_detras()
    return t


def leer(clave: str) -> list:
    """Todos los renglones de la hoja como texto, parejos. No modificar la lista que regresa."""
    return _al_dia(clave)["filas"]


def version(clave: str) -> int:
    """Cambia cada vez que cambia la hoja."""
    return _al_dia(clave)["version"]


def vivo(*claves):
    """Vuelve a leer esas hojas directo de Google y espera, en una sola llamada. Se usa justo antes de guardar algo delicado."""
    _en_fila(_cargar, list(claves))


def edad(clave: str) -> float:
    """Segundos desde la última lectura de Google (infinito si no se ha leído o ya no sirve)."""
    t = _tablas.get(clave)
    return float("inf") if t is None or t["sucia"] else time.time() - t["hora"]


def invalidar(clave: str):
    """La próxima lectura de esa hoja viene fresca de Google."""
    with _interno:
        if clave in _tablas:
            _tablas[clave] = {**_tablas[clave], "sucia": True}


def recordar(clave: tuple, calcular):
    """Guarda en memoria un resultado. La clave debe incluir version() de las hojas que usa."""
    with _interno:
        if clave in _memo:
            _memo.move_to_end(clave)
            return _memo[clave]
    valor = calcular()
    with _interno:
        _memo[clave] = valor
        while len(_memo) > 2000:
            _memo.popitem(last=False)
    return valor


# ---------------------------------------------------------------- Guardar (siempre espera a Google)
def agregar_filas(clave: str, filas: list):
    """filas: renglones completos, en el orden de los encabezados."""
    def tarea():
        if _estado["libro"] is None:
            _abrir()
        try:
            r = _guardar(_hojas[clave].append_rows, filas, value_input_option="RAW")
        except Exception:
            invalidar(clave)  # no se sabe si alcanzó a guardarse: que se lea otra vez
            raise
        # Google dice en qué renglón cayó. Si no es el que se esperaba, la memoria ya no sirve
        m = re.search(r"!\$?([A-Z]+)\$?(\d+)", str(((r or {}).get("updates") or {}).get("updatedRange", "")))
        valores = _tablas[clave]["valores"]
        if m and m.group(1) == "A" and int(m.group(2)) == len(valores) + 1:
            _poner(clave, valores + [list(f) for f in filas], leida=False)
        else:
            invalidar(clave)
    _en_fila(tarea)


def actualizar(clave: str, cambios: dict, encabezado: int = 0):
    """cambios: {número de renglón del Sheet: {columna: valor}}. Todo en una sola llamada."""
    if not cambios:
        return

    def tarea():
        from gspread.utils import rowcol_to_a1

        if _estado["libro"] is None:
            _abrir()
        valores = _tablas[clave]["valores"]
        enc = valores[encabezado]
        lote = [{"range": rowcol_to_a1(fila, enc.index(c) + 1), "values": [[v]]}
                for fila, vals in cambios.items() for c, v in vals.items()]
        try:
            _guardar(_hojas[clave].batch_update, lote, value_input_option="RAW")
        except Exception:
            invalidar(clave)
            raise
        nuevos = [list(f) for f in valores]
        for fila, vals in cambios.items():
            while len(nuevos) < fila:
                nuevos.append([])
            renglon = nuevos[fila - 1]
            renglon += [""] * (len(enc) - len(renglon))
            for c, v in vals.items():
                renglon[enc.index(c)] = _celda(v)
        _poner(clave, nuevos, leida=False)
    _en_fila(tarea)


class HojaDirecta:
    """
    La pestaña de gspread para quien escribe directo en ella (pagos.py). Cada llamada pasa por la fila y,
    si pudo cambiar algo, la memoria se vuelve a leer. get_all_records() sale de la memoria.
    """
    _LECTURAS = ("col_values", "row_values", "get_all_values", "cell", "acell", "find")

    def __init__(self, clave: str):
        self._clave = clave

    def get_all_records(self):
        filas = leer(self._clave)
        return [dict(zip(filas[0], f)) for f in filas[1:]] if filas else []

    def __getattr__(self, metodo):
        if metodo.startswith("_"):
            raise AttributeError(metodo)

        def llamar(*args, **kwargs):
            def tarea():
                if _estado["libro"] is None:
                    _abrir()
                funcion = getattr(_hojas[self._clave], metodo)
                if metodo in self._LECTURAS:
                    return _reintentar(funcion, *args, **kwargs)
                try:
                    return _guardar(funcion, *args, **kwargs)
                finally:
                    invalidar(self._clave)
            return _en_fila(tarea)
        return llamar


def por_detras(funcion, *args):
    """Ejecuta algo aparte, sin esperar (la conciliación con Mercado Pago). Si falla, queda en los logs."""
    def tarea():
        try:
            funcion(*args)
        except Exception:
            log.exception("Falló una tarea por detrás")
    return _aparte.submit(tarea)
