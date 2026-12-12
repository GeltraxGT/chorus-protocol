# Chorus Protocol — binding contract (crazy slate 5)

Consensus by synchronisation: firefly/Kuramoto phase coupling. Nodes pulse
and align without a leader; quorum when phases lock; split-brain appears as
two choruses singing at different phases. Python stdlib only. Simulation,
labelled everywhere. Honest losses in README — no fabricated numbers.

## Slices and file ownership

- **Slice A (core)** owns `chorus/__init__.py`, `chorus/core.py`,
  `tests/test_core.py`. Nothing else.
- **Slice B (SPEC + benchmark + CLI)** owns `SPEC.md`, `bench/benchmark.py`,
  `chorus/cli.py`, `bin/chorus` (executable), `tests/test_cli.py`.
  `bench/results.json` is generated at integration against the merged core;
  the benchmark must refuse (exit 2) rather than fabricate if the core is
  absent. Nothing else.
- **Slice C (demo)** owns `index.html` (root redirect), `web/index.html`,
  `web/chorus.js`, `tests/test_demo.py`. Nothing else.
- Integration owns `README.md`, `bench/results.json`, `docs/screenshots/`.

## Core API (Slice A must provide exactly this surface; B and C rely on it)

```python
from chorus.core import ChorusNetwork, LeaderBaseline, run_scenario, SCENARIOS

net = ChorusNetwork(n=40, coupling=1.2, freq_spread=0.1, topology="full",
                    mode="kuramoto", seed=42)
# topology: "full" | "ring"; mode: "kuramoto" | "pulse"
net.step()                      # advance one tick; returns dict of events
net.order_parameter()           # float R in [0, 1]
net.mean_phase()                # float radians in [0, 2*pi)
net.phases()                    # list[float|None], None for dead nodes
net.alive_count()               # int
net.is_quorum(threshold=0.9)    # R >= threshold and alive majority of n
net.clusters(tolerance=0.35)    # list[list[int]] phase clusters of alive nodes
net.kill(i); net.revive(i)      # churn primitives (revive: random phase)
net.partition(groups)           # groups: list[list[int]]; coupling only inside
net.heal()                      # remove partition
net.pulses                      # int, total flash events emitted so far
net.tick                        # int

base = LeaderBaseline(n=40, seed=42)
base.step()                     # heartbeat/election tick
base.kill(i); base.revive(i)
base.partition(groups); base.heal()
base.leaders()                  # list[int], one per connected component w/ leader
base.has_quorum()               # a leader exists whose component is a majority
base.messages                   # int, total protocol messages so far
base.tick                       # int

SCENARIOS  # tuple of names: "stable", "churn", "partition", "heterogeneous", "noise"
run_scenario(name, seed=42, ticks=600) -> dict with keys:
  scenario, seed, ticks,
  chorus: {sync_time (int|None, first tick R>=0.9 sustained 20 ticks),
           final_R, quorum_fraction, pulses, max_clusters, split_brain_ticks},
  leader: {time_to_leader (int|None), quorum_fraction, messages,
           split_brain_ticks (ticks with >1 leader), elections}
```

Deterministic per seed. No `eval`, no network, no wall-clock dependence in
results (tick counts only). Frequencies centred so mean phase drift is
comparable across modes; document the model honestly in docstrings.

## Benchmark (Slice B)

`bench/benchmark.py` runs every scenario in `SCENARIOS` over >= 5 seeds,
writes `bench/results.json` (means per scenario), prints a table. Metrics:
sync time, quorum fraction under churn/partitions, split-brain ticks,
message/pulse counts — chorus vs leader election. State where chorus loses
(e.g. exact agreement, heterogeneous frequencies, message counting is not
apples-to-apples) in SPEC.md and leave README wording to integration.

## CLI (Slice B)

`bin/chorus demo|bench|sync [--scenario NAME] [--seed N]`
Exit codes: 0 success, 2 usage/refusal (incl. core absent), 1 failure.
`demo` prints a short text run (R over time, quorum moments). `sync` prints
one scenario result as JSON.

## Demo (Slice C)

Self-contained `web/` (zero external resources): canvas of fireflies whose
brightness follows phase; order-parameter meter; quorum indicator in words;
controls for coupling, partition toggle (two choruses visibly split),
churn button, pause. Honest "in-browser simulation" label. Loading state,
keyboard operable, `prefers-reduced-motion` respected, status in words not
colour alone. JS mirrors the core rules qualitatively (labelled as such).

## Rules for everyone

- GeltraxGT only; never touch Geltrax69. No backdating. No credentials in
  code, commits, or logs.
- Tests: `python3 -m unittest discover -s tests` must pass on 3.10 + 3.12.
  Tests for absent sibling slices must skip, not fail.
- Push branch with `~/workspace/ci-healer-tools/api_push.py <clone> <branch>
  chorus-protocol`, open a PR, merge only after green CI.
- Identity: GeltraxGT <88043201+GeltraxGT@users.noreply.github.com>.
