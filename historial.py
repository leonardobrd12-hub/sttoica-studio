"""
Subir alumnas con su historial desde un Excel: la plantilla, la lectura y la revisión.

Aquí no se guarda nada: revisar() separa lo que se puede subir de lo que tiene dudas, y app_prueba.py lo muestra
antes de subirlo. Un dato que no está claro nunca se adivina: va a la lista de dudas con su renglón de Excel.
"""
import re
import unicodedata
from datetime import date, datetime, time
from io import BytesIO

VERSION = 1            # app_prueba.py revisa este número para no quedarse con una versión vieja en memoria
ORIGEN = "Historial"   # así quedan marcadas en la hoja Reservas: no descuentan clases ni generan sueldos

COLUMNAS = {  # {hoja: [(encabezado en el Excel, campo, ejemplo)]}
    "Alumnas": [
        ("Nombre completo", "nombre", "EJEMPLO Ana Pérez López"), ("Teléfono (10 dígitos)", "telefono", "8112345678"),
        ("Matrícula (solo si ya tiene)", "matricula", ""), ("Paquete", "paquete", "8 clases"),
        ("Clases restantes", "restantes", 5), ("Vencimiento", "vence", date(2027, 1, 20)), ("¿Pagado?", "pagado", "Sí"),
    ],
    "Asistencias": [
        ("Alumna (nombre completo o matrícula)", "quien", "EJEMPLO Ana Pérez López"), ("Fecha", "fecha", date(2026, 11, 3)),
        ("Hora (opcional)", "hora", "08:00 AM"), ("Instructora (opcional)", "instructora", "Aby"),
    ],
}
GUIA = [
    "Cómo llenar este archivo",
    "",
    "1. En la hoja Alumnas pon un renglón por alumna. El nombre y el teléfono son obligatorios.",
    "    Su PIN para entrar serán los últimos 4 dígitos de su teléfono.",
    "2. Si tiene paquete, llena las cuatro columnas: paquete, clases que le quedan, vencimiento y si ya está pagado.",
    "    Si no tiene paquete, déjalas vacías.",
    "3. En la hoja Asistencias pon un renglón por cada clase a la que vino. La hora y la instructora son opcionales.",
    "    El nombre debe ir igual que en la hoja Alumnas. Si la alumna ya está en la app, también sirve su matrícula.",
    "4. Si vino dos veces el mismo día, pon la hora en los dos renglones.",
    "5. Borra los renglones que empiezan con EJEMPLO, o déjalos: la app no los toma en cuenta.",
    "",
    "Estas asistencias cuentan para su racha y sus insignias, pero no descuentan clases ni generan sueldos.",
    "Antes de subir verás una vista previa. Puedes subir el mismo archivo otra vez: lo que ya está no se duplica.",
]


def sencillo(v) -> str:
    """Sin acentos, mayúsculas ni espacios de más, para comparar nombres."""
    t = unicodedata.normalize("NFD", str(v)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t).strip().lower()


