"""
Capa de datos del dashboard: carga del archivo limpio, filtros y cálculo de
KPI y series. No depende de Streamlit (se puede probar por separado).
"""
from pathlib import Path

import numpy as np
import pandas as pd

RUTA_CSV = Path("data/clean/oaxaca_limpio.csv")
RUTA_POBLACION = Path("data/catalogos/poblacion_municipios.csv")  # opcional: municipio_res,poblacion

SEMANAS_PROVISIONALES = 3  # las últimas semanas suelen estar incompletas por retraso de captura
ORDEN_GRUPOS = ["0-4", "5-14", "15-29", "30-44", "45-59", "60+"]
COLS_FECHA = ["fecha_actualizacion", "fecha_sintomas", "fecha_ingreso", "fecha_def", "semana_inicio"]

NOMBRES_COMORB = {
    "hipertension": "Hipertensión", "diabetes": "Diabetes", "obesidad": "Obesidad",
    "epoc": "EPOC", "asma": "Asma", "inmusupr": "Inmunosupresión",
    "cardiovascular": "Enfermedad cardiovascular", "renal_cronica": "Enfermedad renal crónica",
    "tabaquismo": "Tabaquismo", "otra_com": "Otra comorbilidad",
}


# --------------------------------------------------------------------------
# Carga y filtros
# --------------------------------------------------------------------------
def cargar(ruta: Path = RUTA_CSV) -> pd.DataFrame:
    cols = pd.read_csv(ruta, nrows=0).columns
    fechas = [c for c in COLS_FECHA if c in cols]
    df = pd.read_csv(ruta, parse_dates=fechas, dtype={"id_registro": str}, low_memory=False)
    df["grupo_edad"] = pd.Categorical(df["grupo_edad"], categories=ORDEN_GRUPOS, ordered=True)
    return df


def virus_disponibles(df: pd.DataFrame) -> list:
    opciones = ["Todos"]
    if "confirmado_covid" in df.columns:
        opciones.append("COVID-19")
    if "confirmado_flu" in df.columns:
        opciones.append("Influenza")
    return opciones


def filtrar(df, desde=None, hasta=None, sexo="Todos", tipo="Todos", grupos=None, virus="Todos"):
    m = pd.Series(True, index=df.index)
    if desde is not None:
        m &= df["fecha_sintomas"] >= pd.Timestamp(desde)
    if hasta is not None:
        m &= df["fecha_sintomas"] <= pd.Timestamp(hasta)
    if sexo != "Todos":
        m &= df["sexo_txt"] == sexo
    if tipo != "Todos":
        m &= df["tipo_paciente_txt"] == tipo
    if grupos:
        m &= df["grupo_edad"].isin(grupos)
    if virus == "COVID-19" and "confirmado_covid" in df.columns:
        m &= df["confirmado_covid"] == 1
    if virus == "Influenza" and "confirmado_flu" in df.columns:
        m &= df["confirmado_flu"] == 1
    return df[m]


def _pct(a, b) -> float:
    return float(100 * a / b) if b else 0.0


# --------------------------------------------------------------------------
# KPI
# --------------------------------------------------------------------------
def kpis(df: pd.DataFrame) -> dict:
    n = len(df)
    conf = int(df["confirmado"].sum())
    hosp = int(df["hospitalizado"].sum())
    defs = int(df["defuncion"].sum())
    edad = df["edad"].dropna()
    con_res = int(df["con_resultado"].sum()) if "con_resultado" in df.columns else n
    return {
        "casos": n,
        "confirmados": conf,
        "pct_confirmados": _pct(conf, n),
        "con_resultado": con_res,
        "positividad": _pct(conf, con_res),
        "hospitalizados": hosp,
        "pct_hosp": _pct(hosp, n),
        "defunciones": defs,
        "letalidad": _pct(defs, n),
        "mediana_edad": float(edad.median()) if len(edad) else float("nan"),
        "edad_q1": float(edad.quantile(0.25)) if len(edad) else float("nan"),
        "edad_q3": float(edad.quantile(0.75)) if len(edad) else float("nan"),
    }


