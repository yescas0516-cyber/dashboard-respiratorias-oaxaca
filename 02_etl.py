"""
Paso 2 del ETL: limpieza y estandarización de los datos de Oaxaca.

Entrada : data/raw/COVID19MEXICO.csv  (o el único .csv que haya en data/raw/)
Salida  : data/clean/oaxaca_limpio.csv  y  data/clean/oaxaca.db (tabla "casos")

Uso:  python 02_etl.py
"""
import sqlite3
from pathlib import Path

import pandas as pd

RAW_DIR = Path("data/raw")
CLEAN_DIR = Path("data/clean")
CATALOGO_MUNICIPIOS = Path("data/catalogos/municipios_oaxaca.csv")  # opcional

ENTIDAD_OAXACA = 20

# ---------------------------------------------------------------------------
# Catálogos de códigos -> etiquetas.
# Verifícalos contra el Diccionario de Datos de la DGE antes de la demo.
# ---------------------------------------------------------------------------
SEXO = {1: "Mujer", 2: "Hombre", 99: "No especificado"}
TIPO_PACIENTE = {1: "Ambulatorio", 2: "Hospitalizado", 99: "No especificado"}
SI_NO = {1: "Sí", 2: "No", 97: "No aplica", 98: "Se ignora", 99: "No especificado"}
# Institución que notifica (catálogo SECTOR). VERIFICAR contra el diccionario de la DGE.
SECTOR = {
    1: "Cruz Roja", 2: "DIF", 3: "Estatal", 4: "IMSS", 5: "IMSS-Bienestar",
    6: "ISSSTE", 7: "Municipal", 8: "Pemex", 9: "Privada", 10: "Sedena",
    11: "Semar", 12: "SSA", 13: "Universitario", 99: "No especificado",
}

COLS_SI_NO = [
    "intubado", "neumonia", "uci", "embarazo", "indigena", "habla_lengua_indig",
    "diabetes", "epoc", "asma", "inmusupr", "hipertension", "otra_com",
    "cardiovascular", "obesidad", "renal_cronica", "tabaquismo",
]
COLS_FECHA = ["fecha_actualizacion", "fecha_sintomas", "fecha_ingreso", "fecha_def"]
COMORBILIDADES = [
    "diabetes", "epoc", "asma", "inmusupr", "hipertension", "otra_com",
    "cardiovascular", "obesidad", "renal_cronica", "tabaquismo",
]

# Códigos de clasificación final que cuentan como "confirmado".
# !! VERIFICAR en el diccionario de la DGE. El script imprime los valores
# !! que existen en los datos para que puedas decidirlo.
CLASIF_COVID_CONFIRMADO = [1, 2, 3]
# Con sus datos reales aparecen los códigos 3, 4, 5, 6 y 7 en ambas columnas.
# Hipótesis a VERIFICAR en el diccionario de la DGE:
#   3 = confirmado, 4 = inválido, 5 = no realizado, 6 = sospechoso, 7 = negativo
CLASIF_FLU_CONFIRMADO = [3]
CLASIF_NEGATIVO = [7]

GRUPOS_EDAD_BINS = [0, 5, 15, 30, 45, 60, 200]
GRUPOS_EDAD_LABELS = ["0-4", "5-14", "15-29", "30-44", "45-59", "60+"]


def encontrar_csv() -> Path:
    preferido = RAW_DIR / "COVID19MEXICO.csv"
    if preferido.exists():
        return preferido
    csvs = list(RAW_DIR.glob("*.csv"))
    if len(csvs) != 1:
        raise SystemExit(f"Esperaba un .csv en {RAW_DIR}, encontré {len(csvs)}.")
    return csvs[0]


def etiquetar(df: pd.DataFrame, col: str, mapa: dict) -> None:
    """Agrega la columna <col>_txt con la etiqueta del código."""
    if col in df.columns:
        df[col + "_txt"] = df[col].map(mapa).fillna("Otro / sin catálogo")


