import copy
import unittest

from core.contingency import run_monte_carlo_parallel, run_n1_analysis
from core.grid_model import create_default_grid, solve_power_flow
from core.telemetry import collect_telemetry_snapshot, simulate_24h


class TestGridPulse(unittest.TestCase):
    def setUp(self):
        self.nodes, self.lines = create_default_grid()

    def test_default_grid_structure(self):
        self.assertEqual(len(self.nodes), 8)
        self.assertEqual(len(self.lines), 11)

    def test_power_flow_basic_results(self):
        res = solve_power_flow(self.nodes, self.lines)
        self.assertEqual(len(res["line_results"]), 11)
        self.assertGreater(res["total_losses_mw"], 0.0)
        self.assertEqual(res["isolated_nodes"], [])
        self.assertTrue(48.5 <= res["frequency_hz"] <= 51.5)

    def test_isolated_node_detection(self):
        sim_lines = copy.deepcopy(self.lines)
        for ln in sim_lines:
            if ln.id in ("L01", "L10"):
                ln.active = False

        res = solve_power_flow(self.nodes, sim_lines)
        self.assertIn("LOAD_TM", res["isolated_nodes"])
        self.assertEqual(res["grid_status"], "CRITICAL")

    def test_multithreaded_telemetry_snapshot(self):
        readings, count = collect_telemetry_snapshot(self.nodes, hour=12, max_workers=4, seed=10)
        self.assertEqual(count, 8)
        self.assertEqual(len(readings), 8)
        self.assertGreater(readings["SOLAR_SUD"]["measured_mw"], 0.0)

    def test_simulate_24h_packets(self):
        sim = simulate_24h(self.nodes, self.lines, max_workers=4, seed=10)
        self.assertEqual(len(sim["hourly_data"]), 24)
        self.assertEqual(sim["total_packets"], 24 * 8)

    def test_n1_analysis_and_monte_carlo(self):
        n1 = run_n1_analysis(self.nodes, self.lines)
        self.assertEqual(len(n1["scenarios"]), 11)

        mc = run_monte_carlo_parallel(
            self.nodes, self.lines, n_scenarios=100, num_processes=2, seed=5
        )
        self.assertEqual(mc["n_scenarios"], 100)
        self.assertEqual(
            mc["stable_count"] + mc["warning_count"] + mc["critical_count"], 100
        )


if __name__ == "__main__":
    unittest.main()