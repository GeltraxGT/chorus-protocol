"""Tests for chorus.core (Slice A).

Run: python3 -m unittest discover -s tests
"""

import math
import unittest

from chorus.core import (
    ChorusNetwork,
    LeaderBaseline,
    SCENARIOS,
    run_scenario,
    _fault_schedule,
)

TWO_PI = 2.0 * math.pi


def stepped(net, ticks):
    for _ in range(ticks):
        net.step()
    return net


class ChorusSyncTest(unittest.TestCase):
    def test_stable_sync_converges_high_R(self):
        net = stepped(ChorusNetwork(seed=42), 300)
        self.assertGreater(net.order_parameter(), 0.95)
        self.assertTrue(net.is_quorum())
        self.assertEqual(len(net.clusters()), 1)

    def test_order_parameter_and_phase_bounds(self):
        net = ChorusNetwork(n=25, seed=7)
        for _ in range(200):
            events = net.step()
            self.assertGreaterEqual(net.order_parameter(), 0.0)
            self.assertLessEqual(net.order_parameter(), 1.0)
            self.assertGreaterEqual(net.mean_phase(), 0.0)
            self.assertLess(net.mean_phase(), TWO_PI)
            self.assertEqual(events["tick"], net.tick)
        for phase in net.phases():
            self.assertGreaterEqual(phase, 0.0)
            self.assertLess(phase, TWO_PI)

    def test_step_events_and_pulse_accounting(self):
        net = ChorusNetwork(seed=42)
        total_flashes = 0
        for _ in range(200):
            events = net.step()
            self.assertEqual(
                set(events),
                {"tick", "flashing", "flashes", "total_pulses", "alive",
                 "order_parameter"})
            self.assertEqual(events["flashes"], len(events["flashing"]))
            total_flashes += events["flashes"]
        self.assertEqual(net.pulses, total_flashes)
        self.assertGreater(net.pulses, 0)
        self.assertEqual(net.tick, 200)

    def test_determinism_same_seed(self):
        a = stepped(ChorusNetwork(seed=123), 150)
        b = stepped(ChorusNetwork(seed=123), 150)
        self.assertEqual(a.phases(), b.phases())
        self.assertEqual(a.pulses, b.pulses)
        c = stepped(ChorusNetwork(seed=124), 150)
        self.assertNotEqual(a.phases(), c.phases())

    def test_zero_coupling_does_not_sync(self):
        net = stepped(ChorusNetwork(coupling=0.0, seed=42), 300)
        self.assertLess(net.order_parameter(), 0.9)
        self.assertFalse(net.is_quorum())

    def test_ring_topology_runs_and_pulses(self):
        net = stepped(ChorusNetwork(topology="ring", seed=42), 300)
        self.assertGreater(net.pulses, 0)
        self.assertGreaterEqual(net.order_parameter(), 0.0)
        self.assertLessEqual(net.order_parameter(), 1.0)
        self.assertEqual(net.alive_count(), 40)

    def test_pulse_mode_emits_pulses_and_syncs(self):
        net = ChorusNetwork(mode="pulse", seed=42)
        r_start = net.order_parameter()
        stepped(net, 600)
        self.assertGreater(net.pulses, 100)
        self.assertGreater(net.order_parameter(), 0.7)
        self.assertGreater(net.order_parameter(), r_start)

    def test_pulse_mode_ring_emits_pulses(self):
        net = stepped(
            ChorusNetwork(mode="pulse", topology="ring", seed=42), 300)
        self.assertGreater(net.pulses, 0)

    def test_noise_mode_runs(self):
        net = stepped(ChorusNetwork(noise=0.18, seed=42), 300)
        self.assertLessEqual(net.order_parameter(), 1.0)
        self.assertGreater(net.pulses, 0)