# --------------------------------------------------------------------------
# Series temporales
# --------------------------------------------------------------------------
def serie_semanal(df: pd.DataFrame) -> pd.DataFrame:
    d = df.dropna(subset=["semana_inicio"])
    if d.empty:
        return pd.DataFrame(columns=["semana_inicio", "casos", "confirmados", "hospitalizados"])
    g = d.groupby("semana_inicio").agg(
        casos=("id_registro", "size"),
        confirmados=("confirmado", "sum"),
        hospitalizados=("hospitalizado", "sum"),
    )
    for c, nombre in (("confirmado_covid", "covid"), ("confirmado_flu", "flu")):
        if c in d.columns:
            g[nombre] = d.groupby("semana_inicio")[c].sum()
    idx = pd.date_range(g.index.min(), g.index.max(), freq="7D")
    g = g.reindex(idx, fill_value=0)
    g.index.name = "semana_inicio"
    return g.reset_index()


def semana_provisional(serie: pd.DataFrame):
    """Fecha desde la que las semanas se consideran provisionales (o None)."""
    if len(serie) > SEMANAS_PROVISIONALES:
        return serie["semana_inicio"].iloc[-SEMANAS_PROVISIONALES]
    return None


def delta_semanal(serie: pd.DataFrame):
    """% de cambio entre las dos últimas semanas consolidadas (o None)."""
    cons = serie.iloc[:-SEMANAS_PROVISIONALES] if len(serie) > SEMANAS_PROVISIONALES else serie.iloc[0:0]
    if len(cons) < 2:
        return None
    ultima, previa = cons["casos"].iloc[-1], cons["casos"].iloc[-2]
    if previa == 0:
        return None
    return float(100 * (ultima - previa) / previa)


def umbral(serie: pd.DataFrame):
    """Umbral de referencia = media + 1 desviación estándar de las semanas consolidadas."""
    cons = serie.iloc[:-SEMANAS_PROVISIONALES] if len(serie) > SEMANAS_PROVISIONALES else serie
    if len(cons) < 4:
        return None
    return float(cons["casos"].mean() + cons["casos"].std())


def mensual(df: pd.DataFrame) -> pd.DataFrame:
    d = df.dropna(subset=["mes"])
    return (
        d.groupby(["mes", "tipo_paciente_txt"]).size().unstack(fill_value=0).reset_index()
    )


# --------------------------------------------------------------------------
# Perfil de pacientes
# --------------------------------------------------------------------------
def grupo_sexo(df: pd.DataFrame) -> pd.DataFrame:
    t = pd.crosstab(df["grupo_edad"], df["sexo_txt"]).reindex(ORDEN_GRUPOS, fill_value=0)
    for s in ("Mujer", "Hombre"):
        if s not in t.columns:
            t[s] = 0
    t["Total"] = t["Mujer"] + t["Hombre"]
    return t[["Mujer", "Hombre", "Total"]]


def perfil_indigena(df: pd.DataFrame) -> dict:
    n = len(df)
    ind = int((df["indigena"] == 1).sum()) if "indigena" in df.columns else 0
    hab = int((df["habla_lengua_indig"] == 1).sum()) if "habla_lengua_indig" in df.columns else 0
    return {"n": n, "indigena": ind, "pct_indigena": _pct(ind, n), "habla": hab, "pct_habla": _pct(hab, n)}


def por_sector(df: pd.DataFrame) -> pd.DataFrame:
    if "sector_txt" not in df.columns:
        return pd.DataFrame(columns=["sector", "casos", "pct"])
    s = df["sector_txt"].value_counts().rename_axis("sector").reset_index(name="casos")
    s["pct"] = 100 * s["casos"] / s["casos"].sum()
    return s


