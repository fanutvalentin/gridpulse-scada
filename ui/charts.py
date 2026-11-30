import plotly.graph_objects as go
from plotly.subplots import make_subplots


NODE_STYLES = {
    "hydro": {"color": "#38BDF8", "symbol": "circle", "label": "Hidro"},
    "thermal": {"color": "#FB923C", "symbol": "circle", "label": "Termo"},
    "solar": {"color": "#FACC15", "symbol": "diamond", "label": "Solar"},
    "wind": {"color": "#34D399", "symbol": "diamond", "label": "Eolian"},
    "load": {"color": "#A78BFA", "symbol": "square", "label": "Consum (Statie)"},
}

LINE_COLORS = {
    "NORMAL": "#10B981",
    "WARNING": "#F59E0B",
    "OVERLOAD": "#EF4444",
    "OFFLINE": "#475569",
    "ISOLATED": "#64748B",
}


def build_grid_map(nodes, lines, power_flow_res):
    node_map = {n.id: n for n in nodes}
    line_res_map = {lr["id"]: lr for lr in power_flow_res["line_results"]}
    isolated_set = set(power_flow_res["isolated_nodes"])

    fig = go.Figure()

    mid_x, mid_y, mid_labels, mid_hover, mid_colors = [], [], [], [], []

    for line in lines:
        u = node_map[line.source]
        v = node_map[line.target]
        lr = line_res_map[line.id]
        status = lr["status"]
        color = LINE_COLORS.get(status, "#94A3B8")

        if status == "OVERLOAD":
            width = 5.0
            dash = "solid"
        elif status == "WARNING":
            width = 3.8
            dash = "solid"
        elif status in ("OFFLINE", "ISOLATED"):
            width = 2.0
            dash = "dot"
        else:
            width = 2.8
            dash = "solid"

        fig.add_trace(
            go.Scatter(
                x=[u.x, v.x],
                y=[u.y, v.y],
                mode="lines",
                line={"color": color, "width": width, "dash": dash},
                hoverinfo="skip",
                showlegend=False,
            )
        )

        mx = (u.x + v.x) / 2.0
        my = (u.y + v.y) / 2.0
        mid_x.append(mx)
        mid_y.append(my)
        mid_colors.append(color)

        if status == "OFFLINE":
            mid_labels.append(f"{line.id} OFF")
        elif status == "ISOLATED":
            mid_labels.append(f"{line.id} IZOLAT")
        else:
            mid_labels.append(f"{line.id} ({lr['loading_pct']:.0f}%)")

        mid_hover.append(
            f"<b>Linia {line.id}</b> ({line.source} -> {line.target})<br>"
            f"Flux activ: {lr['flow_mw']:.1f} MW / {lr['max_mw']:.0f} MW<br>"
            f"Incarcare: {lr['loading_pct']:.1f}%<br>"
            f"Pierderi Joule: {lr['losses_mw']:.2f} MW<br>"
            f"Stare: <b>{status}</b>"
        )

    fig.add_trace(
        go.Scatter(
            x=mid_x,
            y=mid_y,
            mode="text+markers",
            marker={"size": 14, "color": "rgba(15, 23, 42, 0.85)", "line": {"color": mid_colors, "width": 1.2}},
            text=mid_labels,
            textposition="middle center",
            textfont={"size": 10, "color": "#E2E8F0"},
            hovertext=mid_hover,
            hoverinfo="text",
            showlegend=False,
        )
    )

    for ntype, style in NODE_STYLES.items():
        group = [n for n in nodes if n.node_type == ntype]
        if not group:
            continue

        xs, ys, labels, hovers, colors, border_colors = [], [], [], [], [], []

        for n in group:
            xs.append(n.x)
            ys.append(n.y)

            is_iso = n.id in isolated_set
            if not n.active or is_iso:
                colors.append("#475569")
                border_colors.append("#EF4444")
                state_txt = "IZOLAT" if is_iso else "OFFLINE"
            else:
                colors.append(style["color"])
                border_colors.append("#F8FAFC")
                state_txt = "ACTIV"

            sign = "-" if n.node_type == "load" else "+"
            mw_txt = f"{sign}{n.current_mw:.0f} MW" if n.active else "OFF"
            labels.append(f"<b>{n.name}</b><br>{mw_txt}")

            hovers.append(
                f"<b>{n.name}</b> ({n.id})<br>"
                f"Tip: {style['label']}<br>"
                f"Putere curenta: {n.current_mw:.1f} MW / {n.capacity_mw:.0f} MW<br>"
                f"Stare: <b>{state_txt}</b>"
            )

        fig.add_trace(
            go.Scatter(
                x=xs,
                y=ys,
                mode="markers+text",
                name=style["label"],
                marker={
                    "size": 24,
                    "color": colors,
                    "symbol": style["symbol"],
                    "line": {"color": border_colors, "width": 2.2},
                },
                text=labels,
                textposition="top center",
                textfont={"size": 11, "color": "#F8FAFC"},
                hovertext=hovers,
                hoverinfo="text",
            )
        )

    fig.update_layout(
        height=520,
        margin={"l": 15, "r": 15, "t": 35, "b": 15},
        paper_bgcolor="#0B1120",
        plot_bgcolor="#0F172A",
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.01,
            "xanchor": "center",
            "x": 0.5,
            "font": {"color": "#E2E8F0", "size": 12},
        },
        xaxis={"visible": False, "range": [0.2, 9.8]},
        yaxis={"visible": False, "range": [0.6, 6.8]},
    )

    return fig