class ChorusFaultTest(unittest.TestCase):
    def test_kill_and_revive(self):
        net = stepped(ChorusNetwork(seed=42), 100)
        net.kill(3)
        self.assertEqual(net.alive_count(), 39)
        self.assertIsNone(net.phases()[3])
        net.kill(3)  # idempotent
        self.assertEqual(net.alive_count(), 39)
        net.revive(3)
        self.assertEqual(net.alive_count(), 40)
        self.assertIsNotNone(net.phases()[3])
        self.assertGreaterEqual(net.phases()[3], 0.0)
        self.assertLess(net.phases()[3], TWO_PI)

    def test_revive_live_node_is_noop(self):
        net = stepped(ChorusNetwork(seed=42), 50)
        before = net.phases()[5]
        net.revive(5)
        self.assertEqual(net.phases()[5], before)

    def test_quorum_requires_alive_majority(self):
        net = stepped(ChorusNetwork(seed=42), 300)
        self.assertTrue(net.is_quorum())
        for i in range(19):
            net.kill(i)
        self.assertEqual(net.alive_count(), 21)
        self.assertTrue(net.is_quorum())  # 21/40 is a majority, R still high
        net.kill(19)
        self.assertEqual(net.alive_count(), 20)
        self.assertFalse(net.is_quorum())  # 20/40 is not a majority

    def test_all_dead(self):
        net = ChorusNetwork(n=5, seed=1)
        for i in range(5):
            net.kill(i)
        self.assertEqual(net.alive_count(), 0)
        self.assertEqual(net.order_parameter(), 0.0)
        self.assertEqual(net.mean_phase(), 0.0)
        self.assertEqual(net.clusters(), [])
        self.assertFalse(net.is_quorum())
        stepped(net, 10)  # stepping an empty network must not crash
        self.assertEqual(net.pulses, 0)

    def test_partition_creates_two_clusters_then_heal_resyncs(self):
        net = ChorusNetwork(freq_spread=0.25, seed=42)
        stepped(net, 150)
        self.assertGreater(net.order_parameter(), 0.9)
        net.partition([list(range(20)), list(range(20, 40))])
        max_clusters = 0
        min_r = 1.0
        for _ in range(400):
            net.step()
            max_clusters = max(max_clusters, len(net.clusters()))
            min_r = min(min_r, net.order_parameter())
        self.assertGreaterEqual(max_clusters, 2)
        self.assertLess(min_r, 0.85)  # the two choruses drift apart
        net.heal()
        stepped(net, 200)
        self.assertGreater(net.order_parameter(), 0.9)
        self.assertTrue(net.is_quorum())

    def test_partition_unlisted_nodes_isolated(self):
        net = ChorusNetwork(n=10, seed=3)
        net.partition([[0, 1, 2], [3, 4, 5]])
        stepped(net, 50)  # nodes 6..9 isolated; must not crash
        self.assertEqual(net.alive_count(), 10)
        net.heal()
        stepped(net, 50)
        self.assertEqual(net.tick, 100)

    def test_clusters_partition_alive_set(self):
        net = ChorusNetwork(seed=9)
        net.kill(0)
        net.kill(1)
        clusters = net.clusters()
        members = [i for cluster in clusters for i in cluster]
        self.assertEqual(sorted(members), list(range(2, 40)))
        for cluster in clusters:
            self.assertEqual(cluster, sorted(cluster))


class ChorusValidationTest(unittest.TestCase):
    def test_invalid_constructor_args(self):
        for kwargs in ({"n": 0}, {"n": -3}, {"coupling": -1.0},
                       {"freq_spread": -0.1}, {"noise": -0.5},
                       {"topology": "star"}, {"mode": "gossip"},
                       {"coupling": float("inf")},
                       {"freq_spread": float("nan")}):
            with self.assertRaises((ValueError, TypeError), msg=str(kwargs)):
                ChorusNetwork(**kwargs)
        with self.assertRaises(TypeError):
            ChorusNetwork(n=40.5)
        with self.assertRaises(TypeError):
            ChorusNetwork(seed=1.5)
        with self.assertRaises(TypeError):
            ChorusNetwork(n=True)

    def test_invalid_node_index(self):
        net = ChorusNetwork(n=10, seed=1)
        with self.assertRaises(IndexError):
            net.kill(10)
        with self.assertRaises(IndexError):
            net.revive(-1)
        with self.assertRaises(TypeError):
            net.kill(1.5)

    def test_invalid_partition(self):
        net = ChorusNetwork(n=10, seed=1)
        for groups in ([], [[]], [[0, 1], [1, 2]], [[0, 99]], [[0], []]):
            with self.assertRaises((ValueError, TypeError, IndexError),
                                   msg=str(groups)):
                net.partition(groups)

    def test_invalid_threshold_and_tolerance(self):
        net = ChorusNetwork(seed=1)
        with self.assertRaises(ValueError):
            net.is_quorum(threshold=1.5)
        with self.assertRaises(ValueError):
            net.is_quorum(threshold=-0.1)
        with self.assertRaises(ValueError):
            net.clusters(tolerance=-0.1)


