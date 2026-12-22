"""Run the Deep Agent: brief -> outline -> deck. This calls a paid model.

    .venv/bin/python run_agent.py            # the full deck
    .venv/bin/python run_agent.py --sample   # small trial: five slides, without the coverage checks
"""

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from deckgen.agent import DEFAULT_MODEL, openai_model, run
from deckgen.control import Limits
from deckgen.trace import PRICES

ROOT = Path(__file__).resolve().parent


def main() -> int:
    parser = argparse.ArgumentParser(description="Create the deck from workspace/brief.json with the Deep Agent (paid).")
    parser.add_argument("--sample", action="store_true", help="small trial: five slides, without the coverage checks")
    parser.add_argument("--max-model-calls", type=int, default=Limits.model_calls)
    parser.add_argument("--max-minutes", type=float, default=Limits.seconds / 60)
    parser.add_argument("--max-cost", type=float, default=Limits.cost_usd, help="estimated USD for this run")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    if not os.environ.get("OPENAI_API_KEY"):
        print("OPENAI_API_KEY is missing: copy .env.example to .env and fill it in")
        return 2
    name = os.environ.get("AGENT_MODEL") or DEFAULT_MODEL
    limits = Limits(model_calls=args.max_model_calls, seconds=args.max_minutes * 60, cost_usd=args.max_cost)
    if name not in PRICES:
        print(f"warning: no price is known for {name}, so the cost limit is off; the call and time limits still apply")
    report = run(openai_model(name), ROOT / "workspace", limits, sample=args.sample)

    for entry in report["rounds"]:
        print(f"round {entry['round']} ({entry['kind']}): {entry['status']}, {len(entry['failed'])} defects")
    for defect in report["remaining_defects"]:
        print(f"  - {defect}")
    print(f"model: {name}  used: {report['used']}")
    print(f"skill evidence: {report['skill_evidence']}")
    print(f"status: {report['status']}  deck: {report['deck']}")
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
