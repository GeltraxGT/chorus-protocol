# Chorus Protocol — Specification

```
Crazy Slate 5                                          Chorus Protocol
Category: Experimental (simulation)                    2026-12-12

        Consensus by Synchronisation: Phase-Coupled Quorum
```

> **Status of this document.** This is an RFC-*style* design document for a
> research toy / simulation. It is **not** an IETF RFC, has not been through
> any standards process, and must not be cited as one. Nothing here is a
> production consensus protocol. All behaviour described is simulated in
> Python (standard library only); there is no networking code.

## Abstract

Chorus explores a different shape of "agreement": instead of electing a
leader and replicating a log, nodes behave like fireflies or coupled
oscillators. Each node carries a phase; coupling pulls neighbouring phases
together; when the population's phases lock, the system is said to have a
*quorum*. Split-brain is not an error code but a visible state — two
choruses singing at different phases. This document defines the phase
model, the order parameter, quorum, clusters, churn and partition
behaviour, and compares the idea honestly with leader election, including
where it loses.

## 1. Terminology

- **Node** — one simulated participant with a phase θ ∈ [0, 2π).
- **Phase** — position in the node's cycle. Phase 0 (equivalently 2π) is
  the flash point in pulse mode.
- **Pulse** — a flash event emitted when a node's phase wraps past 2π.
- **Coupling (K)** — strength with which a node is pulled toward the
  phases of its neighbours.
- **Order parameter (R)** — a scalar in [0, 1] measuring phase coherence
  (§3).
- **Quorum** — the locked state defined in §4. Note carefully: quorum here
  means *synchronised*, not *agreed on a value* (§10).
- **Cluster** — a maximal group of alive nodes whose phases lie within a
  tolerance of one another (§5).
- **Split-brain** — two or more clusters (choruses) coexisting at distinct
  phases, e.g. under partition (§5, §6).
- **Tick** — one discrete simulation step. All times in this project are
  tick counts; there is no wall-clock dependence in results.

## 2. Phase model

Each node *i* has a natural frequency ω_i. Frequencies are centred so the
mean phase drift is comparable across modes and scenarios. Two coupling
modes are defined; both are discretised to ticks.

### 2.1 Kuramoto mode (continuous coupling)

The classical Kuramoto model of coupled oscillators:

```
dθ_i/dt = ω_i + (K / N) · Σ_j sin(θ_j − θ_i)
```

where the sum runs over node *i*'s coupled neighbours (all alive nodes in
`full` topology, adjacent nodes in `ring` topology, and only same-group
nodes under partition — §6). The sine term is the whole trick: a neighbour
slightly ahead pulls you forward, a neighbour slightly behind pulls you
back, and a neighbour exactly opposite exerts no net pull. Above a
critical coupling (which grows with the spread of natural frequencies),
the population spontaneously phase-locks; below it, phases drift and no
quorum forms. That threshold behaviour is real physics, not an artefact of
this simulation, and it is also a failure mode (§10).

### 2.2 Pulse mode (firefly coupling)

Nodes advance at their natural frequency and *flash* when their phase
wraps past 2π. A node that observes a neighbour's flash nudges its own
phase forward (the Mirollo–Strogatz integrate-and-fire picture, simplified).
Pulse mode communicates in discrete events — flashes — rather than
continuous phase knowledge, which makes it the more "protocol-like" of the
two: a flash is a message you can count, delay, drop, or forge (§9).

### 2.3 Determinism

A run is fully determined by its seed. Initial phases and frequency draws
come from a seeded generator; there is no `eval`, no network access, and
no wall-clock input to any reported result.

## 3. Order parameter

Coherence is measured by the Kuramoto order parameter:

```
R · e^{iΨ} = (1 / M) · Σ_{alive j} e^{iθ_j}
```

where *M* is the number of alive nodes, *R* ∈ [0, 1] is the degree of
synchronisation (1 = all phases identical, near 0 = phases scattered), and
Ψ is the mean phase. *R* is a population statistic: no single node "knows"
*R* without hearing from everyone, which matters for §10 — in this
simulation *R* is computed by the observer, and a real deployment would
need each node to estimate it from local observations.

## 4. Quorum definition

The network is in quorum when both hold:

1. **Coherence:** R ≥ 0.9 (the default threshold), and
2. **Majority:** alive nodes are a strict majority of the configured
   population *n*.