class LeaderTest(unittest.TestCase):
    def test_elects_single_leader_with_quorum(self):
        base = LeaderBaseline(seed=42)
        first_leader_tick = None
        for _ in range(60):
            base.step()
            if base.leaders() and first_leader_tick is None:
                first_leader_tick = base.tick
        self.assertIsNotNone(first_leader_tick)
        self.assertLessEqual(first_leader_tick, 30)
        self.assertEqual(len(base.leaders()), 1)
        self.assertTrue(base.has_quorum())
        self.assertGreater(base.messages, 0)
        self.assertGreaterEqual(base.elections, 1)

    def test_step_events(self):
        base = LeaderBaseline(seed=42)
        total = 0
        for _ in range(50):
            events = base.step()
            self.assertEqual(
                set(events),
                {"tick", "leaders", "messages", "total_messages",
                 "elections", "alive"})
            total += events["messages"]
        self.assertEqual(base.messages, total)
        self.assertEqual(base.tick, 50)

    def test_determinism_same_seed(self):
        a = stepped(LeaderBaseline(seed=77), 150)
        b = stepped(LeaderBaseline(seed=77), 150)
        self.assertEqual(a.leaders(), b.leaders())
        self.assertEqual(a.messages, b.messages)
        self.assertEqual(a.elections, b.elections)

    def test_kill_leader_elects_replacement(self):
        base = stepped(LeaderBaseline(seed=42), 60)
        old_leader = base.leaders()[0]
        base.kill(old_leader)
        self.assertEqual(base.leaders(), [])
        self.assertFalse(base.has_quorum())
        stepped(base, 60)
        self.assertEqual(len(base.leaders()), 1)
        self.assertNotEqual(base.leaders()[0], old_leader)
        self.assertTrue(base.has_quorum())

    def test_partition_split_brain_and_heal(self):
        base = stepped(LeaderBaseline(seed=42), 60)
        self.assertEqual(len(base.leaders()), 1)
        base.partition([list(range(20)), list(range(20, 40))])
        stepped(base, 60)
        self.assertEqual(len(base.leaders()), 2)  # split-brain
        self.assertFalse(base.has_quorum())  # neither half is a majority
        base.heal()
        stepped(base, 30)
        self.assertEqual(len(base.leaders()), 1)
        self.assertTrue(base.has_quorum())

    def test_majority_partition_keeps_quorum(self):
        base = stepped(LeaderBaseline(seed=42), 60)
        base.partition([list(range(30)), list(range(30, 40))])
        stepped(base, 60)
        self.assertEqual(len(base.leaders()), 2)
        self.assertTrue(base.has_quorum())  # 30/40 component has a leader

    def test_kill_revive_and_majority_loss(self):
        base = stepped(LeaderBaseline(seed=42), 60)
        leader = base.leaders()[0]
        victims = [i for i in range(40) if i != leader][:25]
        for i in victims:
            base.kill(i)
        self.assertEqual(base.alive_count(), 15)
        stepped(base, 20)
        self.assertFalse(base.has_quorum())  # 15/40 is not a majority
        for i in victims:
            base.revive(i)
        stepped(base, 60)
        self.assertEqual(base.alive_count(), 40)
        self.assertTrue(base.has_quorum())

    def test_revive_dead_leader_joins_as_follower(self):
        base = stepped(LeaderBaseline(seed=42), 60)
        old_leader = base.leaders()[0]
        base.kill(old_leader)
        stepped(base, 60)
        base.revive(old_leader)
        stepped(base, 30)
        self.assertEqual(len(base.leaders()), 1)
        self.assertTrue(base.has_quorum())

    def test_invalid_args(self):
        with self.assertRaises(ValueError):
            LeaderBaseline(n=0)
        with self.assertRaises(TypeError):
            LeaderBaseline(seed="x")
        base = LeaderBaseline(n=10, seed=1)
        with self.assertRaises(IndexError):
            base.kill(10)
        with self.assertRaises((ValueError, IndexError)):
            base.partition([[0, 1], [1, 2]])


