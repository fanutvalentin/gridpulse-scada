import copy
import math
import queue
import random
import threading
import time

from core.grid_model import create_default_grid, solve_power_flow


def get_hourly_factor(node_type, hour):
    """Returneaza factorul de variatie orara (0-23) specific tipului de nod."""
    if node_type == "solar":
        if 6 <= hour <= 20:
            # Curba sinusoidala intre rasarit si apus, cu varf la ora 13
            return 1.35 * math.sin(math.pi * (hour - 6) / 14.0)
        return 0.0

    if node_type == "wind":
        return 0.95 + 0.18 * math.cos(2 * math.pi * (hour - 2) / 24.0)

    if node_type == "load":
        profile = [
            0.66, 0.62, 0.60, 0.59, 0.61, 0.68,
            0.78, 0.86, 0.92, 0.95, 0.96, 0.95,
            0.93, 0.92, 0.91, 0.92, 0.96, 1.03,
            1.09, 1.12, 1.08, 0.99, 0.86, 0.74,
        ]
        return profile[hour % 24]

    if node_type == "hydro":
        if 17 <= hour <= 21:
            return 1.25
        if 0 <= hour <= 5:
            return 0.58
        return 0.90

    if node_type == "thermal":
        if 0 <= hour <= 5:
            return 0.78
        if 17 <= hour <= 21:
            return 1.08
        return 0.92

    return 1.0


def _sensor_worker(node, hour, telemetry_queue, semaphore, lock, stats, rng):
    """Ruleaza pe un thread separat pentru fiecare nod si trimite telemetria in coada."""
    with semaphore:
        time.sleep(rng.uniform(0.002, 0.008))

        if node.active:
            factor = get_hourly_factor(node.node_type, hour)
            noise = rng.uniform(0.97, 1.03)
            measured_mw = node.current_mw * factor * noise
            measured_mw = max(0.0, min(node.capacity_mw, measured_mw))
            voltage_kv = round(400.0 + rng.uniform(-6.5, 6.5), 2)
        else:
            measured_mw = 0.0
            voltage_kv = 0.0

        packet = {
            "node_id": node.id,
            "node_type": node.node_type,
            "hour": hour,
            "measured_mw": round(measured_mw, 2),
            "voltage_kv": voltage_kv,
            "active": node.active,
        }
        telemetry_queue.put(packet)

        with lock:
            stats["packets_received"] += 1


def collect_telemetry_snapshot(nodes, hour, max_workers=4, seed=None):
    """Colecteaza in paralel telemetria de la toate nodurile pentru o anumita ora."""
    rng = random.Random(seed)
    telemetry_queue = queue.Queue()
    semaphore = threading.Semaphore(max_workers)
    lock = threading.Lock()
    stats = {"packets_received": 0}

    threads = []
    for node in nodes:
        t = threading.Thread(
            target=_sensor_worker,
            args=(node, hour, telemetry_queue, semaphore, lock, stats, rng),
        )
        t.start()
        threads.append(t)

    for t in threads:
        t.join()

    readings = {}
    while not telemetry_queue.empty():
        pkt = telemetry_queue.get()
        readings[pkt["node_id"]] = pkt

    return readings, stats["packets_received"]


def simulate_24h(nodes, lines, cos_phi=0.95, max_workers=4, seed=42):
    """Ruleaza simularea pe 24 de ore folosind colectarea pe thread-uri pentru fiecare ora."""
    start_time = time.perf_counter()
    hourly_data = []
    events = []
    total_packets = 0

    for hour in range(24):
        readings, count = collect_telemetry_snapshot(
            nodes, hour, max_workers=max_workers, seed=seed + hour
        )
        total_packets += count

        sim_nodes = copy.deepcopy(nodes)
        gen_by_type = {"hydro": 0.0, "thermal": 0.0, "solar": 0.0, "wind": 0.0}

        for n in sim_nodes:
            pkt = readings[n.id]
            n.current_mw = pkt["measured_mw"]
            if n.node_type in gen_by_type:
                gen_by_type[n.node_type] += n.current_mw

        result = solve_power_flow(sim_nodes, lines, cos_phi=cos_phi)

        hourly_data.append({
            "hour": hour,
            "time_label": f"{hour:02d}:00",
            "hydro_mw": round(gen_by_type["hydro"], 1),
            "thermal_mw": round(gen_by_type["thermal"], 1),
            "solar_mw": round(gen_by_type["solar"], 1),
            "wind_mw": round(gen_by_type["wind"], 1),
            "total_gen_mw": result["total_gen_mw"],
            "total_load_mw": result["total_load_mw"],
            "losses_mw": result["total_losses_mw"],
            "frequency_hz": result["frequency_hz"],
            "max_loading_pct": result["max_loading_pct"],
            "grid_status": result["grid_status"],
        })

        for alert in result["alerts"]:
            events.append({
                "time": f"{hour:02d}:00",
                "level": result["grid_status"],
                "message": alert,
            })

    elapsed = round(time.perf_counter() - start_time, 3)

    return {
        "hourly_data": hourly_data,
        "events": events,
        "total_packets": total_packets,
        "elapsed_sec": elapsed,
    }


if __name__ == "__main__":
    nodes, lines = create_default_grid()
    sim = simulate_24h(nodes, lines)
    print(f"Simulare 24h finalizata in {sim['elapsed_sec']}s | Pachete telemetrie: {sim['total_packets']}")
    print("-" * 75)
    for row in sim["hourly_data"]:
        print(
            f"{row['time_label']} | Gen: {row['total_gen_mw']:>6.1f} MW "
            f"| Load: {row['total_load_mw']:>6.1f} MW | Freq: {row['frequency_hz']:>6.3f} Hz "
            f"| MaxLine: {row['max_loading_pct']:>5.1f}% | {row['grid_status']}"
        )
    print("-" * 75)
    print(f"Total alarme inregistrate: {len(sim['events'])}")