from collections import deque
from dataclasses import dataclass
import numpy as np


@dataclass
class Node:
    id: str
    name: str
    node_type: str  
    capacity_mw: float
    current_mw: float
    x: float
    y: float
    active: bool = True


@dataclass
class Line:
    id: str
    source: str
    target: str
    reactance_pu: float
    resistance_ohm: float
    max_mw: float
    voltage_kv: float = 400.0
    active: bool = True


def create_default_grid():
    """Creeaza o retea electrica inspirata din SEN (8 noduri, 11 linii de 400 kV)."""
    nodes = [
        Node("HIDRO_PF", "Portile de Fier (Hidro)", "hydro", 1050.0, 620.0, 1.5, 2.2),
        Node("TERMO_OLT", "Turceni (Termo)", "thermal", 800.0, 480.0, 3.2, 2.6),
        Node("SOLAR_SUD", "Parc Solar Sud", "solar", 350.0, 240.0, 5.0, 1.4),
        Node("EOLIAN_DOB", "Parc Eolian Dobrogea", "wind", 600.0, 390.0, 8.8, 2.6),
        Node("LOAD_BUC", "Statie Bucuresti", "load", 900.0, 680.0, 6.4, 2.5),
        Node("LOAD_TM", "Statie Timisoara", "load", 450.0, 310.0, 1.2, 4.7),
        Node("LOAD_CJ", "Statie Cluj-Napoca", "load", 500.0, 370.0, 3.8, 5.5),
        Node("LOAD_IS", "Statie Iasi", "load", 450.0, 340.0, 7.6, 5.8),
    ]

    lines = [
        Line("L01", "HIDRO_PF", "LOAD_TM", 0.08, 7.5, 450.0),
        Line("L02", "HIDRO_PF", "TERMO_OLT", 0.05, 4.8, 550.0),
        Line("L03", "TERMO_OLT", "LOAD_CJ", 0.11, 10.2, 450.0),
        Line("L04", "TERMO_OLT", "SOLAR_SUD", 0.06, 5.5, 450.0),
        Line("L05", "SOLAR_SUD", "LOAD_BUC", 0.05, 4.5, 550.0),
        Line("L06", "EOLIAN_DOB", "LOAD_BUC", 0.07, 6.8, 500.0),
        Line("L07", "EOLIAN_DOB", "LOAD_IS", 0.12, 11.0, 420.0),
        Line("L08", "LOAD_BUC", "LOAD_IS", 0.11, 10.5, 400.0),
        Line("L09", "LOAD_CJ", "LOAD_IS", 0.10, 9.5, 400.0),
        Line("L10", "LOAD_TM", "LOAD_CJ", 0.09, 8.2, 420.0),
        Line("L11", "TERMO_OLT", "LOAD_BUC", 0.09, 8.5, 500.0),
    ]

    return nodes, lines


def get_connected_nodes(start_id, lines):
    """Gaseste toate nodurile conectate la nodul de referinta (BFS)."""
    adj = {}
    for line in lines:
        if not line.active:
            continue
        adj.setdefault(line.source, []).append(line.target)
        adj.setdefault(line.target, []).append(line.source)

    visited = {start_id}
    queue = deque([start_id])

    while queue:
        current = queue.popleft()
        for neighbor in adj.get(current, []):
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append(neighbor)

    return visited


