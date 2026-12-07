"""Evaluate the Decision-1.1 router live against the labelled questions in tests/data/router_cases.json.

A route is correct when it contains every required specialist ("must") and nothing outside must + "may".
Usage: python scripts/eval_router.py [threshold]
"""
import json
import pathlib
import statistics
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from config import credential, setting  # noqa: E402
from decision_router import DecisionRouter, select_specialists  # noqa: E402

threshold = float(sys.argv[1]) if len(sys.argv) > 1 else float(setting("DECISION_THRESHOLD", "0.5"))
router = DecisionRouter(endpoint=setting("FOUNDRY_ACCOUNT_ENDPOINT"), deployment=setting("DECISION_DEPLOYMENT", "decision-router"),
                        credential=credential(), threshold=threshold)
cases = json.loads((ROOT / "tests" / "data" / "router_cases.json").read_text())
correct, latencies = 0, []
router.decide("warm-up")  # the first call after idle can take several seconds
for case in cases:
    decision = router.decide(case["question"])
    picked = set(select_specialists(decision["probabilities"], threshold))
    must, may = set(case["must"]), set(case["may"])
    ok = must <= picked <= must | may
    correct += ok
    latencies.append(decision["latency_ms"])
    print(f"{'OK ' if ok else 'BAD'} {decision['latency_ms']:5d} ms {sorted(picked)!s:28} {case['question'][:70]}")
print(f"\n{correct}/{len(cases)} correct at threshold {threshold}; median {statistics.median(latencies):.0f} ms")
sys.exit(0 if correct == len(cases) else 1)
