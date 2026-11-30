import copy
import multiprocessing
import random
import time

from core.grid_model import create_default_grid, solve_power_flow


def run_n1_analysis(nodes, lines, cos_phi=0.95):
    """
    Testeaza criteriul de siguranta N-1: deconecteaza pe rand fiecare linie
    activa si evalueaza impactul asupra retelei.
    """
    base_result = solve_power_flow(nodes, lines, cos_phi=cos_phi)
    scenarios = []

    for idx, line in enumerate(lines):
        if not line.active:
            continue

        sim_lines = copy.deepcopy(lines)
        sim_lines[idx].active = False
        res = solve_power_flow(nodes, sim_lines, cos_phi=cos_phi)

        most_loaded = max(
            res["line_results"],
            key=lambda lr: lr["loading_pct"],
            default={"id": "-", "loading_pct": 0.0},
        )

        scenarios.append({
            "tripped_line": line.id,
            "corridor": f"{line.source} - {line.target}",
            "grid_status": res["grid_status"],
            "max_loading_pct": res["max_loading_pct"],
            "most_loaded_line": most_loaded["id"],
            "losses_mw": res["total_losses_mw"],
            "isolated_nodes": res["isolated_nodes"],
            "isolated_count": len(res["isolated_nodes"]),
            "alerts_count": len(res["alerts"]),
        })

    scenarios.sort(
        key=lambda item: (item["isolated_count"] > 0, item["max_loading_pct"]),
        reverse=True,
    )

    return {
        "base_status": base_result["grid_status"],
        "base_max_loading_pct": base_result["max_loading_pct"],
        "scenarios": scenarios,
    }


def _run_scenarios_batch(nodes, lines, n_scenarios, cos_phi, seed):
    rng = random.Random(seed)
    active_line_indices = [i for i, ln in enumerate(lines) if ln.active]

    stable = 0
    warning = 0
    critical = 0
    max_loading_sum = 0.0
    losses_sum = 0.0
    worst_loading = 0.0
    overload_by_line = {ln.id: 0 for ln in lines}

    for _ in range(n_scenarios):
        sim_nodes = copy.deepcopy(nodes)
        sim_lines = copy.deepcopy(lines)

        for n in sim_nodes:
            if not n.active:
                continue
            if n.node_type == "solar":
                factor = rng.uniform(0.55, 1.35)
            elif n.node_type == "wind":
                factor = rng.uniform(0.45, 1.35)
            elif n.node_type == "load":
                factor = rng.uniform(0.85, 1.18)
            else:
                factor = rng.uniform(0.90, 1.12)

            n.current_mw = max(0.0, min(n.capacity_mw, n.current_mw * factor))

        if active_line_indices and rng.random() < 0.12:
            trip_idx = rng.choice(active_line_indices)
            sim_lines[trip_idx].active = False

        res = solve_power_flow(sim_nodes, sim_lines, cos_phi=cos_phi)

        if res["grid_status"] == "STABLE":
            stable += 1
        elif res["grid_status"] == "WARNING":
            warning += 1
        else:
            critical += 1

        max_loading_sum += res["max_loading_pct"]
        losses_sum += res["total_losses_mw"]
        if res["max_loading_pct"] > worst_loading:
            worst_loading = res["max_loading_pct"]

        for lr in res["line_results"]:
            if lr["loading_pct"] >= 100.0:
                overload_by_line[lr["id"]] += 1

    return {
        "n_scenarios": n_scenarios,
        "stable": stable,
        "warning": warning,
        "critical": critical,
        "max_loading_sum": max_loading_sum,
        "losses_sum": losses_sum,
        "worst_loading": worst_loading,
        "overload_by_line": overload_by_line,
    }


def _monte_carlo_worker(nodes, lines, n_scenarios, cos_phi, seed, result_queue):
    summary = _run_scenarios_batch(nodes, lines, n_scenarios, cos_phi, seed)
    result_queue.put(summary)