def hacer_excel(filas: dict, paquetes=(), guia=None) -> bytes:
    """filas: {hoja: [renglones]}, en el orden de COLUMNAS."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "Instrucciones"
    ws.column_dimensions["A"].width = 112
    for i, t in enumerate(guia or GUIA, start=1):
        ws.cell(i, 1, t).font = Font(bold=i == 1, size=14 if i == 1 else 11, color="4A1525" if i == 1 else "2C2A29")
    for hoja, columnas in COLUMNAS.items():
        ws = wb.create_sheet(hoja)
        ws.append([c[0] for c in columnas])
        for f in filas[hoja]:
            ws.append(list(f))
        ws.row_dimensions[1].height = 34
        for n, (_, campo, _) in enumerate(columnas, start=1):
            letra = get_column_letter(n)
            c = ws.cell(1, n)
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="4A1525")
            c.alignment = Alignment(wrap_text=True, vertical="center")
            ws.column_dimensions[letra].width = 34 if campo in ("nombre", "quien") else 18
            formato = {"telefono": "@", "fecha": "dd/mm/yyyy", "vence": "dd/mm/yyyy", "hora": "@"}.get(campo)
            if formato:
                for fila in range(2, max(ws.max_row, 300) + 1):
                    ws.cell(fila, n).number_format = formato
            lista = {"paquete": ",".join(paquetes), "pagado": "Sí,No"}.get(campo)
            if lista:
                dv = DataValidation(type="list", formula1=f'"{lista}"', allow_blank=True)
                ws.add_data_validation(dv)
                dv.add(f"{letra}2:{letra}1000")
        ws.freeze_panes = "A2"
    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()


def plantilla(paquetes) -> bytes:
    return hacer_excel({h: [[c[2] for c in cols]] for h, cols in COLUMNAS.items()}, paquetes)


# ---------------------------------------------------------------- Lectura
def _texto(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def leer_excel(contenido: bytes) -> dict:
    """{"Alumnas": [(renglón de Excel, {campo: valor})], "Asistencias": [...], "problemas": [(hoja, renglón, motivo)]}"""
    from openpyxl import load_workbook

    libro = load_workbook(BytesIO(contenido), data_only=True, read_only=True)
    hojas = {sencillo(w.title): w for w in libro.worksheets}
    salida, problemas = {}, []
    for hoja, columnas in COLUMNAS.items():
        salida[hoja] = []
        ws = hojas.get(sencillo(hoja))
        if ws is None:
            problemas.append((hoja, "", "Falta esta hoja en el archivo."))
            continue
        renglones = ws.iter_rows(values_only=True)
        encabezados = [sencillo(_texto(v)) for v in next(renglones, ())]
        lugar = {campo: encabezados.index(sencillo(t)) for t, campo, _ in columnas if sencillo(t) in encabezados}
        faltan = [t for t, campo, _ in columnas if campo not in lugar]
        if faltan:
            problemas.append((hoja, 1, "No encontré estas columnas: " + ", ".join(faltan)))
        for n, fila in enumerate(renglones, start=2):
            r = {campo: (fila[lugar[campo]] if campo in lugar and lugar[campo] < len(fila) else None) for _, campo, _ in columnas}
            if any(_texto(v) for v in r.values()) and not _texto(r[columnas[0][1]]).upper().startswith("EJEMPLO"):
                salida[hoja].append((n, r))
    salida["problemas"] = problemas
    return salida


def _fecha(v):
    """(fecha, motivo). 03/04/2026 escrita como texto puede ser marzo o abril: no se adivina."""
    if isinstance(v, datetime):
        return v.date(), ""
    if isinstance(v, date):
        return v, ""
    t = _texto(v)
    if not t:
        return None, "Falta la fecha."
    if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", t):
        partes = [int(x) for x in t.split("-")]
    elif m := re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", t):
        d, mes, anio = (int(x) for x in m.groups())
        if d <= 12 and mes <= 12 and d != mes:
            return None, f"«{t}» puede ser día/mes o mes/día. Escríbela como {anio}-{mes:02d}-{d:02d} (año-mes-día)."
        partes = [anio, mes, d]
    else:
        return None, f"«{t}» no es una fecha clara."
    try:
        return date(*partes), ""
    except ValueError:
        return None, f"«{t}» no es una fecha clara."


def _hora(v):
    """(hora como '08:00 AM', motivo). Vacía es válida: es opcional."""
    if isinstance(v, datetime):
        v = v.time()
    if isinstance(v, time):
        h, m = v.hour, v.minute
    else:
        t = _texto(v)
        if not t:
            return "", ""
        x = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?(?::00)?\s*([ap]?)\.?\s*(m?)\.?", t, re.I)
        if not x or bool(x[3]) != bool(x[4]):
            return None, f"«{t}» no es una hora clara."
        h, m = int(x[1]), int(x[2] or 0)
        if x[3]:
            if not 1 <= h <= 12:
                return None, f"«{t}» no es una hora clara."
            h = h % 12 + (12 if x[3].lower() == "p" else 0)
        elif 1 <= h <= 12 and not x[1].startswith("0"):
            return None, f"«{t}» puede ser de la mañana o de la tarde. Agrega AM o PM."
        if h > 23 or m > 59:
            return None, f"«{t}» no es una hora clara."
    return f"{h % 12 or 12:02d}:{m:02d} {'AM' if h < 12 else 'PM'}", ""


# ---------------------------------------------------------------- Revisión
def revisar(libro: dict, alumnas: list, reservas: list, paquetes, instructoras, hoy: date) -> dict:
    """
    alumnas y reservas: lo que ya hay en la app, como listas de diccionarios.
    Regresa nuevas, existentes (que vienen en el archivo), asistencias por subir, cuántas ya estaban, dudas y avisos.
    """
    dudas = list(libro["problemas"])
    por_id = {_texto(a["ID"]).upper(): a for a in alumnas if _texto(a["ID"])}
    por_nombre, por_tel = {}, {}
    for a in por_id.values():
        por_nombre.setdefault(sencillo(a["Nombre"]), []).append(a)
        tel = re.sub(r"\D", "", _texto(a.get("Telefono", "")))[-10:]
        if tel:
            por_tel.setdefault(tel, []).append(a)
    nombres_paquete = {}
    for p in paquetes:
        nombres_paquete[sencillo(p)] = nombres_paquete[sencillo(p).split()[0]] = p

    # Un nombre que sale dos veces en el archivo puede ser la misma alumna o dos distintas: se revisan todos sus renglones
    veces = {}
    for _, r in libro["Alumnas"]:
        clave = sencillo(_texto(r["nombre"]))
        veces[clave] = veces.get(clave, 0) + 1

    nuevas, existentes, con_duda, tels = [], {}, set(), {}
    for n, r in libro["Alumnas"]:
        nombre, clave = re.sub(r"\s+", " ", _texto(r["nombre"])), sencillo(_texto(r["nombre"]))
        tel, matricula = re.sub(r"\D", "", _texto(r["telefono"])), _texto(r["matricula"]).upper()
        if len(tel) in (12, 13) and tel.startswith("52"):
            tel = tel[-10:]
        motivos = []

        def dudar(*textos):
            for t in textos:
                dudas.append(("Alumnas", n, f"{nombre or 'Sin nombre'}: {t}"))
            if clave:
                con_duda.add(clave)

        if not clave:
            dudar("falta el nombre.")
            continue
        if veces[clave] > 1:
            dudar("su nombre está repetido en el archivo. Deja un solo renglón, o distingue los nombres si son dos personas.")
            continue
        if matricula:
            a = por_id.get(matricula)
            if a is None:
                dudar(f"la matrícula {matricula} no existe en la app.")
            elif sencillo(a["Nombre"]) != clave:
                dudar(f"la matrícula {matricula} es de {a['Nombre']} en la app.")
            else:
                existentes[clave] = a
            continue
        iguales = por_nombre.get(clave, [])
        if iguales:
            suyas = [a for a in iguales if tel and re.sub(r"\D", "", _texto(a.get("Telefono", "")))[-10:] == tel]
            if len(suyas) == 1:
                existentes[clave] = suyas[0]
            else:
                dudar("ya hay una alumna con ese nombre en la app, pero no coincide el teléfono. "
                      "Si es ella, escribe su matrícula (" + ", ".join(_texto(a["ID"]) for a in iguales) + ").")
            continue
        if len(tel) != 10:
            motivos.append(f"el teléfono «{_texto(r['telefono'])}» no tiene 10 dígitos." if tel else "falta el teléfono (de ahí sale su PIN).")
        elif tel in por_tel:
            motivos.append(f"su teléfono ya es de {por_tel[tel][0]['Nombre']} en la app. Revisa si es la misma persona.")
        elif tel in tels:
            motivos.append(f"tiene el mismo teléfono que {tels[tel]} en el archivo.")

        nueva = {"Nombre": nombre, "Telefono": tel, "Estatus_Pago": "Pendiente", "Paquete": "", "Clases_Restantes": "", "Vencimiento": ""}
        paquete, restantes, pagado = _texto(r["paquete"]), _texto(r["restantes"]), sencillo(_texto(r["pagado"]))
        if paquete or restantes or _texto(r["vence"]) or pagado:
            real = nombres_paquete.get(sencillo(paquete))
            if not real:
                motivos.append(f"el paquete «{paquete}» no existe." if paquete else "trae datos de paquete, pero falta cuál es.")
            if not restantes.isdigit() or int(restantes) > 100:
                motivos.append(f"las clases restantes «{restantes}» no son claras." if restantes else "faltan las clases restantes.")
            vence, motivo = _fecha(r["vence"])
            if motivo:
                motivos.append("vencimiento: " + motivo[0].lower() + motivo[1:])
            if pagado not in ("si", "no"):
                motivos.append("falta indicar si ya está pagado (Sí o No).")
            if not motivos:
                nueva.update(Estatus_Pago="Pagado" if pagado == "si" else "Pendiente", Paquete=real,
                             Clases_Restantes=int(restantes), Vencimiento=str(vence))
        if motivos:
            dudar(*motivos)
        else:
            tels[tel] = nombre
            nuevas.append({**nueva, "clave": clave})

    # --- Asistencias
    ya = {}  # {(matrícula o nombre, fecha): [(hora, asistencia)]}
    for x in reservas:
        if x["Estatus"] == "Confirmada":
            quien = _texto(x.get("ID_Alumna", "")).upper() or sencillo(x["Alumna"])
            ya.setdefault((quien, x["Fecha"]), []).append((x["Hora"], x.get("Asistencia", "")))
    claves_nuevas = {a["clave"] for a in nuevas}
    equipo = {sencillo(i): i for i in instructoras}
    asistencias, ya_estaban, en_archivo, desconocidas = [], 0, {}, set()
    for n, r in libro["Asistencias"]:
        texto = _texto(r["quien"])
        clave = sencillo(texto)

        def dudar(motivo):
            dudas.append(("Asistencias", n, f"{texto or 'Sin nombre'}: {motivo}"))

        a = por_id.get(texto.upper()) or existentes.get(clave)
        if a is None and clave not in claves_nuevas:
            iguales = por_nombre.get(clave, [])
            if clave in con_duda:
                dudar("tiene una duda en la hoja Alumnas.")
                continue
            if len(iguales) != 1:
                dudar("hay más de una con ese nombre en la app; escribe su matrícula." if iguales
                      else "no está en la hoja Alumnas ni en la app." if clave else "falta quién es.")
                continue
            a = iguales[0]
        fecha, motivo = _fecha(r["fecha"])
        hora, motivo_hora = _hora(r["hora"])
        if motivo or motivo_hora:
            dudar(motivo or motivo_hora)
            continue
        if fecha >= hoy:
            dudar(f"{fecha:%d/%m/%Y} no es una fecha pasada. Las clases de hoy se marcan en Asistencia.")
            continue
        if fecha.year < 2015:
            dudar(f"revisa el año de {fecha:%d/%m/%Y}.")
            continue
        quien = _texto(a["ID"]).upper() if a else clave
        previas = ya.get((quien, str(fecha)), []) + (ya.get((sencillo(a["Nombre"]), str(fecha)), []) if a else [])
        # Sin hora de un lado no se puede saber si fue otra clase: se toma como la misma, para no duplicar
        misma = [x for x in previas if not hora or not x[0] or x[0] == hora]
        if any(x[1] == "No asistió" for x in misma):
            dudar(f"en la app dice que no asistió el {fecha:%d/%m/%Y}.")
            continue
        if misma:
            ya_estaban += 1
            continue
        otras = en_archivo.setdefault((quien, fecha), [])
        if any(not hora or not o or o == hora for o in otras):
            dudar(f"el {fecha:%d/%m/%Y} está repetido en el archivo. Si vino dos veces, pon la hora en los dos renglones.")
            continue
        otras.append(hora)
        instr = re.sub(r"\s+", " ", _texto(r["instructora"]))
        if instr and sencillo(instr) not in equipo:
            desconocidas.add(instr)
        asistencias.append({"matricula": _texto(a["ID"]) if a else "", "clave": clave, "nombre": a["Nombre"] if a else "",
                            "Fecha": str(fecha), "Hora": hora, "Instructor": equipo.get(sencillo(instr), instr)})

    avisos = []
    if existentes:
        avisos.append(f"{len(existentes)} ya estaban en la app: se quedan con su paquete y sus clases como están, "
                      "solo se agregan las asistencias que les falten.")
    if desconocidas:
        avisos.append("Estas instructoras no están en Equipo y se guardan tal como vienen: " + ", ".join(sorted(desconocidas)) + ".")
    return {"nuevas": nuevas, "existentes": list(existentes.values()), "asistencias": asistencias,
            "ya_estaban": ya_estaban, "dudas": dudas, "avisos": avisos}
