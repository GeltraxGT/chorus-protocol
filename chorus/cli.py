"""Chorus Protocol CLI: demo | bench | sync.

Exit codes: 0 success, 2 usage error / refusal (including chorus.core
absent — never fabricate output), 1 failure. Simulation only.
"""

import importlib.util
import json
import os
import sys

USAGE = """usage: chorus <demo|bench|sync> [--scenario NAME] [--seed N] [--ticks N]

  demo   short text run: order parameter R over time, quorum moments
  sync   one scenario result as JSON (default scenario: stable)
  bench  run the full benchmark (writes bench/results.json)

options:
  --scenario NAME   scenario for sync (see chorus.core.SCENARIOS)
  --seed N          integer seed (default 42)
  --ticks N         positive integer tick count
                    (default: demo 160, sync 600)

exit codes: 0 success, 2 usage/refusal, 1 failure"""

try:
    from chorus.core import SCENARIOS, ChorusNetwork, run_scenario

    CORE_AVAILABLE = True
except ImportError:
    SCENARIOS = ()
    ChorusNetwork = None
    run_scenario = None
    CORE_AVAILABLE = False


def _parse_args(argv):
    """Return (command, options) or (None, error_message)."""
    if not argv:
        return None, "no command given"
    command, rest = argv[0], argv[1:]
    if command not in ("demo", "bench", "sync"):
        return None, f"unknown command: {command}"
    options = {"scenario": "stable", "seed": 42, "ticks": None}
    i = 0
    while i < len(rest):
        flag = rest[i]
        if flag not in ("--scenario", "--seed", "--ticks"):
            return None, f"unknown option: {flag}"
        if i + 1 >= len(rest):
            return None, f"option {flag} needs a value"
        value = rest[i + 1]
        if flag == "--scenario":
            options["scenario"] = value
        else:
            try:
                number = int(value)
            except ValueError:
                return None, f"option {flag} needs an integer, got: {value}"
            if flag == "--ticks" and number <= 0:
                return None, "option --ticks needs a positive integer"
            options[flag[2:]] = number
        i += 2
    return command, options


def _refuse_core_absent(command):
    print(
        f"refusing to run '{command}': chorus.core is absent; "
        "output would be fabricated",
        file=sys.stderr,
    )
    return 2


def _cmd_demo(options):
    ticks = options["ticks"] or 160
    net = ChorusNetwork(
        n=40, coupling=1.2, freq_spread=0.1, topology="full",
        mode="kuramoto", seed=options["seed"],
    )
    print(f"Chorus demo (simulation): 40 nodes, kuramoto, seed={options['seed']}")
    print("R = order parameter (1.0 = phases locked); quorum = R>=0.9 "
          "and alive majority\n")
    every = max(1, ticks // 20)
    was_quorum = net.is_quorum()
    quorum_moments = []
    if was_quorum:
        quorum_moments.append((0, "quorum at start"))
    for tick in range(1, ticks + 1):
        net.step()
        quorum = net.is_quorum()
        if quorum and not was_quorum:
            quorum_moments.append((tick, "quorum gained"))
        elif was_quorum and not quorum:
            quorum_moments.append((tick, "quorum lost"))
        was_quorum = quorum
        if tick % every == 0 or tick == ticks:
            r = net.order_parameter()
            bar = "#" * int(round(r * 40))
            print(f"tick {tick:>4}  R={r:.3f}  |{bar:<40}|  "
                  f"alive={net.alive_count()}  clusters={len(net.clusters())}  "
                  f"{'QUORUM' if quorum else ''}")
    print()
    if quorum_moments:
        for tick, what in quorum_moments:
            print(f"  tick {tick}: {what}")
    else:
        print("  quorum never reached in this run")
    print(f"\nfinal R={net.order_parameter():.3f}  pulses={net.pulses}  "
          f"ticks={net.tick}")
    return 0


def _cmd_sync(options):
    if options["scenario"] not in SCENARIOS:
        print(
            f"unknown scenario: {options['scenario']} "
            f"(choose from: {', '.join(SCENARIOS)})",
            file=sys.stderr,
        )
        return 2
    result = run_scenario(
        options["scenario"], seed=options["seed"],
        ticks=options["ticks"] or 600,
    )
    print(json.dumps(result, indent=2))
    return 0


def _cmd_bench(options):
    # bench/ is not a package; load benchmark.py by path from repo root.
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(repo_root, "bench", "benchmark.py")
    spec = importlib.util.spec_from_file_location("chorus_benchmark", path)
    if spec is None or spec.loader is None:
        print("benchmark failed: cannot load bench/benchmark.py", file=sys.stderr)
        return 1
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main([])


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    command, options = _parse_args(argv)
    if command is None:
        print(f"error: {options}\n\n{USAGE}", file=sys.stderr)
        return 2
    if not CORE_AVAILABLE:
        return _refuse_core_absent(command)
    try:
        if command == "demo":
            return _cmd_demo(options)
        if command == "sync":
            return _cmd_sync(options)
        return _cmd_bench(options)
    except Exception as exc:  # failure, not usage
        print(f"{command} failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