class ScenarioTest(unittest.TestCase):
    def test_scenarios_tuple(self):
        self.assertEqual(
            SCENARIOS,
            ("stable", "churn", "partition", "heterogeneous", "noise"))

    def test_result_shape_all_scenarios(self):
        for name in SCENARIOS:
            result = run_scenario(name, seed=42, ticks=150)
            self.assertEqual(set(result),
                             {"scenario", "seed", "ticks", "chorus", "leader"})
            self.assertEqual(result["scenario"], name)
            self.assertEqual(result["seed"], 42)
            self.assertEqual(result["ticks"], 150)
            self.assertEqual(
                set(result["chorus"]),
                {"sync_time", "final_R", "quorum_fraction", "pulses",
                 "max_clusters", "split_brain_ticks"})
            self.assertEqual(
                set(result["leader"]),
                {"time_to_leader", "quorum_fraction", "messages",
                 "split_brain_ticks", "elections"})
            chorus, leader = result["chorus"], result["leader"]
            self.assertGreaterEqual(chorus["final_R"], 0.0)
            self.assertLessEqual(chorus["final_R"], 1.0)
            for fraction in (chorus["quorum_fraction"],
                             leader["quorum_fraction"]):
                self.assertGreaterEqual(fraction, 0.0)
                self.assertLessEqual(fraction, 1.0)
            self.assertTrue(chorus["sync_time"] is None
                            or 1 <= chorus["sync_time"] <= 150)
            self.assertTrue(leader["time_to_leader"] is None
                            or 1 <= leader["time_to_leader"] <= 150)
            self.assertGreater(chorus["pulses"], 0)
            self.assertGreater(leader["messages"], 0)
            self.assertGreaterEqual(chorus["max_clusters"], 1)
            self.assertGreaterEqual(chorus["split_brain_ticks"], 0)
            self.assertGreaterEqual(leader["split_brain_ticks"], 0)

    def test_stable_scenario(self):
        result = run_scenario("stable", seed=42, ticks=600)
        self.assertIsNotNone(result["chorus"]["sync_time"])
        self.assertLess(result["chorus"]["sync_time"], 150)
        self.assertGreater(result["chorus"]["final_R"], 0.95)
        self.assertGreater(result["chorus"]["quorum_fraction"], 0.85)
        self.assertEqual(result["chorus"]["split_brain_ticks"], 0)
        self.assertIsNotNone(result["leader"]["time_to_leader"])
        self.assertGreater(result["leader"]["quorum_fraction"], 0.95)
        self.assertEqual(result["leader"]["split_brain_ticks"], 0)

    def test_partition_scenario_split_brain_both(self):
        result = run_scenario("partition", seed=42, ticks=600)
        self.assertGreater(result["chorus"]["split_brain_ticks"], 50)
        self.assertGreaterEqual(result["chorus"]["max_clusters"], 2)
        self.assertLess(result["chorus"]["quorum_fraction"], 0.6)
        self.assertGreater(result["leader"]["split_brain_ticks"], 100)
        self.assertLess(result["leader"]["quorum_fraction"], 0.5)

    def test_heterogeneous_chorus_struggles(self):
        result = run_scenario("heterogeneous", seed=42, ticks=600)
        self.assertIsNone(result["chorus"]["sync_time"])
        self.assertLess(result["chorus"]["quorum_fraction"], 0.1)
        self.assertLess(result["chorus"]["final_R"], 0.9)
        # The leader baseline does not care about oscillator frequencies.
        self.assertGreater(result["leader"]["quorum_fraction"], 0.95)

    def test_noise_chorus_struggles(self):
        noisy = run_scenario("noise", seed=42, ticks=600)
        stable = run_scenario("stable", seed=42, ticks=600)
        self.assertLess(noisy["chorus"]["quorum_fraction"],
                        stable["chorus"]["quorum_fraction"] - 0.2)
        self.assertGreater(noisy["leader"]["quorum_fraction"], 0.95)

    def test_churn_chorus_loses_quorum_time(self):
        result = run_scenario("churn", seed=42, ticks=600)
        self.assertLess(result["chorus"]["quorum_fraction"], 0.85)
        self.assertLess(result["chorus"]["quorum_fraction"],
                        result["leader"]["quorum_fraction"])
        self.assertGreater(result["chorus"]["final_R"], 0.9)

    def test_determinism_same_seed_same_result(self):
        a = run_scenario("partition", seed=99, ticks=300)
        b = run_scenario("partition", seed=99, ticks=300)
        self.assertEqual(a, b)
        c = run_scenario("churn", seed=99, ticks=300)
        d = run_scenario("churn", seed=99, ticks=300)
        self.assertEqual(c, d)

    def test_fault_schedule_shared_and_well_formed(self):
        # One schedule object is applied to both systems in run_scenario;
        # here we pin its shape: deterministic, partition covers all nodes,
        # churn never drops the alive count to a minority.
        schedule = _fault_schedule("partition", seed=42, ticks=600)
        self.assertEqual(schedule, _fault_schedule("partition", 42, 600))
        actions = [a for acts in schedule.values() for a in acts]
        partitions = [arg for action, arg in actions if action == "partition"]
        self.assertEqual(len(partitions), 1)
        members = sorted(i for group in partitions[0] for i in group)
        self.assertEqual(members, list(range(40)))
        self.assertIn(("heal", None), actions)

        churn = _fault_schedule("churn", seed=42, ticks=600)
        alive = 40
        for tick in sorted(churn):
            for action, _arg in churn[tick]:
                alive += -1 if action == "kill" else 1
            self.assertGreater(alive, 20)

        self.assertEqual(_fault_schedule("stable", 42, 600), {})

    def test_invalid_scenario_args(self):
        with self.assertRaises(ValueError):
            run_scenario("chaos")
        with self.assertRaises(ValueError):
            run_scenario("stable", ticks=0)
        with self.assertRaises(TypeError):
            run_scenario("stable", seed=1.5)
        with self.assertRaises(TypeError):
            run_scenario("stable", ticks="600")


if __name__ == "__main__":
    unittest.main()