# --------------------------------------------------------------------------
# Gravedad y comorbilidades
# --------------------------------------------------------------------------
def cascada(df: pd.DataFrame) -> pd.DataFrame:
    n = len(df)
    amb = int((df["tipo_paciente"] == 1).sum())
    hosp = int(df["hospitalizado"].sum())
    uci = int((df["uci"] == 1).sum()) if "uci" in df.columns else 0
    intub = int((df["intubado"] == 1).sum()) if "intubado" in df.columns else 0
    defs = int(df["defuncion"].sum())
    filas = [
        ("Casos notificados", n), ("Ambulatorios", amb), ("Hospitalizados", hosp),
        ("Ingresaron a UCI", uci), ("Intubados", intub), ("Defunciones", defs),
    ]
    out = pd.DataFrame(filas, columns=["etapa", "n"])
    out["pct_total"] = [_pct(v, n) for v in out["n"]]
    return out


def comorbilidades(df: pd.DataFrame, solo_hosp: bool = True):
    base = df[df["hospitalizado"] == 1] if solo_hosp else df
    filas = []
    for c, nombre in NOMBRES_COMORB.items():
        if c in base.columns:
            k = int((base[c] == 1).sum())
            filas.append((nombre, k, _pct(k, len(base))))
    out = pd.DataFrame(filas, columns=["comorbilidad", "n", "pct"]).sort_values("pct", ascending=False)
    sin = _pct(int((base["num_comorbilidades"] == 0).sum()), len(base)) if "num_comorbilidades" in base.columns else float("nan")
    return out, sin, len(base)


def demora(df: pd.DataFrame) -> dict:
    h = df[(df["hospitalizado"] == 1)].dropna(subset=["dias_a_ingreso"])
    if h.empty:
        return {"n": 0}
    d = h["dias_a_ingreso"]
    bins = [-0.5, 2.5, 5.5, 9.5, np.inf]
    labels = ["0 a 2 días", "3 a 5 días", "6 a 9 días", "10 o más"]
    cat = pd.cut(d, bins=bins, labels=labels)
    dist = cat.value_counts().reindex(labels, fill_value=0).rename_axis("rango").reset_index(name="n")
    dist["pct"] = 100 * dist["n"] / len(h)
    temprano = h[h["dias_a_ingreso"] <= 5]
    tardio = h[h["dias_a_ingreso"] > 5]
    return {
        "n": len(h),
        "media": float(d.mean()),
        "mediana": float(d.median()),
        "q1": float(d.quantile(0.25)),
        "q3": float(d.quantile(0.75)),
        "dist": dist,
        "uci_temprano": _pct(int((temprano["uci"] == 1).sum()), len(temprano)),
        "uci_tardio": _pct(int((tardio["uci"] == 1).sum()), len(tardio)),
        "n_temprano": len(temprano),
        "n_tardio": len(tardio),
    }


# --------------------------------------------------------------------------
# Territorio
# --------------------------------------------------------------------------
def top_municipios(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    t = df["nombre_municipio"].value_counts().rename_axis("municipio").reset_index(name="casos")
    t["pct"] = 100 * t["casos"] / len(df) if len(df) else 0.0
    return t.head(n)


def tabla_municipios(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby(["municipio_res", "nombre_municipio"]).agg(
        casos=("id_registro", "size"),
        hospitalizados=("hospitalizado", "sum"),
        defunciones=("defuncion", "sum"),
    ).reset_index()
    g["pct_hosp"] = 100 * g["hospitalizados"] / g["casos"]
    g["letalidad"] = 100 * g["defunciones"] / g["casos"]
    if RUTA_POBLACION.exists():
        pob = pd.read_csv(RUTA_POBLACION)
        g = g.merge(pob, on="municipio_res", how="left")
        g["tasa_100k"] = 100000 * g["casos"] / g["poblacion"]
    return g.sort_values("casos", ascending=False).reset_index(drop=True)
