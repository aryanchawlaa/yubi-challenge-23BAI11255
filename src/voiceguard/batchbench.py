"""Whole-batch measurement: audit N calls in ONE batch (fleet checks included)
and report wall time and peak memory. Run with `make bench-batch` (Linux, in
Docker): peak RSS comes from resource.getrusage, which Windows lacks.
"""

from __future__ import annotations

import json
import sys
import time

from .engine import audit_lines
from .pipeline import SEEDS, default_model
from .policy import load_policy
from .synth.generator import generate


def _rss_mb() -> float | None:
    try:
        import resource
    except ImportError:  # Windows
        return None
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024  # KiB on Linux


def run(n: int = 100_000) -> dict:
    policy = load_policy()
    model = default_model()
    lines, _ = generate(n, seed=SEEDS["bench"], phrasing="heldout2", prefix="batch")
    input_mb = sum(len(s.encode("utf-8")) for s in lines) / 2**20
    rss_before = _rss_mb()
    t0 = time.perf_counter()
    results = audit_lines(lines, policy, model)
    wall = time.perf_counter() - t0
    rss_after = _rss_mb()
    out = {"n_calls": len(results), "input_mb": round(input_mb, 1), "wall_s": round(wall, 1),
           "calls_per_s": round(n / wall), "peak_rss_mb_before_audit": rss_before,
           "peak_rss_mb_after_audit": rss_after,
           "note": "single process, one batch, T4 model on, fleet checks included; "
                   "input lines and all results held in memory"}
    if rss_before is not None:
        out["peak_rss_mb_before_audit"] = round(rss_before)
        out["peak_rss_mb_after_audit"] = round(rss_after)
        out["audit_rss_growth_mb"] = round(rss_after - rss_before)
    return out


if __name__ == "__main__":
    print(json.dumps(run(int(sys.argv[1]) if len(sys.argv) > 1 else 100_000), indent=2))