The majority clause prevents a small surviving fragment from declaring
quorum on its own — two perfectly synchronised nodes out of forty are a
duet, not a quorum.

For benchmarking, *sync time* is the first tick at which R ≥ 0.9 and stays
there for 20 consecutive ticks (sustained lock, not a transient crossing).
If that never happens within the run, sync time is reported as absent
(`None`) — never extrapolated, never replaced with the run length.

## 5. Clusters and split-brain

Alive nodes are grouped into clusters by phase proximity (default
tolerance 0.35 rad): nodes whose phases chain together within tolerance
form one cluster. One cluster ≈ one chorus. Two or more substantial
clusters at distinct phases is split-brain made visible: each side may be
internally coherent — each may even satisfy the coherence clause — while
the population as a whole does not agree on a phase.

This is the honest analogue of the leader-election failure where two
partitions each believe they hold leadership. The difference is legibility:
in Chorus, split-brain is a measurable geometric state (cluster count,
cluster sizes, phase separation) rather than an inference from timeouts.
Legibility is not safety, though — seeing the split does not prevent
either side from acting on its local lock (§10).

Benchmarks report `max_clusters` and `split_brain_ticks` (ticks spent with
more than one substantial cluster) so the split is quantified, not
anecdotal.

## 6. Churn and partition

- **Kill / revive.** A killed node stops advancing and stops coupling; its
  phase is reported as absent. A revived node re-enters at a random phase
  and must be pulled back into lock by coupling — rejoin is gradual, not a
  handshake. If deaths take alive nodes to half of *n* or below, quorum is
  impossible by definition (§4) until nodes revive.
- **Partition.** The population is divided into groups; coupling acts only
  within a group. Each group may lock internally at its own phase —
  the canonical way to manufacture split-brain (§5).
- **Heal.** Removing the partition restores cross-group coupling. The two
  choruses then either merge into one lock or, if coupling is too weak
  relative to frequency spread, continue drifting past each other. Healing
  is not guaranteed convergence; it is restored *opportunity* to converge.

## 7. Scenarios

The benchmark suite (see `bench/benchmark.py`) runs five named scenarios,
each over multiple seeds, for both Chorus and the leader baseline:

| Scenario        | What it stresses                                             |
|-----------------|--------------------------------------------------------------|
| `stable`        | No faults. Baseline time-to-lock vs time-to-leader.          |
| `churn`         | Nodes die and revive during the run.                         |
| `partition`     | Population split, then healed; split-brain ticks counted.   |
| `heterogeneous` | Wide natural-frequency spread; lock may never form.          |
| `noise`         | Perturbed phases; does lock survive / reform?                |

Scenario parameters live in the core implementation; this document defines
their intent. Results are generated at integration time into
`bench/results.json` from real runs — this specification contains no
benchmark numbers, and none should be quoted from anywhere except a
generated `results.json`.

## 8. Comparison with leader election

The baseline is a simplified leader-election protocol: nodes heartbeat, a
component elects a leader, quorum means a leader exists whose connected
component is a majority, and split-brain ticks are ticks with more than
one leader. It is a *baseline for comparison*, not a Raft/Paxos
implementation.

| Dimension              | Chorus (synchronisation)              | Leader election                     |
|------------------------|---------------------------------------|-------------------------------------|
| Agreement object       | A shared phase / timing               | A leader identity, then a log       |
| Agreement on values    | **No** — see §10                      | Yes, via replication                |
| Leader                 | None; symmetric                       | One per component                   |
| Quorum test            | R ≥ 0.9 and alive majority            | Majority component has a leader     |
| Split-brain            | Two phase clusters; directly measured | Two leaders; inferred from state    |
| Rejoin after churn     | Gradual phase pull-in                 | Catch-up replication                |
| Partition heal         | Choruses may merge (not guaranteed)   | Higher term wins; deterministic     |
| Communication counted  | Pulses (flashes)                      | Protocol messages (heartbeats etc.) |
| Failure flavour        | Fails to lock; lock is fuzzy          | Fails to elect; election is crisp   |

Where Chorus is genuinely interesting: no leader bottleneck or election
storm, graceful degradation (R falls continuously rather than flipping a
bit), and a split-brain state you can *see*. Where it loses, plainly:
exact agreement, value consensus, deterministic recovery, and any setting
where "mostly synchronised" is not good enough.