def solve_power_flow(nodes, lines, cos_phi=0.95):
    """
    Calculeaza circulatia de puteri active (DC Power Flow) si pierderile Joule.
    Nodul HIDRO_PF joaca rol de nod de echilibru (slack bus).
    """
    node_map = {n.id: n for n in nodes}
    slack_id = "HIDRO_PF" if "HIDRO_PF" in node_map else nodes[0].id

    connected_ids = get_connected_nodes(slack_id, lines)
    isolated_nodes = [n.id for n in nodes if n.id not in connected_ids]

    # Ordonam nodurile conectate a.i nodul de echilibru sa fie pe pozitia 0
    ordered_ids = [slack_id] + [n.id for n in nodes if n.id in connected_ids and n.id != slack_id]
    idx_map = {nid: i for i, nid in enumerate(ordered_ids)}
    m = len(ordered_ids)

    # Injectii de putere (+ pentru productie, - pentru consum)
    p_inject = np.zeros(m)
    total_gen = 0.0
    total_load = 0.0

    for nid in ordered_ids:
        node = node_map[nid]
        if not node.active:
            continue
        if node.node_type == "load":
            p_inject[idx_map[nid]] = -node.current_mw
            total_load += node.current_mw
        else:
            p_inject[idx_map[nid]] = node.current_mw
            total_gen += node.current_mw

    raw_imbalance = total_gen - total_load

    # (B * theta = P)
    B = np.zeros((m, m))
    for line in lines:
        if not line.active:
            continue
        if line.source in idx_map and line.target in idx_map:
            u = idx_map[line.source]
            v = idx_map[line.target]
            b = 1.0 / line.reactance_pu
            B[u, u] += b
            B[v, v] += b
            B[u, v] -= b
            B[v, u] -= b

    # (theta[0] = 0)
    theta = np.zeros(m)
    if m > 1:
        theta[1:] = np.linalg.solve(B[1:, 1:], p_inject[1:])

    # fluxurile si pierderile pe fiecare linie
    line_results = []
    total_losses = 0.0
    alerts = []

    for line in lines:
        if not line.active:
            line_results.append({
                "id": line.id,
                "source": line.source,
                "target": line.target,
                "flow_mw": 0.0,
                "max_mw": line.max_mw,
                "loading_pct": 0.0,
                "losses_mw": 0.0,
                "status": "OFFLINE",
            })
            continue

        if line.source not in idx_map or line.target not in idx_map:
            line_results.append({
                "id": line.id,
                "source": line.source,
                "target": line.target,
                "flow_mw": 0.0,
                "max_mw": line.max_mw,
                "loading_pct": 0.0,
                "losses_mw": 0.0,
                "status": "ISOLATED",
            })
            continue

        u = idx_map[line.source]
        v = idx_map[line.target]
        flow_mw = (theta[u] - theta[v]) / line.reactance_pu
        loading_pct = (abs(flow_mw) / line.max_mw) * 100.0

        # Pierderi active in retea trifazata: dP = R * P^2 / (U^2 * cos_phi^2)
        losses_mw = line.resistance_ohm * (flow_mw ** 2) / ((line.voltage_kv ** 2) * (cos_phi ** 2))
        total_losses += losses_mw

        if loading_pct >= 100.0:
            status = "OVERLOAD"
            alerts.append(f"SUPRASARCINA pe linia {line.id} ({line.source}-{line.target}): {loading_pct:.1f}%")
        elif loading_pct >= 80.0:
            status = "WARNING"
            alerts.append(f"Atentie incarcare ridicata pe {line.id}: {loading_pct:.1f}%")
        else:
            status = "NORMAL"

        line_results.append({
            "id": line.id,
            "source": line.source,
            "target": line.target,
            "flow_mw": round(flow_mw, 2),
            "max_mw": line.max_mw,
            "loading_pct": round(loading_pct, 1),
            "losses_mw": round(losses_mw, 2),
            "status": status,
        })

    freq_hz = 50.0 + (raw_imbalance / 1000.0)
    freq_hz = round(max(48.5, min(51.5, freq_hz)), 3)

    if isolated_nodes:
        alerts.append(f"Noduri izolate (fara alimentare): {', '.join(isolated_nodes)}")
    if abs(freq_hz - 50.0) >= 0.5:
        alerts.append(f"Deviatie critica de frecventa: {freq_hz:.3f} Hz")

    max_loading = max((lr["loading_pct"] for lr in line_results), default=0.0)

    if max_loading >= 100.0 or isolated_nodes or abs(freq_hz - 50.0) >= 0.5:
        grid_status = "CRITICAL"
    elif max_loading >= 80.0 or abs(freq_hz - 50.0) >= 0.2:
        grid_status = "WARNING"
    else:
        grid_status = "STABLE"

    return {
        "grid_status": grid_status,
        "frequency_hz": freq_hz,
        "total_gen_mw": round(total_gen, 2),
        "total_load_mw": round(total_load, 2),
        "imbalance_mw": round(raw_imbalance, 2),
        "total_losses_mw": round(total_losses, 2),
        "max_loading_pct": round(max_loading, 1),
        "cos_phi": cos_phi,
        "isolated_nodes": isolated_nodes,
        "line_results": line_results,
        "alerts": alerts,
    }


if __name__ == "__main__":
    nodes, lines = create_default_grid()
    res = solve_power_flow(nodes, lines)
    print(f"Stare retea: {res['grid_status']} | Frecventa: {res['frequency_hz']} Hz")
    print(f"Productie: {res['total_gen_mw']} MW | Consum: {res['total_load_mw']} MW | Pierderi: {res['total_losses_mw']} MW")
    print("-" * 60)
    for lr in res["line_results"]:
        print(f"{lr['id']} ({lr['source']} -> {lr['target']}): {lr['flow_mw']:>7} MW | {lr['loading_pct']:>5}% | {lr['status']}")