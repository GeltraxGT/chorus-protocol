"""Chorus Protocol core: consensus-by-synchronisation simulation.

This is a *simulation*, not a network protocol.  It models two ways a group
of nodes might agree on "now" (a shared phase / a shared leader) and lets a
benchmark compare them under identical fault schedules.  Nothing here opens
sockets, reads a clock, or agrees on an actual value: phase-locking is a
proxy for agreement, not agreement itself.  That gap is the main limit of
the whole idea and is stated wherever results are reported.

Chorus model (``ChorusNetwork``)
--------------------------------
Each node is an oscillator with phase ``theta`` in ``[0, 2*pi)`` and natural
frequency ``omega``.  Frequencies are log-normal around ``OMEGA0``:
``omega_i = OMEGA0 * exp(freq_spread * z_i)`` with ``z_i`` standard normal,
then the sample is rescaled so the mean frequency is exactly ``OMEGA0``.
Centring matters: mean phase drift is then comparable across seeds and
modes, and any difference in behaviour comes from coupling/faults, not from
one seed's oscillators happening to run faster.  ``freq_spread`` is
therefore roughly the relative (fractional) standard deviation of frequency
for small values; all frequencies stay positive.

One tick advances time by ``DT``.  Two coupling modes:

``kuramoto``
    Continuous phase coupling, integrated with explicit Euler::

        d(theta_i)/dt = omega_i
                        + (coupling / deg_i) * sum_j sin(theta_j - theta_i)

    where the sum runs over alive, reachable neighbours ``j`` and ``deg_i``
    is their count (mean-field normalisation, so total coupling strength
    does not grow with group size).  Topology ``"full"`` connects every
    reachable pair; ``"ring"`` connects only ``i-1`` and ``i+1`` (mod n).
    A ring can settle into a twisted/travelling wave -- neighbours aligned,
    global order parameter low -- which is real Kuramoto behaviour, not a
    bug.

``pulse``
    Firefly-style pulse coupling.  A node "flashes" when its phase wraps
    past ``2*pi``; each flash advances every reachable neighbour's phase by
    ``coupling * PULSE_KICK / deg`` radians, scaled by a phase-response
    factor ``(theta / 2*pi)**2`` so nodes near flashing advance most and
    just-flashed nodes barely move (a constant kick does not synchronise:
    the leader gets kicked by every follower and keeps its lead).  Kicks
    are capped just below the flash threshold, so a kick alone never makes
    a node flash in the same tick.
    Between flashes nodes free-run at their natural frequency.  Pulse
    coupling is weaker and slower to converge than continuous coupling at
    the same ``coupling`` value; that asymmetry is part of the model.

In both modes ``pulses`` counts flash events *emitted* (phase wrap
crossings).  Optional ``noise`` adds independent Gaussian phase jitter of
that standard deviation (radians) to every alive node every tick.

Synchrony is measured by the Kuramoto order parameter
``R = |mean(exp(i*theta))|`` over alive nodes, in ``[0, 1]``.  "Quorum" is
defined as ``R >= threshold`` *and* a strict majority of the original ``n``
nodes alive.  Note what this does not give you: nodes agreeing they are in
phase is not nodes agreeing on a value, a log entry, or who may write.
Phase clusters (single-linkage grouping of alive phases within a circular
tolerance) make split-brain visible: a partitioned network forms two
internally-synced choruses whose phases drift apart because the two
halves' mean frequencies differ slightly.

Fault primitives: ``kill``/``revive`` (revive restarts at a random phase,
keeping the node's frequency) and ``partition``/``heal`` (coupling only
inside each listed group; unlisted nodes are isolated singletons).  There
is no message delay, loss, or Byzantine behaviour beyond these faults.
Kuramoto full topology uses the mean-field identity (O(n) per tick);
pulse mode scans neighbours directly (O(n^2) at full topology).  This is
a small-n simulation either way.

Leader baseline (``LeaderBaseline``)
------------------------------------
A deliberately simplified heartbeat/election protocol in the Raft family:
followers have randomised election deadlines, a leader heartbeats its
connected component every ``HEARTBEAT_INTERVAL`` ticks (resetting
deadlines), and a follower whose deadline expires starts an election,
collecting votes within its reachable component.  ``messages`` counts
heartbeats and vote request/reply messages, one per recipient.

One simplification drives the partition behaviour and must not be hidden:
an election needs a majority of the *reachable component*, not a majority
of ``n``.  A real Raft cluster requires a majority of the whole cluster, so
a minority partition cannot elect a leader (it loses availability instead).
Here each side of a partition elects its own leader, so split-brain is
directly visible as ``len(leaders()) > 1`` -- at the price of the baseline
being weaker than Raft under partition.  ``has_quorum()`` still checks the
stricter property: some leader's component holds a majority of ``n``.
On heal, competing leaders resolve within one tick by term (higher wins,
ties by higher id); real systems resolve on heartbeat exchange, so this is
slightly optimistic for the baseline.

Counting asymmetry: chorus ``pulses`` counts broadcasts emitted (one per
flash, however many neighbours hear it), while leader ``messages`` counts
per-recipient deliveries.  The two numbers are not apples-to-apples and
must not be quoted as if they were.

Scenarios (``run_scenario``)
----------------------------
``SCENARIOS = ("stable", "churn", "partition", "heterogeneous", "noise")``.
Both systems run ``n=40`` for ``ticks`` ticks; chorus uses
``coupling=1.2, freq_spread=0.25``, kuramoto mode, full topology unless the
scenario says otherwise.  The fault schedule is generated once per seed
and applied identically to both systems at the same ticks:

- ``stable``: no faults.
- ``churn``: every 50 ticks (scaled for short runs, never on the final
  tick), 8 alive nodes are killed and up to 8 dead nodes revived at
  random phases.  A majority always stays alive; revived nodes must
  re-sync from scratch.
- ``partition``: at 1/6 of the run the nodes split into two shuffled
  halves of 20/20 (neither is a majority), healing at 5/6.  The halves'
  mean frequencies differ by chance, so their phases drift apart; note
  chorus ``is_quorum`` cannot tell a partition from synchrony when the
  two choruses happen to be in phase -- it has no membership view.  That
  blindness is a real weakness of phase-only quorum, visible in the
  numbers: chorus quorum_fraction falls far less than the leader's.
- ``heterogeneous``: no faults, but ``freq_spread=0.9`` -- natural
  frequencies vary by roughly a factor of e, past the Kuramoto critical
  coupling for ``coupling=1.2``, so the chorus only partially locks.  The
  leader baseline does not care about oscillator frequencies; this is an
  honest chorus loss.
- ``noise``: no faults, but per-tick phase jitter with sigma 0.18 rad
  fights the coupling; R hovers below the quorum threshold much of the
  time.  Also an honest chorus loss.

Everything is deterministic per seed (``random.Random(seed)`` only; no
wall clock anywhere in results -- tick counts only).
"""

