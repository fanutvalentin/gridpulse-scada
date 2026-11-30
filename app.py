import copy
import json
from datetime import datetime

import pandas as pd
import streamlit as st

from core.contingency import run_benchmark, run_n1_analysis
from core.grid_model import create_default_grid, solve_power_flow
from core.telemetry import simulate_24h
from ui.charts import (
    build_24h_generation_chart,
    build_24h_stability_chart,
    build_benchmark_chart,
    build_grid_map,
    build_n1_chart,
    build_overload_frequency_chart,
)


st.set_page_config(
    page_title="GridPulse SCADA",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1.4rem;
        padding-bottom: 2rem;
    }
    .scada-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 1rem 1.4rem;
        background: linear-gradient(90deg, #0F172A 0%, #1E293B 100%);
        border: 1px solid #334155;
        border-radius: 12px;
        margin-bottom: 1.2rem;
    }
    .scada-title {
        font-size: 1.6rem;
        font-weight: 700;
        color: #F8FAFC;
        margin: 0;
    }
    .scada-subtitle {
        font-size: 0.9rem;
        color: #94A3B8;
        margin: 0.2rem 0 0 0;
    }
    .status-badge {
        padding: 0.45rem 1rem;
        border-radius: 999px;
        font-weight: 700;
        font-size: 0.9rem;
        letter-spacing: 0.05em;
    }
    .status-STABLE {
        background-color: rgba(16, 185, 129, 0.18);
        color: #34D399;
        border: 1px solid #10B981;
    }
    .status-WARNING {
        background-color: rgba(245, 158, 11, 0.18);
        color: #FBBF24;
        border: 1px solid #F59E0B;
    }
    .status-CRITICAL {
        background-color: rgba(239, 68, 68, 0.2);
        color: #F87171;
        border: 1px solid #EF4444;
    }
    div[data-testid="stMetric"] {
        background-color: #111827;
        border: 1px solid #1F2937;
        padding: 0.85rem 1rem;
        border-radius: 10px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def generate_recommendations(res, nodes):
    recs = []

    if res["isolated_nodes"]:
        recs.append(
            f"Reconectare urgenta necesara: nodurile {', '.join(res['isolated_nodes'])} sunt izolate (fara alimentare)."
        )

    overloaded = [lr for lr in res["line_results"] if lr["loading_pct"] >= 100.0]
    for lr in overloaded:
        recs.append(
            f"Linia {lr['id']} ({lr['source']} - {lr['target']}) depaseste limita termica ({lr['loading_pct']}%). "
            "Reduceti injectia din nodul sursa sau redistribuiti productia pe alte centrale."
        )

    if not overloaded:
        warn_lines = [lr for lr in res["line_results"] if lr["loading_pct"] >= 80.0]
        for lr in warn_lines:
            recs.append(
                f"Monitorizare atenta pe {lr['id']} ({lr['loading_pct']}% incarcare) — rezerva termica redusa in regim N-1."
            )

    if res["imbalance_mw"] < -150:
        recs.append(
            f"Deficit de putere activa ({res['imbalance_mw']} MW). Creste productia la Hidro Portile de Fier sau Termo Turceni."
        )
    elif res["imbalance_mw"] > 200:
        recs.append(
            f"Excedent de productie (+{res['imbalance_mw']} MW). Reduceti debitul hidro sau limitati injectia regenerabila."
        )

    if res["cos_phi"] < 0.92:
        recs.append(
            f"Factor de putere scazut (cos phi = {res['cos_phi']}). Conectati baterii de condensatoare pentru reducerea pierderilor Joule."
        )

    if not recs:
        recs.append("Sistemul functioneaza in parametri optimi. Nu sunt necesare manevre imediate de redispecerizare.")

    return recs


default_nodes, default_lines = create_default_grid()

# PANOU LATERAL (CONTROL DISPECER) 
st.sidebar.title("Panou Dispecer")
st.sidebar.caption("Ajusteaza puterile sau simuleaza avarii in timp real")

if st.sidebar.button("Reseteaza reteaua (default)", use_container_width=True):
    for key in list(st.session_state.keys()):
        if key.startswith(("mw_", "off_")):
            del st.session_state[key]
    st.rerun()

cos_phi = st.sidebar.slider("Factor de putere (cos phi)", 0.80, 1.00, 0.95, 0.01)

st.sidebar.subheader("Deconectare avarii (400 kV)")
line_labels = {f"{ln.id}: {ln.source} - {ln.target}": ln.id for ln in default_lines}
tripped_labels = st.sidebar.multiselect(
    "Linii scoase din functiune",
    options=list(line_labels.keys()),
    default=[],
    key="off_lines",
)
tripped_line_ids = {line_labels[lbl] for lbl in tripped_labels}

node_labels = {f"{n.name} ({n.id})": n.id for n in default_nodes if n.id != "HIDRO_PF"}
offline_node_labels = st.sidebar.multiselect(
    "Centrale / statii oprite",
    options=list(node_labels.keys()),
    default=[],
    key="off_nodes",
)
offline_node_ids = {node_labels[lbl] for lbl in offline_node_labels}

st.sidebar.subheader("Reglaj puteri active (MW)")
sim_nodes = copy.deepcopy(default_nodes)
sim_lines = copy.deepcopy(default_lines)

for n in sim_nodes:
    if n.id in offline_node_ids:
        n.active = False
    prefix = "Consum" if n.node_type == "load" else "Prod."
    n.current_mw = st.sidebar.slider(
        f"{prefix} — {n.name}",
        min_value=0.0,
        max_value=float(n.capacity_mw),
        value=float(n.current_mw),
        step=10.0,
        disabled=not n.active,
        key=f"mw_{n.id}",
    )

for ln in sim_lines:
    if ln.id in tripped_line_ids:
        ln.active = False

pf_res = solve_power_flow(sim_nodes, sim_lines, cos_phi=cos_phi)

# HEADER PRINCIPAL 
status_txt = pf_res["grid_status"]
st.markdown(
    f"""
    <div class="scada-header">
        <div>
            <p class="scada-title">GridPulse SCADA — Dispecerat Energetic 400 kV</p>
            <p class="scada-subtitle">Model SEN simplificat (8 noduri, 11 linii) | DC Power Flow, Multithreading &amp; Multiprocessing</p>
        </div>
        <div class="status-badge status-{status_txt}">STARE RETEA: {status_txt}</div>
    </div>
    """,
    unsafe_allow_html=True,
)

# CARDURI KPI 
k1, k2, k3, k4, k5 = st.columns(5)
freq_delta = round(pf_res["frequency_hz"] - 50.0, 3)
k1.metric("Frecventa sistem", f"{pf_res['frequency_hz']:.3f} Hz", f"{freq_delta:+.3f} Hz")
k2.metric("Productie totala", f"{pf_res['total_gen_mw']:.1f} MW")
k3.metric("Consum total", f"{pf_res['total_load_mw']:.1f} MW", f"Balanta {pf_res['imbalance_mw']:+.1f} MW")
k4.metric("Pierderi Joule", f"{pf_res['total_losses_mw']:.2f} MW", f"cos phi {cos_phi:.2f}")
k5.metric("Incarcare max. linie", f"{pf_res['max_loading_pct']:.1f}%", f"{len(pf_res['alerts'])} alarme")

# TAB-URI PRINCIPALE 
tab1, tab2, tab3, tab4 = st.tabs([
    "Live Dispecerat (SCADA)",
    "Telemetrie 24h (Threading)",
    "Contingenta N-1 & Monte Carlo (Multiprocessing)",
    "Raport Tehnic & Export",
])

with tab1:
    col_map, col_alerts = st.columns([2.2, 1])

    with col_map:
        st.plotly_chart(build_grid_map(sim_nodes, sim_lines, pf_res), use_container_width=True)

    with col_alerts:
        st.subheader("Alarme active")
        if pf_res["alerts"]:
            for alert in pf_res["alerts"]:
                if "SUPRASARCINA" in alert or "izolate" in alert or "critica" in alert:
                    st.error(alert)
                else:
                    st.warning(alert)
        else:
            st.success("Nicio alarma activa. Toate liniile sunt sub 80% incarcare.")

        st.subheader("Rezumat noduri")
        node_df = pd.DataFrame([
            {
                "Nod": n.id,
                "Tip": n.node_type.upper(),
                "Putere (MW)": n.current_mw if n.active else 0.0,
                "Stare": "OFFLINE" if not n.active else ("IZOLAT" if n.id in pf_res["isolated_nodes"] else "ACTIV"),
            }
            for n in sim_nodes
        ])
        st.dataframe(node_df, use_container_width=True, hide_index=True, height=280)

    st.subheader("Circulatia de puteri pe liniile de 400 kV")
    lines_df = pd.DataFrame(pf_res["line_results"])
    lines_df.columns = [
        "Linie", "Sursa", "Destinatie", "Flux activ (MW)",
        "Limita (MW)", "Incarcare (%)", "Pierderi (MW)", "Stare"
    ]
    st.dataframe(lines_df, use_container_width=True, hide_index=True)

with tab2:
    st.subheader("Colectare concurenta de telemetrie pe 24 de ore (Thread + Semaphore + Queue + Lock)")
    c1, c2, c3 = st.columns([1.2, 1, 1])
    max_workers = c1.slider("Conexiuni simultane (Semaphore)", 1, 8, 4)
    sim_seed = c2.number_input("Seed simulare", min_value=1, max_value=9999, value=42, step=1)
    run_24h_btn = c3.button("Ruleaza simulare 24h", type="primary", use_container_width=True)

    if run_24h_btn or "sim_24h_result" not in st.session_state:
        with st.spinner("Colectare telemetrie pe thread-uri pentru 24h..."):
            st.session_state["sim_24h_result"] = simulate_24h(
                sim_nodes, sim_lines, cos_phi=cos_phi, max_workers=max_workers, seed=int(sim_seed)
            )

    sim24 = st.session_state["sim_24h_result"]
    peak_load = max(row["total_load_mw"] for row in sim24["hourly_data"])
    peak_line = max(row["max_loading_pct"] for row in sim24["hourly_data"])

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Timp colectare (threading)", f"{sim24['elapsed_sec']:.3f} s")
    m2.metric("Pachete telemetrie (Queue)", f"{sim24['total_packets']}")
    m3.metric("Varf consum 24h", f"{peak_load:.1f} MW")
    m4.metric("Varf incarcare linii", f"{peak_line:.1f}%", f"{len(sim24['events'])} alarme")

    st.plotly_chart(build_24h_generation_chart(sim24["hourly_data"]), use_container_width=True)
    st.plotly_chart(build_24h_stability_chart(sim24["hourly_data"]), use_container_width=True)

    st.subheader("Jurnal de evenimente (Event Log)")
    if sim24["events"]:
        ev_df = pd.DataFrame(sim24["events"])
        ev_df.columns = ["Ora", "Nivel", "Mesaj alerta"]
        st.dataframe(ev_df, use_container_width=True, hide_index=True, height=240)
    else:
        st.success("Nu au aparut alarme pe parcursul celor 24 de ore simulate.")

with tab3:
    st.subheader("1. Analiza de siguranta N-1 (caderea pe rand a fiecarei linii active)")
    n1_res = run_n1_analysis(sim_nodes, sim_lines, cos_phi=cos_phi)

    col_n1_chart, col_n1_tbl = st.columns([1.4, 1])
    with col_n1_chart:
        st.plotly_chart(build_n1_chart(n1_res["scenarios"]), use_container_width=True)

    with col_n1_tbl:
        n1_df = pd.DataFrame([
            {
                "Linie cazuta": s["tripped_line"],
                "Linie critica": s["most_loaded_line"],
                "Max %": s["max_loading_pct"],
                "Izolate": s["isolated_count"],
                "Stare": s["grid_status"],
            }
            for s in n1_res["scenarios"]
        ])
        st.dataframe(n1_df, use_container_width=True, hide_index=True, height=400)

    st.divider()
    st.subheader("2. Simulare Monte Carlo & Benchmark Paralel (multiprocessing.Process + Queue)")

    mc_c1, mc_c2 = st.columns([1.5, 1])
    n_scenarios = mc_c1.select_slider(
        "Numar scenarii Monte Carlo",
        options=[2000, 4000, 6000, 10000],
        value=4000,
    )
    run_mc_btn = mc_c2.button(
        "Ruleaza Benchmark (1 vs 2 vs 4 procese)",
        type="primary",
        use_container_width=True,
    )

    if run_mc_btn:
        with st.spinner(f"Se ruleaza {n_scenarios} scenarii pe 1, 2 si 4 procese..."):
            bench_res, mc_res = run_benchmark(
                sim_nodes, sim_lines, n_scenarios=n_scenarios, worker_counts=(1, 2, 4), cos_phi=cos_phi
            )
            st.session_state["bench_res"] = bench_res
            st.session_state["mc_res"] = mc_res

    if "mc_res" in st.session_state:
        bench_res = st.session_state["bench_res"]
        mc_res = st.session_state["mc_res"]
        best_speedup = max(r["speedup"] for r in bench_res)

        b1, b2, b3, b4 = st.columns(4)
        b1.metric("Scenarii STABLE", f"{mc_res['stable_pct']}%")
        b2.metric("Scenarii WARNING", f"{mc_res['warning_pct']}%")
        b3.metric("Scenarii CRITICAL", f"{mc_res['critical_pct']}%")
        b4.metric("Best Speedup", f"{best_speedup:.2f}x", f"Worst line: {mc_res['worst_loading_pct']}%")

        g1, g2 = st.columns(2)
        with g1:
            st.plotly_chart(build_benchmark_chart(bench_res), use_container_width=True)
        with g2:
            st.plotly_chart(
                build_overload_frequency_chart(mc_res["overload_by_line"], mc_res["n_scenarios"]),
                use_container_width=True,
            )
    else:
        st.info("Apasa butonul de mai sus pentru a porni analiza Monte Carlo in paralel si a masura speedup-ul.")

with tab4:
    st.subheader("Recomandari automate de redispecerizare")
    recommendations = generate_recommendations(pf_res, sim_nodes)
    for rec in recommendations:
        st.markdown(f"- {rec}")

    st.divider()
    st.subheader("Export date dispecerat")

    export_lines_df = pd.DataFrame(pf_res["line_results"])
    csv_bytes = export_lines_df.to_csv(index=False).encode("utf-8")

    report_payload = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "grid_status": pf_res["grid_status"],
        "frequency_hz": pf_res["frequency_hz"],
        "total_gen_mw": pf_res["total_gen_mw"],
        "total_load_mw": pf_res["total_load_mw"],
        "total_losses_mw": pf_res["total_losses_mw"],
        "cos_phi": pf_res["cos_phi"],
        "alerts": pf_res["alerts"],
        "recommendations": recommendations,
        "line_results": pf_res["line_results"],
    }
    json_bytes = json.dumps(report_payload, indent=2, ensure_ascii=False).encode("utf-8")

    e1, e2 = st.columns(2)
    e1.download_button(
        label="Descarca tabel linii (CSV)",
        data=csv_bytes,
        file_name="gridpulse_lines_report.csv",
        mime="text/csv",
        use_container_width=True,
    )
    e2.download_button(
        label="Descarca raport complet SCADA (JSON)",
        data=json_bytes,
        file_name="gridpulse_scada_report.json",
        mime="application/json",
        use_container_width=True,
    )

    with st.expander("Previzualizare raport JSON"):
        st.json(report_payload)