def run_monte_carlo_parallel(
    nodes, lines, n_scenarios=4000, num_processes=4, cos_phi=0.95, seed=100
):
  
    start_time = time.perf_counter()

    if num_processes <= 1:
        partials = [_run_scenarios_batch(nodes, lines, n_scenarios, cos_phi, seed)]
    else:
        base_chunk = n_scenarios // num_processes
        remainder = n_scenarios % num_processes
        chunks = [base_chunk + (1 if i < remainder else 0) for i in range(num_processes)]

        result_queue = multiprocessing.Queue()
        processes = []

        for i, chunk_size in enumerate(chunks):
            if chunk_size == 0:
                continue
            p = multiprocessing.Process(
                target=_monte_carlo_worker,
                args=(nodes, lines, chunk_size, cos_phi, seed + i * 1000, result_queue),
            )
            p.start()
            processes.append(p)

        partials = [result_queue.get() for _ in range(len(processes))]

        for p in processes:
            p.join()

    elapsed = round(time.perf_counter() - start_time, 3)

    total = sum(p["n_scenarios"] for p in partials)
    stable = sum(p["stable"] for p in partials)
    warning = sum(p["warning"] for p in partials)
    critical = sum(p["critical"] for p in partials)
    max_loading_sum = sum(p["max_loading_sum"] for p in partials)
    losses_sum = sum(p["losses_sum"] for p in partials)
    worst_loading = max((p["worst_loading"] for p in partials), default=0.0)

    overload_by_line = {ln.id: 0 for ln in lines}
    for part in partials:
        for line_id, count in part["overload_by_line"].items():
            overload_by_line[line_id] += count

    return {
        "n_scenarios": total,
        "num_processes": num_processes,
        "elapsed_sec": elapsed,
        "stable_count": stable,
        "warning_count": warning,
        "critical_count": critical,
        "stable_pct": round((stable / total) * 100.0, 1) if total else 0.0,
        "warning_pct": round((warning / total) * 100.0, 1) if total else 0.0,
        "critical_pct": round((critical / total) * 100.0, 1) if total else 0.0,
        "avg_max_loading_pct": round(max_loading_sum / total, 1) if total else 0.0,
        "avg_losses_mw": round(losses_sum / total, 2) if total else 0.0,
        "worst_loading_pct": round(worst_loading, 1),
        "overload_by_line": overload_by_line,
    }


def run_benchmark(nodes, lines, n_scenarios=4000, worker_counts=(1, 2, 4), cos_phi=0.95):
    """Compara timpul de executie intre 1 proces  si mai multe procese."""
    results = []
    last_mc = None
    seq_time = None

    for w in worker_counts:
        mc = run_monte_carlo_parallel(
            nodes, lines, n_scenarios=n_scenarios, num_processes=w, cos_phi=cos_phi
        )
        if seq_time is None:
            seq_time = mc["elapsed_sec"]

        speedup = round(seq_time / mc["elapsed_sec"], 2) if mc["elapsed_sec"] > 0 else 1.0
        results.append({
            "processes": w,
            "elapsed_sec": mc["elapsed_sec"],
            "speedup": speedup,
        })
        last_mc = mc

    return results, last_mc


if __name__ == "__main__":
    nodes, lines = create_default_grid()

    print("=== Analiza de contingenta N-1 ===")
    n1 = run_n1_analysis(nodes, lines)
    for sc in n1["scenarios"][:5]:
        print(
            f"Cadere {sc['tripped_line']} ({sc['corridor']}): "
            f"MaxLine {sc['max_loading_pct']:>5.1f}% pe {sc['most_loaded_line']} | {sc['grid_status']}"
        )

    print("\n=== Benchmark Monte Carlo (6000 scenarii) ===")
    bench, mc = run_benchmark(nodes, lines, n_scenarios=6000, worker_counts=(1, 2, 4))
    for row in bench:
        print(f"Procese: {row['processes']} | Timp: {row['elapsed_sec']}s | Speedup: {row['speedup']}x")

    print(
        f"\nDistributie stari: STABLE {mc['stable_pct']}% | "
        f"WARNING {mc['warning_pct']}% | CRITICAL {mc['critical_pct']}%"
    )