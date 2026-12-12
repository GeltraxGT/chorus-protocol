import importlib.util
import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin", "chorus")
RESULTS = os.path.join(ROOT, "bench", "results.json")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

try:
    import chorus.core  # noqa: F401

    CORE_PRESENT = True
except ImportError:
    CORE_PRESENT = False


def run_cli(*args):
    return subprocess.run(
        [sys.executable, BIN, *args],
        capture_output=True, text=True, timeout=120,
    )


def load_benchmark():
    path = os.path.join(ROOT, "bench", "benchmark.py")
    spec = importlib.util.spec_from_file_location("chorus_benchmark_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UsageTest(unittest.TestCase):
    def test_no_args_is_usage_exit_2(self):
        proc = run_cli()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("usage", proc.stderr.lower())

    def test_unknown_command_exit_2(self):
        self.assertEqual(run_cli("sing").returncode, 2)

    def test_unknown_option_exit_2(self):
        self.assertEqual(run_cli("demo", "--loud").returncode, 2)

    def test_bad_seed_exit_2(self):
        self.assertEqual(run_cli("sync", "--seed", "abc").returncode, 2)

    def test_nonpositive_ticks_exit_2(self):
        self.assertEqual(run_cli("demo", "--ticks", "0").returncode, 2)

    def test_help_exit_0(self):
        proc = run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("demo", proc.stdout)

    def test_bin_is_executable(self):
        self.assertTrue(os.access(BIN, os.X_OK))


@unittest.skipIf(CORE_PRESENT, "core present; refusal path not applicable")
class CoreAbsentRefusalTest(unittest.TestCase):
    def test_demo_sync_bench_refuse_exit_2(self):
        for args in (("demo",), ("sync",), ("bench",)):
            proc = run_cli(*args)
            self.assertEqual(proc.returncode, 2, args)
            self.assertIn("absent", proc.stderr)

    def test_bench_does_not_fabricate_results(self):
        before = None
        if os.path.exists(RESULTS):
            with open(RESULTS, "rb") as fh:
                before = fh.read()
        proc = run_cli("bench")
        self.assertEqual(proc.returncode, 2)
        if before is None:
            self.assertFalse(os.path.exists(RESULTS))
        else:
            with open(RESULTS, "rb") as fh:
                self.assertEqual(fh.read(), before)

    def test_benchmark_script_refuses_exit_2(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "bench", "benchmark.py")],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("absent", proc.stderr)


class AggregateTest(unittest.TestCase):
    """Aggregation math is pure; test it with synthetic run dicts."""

    def _run(self, sync_time, time_to_leader):
        return {
            "scenario": "stable", "seed": 1, "ticks": 600,
            "chorus": {
                "sync_time": sync_time, "final_R": 0.95,
                "quorum_fraction": 0.5, "pulses": 100,
                "max_clusters": 2, "split_brain_ticks": 10,
            },
            "leader": {
                "time_to_leader": time_to_leader, "quorum_fraction": 0.9,
                "messages": 500, "split_brain_ticks": 0, "elections": 1,
            },
        }

    def test_none_sync_time_handled_honestly(self):
        bench = load_benchmark()
        agg = bench.aggregate([self._run(100, 5), self._run(None, None)])
        self.assertEqual(agg["chorus"]["sync_time_mean"], 100.0)
        self.assertEqual(agg["chorus"]["synced_fraction"], 0.5)
        self.assertEqual(agg["leader"]["time_to_leader_mean"], 5.0)
        self.assertEqual(agg["leader"]["leader_fraction"], 0.5)

    def test_never_synced_mean_is_none_not_fabricated(self):
        bench = load_benchmark()
        agg = bench.aggregate([self._run(None, None)])
        self.assertIsNone(agg["chorus"]["sync_time_mean"])
        self.assertEqual(agg["chorus"]["synced_fraction"], 0.0)

    def test_at_least_five_seeds(self):
        bench = load_benchmark()
        self.assertGreaterEqual(len(bench.SEEDS), 5)


@unittest.skipUnless(CORE_PRESENT, "chorus.core absent (Slice A not merged)")
class CorePresentSmokeTest(unittest.TestCase):
    def test_sync_prints_json_result(self):
        proc = run_cli("sync", "--scenario", "stable", "--seed", "42",
                       "--ticks", "60")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual(result["scenario"], "stable")
        self.assertIn("chorus", result)
        self.assertIn("leader", result)
        self.assertIn("sync_time", result["chorus"])

    def test_sync_unknown_scenario_exit_2(self):
        proc = run_cli("sync", "--scenario", "nope")
        self.assertEqual(proc.returncode, 2)

    def test_demo_short_run(self):
        proc = run_cli("demo", "--seed", "42", "--ticks", "30")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("R=", proc.stdout)


if __name__ == "__main__":
    unittest.main()