def build_24h_generation_chart(hourly_data):
    hours = [row["time_label"] for row in hourly_data]

    fig = go.Figure()
    series = [
        ("hydro_mw", "Hidro", "#38BDF8"),
        ("thermal_mw", "Termo", "#FB923C"),
        ("wind_mw", "Eolian", "#34D399"),
        ("solar_mw", "Solar", "#FACC15"),
    ]

    for key, label, color in series:
        fig.add_trace(
            go.Scatter(
                x=hours,
                y=[row[key] for row in hourly_data],
                name=label,
                mode="lines",
                stackgroup="gen",
                line={"width": 1.5, "color": color},
            )
        )

    fig.add_trace(
        go.Scatter(
            x=hours,
            y=[row["total_load_mw"] for row in hourly_data],
            name="Consum Total",
            mode="lines+markers",
            line={"color": "#F43F5E", "width": 3},
            marker={"size": 6},
        )
    )

    fig.update_layout(
        title="Mix de productie vs. Curba de sarcina (24h)",
        height=400,
        margin={"l": 20, "r": 20, "t": 45, "b": 20},
        paper_bgcolor="#0B1120",
        plot_bgcolor="#0F172A",
        font={"color": "#E2E8F0"},
        yaxis_title="Putere (MW)",
        hovermode="x unified",
        legend={"orientation": "h", "y": -0.2, "x": 0.5, "xanchor": "center"},
    )
    return fig


def build_24h_stability_chart(hourly_data):
    hours = [row["time_label"] for row in hourly_data]

    fig = make_subplots(specs=[[{"secondary_y": True}]])

    fig.add_trace(
        go.Scatter(
            x=hours,
            y=[row["frequency_hz"] for row in hourly_data],
            name="Frecventa (Hz)",
            mode="lines+markers",
            line={"color": "#00D4FF", "width": 2.5},
        ),
        secondary_y=False,
    )

    fig.add_trace(
        go.Bar(
            x=hours,
            y=[row["max_loading_pct"] for row in hourly_data],
            name="Incarcare max. linie (%)",
            marker_color="rgba(245, 158, 11, 0.45)",
        ),
        secondary_y=True,
    )

    fig.add_hline(y=50.0, line_dash="dot", line_color="#94A3B8", secondary_y=False)
    fig.add_hline(y=100.0, line_dash="dash", line_color="#EF4444", secondary_y=True)

    fig.update_layout(
        title="Stabilitate retea: Frecventa vs. Incarcare maxima linii",
        height=360,
        margin={"l": 20, "r": 20, "t": 45, "b": 20},
        paper_bgcolor="#0B1120",
        plot_bgcolor="#0F172A",
        font={"color": "#E2E8F0"},
        hovermode="x unified",
        legend={"orientation": "h", "y": -0.22, "x": 0.5, "xanchor": "center"},
    )
    fig.update_yaxes(title_text="Frecventa (Hz)", range=[49.4, 50.6], secondary_y=False)
    fig.update_yaxes(title_text="Incarcare (%)", range=[0, 140], secondary_y=True)
    return fig