**Message counting is not apples-to-apples.** A pulse is a broadcast flash
observed by all neighbours; a heartbeat is a point-to-point message. Pulse
counts and message counts are reported side by side because both are "how
much the protocol talked", but a pulse in a real network would cost
roughly a broadcast, and Kuramoto mode as simulated assumes continuous
phase visibility that no real network provides for free. Any efficiency
claim built on comparing those two columns directly would be dishonest,
and this project does not make one.

## 9. Security considerations

Chorus as specified has **no authentication and no Byzantine tolerance**.
Known attack shapes, named so nobody mistakes the simulation for a secure
protocol:

- **Phase spoofing.** A node (or impostor) advertising a false phase drags
  neighbours toward it. Coupling is trust: every observed phase is
  believed.
- **Sybil pulses.** One attacker flashing as many identities multiplies its
  pull on the population. Pulse mode counts flashes, not verified senders,
  so apparent majority coherence can be manufactured.
- **Eclipse.** If an attacker controls all of a victim's observed
  neighbours, the victim locks to the attacker's phase while believing it
  is in quorum with the population.
- **Jamming.** Flooding flashes (or noise) prevents lock entirely — a
  denial of quorum that needs no sophistication, only volume. Conversely,
  a steady artificial flash train can *entrain* the population to an
  attacker-chosen rhythm.
- **Threshold gaming.** Because quorum is R ≥ 0.9, an attacker who can
  nudge R across the line controls the moments at which the system
  believes itself synchronised.

Mitigations (signed pulses, identity, rate limits, robust order-parameter
estimation) are out of scope for this simulation and would change the
protocol's character; they are listed here only to mark the gap.

## 10. Honest limits

- **Synchronisation is not agreement on values.** A locked chorus agrees
  on *when*, not on *what*. Chorus alone cannot choose between two
  transactions, order a log, or prevent two locked clusters from committing
  conflicting writes. At best it could serve as a timing/coordination layer
  under a real consensus protocol.
- **No safety proof.** There is no proof — formal or otherwise — that
  quorum in the §4 sense excludes a second quorum elsewhere, and under
  partition it plainly does not (§5). Do not build anything load-bearing
  on it.
- **Heterogeneous frequencies can prevent lock.** If natural frequencies
  spread too wide for the coupling strength, the population never locks
  and sync time is `None`. Real clocks and real nodes are heterogeneous;
  the `heterogeneous` scenario exists to show this failure, not hide it.
- **R is an observer statistic.** The simulation computes R globally. Real
  nodes would estimate it locally, with delay and partial views, and
  different nodes would disagree about whether quorum holds — reintroducing
  exactly the ambiguity the model appears to remove.
- **Message counting is not apples-to-apples** (§8). Pulse counts flatter
  Chorus; treat cross-column comparisons as illustrative only.
- **Simulation, labelled everywhere.** Topologies are `full` and `ring`;
  there is no packet loss model, no latency distribution, no clock skew
  beyond frequency spread, and no real network. Numbers from
  `bench/results.json` describe this simulation under its scenarios and
  seeds — nothing more.
- **Fuzzy boundary.** R = 0.899 and R = 0.901 are physically nearly
  identical but fall on opposite sides of quorum. Any consumer of the
  quorum signal inherits that arbitrariness.

## 11. Interfaces

The binding API surface (core, benchmark, CLI, demo ownership and exit
codes) is defined in `CONTRACT.md`, which governs in case of any conflict
with this document. In brief: `bin/chorus demo|bench|sync` with exit codes
0 (success), 2 (usage error or refusal, including core absent), 1
(failure); `bench/benchmark.py` aggregates every scenario over at least
five seeds into `bench/results.json` and refuses to fabricate results when
the core is absent.

## 12. References (background reading)

- Y. Kuramoto, work on coupled oscillators and the order parameter.
- R. E. Mirollo & S. H. Strogatz, "Synchronization of Pulse-Coupled
  Biological Oscillators" (1990) — the firefly model behind pulse mode.
- D. Ongaro & J. Ousterhout, "In Search of an Understandable Consensus
  Algorithm" (Raft, 2014) — representative of the leader-election family
  used as the baseline contrast.

These are pointers for the curious, not citations supporting any claim of
correctness for Chorus itself.
