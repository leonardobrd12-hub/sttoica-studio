"""
Rachas, insignias, reto del mes y tabla de Sttoica Studio.

Todo se calcula con la hoja Reservas (columna Asistencia); no guarda nada aparte.
Aquí no hay Streamlit ni Google Sheets: solo cuentas.
"""
from collections import Counter
from datetime import date, timedelta

# ---- Lo que puedes cambiar a tu gusto ----
META_RETO = 8            # clases en el mes para completar el reto
SEMANAS_POR_DESCANSO = 4  # cada cuántas semanas de racha se gana un descanso
MAX_DESCANSOS = 1        # descansos que se pueden tener guardados
HORA_TEMPRANO = 9         # cuentan como tempranas las clases que empiezan antes de las 9 AM

NIVELES = [  # (semanas mínimas, emoji, nombre)
    (0, "🤍", "Por empezar"), (1, "🌱", "Semilla"), (4, "🌿", "Raíz"),
    (8, "🌷", "Brote"), (16, "🌸", "Flor"), (26, "🪷", "Loto"),
]


def lunes(d: date) -> date:
    return d - timedelta(days=d.weekday())


def nivel(semanas: int):
    """(emoji, nombre, semanas que faltan para el siguiente nivel o None)"""
    actual, faltan = NIVELES[0], None
    for n in NIVELES:
        if semanas >= n[0]:
            actual = n
        else:
            faltan = n[0] - semanas
            break
    return actual[1], actual[2], faltan


def calcular_racha(asistidas, por_marcar, hoy: date) -> dict:
    """
    asistidas: fechas con asistencia marcada.
    por_marcar: fechas pasadas con reserva confirmada que el estudio aún no marca.
    - La semana en curso no rompe la racha.
    - Una semana con asistencia por marcar tampoco (no es culpa de la alumna).
    - Una semana sin clases gasta un descanso; sin descansos, la racha vuelve a cero.
    """
    semanas = {lunes(d) for d in asistidas if d <= hoy}
    dudosas = {lunes(d) for d in por_marcar if d <= hoy}
    racha = mejor = descansos = 0
    if semanas:
        s, actual = min(semanas), lunes(hoy)
        while s <= actual:
            if s in semanas:
                racha += 1
                mejor = max(mejor, racha)
                if racha % SEMANAS_POR_DESCANSO == 0:
                    descansos = min(MAX_DESCANSOS, descansos + 1)
            elif s == actual or s in dudosas:
                pass
            elif descansos:
                descansos -= 1
            else:
                racha = descansos = 0
            s += timedelta(days=7)
    return {"racha": racha, "mejor": mejor, "descansos": descansos,
            "esta_semana": lunes(hoy) in semanas}


def por_semana(fechas, hoy: date, n: int = 12) -> list:
    """[(lunes, cantidad)] de las últimas n semanas; la última es la actual."""
    cuenta = Counter(lunes(d) for d in fechas)
    base = lunes(hoy)
    return [(base - timedelta(days=7 * i), cuenta.get(base - timedelta(days=7 * i), 0))
            for i in range(n - 1, -1, -1)]


def clases_del_mes(fechas, hoy: date) -> int:
    return sum(1 for d in fechas if (d.year, d.month) == (hoy.year, hoy.month) and d <= hoy)


def es_temprano(hora: str) -> bool:
    h = str(hora).strip().upper()
    try:
        return h.endswith("AM") and int(h.split(":")[0]) % 12 < HORA_TEMPRANO
    except ValueError:
        return False


def insignias(asistencias, mejor_racha: int, instructoras) -> list:
    """asistencias: [(fecha, hora, instructora)]. Regresa [(emoji, nombre, avance, meta)]."""
    total = len(asistencias)
    meses = Counter((f.year, f.month) for f, _, _ in asistencias)
    temprano = sum(1 for _, h, _ in asistencias if es_temprano(h))
    distintas = len({i for _, _, i in asistencias if i in instructoras})
    lista = [
        ("✨", "Primera clase", total, 1), ("💪", "10 clases", total, 10),
        ("🏅", "25 clases", total, 25), ("💎", "50 clases", total, 50),
        ("👑", "100 clases", total, 100), ("🌿", "4 semanas seguidas", mejor_racha, 4),
        ("🌷", "12 semanas seguidas", mejor_racha, 12),
        ("🌅", "5 clases tempranas", temprano, 5),
        ("📅", f"{META_RETO} clases en un mes", max(meses.values(), default=0), META_RETO),
        ("🤝", "Con cada instructora", distintas, len(instructoras)),
    ]
    return [(e, n, min(a, m), m) for e, n, a, m in lista]


def nombre_corto(nombre: str) -> str:
    """'Regina Martínez López' -> 'Regina M.' (para no mostrar apellidos a otras alumnas)"""
    p = str(nombre).split()
    if not p:
        return "Alumna"
    return p[0] if len(p) == 1 else f"{p[0]} {p[1][0].upper()}."
