"""
Dashboard: Vigilancia de virus respiratorios en Oaxaca.
Fuente: datos abiertos de la DGE (Secretaría de Salud).

Uso (después de correr 01_descargar.py y 02_etl.py):
    streamlit run app.py
"""
import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import datos as dt

st.set_page_config(page_title="Vigilancia respiratoria · Oaxaca", page_icon="🫁", layout="wide",
                   initial_sidebar_state="expanded")

# --- Paleta (definida en DESIGN.md de Stitch) ------------------------------
NAVY, VERDE = "#03294a", "#7bb881"
AZUL2, AZUL3, GRIS = "#1e4976", "#3b6b9b", "#94a3b8"
ROJO, BORDE, TEXTO2 = "#ba1a1a", "#e2e8f0", "#64748b"
# Uso del color: verde = serie principal (casos); azul marino = subgrupo de interés
# (confirmados, hospitalizados); mujer = verde, hombre = azul marino.
COLOR_TIPO = {"Ambulatorio": AZUL3, "Hospitalizado": NAVY}

PAGINAS = ["Resumen general", "Tendencia y temporada", "Perfil de pacientes",
           "Gravedad y comorbilidades", "Territorio", "Datos y metodología"]

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
/* Ocultar marcas de Streamlit SIN tocar el botón que reabre la barra lateral */
#MainMenu, footer, [data-testid="stMainMenu"], [data-testid="stAppDeployButton"],
[data-testid="stDecoration"], [data-testid="stStatusWidget"], .stDeployButton {visibility: hidden; display: none;}
header[data-testid="stHeader"] {background: transparent;}
[data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapsedControl"] {
  visibility: visible !important; display: flex !important; z-index: 999999;}