def build_n1_chart(scenarios):
    labels = [f"{s['tripped_line']} ({s['corridor']})" for s in scenarios]
    values = [s["max_loading_pct"] for s in scenarios]
    colors = [
        "#EF4444" if s["grid_status"] == "CRITICAL"
        else "#F59E0B" if s["grid_status"] == "WARNING"
        else "#10B981"
        for s in scenarios
    ]

    fig = go.Figure(
        go.Bar(
            x=values,
            y=labels,
            orientation="h",
            marker_color=colors,
            text=[f"{v:.1f}%" for v in values],
            textposition="outside",
        )
    )

    fig.add_vline(x=100.0, line_dash="dash", line_color="#EF4444")
    fig.add_vline(x=80.0, line_dash="dot", line_color="#F59E0B")

    fig.update_layout(
        title="Vulnerabilitate N-1: Incarcarea maxima ramasa dupa caderea liniei",
        height=420,
        margin={"l": 20, "r": 50, "t": 45, "b": 20},
        paper_bgcolor="#0B1120",
        plot_bgcolor="#0F172A",
        font={"color": "#E2E8F0"},
        xaxis_title="Incarcare maxima in retea (%)",
        yaxis={"autorange": "reversed"},
    )
    return fig


def build_benchmark_chart(bench_results):
    procs = [f"{r['processes']} proc." for r in bench_results]
    times = [r["elapsed_sec"] for r in bench_results]
    speedups = [r["speedup"] for r in bench_results]

    fig = make_subplots(specs=[[{"secondary_y": True}]])

    fig.add_trace(
        go.Bar(
            x=procs,
            y=times,
            name="Timp executie (s)",
            marker_color="#38BDF8",
            text=[f"{t:.2f}s" for t in times],
            textposition="outside",
        ),
        secondary_y=False,
    )

    fig.add_trace(
        go.Scatter(
            x=procs,
            y=speedups,
            name="Speedup (x)",
            mode="lines+markers+text",
            line={"color": "#10B981", "width": 3},
            marker={"size": 9},
            text=[f"{s:.2f}x" for s in speedups],
            textposition="top center",
        ),
        secondary_y=True,
    )

    fig.update_layout(
        title="Benchmark Multiprocessing: Secvential vs. Paralel",
        height=360,
        margin={"l": 20, "r": 20, "t": 45, "b": 20},
        paper_bgcolor="#0B1120",
        plot_bgcolor="#0F172A",
        font={"color": "#E2E8F0"},
        legend={"orientation": "h", "y": -0.2, "x": 0.5, "xanchor": "center"},
    )
    fig.update_yaxes(title_text="Timp (secunde)", secondary_y=False)
    fig.update_yaxes(title_text="Speedup (x)", rangemode="tozero", secondary_y=True)
    return fig


def build_overload_frequency_chart(overload_by_line, n_scenarios):
    sorted_items = sorted(overload_by_line.items(), key=lambda x: x[1], reverse=True)
    line_ids = [item[0] for item in sorted_items]
    pcts = [round((item[1] / n_scenarios) * 100.0, 1) if n_scenarios else 0.0 for item in sorted_items]

    fig = go.Figure(
        go.Bar(
            x=line_ids,
            y=pcts,
            marker_color="#F43F5E",
            text=[f"{p:.1f}%" for p in pcts],
            textposition="outside",
        )
    )

    fig.update_layout(
        title="Probabilitate de suprasarcina pe fiecare linie (Monte Carlo)",
        height=360,
        margin={"l": 20, "r": 20, "t": 45, "b": 20},
        paper_bgcolor="#0B1120",
        plot_bgcolor="#0F172A",
        font={"color": "#E2E8F0"},
        yaxis_title="Scenarii cu suprasarcina (%)",
    )
    return fig