from __future__ import annotations

import math
import random

__all__ = ["ChorusNetwork", "LeaderBaseline", "run_scenario", "SCENARIOS"]

SCENARIOS = ("stable", "churn", "partition", "heterogeneous", "noise")

_TWO_PI = 2.0 * math.pi

# Chorus model constants (see module docstring).
OMEGA0 = 1.0        # mean natural frequency, rad per unit time
DT = 0.1            # time units per tick; a free node flashes every ~63 ticks
PULSE_KICK = 3.0    # total phase advance (rad) if every neighbour flashes

# Leader baseline constants.
HEARTBEAT_INTERVAL = 4     # ticks between leader heartbeats
_ELECTION_MIN = 12         # election deadline reset range, ticks
_ELECTION_MAX = 24
_INITIAL_MIN = 8           # first election deadline range, ticks
_INITIAL_MAX = 20

# Scenario parameters.
_SCENARIO_N = 40
_SCENARIO_COUPLING = 1.2
_SCENARIO_FREQ_SPREAD = 0.25
_HETEROGENEOUS_SPREAD = 0.9
_NOISE_SIGMA = 0.18
_QUORUM_R = 0.9
_SYNC_SUSTAIN_TICKS = 20
_CLUSTER_TOLERANCE = 0.35


# --------------------------------------------------------------------------
# validation helpers
# --------------------------------------------------------------------------

def _check_int(value, name):
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("%s must be an int, got %r" % (name, value))
    return value