[data-testid="stExpandSidebarButton"] *, [data-testid="stSidebarCollapsedControl"] * {color: #03294a !important;}
html, body, .stApp, [class*="css"] {font-family: 'Inter', sans-serif;}
.stApp {background: #f4f6f8;}
.block-container {padding-top: 1.2rem; max-width: 1400px;}
[data-testid="stSidebar"] {background: #03294a;}
[data-testid="stSidebar"] * {color: #ffffff;}
[data-testid="stSidebar"] [role="radiogroup"] {gap: .25rem;}
[data-testid="stSidebar"] [role="radiogroup"] label {padding: .55rem .8rem; border-radius: .5rem; width: 100%;}
[data-testid="stSidebar"] [role="radiogroup"] label > div:first-child {display: none;}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {background: #7bb881;}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) * {color: #03294a !important; font-weight: 600;}
[data-testid="stVerticalBlockBorderWrapper"] {background: #ffffff; border-radius: 1rem;}
.kpi {background:#fff; border:1px solid #e2e8f0; border-radius:1rem; padding:1.1rem 1.2rem; height:100%;}
.kpi-l {font-size:11px; font-weight:600; letter-spacing:.04em; text-transform:uppercase; color:#64748b;}
.kpi-v {font-size:34px; font-weight:700; color:#03294a; letter-spacing:-.03em; line-height:1.2;
        font-variant-numeric: tabular-nums;}
.kpi-d {font-size:12px; color:#64748b; margin-top:.35rem;}
.pill {display:inline-block; font-size:11px; font-weight:600; border-radius:9999px; padding:2px 10px; margin-top:.2rem;}
.pill.ok {background:#b2f2b6; color:#155125;}
.pill.alerta {background:#ffdad6; color:#93000a;}
.pill.neutro {background:#e5eeff; color:#2a486b;}
.hallazgo {font-size:19px; font-weight:600; color:#03294a; letter-spacing:-.01em; line-height:1.3;}
.sub {font-size:13px; color:#64748b; margin-bottom:.6rem;}
.titulo {font-size:26px; font-weight:700; color:#03294a; letter-spacing:-.02em;}
.pie {font-size:12px; color:#64748b; text-align:center; padding:1.2rem 0 .4rem;}
</style>
"""


# --------------------------------------------------------------------------
# Utilidades de interfaz
# --------------------------------------------------------------------------
def num(x, dec=0, suf=""):
    return "—" if x is None or pd.isna(x) else f"{x:,.{dec}f}{suf}"


def mostrar(fig):
    cfg = {"displayModeBar": False}
    try:
        st.plotly_chart(fig, width="stretch", config=cfg)
    except TypeError:
        st.plotly_chart(fig, use_container_width=True, config=cfg)


def tabla(df):
    try:
        st.dataframe(df, hide_index=True, width="stretch")
    except TypeError:
        st.dataframe(df, hide_index=True, use_container_width=True)


def base(fig, alto=340, leyenda=True):
    fig.update_layout(
        height=alto, margin=dict(l=8, r=8, t=8, b=8), paper_bgcolor="white", plot_bgcolor="white",
        font=dict(family="Inter, Arial, sans-serif", size=12, color=NAVY), showlegend=leyenda,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
    )
    fig.update_xaxes(gridcolor=BORDE, zeroline=False, linecolor=BORDE)
    fig.update_yaxes(gridcolor=BORDE, zeroline=False, linecolor=BORDE)
    return fig


def barra_h(etiquetas, valores, textos, color=NAVY):
    fig = go.Figure(go.Bar(
        y=list(etiquetas), x=list(valores), orientation="h", marker_color=color,
        text=list(textos), textposition="outside", cliponaxis=False,
        hovertemplate="%{y}: %{x:,.0f}<extra></extra>",
    ))
    base(fig, max(220, 34 * len(etiquetas) + 40), leyenda=False)
    fig.update_layout(margin=dict(l=8, r=90, t=8, b=8))
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(showgrid=False, visible=False)
    return fig


def encabezado(hallazgo, subtitulo=""):
    st.markdown(f"<div class='hallazgo'>{hallazgo}</div><div class='sub'>{subtitulo}</div>",
                unsafe_allow_html=True)


def tarjeta(etiqueta, valor, detalle="", pill=None, tono="neutro"):
    p = f"<div><span class='pill {tono}'>{pill}</span></div>" if pill else ""
    return (f"<div class='kpi'><div class='kpi-l'>{etiqueta}</div><div class='kpi-v'>{valor}</div>"
            f"{p}<div class='kpi-d'>{detalle}</div></div>")


def fila_tarjetas(items):
    cols = st.columns(len(items))
    for col, it in zip(cols, items):
        col.markdown(tarjeta(*it[:3], **(it[3] if len(it) > 3 else {})), unsafe_allow_html=True)


# --------------------------------------------------------------------------
# Vistas
# --------------------------------------------------------------------------
def pagina_resumen(df, df_all):
    k, s = dt.kpis(df), dt.serie_semanal(df)
    delta = dt.delta_semanal(s)
    if delta is None:
        pill, tono = "Sin comparación", "neutro"
    elif delta > 0:
        pill, tono = f"▲ {delta:+.1f}% vs semana previa", "alerta"
    else:
        pill, tono = f"▼ {delta:+.1f}% vs semana previa", "ok"

    fila_tarjetas([
        ("Casos registrados", num(k["casos"]), "Notificados en vigilancia centinela", {"pill": pill, "tono": tono}),
        ("Positividad", num(k["positividad"], 1, "%"),
         f"{num(k['confirmados'])} confirmados de {num(k['con_resultado'])} casos con resultado"),
        ("% hospitalizados", num(k["pct_hosp"], 1, "%"),
         f"{num(k['hospitalizados'])} pacientes · ver nota en Datos y metodología"),
        ("Defunciones", num(k["defunciones"]), f"Letalidad: {num(k['letalidad'], 1, '%')} de los casos"),
        ("Mediana de edad", num(k["mediana_edad"], 0, " años"),
         f"Rango intercuartílico: {num(k['edad_q1'])} – {num(k['edad_q3'])} años"),
    ])
    st.write("")

    with st.container(border=True):
        if s.empty:
            st.info("No hay casos con fecha de inicio de síntomas para esta selección.")
        else:
            pico = s.loc[s["casos"].idxmax()]
            encabezado(
                f"El máximo semanal fue de {int(pico['casos'])} casos, en la semana del {pico['semana_inicio'].strftime('%d/%m/%Y')}",
                "Casos notificados y confirmados por semana (inicio de síntomas)")
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=s["semana_inicio"], y=s["casos"], name="Casos notificados", mode="lines",
                                     line=dict(color=VERDE, width=2), fill="tozeroy",
                                     fillcolor="rgba(123,184,129,0.25)"))
            fig.add_trace(go.Scatter(x=s["semana_inicio"], y=s["confirmados"], name="Confirmados",
                                     mode="lines", line=dict(color=NAVY, width=2)))
            u = dt.umbral(s)
            if u is not None:
                fig.add_trace(go.Scatter(x=[s["semana_inicio"].iloc[0], s["semana_inicio"].iloc[-1]], y=[u, u],
                                         name="Umbral de referencia", mode="lines",
                                         line=dict(color=ROJO, width=1.5, dash="dash")))
            prov = dt.semana_provisional(s)
            if prov is not None:
                fig.add_vrect(x0=prov, x1=s["semana_inicio"].iloc[-1] + pd.Timedelta(days=7),
                              fillcolor=GRIS, opacity=0.18, line_width=0)
            base(fig, 360)
            mostrar(fig)
            st.caption(f"Zona gris: últimas {dt.SEMANAS_PROVISIONALES} semanas, provisionales por retraso de captura. "
                       "Umbral de referencia = media + 1 desviación estándar de las semanas consolidadas.")

    c1, c2 = st.columns(2)
    with c1, st.container(border=True):
        gs = dt.grupo_sexo(df)
        if gs["Total"].sum() > 0:
            lider = gs["Total"].idxmax()
            encabezado(f"El grupo de {lider} años concentra {100 * gs['Total'].max() / gs['Total'].sum():.0f}% de los casos",
                       "Casos por grupo de edad y sexo")
            fig = go.Figure()
            fig.add_bar(y=gs.index.astype(str), x=gs["Mujer"], orientation="h", name="Mujeres", marker_color=VERDE)
            fig.add_bar(y=gs.index.astype(str), x=gs["Hombre"], orientation="h", name="Hombres", marker_color=NAVY)
            fig.update_layout(barmode="stack")
            base(fig, 340)
            fig.update_yaxes(autorange="reversed")
            mostrar(fig)
    with c2, st.container(border=True):
        top = dt.top_municipios(df, 5)
        if not top.empty:
            encabezado(f"Los {len(top)} municipios con más casos concentran el {top['pct'].sum():.0f}% de las notificaciones",
                       "Casos por municipio de residencia")
            mostrar(barra_h(top["municipio"], top["casos"], [f"{c:,} ({p:.1f}%)" for c, p in zip(top["casos"], top["pct"])]))


def pagina_tendencia(df, df_all):
    s = dt.serie_semanal(df)
    prov = dt.semana_provisional(s)
    st.info(f"**Aviso metodológico.** Las últimas {dt.SEMANAS_PROVISIONALES} semanas pueden estar incompletas por retraso "
            "de captura y validación por laboratorio; sus cifras son provisionales y pueden ajustarse.")
    with st.container(border=True):
        if s.empty:
            st.info("No hay casos con fecha de inicio de síntomas para esta selección.")
        else:
            col = "confirmados"
            pico = s.loc[s[col].idxmax()] if s[col].sum() > 0 else s.loc[s["casos"].idxmax()]
            tipo = "casos confirmados" if s[col].sum() > 0 else "casos notificados"
            valor = int(pico[col]) if s[col].sum() > 0 else int(pico["casos"])
            encabezado(f"El máximo de {tipo} fue de {valor} en la semana del {pico['semana_inicio'].strftime('%d/%m/%Y')}",
                       "Curva epidemiológica semanal por inicio de síntomas")
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=s["semana_inicio"], y=s["casos"], name="Casos notificados",
                                     mode="lines", line=dict(color=VERDE, width=2)))
            if "covid" in s.columns:
                fig.add_trace(go.Scatter(x=s["semana_inicio"], y=s["covid"], name="COVID-19 confirmado",
                                         mode="lines", line=dict(color=NAVY, width=2)))
            if "flu" in s.columns:
                fig.add_trace(go.Scatter(x=s["semana_inicio"], y=s["flu"], name="Influenza confirmada",
                                         mode="lines", line=dict(color=AZUL3, width=2)))
            if prov is not None:
                fig.add_vrect(x0=prov, x1=s["semana_inicio"].iloc[-1] + pd.Timedelta(days=7),
                              fillcolor=GRIS, opacity=0.18, line_width=0)
            base(fig, 380)
            mostrar(fig)
            if "flu" not in s.columns:
                st.caption("La serie de influenza aparecerá cuando se definan sus códigos de confirmación en 02_etl.py.")

    c1, c2 = st.columns([2, 1])
    with c1, st.container(border=True):
        m = dt.mensual(df)
        if not m.empty:
            m["total"] = m.drop(columns="mes").sum(axis=1)
            fila = m.loc[m["total"].idxmax()]
            etiqueta = pd.to_datetime(fila["mes"] + "-01").strftime("%m/%Y")
            encabezado(f"{etiqueta} fue el mes con mayor demanda ({int(fila['total'])} casos)",
                       "Casos por mes y tipo de atención")
            fig = go.Figure()
            for t in ("Ambulatorio", "Hospitalizado"):
                if t in m.columns:
                    fig.add_bar(x=m["mes"], y=m[t], name=t, marker_color=COLOR_TIPO[t])
            fig.update_layout(barmode="stack")
            base(fig, 320)
            mostrar(fig)
    with c2:
        k = dt.kpis(df)
        sin = k["casos"] - k["confirmados"]
        filas = [("Casos confirmados", num(k["confirmados"]), f"{num(k['pct_confirmados'], 1, '%')} del total")]
        if "confirmado_covid" in df.columns:
            filas.append(("COVID-19 confirmado", num(int(df["confirmado_covid"].sum())), "Clasificación final de la DGE"))
        if "confirmado_flu" in df.columns:
            filas.append(("Influenza confirmada", num(int(df["confirmado_flu"].sum())), "Clasificación final de la DGE"))
        filas.append(("Sin confirmar", num(sin), "Sospechosos, negativos o sin resultado"))
        for f in filas:
            st.markdown(tarjeta(*f), unsafe_allow_html=True)
            st.write("")


def pagina_perfil(df, df_all):
    k = dt.kpis(df)
    gs = dt.grupo_sexo(df)
    tot = gs["Total"].sum()
    fila_tarjetas([
        ("Universo analítico", num(k["casos"]), "Casos con los filtros actuales"),
        ("Mediana de edad", num(k["mediana_edad"], 0, " años"), f"Rango intercuartílico: {num(k['edad_q1'])} – {num(k['edad_q3'])}"),
        ("Distribución por sexo", f"{num(100 * gs['Mujer'].sum() / tot if tot else float('nan'), 1, '%')} mujeres",
         f"{num(gs['Mujer'].sum())} mujeres · {num(gs['Hombre'].sum())} hombres"),
    ])
    st.write("")

    with st.container(border=True):
        if tot > 0:
            hosp = df.groupby("grupo_edad", observed=False)["hospitalizado"].mean().dropna()
            extra = ""
            if not hosp.empty:
                extra = f"; la mayor proporción de hospitalizados está en {hosp.idxmax()} años ({100 * hosp.max():.0f}%)"
            encabezado(f"La demanda se concentra en el grupo de {gs['Total'].idxmax()} años{extra}",
                       "Pirámide de casos por edad y sexo")
            fig = go.Figure()
            idx = gs.index.astype(str)
            fig.add_bar(y=idx, x=-gs["Hombre"], orientation="h", name="Hombres", marker_color=NAVY,
                        customdata=gs["Hombre"], hovertemplate="%{y}: %{customdata} casos<extra>Hombres</extra>")
            fig.add_bar(y=idx, x=gs["Mujer"], orientation="h", name="Mujeres", marker_color=VERDE,
                        hovertemplate="%{y}: %{x} casos<extra>Mujeres</extra>")
            m = max(int(gs[["Mujer", "Hombre"]].max().max()), 1)
            ticks = [-m, -m / 2, 0, m / 2, m]
            fig.update_layout(barmode="relative")
            base(fig, 340)
            fig.update_xaxes(tickvals=ticks, ticktext=[f"{abs(t):.0f}" for t in ticks])
            mostrar(fig)

    with st.container(border=True):
        p = dt.perfil_indigena(df)
        encabezado(f"{p['pct_indigena']:.1f}% de los pacientes se identifican como población indígena y {p['pct_habla']:.1f}% hablan una lengua indígena",
                   "Diversidad e interculturalidad")
        c1, c2 = st.columns(2)
        c1.markdown(tarjeta("Se identifican como indígenas", num(p["pct_indigena"], 1, "%"),
                            f"{num(p['indigena'])} de {num(p['n'])} pacientes"), unsafe_allow_html=True)
        c2.markdown(tarjeta("Hablan lengua indígena", num(p["pct_habla"], 1, "%"),
                            f"{num(p['habla'])} de {num(p['n'])} pacientes"), unsafe_allow_html=True)
        st.caption("La base solo registra sí/no; no distingue qué lengua se habla. Los códigos 'no especificado' cuentan como no.")

    with st.container(border=True):
        sec = dt.por_sector(df)
        if not sec.empty:
            encabezado(f"{sec['sector'].iloc[0]} notifica el {sec['pct'].iloc[0]:.0f}% de los casos",
                       "Casos por institución de salud que notifica")
            sec = sec.head(8)
            mostrar(barra_h(sec["sector"], sec["casos"], [f"{c:,} ({p:.1f}%)" for c, p in zip(sec["casos"], sec["pct"])]))


def pagina_gravedad(df, df_all):
    casc = dt.cascada(df)
    n, hosp = int(casc.loc[0, "n"]), int(casc.loc[2, "n"])
    uci, intub, defs = int(casc.loc[3, "n"]), int(casc.loc[4, "n"]), int(casc.loc[5, "n"])
    def_hosp = int(((df["hospitalizado"] == 1) & (df["defuncion"] == 1)).sum())
    pct = lambda a, b: 100 * a / b if b else float("nan")
    fila_tarjetas([
        ("% hospitalizados", num(pct(hosp, n), 1, "%"), f"{num(hosp)} de {num(n)} casos notificados"),
        ("Ingresos a UCI", num(pct(uci, hosp), 1, "%"), f"{num(uci)} · % de los hospitalizados"),
        ("Intubados", num(pct(intub, hosp), 1, "%"), f"{num(intub)} · % de los hospitalizados"),
        ("Letalidad hospitalaria", num(pct(def_hosp, hosp), 1, "%"), f"{num(def_hosp)} defunciones entre hospitalizados"),
    ])
    st.write("")

    c1, c2 = st.columns(2)
    with c1, st.container(border=True):
        encabezado(f"De {num(n)} casos notificados, {num(pct(hosp, n), 1)}% son pacientes hospitalizados y {num(pct(defs, n), 1)}% tuvo desenlace fatal",
                   "Cascada de gravedad")
        mostrar(barra_h(casc["etapa"], casc["n"], [f"{a:,} ({b:.1f}%)" for a, b in zip(casc["n"], casc["pct_total"])]))
        st.caption("La vigilancia centinela da seguimiento prioritario a los pacientes graves: este % no equivale "
                   "a la proporción de personas infectadas que se hospitaliza.")
    with c2, st.container(border=True):
        com, sin, nb = dt.comorbilidades(df)
        if nb == 0 or com.empty:
            st.info("No hay pacientes hospitalizados con esta selección.")
        else:
            top2 = " y ".join(com["comorbilidad"].head(2))
            encabezado(f"{top2} son las comorbilidades más frecuentes entre los hospitalizados",
                       f"Base: {nb} pacientes hospitalizados · sin comorbilidades registradas: {num(sin, 1, '%')}")
            c = com.head(8)
            mostrar(barra_h(c["comorbilidad"], c["pct"], [f"{p:.1f}% ({k})" for p, k in zip(c["pct"], c["n"])]))
            st.caption("Un paciente puede tener varias comorbilidades, por lo que los porcentajes no suman 100%.")

    with st.container(border=True):
        d = dt.demora(df)
        if d["n"] == 0:
            st.info("No hay hospitalizados con fechas de síntomas e ingreso para esta selección.")
        else:
            encabezado(f"El tiempo mediano entre el inicio de síntomas y el ingreso hospitalario es de {d['mediana']:.0f} días",
                       f"Rango intercuartílico: {d['q1']:.0f} – {d['q3']:.0f} días · media {d['media']:.1f} días · {d['n']} hospitalizados")
            a, b = st.columns(2)
            with a:
                dist = d["dist"]
                mostrar(barra_h(dist["rango"], dist["n"], [f"{p:.0f}% ({k})" for p, k in zip(dist["pct"], dist["n"])], VERDE))
            with b:
                st.markdown(tarjeta(
                    "Ingreso a UCI según demora",
                    f"{d['uci_temprano']:.1f}% vs {d['uci_tardio']:.1f}%",
                    f"≤ 5 días de evolución (n={d['n_temprano']}) vs más de 5 días (n={d['n_tardio']})"),
                    unsafe_allow_html=True)
                if min(d["n_temprano"], d["n_tardio"]) < 30:
                    st.caption("Alguno de los grupos tiene menos de 30 pacientes: interpretar con cautela.")


def pagina_territorio(df, df_all):
    t = dt.tabla_municipios(df)
    top = dt.top_municipios(df, 10)
    letal = t[t["casos"] >= 20]
    fila_tarjetas([
        ("Municipios con casos", num(len(t)), "Con al menos un caso notificado"),
        ("Municipio con más casos", t["nombre_municipio"].iloc[0], f"{num(t['casos'].iloc[0])} casos"),
        ("Concentración top 10", num(top["pct"].sum(), 1, "%"), f"{num(top['casos'].sum())} casos en 10 municipios"),
        ("Mayor letalidad", num(letal["letalidad"].max(), 1, "%") if not letal.empty else "—",
         letal.loc[letal["letalidad"].idxmax(), "nombre_municipio"] + " (≥ 20 casos)" if not letal.empty else "Ningún municipio con ≥ 20 casos"),
    ])
    st.write("")

    with st.container(border=True):
        encabezado(f"{top['municipio'].iloc[0]} concentra {top['pct'].iloc[0]:.0f}% de los casos; los 10 primeros suman {top['pct'].sum():.0f}%",
                   "Top 10 de municipios por casos")
        mostrar(barra_h(top["municipio"], top["casos"], [f"{c:,} ({p:.1f}%)" for c, p in zip(top["casos"], top["pct"])]))

    with st.container(border=True):
        encabezado("Indicadores por municipio", "Casos, hospitalización y letalidad (busca por nombre)")
        q = st.text_input("Buscar municipio", "")
        v = t[t["nombre_municipio"].str.contains(q, case=False, na=False)] if q else t
        cols = {"nombre_municipio": "Municipio", "casos": "Casos", "hospitalizados": "Hospitalizados",
                "pct_hosp": "% hosp.", "defunciones": "Defunciones", "letalidad": "Letalidad %"}
        if "tasa_100k" in v.columns:
            cols["tasa_100k"] = "Tasa x 100 mil"
        out = v[list(cols)].rename(columns=cols).round(1)
        tabla(out)
        if "tasa_100k" not in t.columns:
            st.caption("Para mostrar tasas por 100 mil habitantes, agrega data/catalogos/poblacion_municipios.csv "
                       "con las columnas municipio_res,poblacion (INEGI).")
        if t["nombre_municipio"].str.startswith("Municipio ").all():
            st.caption("Los nombres aparecen como claves porque falta data/catalogos/municipios_oaxaca.csv.")


def pagina_metodologia(df, df_all):
    with st.container(border=True):
        encabezado("Fuente y alcance de los datos")
        st.markdown(
            "- **Fuente:** Dirección General de Epidemiología, Secretaría de Salud. Datos abiertos de influenza, COVID-19 y otros virus respiratorios.\n"
            "- **Alcance:** casos notificados con residencia en Oaxaca (clave de entidad 20).\n"
            "- **Vigilancia centinela:** los datos **no** representan todos los casos del estado; sirven para ver tendencias, no incidencia real.\n"
            "- **Datos preliminares:** las últimas semanas se completan con retraso.\n"
            "- **Sesgo hacia casos graves:** la vigilancia prioriza pacientes hospitalizados, por lo que el % de "
            "hospitalizados refleja el diseño de la vigilancia y no la gravedad de todos los casos.")
        meta = Path("data/raw/metadatos_descarga.json")
        if meta.exists():
            m = json.loads(meta.read_text(encoding="utf-8"))
            st.markdown(f"- **Archivo usado:** modificado el {m.get('last_modified')}, consultado el {m.get('fecha_consulta')}.")
        st.markdown(f"- **Registros cargados:** {len(df_all):,}.")
    with st.container(border=True):
        encabezado("Definiciones usadas")
        st.markdown(
            "- **Caso notificado:** cada registro de la base.\n"
            "- **Confirmado:** clasificación final de la DGE como confirmado (códigos definidos en `02_etl.py`).\n"
            "- **Positividad:** confirmados ÷ casos con resultado definitivo (confirmado o negativo). "
            "Los sospechosos sin resultado no entran en el denominador.\n"
            "- **Hospitalizado:** tipo de paciente = hospitalizado.\n"
            "- **Defunción:** registro con fecha de defunción.\n"
            "- **Semana:** inicia en domingo, según la fecha de inicio de síntomas.\n"
            "- **Demora:** días entre inicio de síntomas e ingreso (se descartan valores negativos).")
    with st.container(border=True):
        encabezado("Descargar datos filtrados")
        st.download_button("Descargar CSV", df.to_csv(index=False).encode("utf-8"),
                           file_name="oaxaca_filtrado.csv", mime="text/csv")


FUNCIONES = {
    "Resumen general": pagina_resumen, "Tendencia y temporada": pagina_tendencia,
    "Perfil de pacientes": pagina_perfil, "Gravedad y comorbilidades": pagina_gravedad,
    "Territorio": pagina_territorio, "Datos y metodología": pagina_metodologia,
}


# --------------------------------------------------------------------------
# Datos, filtros y arranque
# --------------------------------------------------------------------------
@st.cache_data(show_spinner="Cargando datos…")
def cargar_datos(marca):
    return dt.cargar()


def filtros(df):
    fmin, fmax = df["fecha_sintomas"].min().date(), df["fecha_sintomas"].max().date()
    c1, c2, c3, c4, c5 = st.columns([2, 1.3, 1.3, 1.8, 1.2])
    rango = c1.date_input("Periodo (inicio de síntomas)", value=(fmin, fmax), min_value=fmin, max_value=fmax)
    virus = c2.selectbox("Virus confirmado", dt.virus_disponibles(df))
    tipo = c3.selectbox("Tipo de paciente", ["Todos", "Ambulatorio", "Hospitalizado"])
    grupos = c4.multiselect("Grupo de edad", dt.ORDEN_GRUPOS, help="Vacío = todos los grupos")
    sexo = c5.selectbox("Sexo", ["Todos", "Mujer", "Hombre"])
    desde, hasta = rango if isinstance(rango, (tuple, list)) and len(rango) == 2 else (fmin, fmax)
    return dt.filtrar(df, None if desde == fmin else desde, None if hasta == fmax else hasta,
                      sexo, tipo, grupos, virus)


def main():
    st.markdown(CSS, unsafe_allow_html=True)
    if not dt.RUTA_CSV.exists():
        st.error("No encuentro data/clean/oaxaca_limpio.csv. Ejecuta primero 01_descargar.py y 02_etl.py.")
        st.stop()
    df_all = cargar_datos(dt.RUTA_CSV.stat().st_mtime)
    if df_all["fecha_sintomas"].notna().sum() == 0:
        st.error("Ningún registro tiene fecha de inicio de síntomas válida. Revisa el ETL.")
        st.stop()

    with st.sidebar:
        st.markdown("### Vigilancia de virus respiratorios")
        st.caption("Oaxaca · DGE, Secretaría de Salud")
        pagina = st.radio("Navegación", PAGINAS, label_visibility="collapsed")
        st.write("")
        st.caption(f"{len(df_all):,} casos registrados")

    st.markdown("<div class='titulo'>Vigilancia de virus respiratorios en Oaxaca</div>", unsafe_allow_html=True)
    st.caption("Influenza, COVID-19 y otros virus respiratorios · vigilancia centinela")
    df = filtros(df_all)
    if df.empty:
        st.info("Sin casos para esta selección de filtros. Amplía el periodo o quita algún filtro.")
        st.stop()

    FUNCIONES[pagina](df, df_all)

    actualizacion = df_all["fecha_actualizacion"].max() if "fecha_actualizacion" in df_all.columns else None
    texto = f" · Última actualización de la base: {actualizacion.strftime('%d/%m/%Y')}" if pd.notna(actualizacion) else ""
    st.markdown(f"<div class='pie'>Fuente: Dirección General de Epidemiología, Secretaría de Salud{texto}</div>",
                unsafe_allow_html=True)


main()
