# Chorus Protocol

**Consensus by synchronisation.** No leader, no election, no votes: every
node is an oscillator with a phase, phases pull on each other
(Kuramoto coupling, or firefly-style pulse kicks), and when the phases lock
the network has a quorum. Split the coupling and you get split-brain in its
most literal form — two choruses flashing at different phases.

> Simulation throughout. This is a research toy exploring whether
> synchronisation can stand in for agreement, measured honestly against a
> leader-election baseline. It is not a consensus protocol you should run.

**Live demo:** https://geltraxgt.github.io/chorus-protocol/
**Spec:** [SPEC.md](SPEC.md) (RFC-style, explicitly not IETF)

![Fireflies locked in phase, quorum declared](docs/screenshots/demo.png)
![Split-brain: two choruses at different phases](docs/screenshots/split-brain.png)
![The chorus forming](docs/screenshots/sync.gif)

## How it works

- Each of 40 nodes has a phase θ and a natural frequency ω. In **Kuramoto
  mode** phases pull toward the mean field: `dθ/dt = ω + K·R·sin(ψ − θ)`.
  In **pulse mode** a node flashes when its phase wraps and the flash kicks
  neighbours' phases (advance the late, delay the early).
- The **order parameter** R ∈ [0, 1] measures lock: R = 1 is every phase
  identical, R ≈ 0 is scattered.
- **Quorum** = R ≥ 0.90 sustained, with a strict majority of nodes alive.
  Sync time is the first tick R ≥ 0.90 holds for 20 ticks.
- **Clusters** are groups of alive nodes sharing a phase; ≥ 2 tight
  clusters is split-brain, counted in ticks.
- The baseline is a simplified **leader election** (heartbeats, randomised
  deadlines, votes within the reachable component) facing the identical
  seeded fault schedule.

## Benchmark (real run, means over 5 seeds, 600 ticks)

Full data: [bench/results.json](bench/results.json). Reproduce with
`./bin/chorus bench`.

| scenario | chorus sync | chorus quorum | chorus split ticks | leader time | leader quorum | leader split ticks |
|---|---:|---:|---:|---:|---:|---:|
| stable | 46.0 | 0.925 | 0.4 | 8.2 | 0.988 | 0.0 |
| churn | 44.8 | 0.675 | 0.4 | 8.2 | 0.949 | 0.0 |
| partition | 46.0 | 0.456 | 247.2 | 8.2 | 0.321 | 391.4 |
| heterogeneous | never (0/5) | 0.000 | 0.4 | 8.2 | 0.988 | 0.0 |
| noise | 217.2 (4/5) | 0.431 | 0.0 | 8.2 | 0.988 | 0.0 |

### Honest reading

- **The leader wins almost everywhere.** It reaches quorum ~6× faster when
  stable (8 vs 46 ticks) and holds quorum far better under churn
  (0.949 vs 0.675), heterogeneity (0.988 vs 0.000 — past critical coupling
  the chorus *never* locks), and noise (0.988 vs 0.431).
- **Partition is the one scenario where the chorus looks better** — higher
  quorum fraction (0.456 vs 0.321) and fewer split-brain ticks (247 vs
  391) — and even that needs an asterisk: phase quorum is
  **partition-blind**. The chorus has no membership view; when the two
  halves' mean frequencies happen to nearly match, R stays high through a
  20/20 partition and the "quorum" is partly an artefact of slow drift,
  not knowledge. The leader baseline at least *knows* it is split (two
  leaders, counted).
- **Synchronisation is not agreement.** Phase-locking says nodes share a
  rhythm; it says nothing about agreeing on a value, an order, or a log.
  There is no safety proof here and no Byzantine tolerance — a node lying
  about its phase (or flashing constantly) is unhandled; see SPEC.md
  security considerations.
- **Pulse vs message counts are not apples-to-apples** (~386 pulses vs
  ~5,881 leader messages in stable): pulses are broadcasts emitted,
  leader messages are per-recipient deliveries. Quoted for shape, not as
  a 15× win.
- Ring topology settles into twisted waves (local alignment, low global
  R); pulse mode converges slower than Kuramoto at equal coupling; noise
  inflates pulse counts. The leader baseline itself is simplified
  (component-majority election, optimistic heal) — documented in
  `chorus/core.py`.

## Run it

```sh
./bin/chorus demo                          # text run: R trace, quorum moments
./bin/chorus sync --scenario partition     # one scenario as JSON
./bin/chorus bench                         # regenerate bench/results.json
python3 -m unittest discover -s tests      # test suite
```

Exit codes: 0 success, 2 usage/refusal, 1 failure. Python 3.10+, stdlib
only. The [web demo](web/) is self-contained (zero external resources);
its JS mirrors the core qualitatively, labelled as such.

## Layout

- `chorus/core.py` — simulation: `ChorusNetwork`, `LeaderBaseline`,
  `run_scenario`, `SCENARIOS`
- `chorus/cli.py`, `bin/chorus` — CLI
- `bench/benchmark.py` — benchmark (refuses rather than fabricates)
- `web/` — firefly demo; `index.html` redirects to it
- `SPEC.md` — protocol specification and honest limits
- `CONTRACT.md` — the binding slice contract this was built against

## Future work

Value agreement layered on phase-lock (does the rhythm buy anything once
you still need a log?), authenticated pulses, delay/loss in the coupling,
adaptive coupling strength, second implementation against SPEC.md.

MIT licensed. Part of the crazy-concepts series: spec, working
implementation, honest benchmark, losses included.