def _check_nonnegative_finite(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("%s must be a number, got %r" % (name, value))
    value = float(value)
    if not math.isfinite(value) or value < 0.0:
        raise ValueError("%s must be finite and >= 0, got %r" % (name, value))
    return value


def _check_node_index(index, n):
    _check_int(index, "node index")
    if not 0 <= index < n:
        raise IndexError("node index %d out of range for n=%d" % (index, n))
    return index


def _validate_partition(groups, n):
    """Return groups as a list of frozensets, or raise ValueError/TypeError.

    Groups must be non-empty, disjoint, and contain valid node indices.
    Nodes in no group are isolated singletons (documented behaviour).
    """
    if isinstance(groups, (str, bytes)) or not hasattr(groups, "__iter__"):
        raise TypeError("groups must be a list of lists of node indices")
    result = []
    seen = set()
    for group in groups:
        if isinstance(group, (str, bytes)) or not hasattr(group, "__iter__"):
            raise TypeError("each partition group must be a list of node indices")
        members = list(group)
        if not members:
            raise ValueError("partition groups must not be empty")
        for index in members:
            _check_node_index(index, n)
            if index in seen:
                raise ValueError("node %d appears in two partition groups" % index)
            seen.add(index)
        result.append(frozenset(members))
    if not result:
        raise ValueError("partition needs at least one group; use heal() to clear")
    return result


class _FaultPrimitives:
    """Shared kill/revive/partition/heal bookkeeping for both systems."""

    def _init_faults(self, n):
        self.n = n
        self._alive = [True] * n
        self._groups = None  # None = no partition; else list[frozenset]
        self._group_of = [None] * n

    def alive_count(self):
        """Number of nodes currently alive."""
        return sum(self._alive)

    def kill(self, i):
        """Kill node ``i``.  Killing a dead node is a no-op."""
        _check_node_index(i, self.n)
        if self._alive[i]:
            self._alive[i] = False
            self._on_kill(i)

    def revive(self, i):
        """Revive node ``i``.  Reviving a live node is a no-op."""
        _check_node_index(i, self.n)
        if not self._alive[i]:
            self._alive[i] = True
            self._on_revive(i)

    def partition(self, groups):
        """Split the network: interaction only inside each listed group.

        ``groups`` is a list of lists of node indices; groups must be
        non-empty and disjoint.  Nodes in no group are isolated.  Calling
        ``partition`` again replaces the previous partition.
        """
        validated = _validate_partition(groups, self.n)
        self._groups = validated
        self._group_of = [None] * self.n
        for gid, group in enumerate(validated):
            for index in group:
                self._group_of[index] = gid

    def heal(self):
        """Remove any partition, restoring full connectivity."""
        self._groups = None
        self._group_of = [None] * self.n

    def _reachable(self, i, j):
        """True if nodes i and j may interact under the current partition."""
        if self._groups is None:
            return True
        gi = self._group_of[i]
        return gi is not None and gi == self._group_of[j]

    def _components(self):
        """Alive connected components (partition groups, else one group)."""
        if self._groups is None:
            alive = [i for i in range(self.n) if self._alive[i]]
            return [alive] if alive else []
        components = []
        grouped = set()
        for group in self._groups:
            members = sorted(i for i in group if self._alive[i])
            grouped.update(group)
            if members:
                components.append(members)
        for i in range(self.n):
            if i not in grouped and self._alive[i]:
                components.append([i])
        return components

    # hooks implemented by subclasses
    def _on_kill(self, i):  # pragma: no cover - overridden
        pass

    def _on_revive(self, i):  # pragma: no cover - overridden
        pass


# --------------------------------------------------------------------------
# Chorus
# --------------------------------------------------------------------------

class ChorusNetwork(_FaultPrimitives):
    """Leaderless phase-coupled oscillators (Kuramoto or firefly pulse mode).

    Parameters: ``n`` nodes, ``coupling`` strength K, ``freq_spread``
    (log-frequency std dev, ~relative frequency spread), ``topology``
    ``"full"`` or ``"ring"``, ``mode`` ``"kuramoto"`` or ``"pulse"``,
    ``seed`` for determinism, and optional per-tick phase ``noise`` sigma
    in radians.  See the module docstring for the model and its limits.
    """

    def __init__(self, n=40, coupling=1.2, freq_spread=0.1, topology="full",
                 mode="kuramoto", seed=42, noise=0.0):
        _check_int(n, "n")
        if n < 1:
            raise ValueError("n must be >= 1, got %d" % n)
        _check_int(seed, "seed")
        if topology not in ("full", "ring"):
            raise ValueError("topology must be 'full' or 'ring', got %r" % (topology,))
        if mode not in ("kuramoto", "pulse"):
            raise ValueError("mode must be 'kuramoto' or 'pulse', got %r" % (mode,))
        self.coupling = _check_nonnegative_finite(coupling, "coupling")
        self.freq_spread = _check_nonnegative_finite(freq_spread, "freq_spread")
        self.noise = _check_nonnegative_finite(noise, "noise")
        self.topology = topology
        self.mode = mode
        self.seed = seed
        self._init_faults(n)
        self._rng = random.Random(seed)
        self.tick = 0
        self.pulses = 0
        # Log-normal frequencies, rescaled so the sample mean is OMEGA0.
        raw = [OMEGA0 * math.exp(self.freq_spread * self._rng.gauss(0.0, 1.0))
               for _ in range(n)]
        mean = sum(raw) / n
        self._omega = [w * OMEGA0 / mean for w in raw]
        self._phase = [self._rng.random() * _TWO_PI for _ in range(n)]
        # Once-per-cycle flash hysteresis (see module docstring).
        self._flash_armed = [p >= math.pi for p in self._phase]

    # -- fault hooks ------------------------------------------------------
    def _on_revive(self, i):
        # A revived node restarts at a random phase, keeping its frequency.
        self._phase[i] = self._rng.random() * _TWO_PI
        self._flash_armed[i] = self._phase[i] >= math.pi

    # -- inspection -------------------------------------------------------
    def phases(self):
        """List of phases in [0, 2*pi), with ``None`` for dead nodes."""
        return [self._phase[i] if self._alive[i] else None
                for i in range(self.n)]

    def _order(self):
        """(R, mean_phase) over alive nodes; (0.0, 0.0) if none alive."""
        sx = sy = 0.0
        count = 0
        for i in range(self.n):
            if self._alive[i]:
                sx += math.cos(self._phase[i])
                sy += math.sin(self._phase[i])
                count += 1
        if count == 0:
            return 0.0, 0.0
        r = math.hypot(sx, sy) / count
        # Clamp float dust so R is always in [0, 1].
        r = min(1.0, max(0.0, r))
        return r, math.atan2(sy, sx) % _TWO_PI

    def order_parameter(self):
        """Kuramoto order parameter R in [0, 1] over alive nodes."""
        return self._order()[0]

    def mean_phase(self):
        """Circular mean phase in [0, 2*pi); 0.0 if no node is alive.

        Meaningless when R is near 0 (phases spread around the circle);
        callers should check ``order_parameter()`` first.
        """
        return self._order()[1]

    def is_quorum(self, threshold=0.9):
        """True if R >= threshold and a strict majority of n is alive."""
        threshold = _check_nonnegative_finite(threshold, "threshold")
        if threshold > 1.0:
            raise ValueError("threshold must be <= 1, got %r" % (threshold,))
        return (self.alive_count() * 2 > self.n
                and self.order_parameter() >= threshold)

    def clusters(self, tolerance=0.35):
        """Phase clusters of alive nodes: list of sorted index lists.

        Single-linkage grouping on the circle: alive nodes sorted by phase
        are split wherever the circular gap between neighbours exceeds
        ``tolerance`` radians.  Chaining means a cluster can span more than
        ``tolerance`` end to end.  Clusters are ordered by smallest member.
        """
        tolerance = _check_nonnegative_finite(tolerance, "tolerance")
        alive = [(self._phase[i], i) for i in range(self.n) if self._alive[i]]
        if not alive:
            return []
        alive.sort()
        groups = [[alive[0][1]]]
        for k in range(1, len(alive)):
            if alive[k][0] - alive[k - 1][0] > tolerance:
                groups.append([])
            groups[-1].append(alive[k][1])
        # Merge first/last across the 0 / 2*pi seam if the wrap gap is small.
        if len(groups) > 1:
            wrap_gap = (alive[0][0] + _TWO_PI) - alive[-1][0]
            if wrap_gap <= tolerance:
                groups[0] = groups.pop() + groups[0]
        result = [sorted(g) for g in groups]
        result.sort(key=lambda g: g[0])
        return result

    # -- dynamics ---------------------------------------------------------
    def _neighbours(self, i):
        """Alive, reachable neighbours of i under topology + partition."""
        if self.topology == "ring":
            if self.n == 1:
                candidates = []
            elif self.n == 2:
                candidates = [1 - i]
            else:
                candidates = [(i - 1) % self.n, (i + 1) % self.n]
        else:
            candidates = [j for j in range(self.n) if j != i]
        return [j for j in candidates
                if self._alive[j] and self._reachable(i, j)]

    def step(self):
        """Advance one tick.  Returns an events dict:

        ``tick`` (new tick count), ``flashing`` (indices that flashed this
        tick), ``flashes`` (their count), ``total_pulses``, ``alive``, and
        ``order_parameter`` after the step.
        """
        self.tick += 1
        alive = [i for i in range(self.n) if self._alive[i]]
        flashing = []

        if self.mode == "kuramoto":
            # Pull per node.  Full topology uses the mean-field identity
            # sum_j sin(theta_j - theta_i)
            #     = cos(theta_i) * sum_j sin(theta_j)
            #       - sin(theta_i) * sum_j cos(theta_j)
            # per connected component, so a tick is O(n), not O(n^2).
            pull = {i: 0.0 for i in alive}
            if self.topology == "full":
                for component in self._components():
                    if len(component) < 2:
                        continue
                    s_sin = sum(math.sin(self._phase[j]) for j in component)
                    s_cos = sum(math.cos(self._phase[j]) for j in component)
                    scale = self.coupling / (len(component) - 1)
                    for i in component:
                        pull[i] = scale * (math.cos(self._phase[i]) * s_sin
                                           - math.sin(self._phase[i]) * s_cos)
            else:  # ring: at most two neighbours, sum directly
                for i in alive:
                    nbrs = self._neighbours(i)
                    if nbrs:
                        pull[i] = (self.coupling / len(nbrs)) * sum(
                            math.sin(self._phase[j] - self._phase[i])
                            for j in nbrs)
            new_phase = {i: self._phase[i] + DT * (self._omega[i] + pull[i])
                         for i in alive}
            for i in alive:
                advanced = new_phase[i]
                if self.noise:
                    advanced += self._rng.gauss(0.0, self.noise)
                if math.floor(advanced / _TWO_PI) != 0 and self._flash_armed[i]:
                    # Crossed the flash point (frequencies are positive, but
                    # strong pull/noise can push a phase backwards over 0).
                    flashing.append(i)
                    self._flash_armed[i] = False
                self._phase[i] = advanced % _TWO_PI
        else:  # pulse / firefly mode
            # Free-run first; flashes are decided on the pre-kick phases so
            # a tick's flashes are simultaneous, then kicks are applied.
            kicked = {i: 0.0 for i in alive}
            for i in alive:
                advanced = self._phase[i] + DT * self._omega[i]
                if self.noise:
                    advanced += self._rng.gauss(0.0, self.noise)
                if advanced >= _TWO_PI:
                    if self._flash_armed[i]:
                        flashing.append(i)
                        self._flash_armed[i] = False
                    advanced %= _TWO_PI
                self._phase[i] = advanced % _TWO_PI
            flash_set = set(flashing)
            for i in alive:
                nbrs = self._neighbours(i)
                heard = sum(1 for j in nbrs if j in flash_set)
                if heard and nbrs:
                    # Winfree phase response: advance late nodes, delay
                    # early nodes (see module docstring).
                    response = -math.sin(self._phase[i])
                    kicked[i] = (self.coupling * PULSE_KICK * response
                                 * heard / len(nbrs))
            for i in alive:
                if kicked[i]:
                    # A kick never itself triggers a flash this tick.
                    self._phase[i] = min(max(self._phase[i] + kicked[i], 0.0),
                                         _TWO_PI - 1e-9)

        for i in alive:
            if self._phase[i] >= math.pi:
                self._flash_armed[i] = True
        self.pulses += len(flashing)
        return {
            "tick": self.tick,
            "flashing": sorted(flashing),
            "flashes": len(flashing),
            "total_pulses": self.pulses,
            "alive": len(alive),
            "order_parameter": self.order_parameter(),
        }


# --------------------------------------------------------------------------
# Leader baseline
# --------------------------------------------------------------------------

class LeaderBaseline(_FaultPrimitives):
    """Simplified heartbeat/election leader protocol (see module docstring).

    Followers whose randomised election deadline expires start an election
    in their reachable component; a candidate needs a majority of that
    component (not of ``n`` -- the documented simplification that makes
    partition split-brain visible).  ``messages`` counts heartbeats and
    vote request/reply deliveries; ``elections`` counts elections started.
    """

    def __init__(self, n=40, seed=42):
        _check_int(n, "n")
        if n < 1:
            raise ValueError("n must be >= 1, got %d" % n)
        _check_int(seed, "seed")
        self.seed = seed
        self._init_faults(n)
        self._rng = random.Random(seed)
        self.tick = 0
        self.messages = 0
        self.elections = 0
        self._role = ["follower"] * n       # "leader" | "follower"
        self._term = [0] * n
        self._voted_for = [None] * n        # (term, candidate) last vote
        self._deadline = [self._rng.randint(_INITIAL_MIN, _INITIAL_MAX)
                          for _ in range(n)]
        self._next_heartbeat = [0] * n

    # -- fault hooks ------------------------------------------------------
    def _on_kill(self, i):
        self._role[i] = "follower"

    def _on_revive(self, i):
        # A revived node rejoins as a follower with a fresh deadline; it
        # keeps its old term and will learn the current one by heartbeat.
        self._role[i] = "follower"
        self._deadline[i] = self.tick + self._rng.randint(_ELECTION_MIN,
                                                          _ELECTION_MAX)

    # -- inspection -------------------------------------------------------
    def leaders(self):
        """Sorted ids of alive nodes that currently believe they lead."""
        return [i for i in range(self.n)
                if self._alive[i] and self._role[i] == "leader"]

    def has_quorum(self):
        """True if some leader's component holds a majority of n."""
        leader_set = set(self.leaders())
        if not leader_set:
            return False
        for component in self._components():
            if len(component) * 2 > self.n and leader_set.intersection(component):
                return True
        return False

    # -- dynamics ---------------------------------------------------------
    def _reset_deadline(self, i):
        self._deadline[i] = self.tick + self._rng.randint(_ELECTION_MIN,
                                                          _ELECTION_MAX)

    def _heartbeat(self, leader, component):
        """Leader heartbeats its component; returns messages sent."""
        sent = 0
        for j in component:
            if j == leader:
                continue
            sent += 1
            if self._term[leader] >= self._term[j]:
                self._term[j] = self._term[leader]
                if self._role[j] == "leader":
                    self._role[j] = "follower"
                self._reset_deadline(j)
        self._next_heartbeat[leader] = self.tick + HEARTBEAT_INTERVAL
        return sent

    def step(self):
        """Advance one tick.  Returns an events dict with ``tick``,
        ``leaders``, ``messages`` sent this tick, ``total_messages``,
        ``elections`` started this tick, and ``alive``.
        """
        self.tick += 1
        sent = 0
        elections_started = 0
        components = self._components()
        component_of = {}
        for component in components:
            for i in component:
                component_of[i] = component

        # 1. Competing leaders in one component (e.g. after heal) resolve
        #    by term, then id.  Real systems do this on heartbeat exchange;
        #    resolving in one tick is slightly optimistic (documented).
        for component in components:
            comp_leaders = [i for i in component if self._role[i] == "leader"]
            if len(comp_leaders) > 1:
                winner = max(comp_leaders, key=lambda i: (self._term[i], i))
                for i in comp_leaders:
                    if i != winner:
                        self._role[i] = "follower"
                        self._reset_deadline(i)

        # 2. Due heartbeats reset follower deadlines in the component.
        for component in components:
            for i in component:
                if (self._role[i] == "leader"
                        and self.tick >= self._next_heartbeat[i]):
                    sent += self._heartbeat(i, component)

        # 3. Expired followers start elections, in id order so simultaneous
        #    expiries resolve deterministically (first candidate collects
        #    the votes; later ones find the term already voted in).
        for component in components:
            if any(self._role[i] == "leader" for i in component):
                continue
            for i in component:
                if self._role[i] == "leader":
                    continue
                if self.tick < self._deadline[i]:
                    continue
                if any(self._role[j] == "leader" for j in component):
                    break  # an earlier candidate this tick already won
                elections_started += 1
                self.elections += 1
                self._term[i] += 1
                term = self._term[i]
                self._voted_for[i] = (term, i)
                votes = 1
                for j in component:
                    if j == i:
                        continue
                    sent += 1  # vote request
                    already = self._voted_for[j]
                    if term > self._term[j] or (
                            term == self._term[j]
                            and (already is None or already[0] < term)):
                        self._term[j] = term
                        self._voted_for[j] = (term, i)
                        votes += 1
                        sent += 1  # vote reply
                        self._reset_deadline(j)
                if votes * 2 > len(component):
                    self._role[i] = "leader"
                    sent += self._heartbeat(i, component)
                else:
                    self._reset_deadline(i)

        self.messages += sent
        return {
            "tick": self.tick,
            "leaders": self.leaders(),
            "messages": sent,
            "total_messages": self.messages,
            "elections": elections_started,
            "alive": self.alive_count(),
        }


# --------------------------------------------------------------------------
# Scenarios
# --------------------------------------------------------------------------

def _fault_schedule(name, seed, ticks):
    """Deterministic fault schedule shared by chorus and leader.

    Returns ``{tick: [action, ...]}`` where an action is ``("kill", i)``,
    ``("revive", i)``, ``("partition", groups)`` or ``("heal", None)``.
    Actions for tick ``t`` are applied before both systems step to ``t``.
    The schedule depends only on ``(name, seed, ticks)``, so chorus and
    leader face identical faults; churn victims and partition membership
    are drawn from a seed-derived RNG separate from either system's RNG.
    """
    schedule = {}
    if name in ("stable", "heterogeneous", "noise"):
        return schedule
    rng = random.Random(seed * 1000003 + 7919)
    n = _SCENARIO_N
    if name == "partition":
        order = list(range(n))
        rng.shuffle(order)
        groups = [sorted(order[: n // 2]), sorted(order[n // 2:])]
        start = max(1, ticks // 6)
        heal = max(start + 1, (5 * ticks) // 6)
        if heal <= ticks:
            schedule.setdefault(start, []).append(("partition", groups))
            schedule.setdefault(heal, []).append(("heal", None))
        else:  # very short run: partition for the remainder
            schedule.setdefault(start, []).append(("partition", groups))
        return schedule
    # churn: periodically swap a batch of alive nodes for dead ones.
    interval = 50 if ticks >= 200 else max(5, ticks // 12)
    batch = 8
    alive = list(range(n))
    dead = []
    tick = interval
    while tick < ticks:
        victims = rng.sample(alive, min(batch, len(alive) - (n // 2 + 1)))
        returning = rng.sample(dead, min(batch, len(dead))) if dead else []
        for i in victims:
            schedule.setdefault(tick, []).append(("kill", i))
            alive.remove(i)
            dead.append(i)
        for i in returning:
            schedule.setdefault(tick, []).append(("revive", i))
            dead.remove(i)
            alive.append(i)
        tick += interval
    return schedule


def run_scenario(name, seed=42, ticks=600):
    """Run one scenario for chorus and leader under identical faults.

    Returns exactly::

        {"scenario": name, "seed": seed, "ticks": ticks,
         "chorus": {"sync_time": int|None, "final_R": float,
                    "quorum_fraction": float, "pulses": int,
                    "max_clusters": int, "split_brain_ticks": int},
         "leader": {"time_to_leader": int|None, "quorum_fraction": float,
                    "messages": int, "split_brain_ticks": int,
                    "elections": int}}

    Definitions: ``sync_time`` is the first tick of the first run of 20
    consecutive ticks with R >= 0.9 (``None`` if never); chorus
    ``split_brain_ticks`` counts ticks with at least two *tight* phase
    clusters (circular span <= 1.0 rad) each holding >= 25% of alive nodes
    -- two choruses, not the initial random-phase transient and not mere
    fragmentation; ``max_clusters`` is the largest cluster count from
    ``sync_time`` onward (or over the second half of the run if the chorus
    never syncs), so it is not dominated by the initial transient; leader
    ``split_brain_ticks`` counts ticks with more than one leader; quorum
    fractions are over post-step observations of each tick.  Scenario
    parameters and honest-loss expectations are in the module docstring.
    Deterministic per seed; tick counts only.
    """
    if name not in SCENARIOS:
        raise ValueError("unknown scenario %r; expected one of %r"
                         % (name, SCENARIOS))
    _check_int(seed, "seed")
    _check_int(ticks, "ticks")
    if ticks < 1:
        raise ValueError("ticks must be >= 1, got %d" % ticks)

    freq_spread = (_HETEROGENEOUS_SPREAD if name == "heterogeneous"
                   else _SCENARIO_FREQ_SPREAD)
    noise = _NOISE_SIGMA if name == "noise" else 0.0
    chorus = ChorusNetwork(n=_SCENARIO_N, coupling=_SCENARIO_COUPLING,
                           freq_spread=freq_spread, topology="full",
                           mode="kuramoto", seed=seed, noise=noise)
    leader = LeaderBaseline(n=_SCENARIO_N, seed=seed)
    schedule = _fault_schedule(name, seed, ticks)

    sync_time = None
    sync_run = 0
    chorus_quorum_ticks = 0
    chorus_split_brain = 0
    max_clusters_after_sync = None
    max_clusters_second_half = 0
    time_to_leader = None
    leader_quorum_ticks = 0
    leader_split_brain = 0

    for tick in range(1, ticks + 1):
        for action, arg in schedule.get(tick, ()):
            if action == "kill":
                chorus.kill(arg)
                leader.kill(arg)
            elif action == "revive":
                chorus.revive(arg)
                leader.revive(arg)
            elif action == "partition":
                chorus.partition(arg)
                leader.partition(arg)
            elif action == "heal":
                chorus.heal()
                leader.heal()
        chorus.step()
        leader.step()

        r = chorus.order_parameter()
        alive = chorus.alive_count()
        if r >= _QUORUM_R:
            sync_run += 1
        else:
            sync_run = 0
        # Same rule as ChorusNetwork.is_quorum, reusing r/alive.
        if r >= _QUORUM_R and alive * 2 > _SCENARIO_N:
            chorus_quorum_ticks += 1
        clusters = chorus.clusters(_CLUSTER_TOLERANCE)
        if sync_time is None and sync_run >= _SYNC_SUSTAIN_TICKS:
            sync_time = tick - _SYNC_SUSTAIN_TICKS + 1
            max_clusters_after_sync = len(clusters)
        elif sync_time is not None:
            max_clusters_after_sync = max(max_clusters_after_sync,
                                          len(clusters))
        if tick > ticks // 2:
            max_clusters_second_half = max(max_clusters_second_half,
                                           len(clusters))
        phases = chorus.phases()
        tight_substantial = 0
        for cluster in clusters:
            if len(cluster) * 4 < alive:
                continue
            member_phases = sorted(phases[i] for i in cluster)
            gaps = [member_phases[k + 1] - member_phases[k]
                    for k in range(len(member_phases) - 1)]
            gaps.append(member_phases[0] + _TWO_PI - member_phases[-1])
            span = _TWO_PI - max(gaps)  # circular span of the cluster
            if span <= 1.0:
                tight_substantial += 1
        if tight_substantial >= 2:
            chorus_split_brain += 1

        leaders = leader.leaders()
        if leaders and time_to_leader is None:
            time_to_leader = tick
        if leader.has_quorum():
            leader_quorum_ticks += 1
        if len(leaders) > 1:
            leader_split_brain += 1

    return {
        "scenario": name,
        "seed": seed,
        "ticks": ticks,
        "chorus": {
            "sync_time": sync_time,
            "final_R": round(chorus.order_parameter(), 6),
            "quorum_fraction": round(chorus_quorum_ticks / ticks, 6),
            "pulses": chorus.pulses,
            "max_clusters": (max_clusters_after_sync
                             if max_clusters_after_sync is not None
                             else max_clusters_second_half),
            "split_brain_ticks": chorus_split_brain,
        },
        "leader": {
            "time_to_leader": time_to_leader,
            "quorum_fraction": round(leader_quorum_ticks / ticks, 6),
            "messages": leader.messages,
            "split_brain_ticks": leader_split_brain,
            "elections": leader.elections,
        },
    }