def main():
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    ruta = encontrar_csv()
    print("Leyendo", ruta)

    # --- EXTRACCIÓN ---------------------------------------------------------
    df = pd.read_csv(ruta, dtype={"ID_REGISTRO": str}, low_memory=False)
    df.columns = df.columns.str.lower()
    print(f"Filas nacionales: {len(df):,} | Columnas: {df.shape[1]}")

    # Renombrar a nombres cortos y consistentes (solo si existen)
    df = df.rename(columns={
        "clasificacion_final_covid": "clasificacion_covid",
        "clasificacion_final_flu": "clasificacion_flu",
        "resultado_pcr": "resultado_lab",
    })

    # --- TRANSFORMACIÓN -----------------------------------------------------
    # 1. Filtrar por entidad de residencia = Oaxaca (usa TODOS los registros)
    df = df[df["entidad_res"] == ENTIDAD_OAXACA].copy()
    print(f"Registros de Oaxaca: {len(df):,}")

    # 2. Fechas: 9999-99-99 significa "sin dato"
    for c in [c for c in COLS_FECHA if c in df.columns]:
        df[c] = df[c].replace("9999-99-99", pd.NA)
        df[c] = pd.to_datetime(df[c], format="%Y-%m-%d", errors="coerce")

    # 3. Etiquetas legibles para los códigos
    etiquetar(df, "sexo", SEXO)
    etiquetar(df, "tipo_paciente", TIPO_PACIENTE)
    etiquetar(df, "sector", SECTOR)
    for c in COLS_SI_NO:
        etiquetar(df, c, SI_NO)

    # 4. Variables derivadas
    df["edad"] = pd.to_numeric(df["edad"], errors="coerce")
    df["grupo_edad"] = pd.cut(
        df["edad"], bins=GRUPOS_EDAD_BINS, labels=GRUPOS_EDAD_LABELS, right=False
    )
    df["hospitalizado"] = (df["tipo_paciente"] == 2).astype(int)
    df["defuncion"] = df["fecha_def"].notna().astype(int)

    if "clasificacion_covid" in df.columns:
        df["confirmado_covid"] = df["clasificacion_covid"].isin(CLASIF_COVID_CONFIRMADO).astype(int)
    if CLASIF_FLU_CONFIRMADO and "clasificacion_flu" in df.columns:
        df["confirmado_flu"] = df["clasificacion_flu"].isin(CLASIF_FLU_CONFIRMADO).astype(int)
    else:
        print("AVISO: CLASIF_FLU_CONFIRMADO está vacío; no se creó 'confirmado_flu'.")

    # Confirmado por cualquiera de los virus para los que hay códigos definidos
    df["confirmado"] = 0
    for c in ["confirmado_covid", "confirmado_flu"]:
        if c in df.columns:
            df["confirmado"] = (df["confirmado"] | df[c]).astype(int)

    # Casos con resultado definitivo (confirmado, o negativo a los virus evaluados).
    # Es la base correcta para la positividad: los sospechosos aún no tienen resultado.
    if "clasificacion_covid" in df.columns:
        neg = df["clasificacion_covid"].isin(CLASIF_NEGATIVO)
        if CLASIF_FLU_CONFIRMADO and "clasificacion_flu" in df.columns:
            neg = neg & df["clasificacion_flu"].isin(CLASIF_NEGATIVO)
        df["con_resultado"] = ((df["confirmado"] == 1) | neg).astype(int)

    # Días entre inicio de síntomas e ingreso (negativos = error de captura -> nulo)
    dias = (df["fecha_ingreso"] - df["fecha_sintomas"]).dt.days
    df["dias_a_ingreso"] = dias.where(dias >= 0)

    n_comorb = sum(1 for c in COMORBILIDADES if c in df.columns)
    if n_comorb:
        df["num_comorbilidades"] = sum(
            (df[c] == 1).astype(int) for c in COMORBILIDADES if c in df.columns
        )

    # Semana: fecha del domingo que inicia la semana epidemiológica
    # (se usa la fecha de inicio de síntomas)
    if "fecha_sintomas" in df.columns:
        offset = (df["fecha_sintomas"].dt.dayofweek + 1) % 7
        df["semana_inicio"] = (df["fecha_sintomas"] - pd.to_timedelta(offset, unit="D")).dt.normalize()
        df["mes"] = df["fecha_sintomas"].dt.to_period("M").astype(str)

    # 5. Nombre del municipio (catálogo opcional con columnas: municipio_res,nombre_municipio)
    if CATALOGO_MUNICIPIOS.exists():
        cat = pd.read_csv(CATALOGO_MUNICIPIOS)
        df = df.merge(cat, on="municipio_res", how="left")
        df["nombre_municipio"] = df["nombre_municipio"].fillna(
            "Municipio " + df["municipio_res"].astype(str)
        )
    else:
        print(f"AVISO: no existe {CATALOGO_MUNICIPIOS}; se usarán claves como nombre.")
        df["nombre_municipio"] = "Municipio " + df["municipio_res"].astype(str)

    # --- PERFILADO (para documentar y verificar) ----------------------------
    print("\n== PERFIL ==")
    print("Rango fecha_sintomas:", df["fecha_sintomas"].min(), "->", df["fecha_sintomas"].max())
    print("Nulos en fecha_sintomas:", int(df["fecha_sintomas"].isna().sum()))
    print("Duplicados de id_registro:", int(df["id_registro"].duplicated().sum()))
    for c in ["clasificacion_covid", "clasificacion_flu", "tipo_paciente"]:
        if c in df.columns:
            print(f"\nValores de {c}:\n{df[c].value_counts(dropna=False).sort_index().to_string()}")

    if "clasificacion_covid" in df.columns and "clasificacion_flu" in df.columns:
        print("\nCruce clasificacion_covid (filas) x clasificacion_flu (columnas):")
        print(pd.crosstab(df["clasificacion_covid"], df["clasificacion_flu"]).to_string())
    for c in ["resultado_lab", "resultado_antigeno"]:
        if c in df.columns:
            print(f"\nValores de {c}:\n{df[c].value_counts(dropna=False).sort_index().to_string()}")
    if "con_resultado" in df.columns:
        print(f"\nCasos con resultado definitivo: {int(df['con_resultado'].sum()):,} "
              f"| confirmados: {int(df['confirmado'].sum()):,}")

    # --- CARGA --------------------------------------------------------------
    salida_csv = CLEAN_DIR / "oaxaca_limpio.csv"
    df.to_csv(salida_csv, index=False, encoding="utf-8")
    with sqlite3.connect(CLEAN_DIR / "oaxaca.db") as con:
        df.to_sql("casos", con, if_exists="replace", index=False)
    print(f"\nListo: {len(df):,} registros -> {salida_csv} y data/clean/oaxaca.db")


if __name__ == "__main__":
    main()
