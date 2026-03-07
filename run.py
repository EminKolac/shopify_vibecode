"""Orchestrator — Run the 3-agent DTC brand research pipeline.

Usage:
    python run.py              # Run all 3 agents sequentially
    python run.py scout        # Run only scout
    python run.py analyst      # Run only analyst (requires scout output)
    python run.py validator    # Run only validator (requires analyst output)
"""

import sys

from agents import scout, analyst, validator


AGENTS = {
    "scout": scout.run,
    "analyst": analyst.run,
    "validator": validator.run,
}


def run_all():
    print("Starting DTC Brand Research Pipeline")
    print("Agents: Scout → Analyst → Validator\n")

    scout_result = scout.run()
    print(f"\nScout found {scout_result['brand_count']} brands\n")

    analyst_result = analyst.run()
    print(f"\nAnalyst deep-dived {analyst_result['tier_2_deep_dived']} brands\n")

    validator_result = validator.run()
    print(f"\nValidator ranked {validator_result['brands_validated']} brands")
    print(f"\nFinal output: {validator_result}")

    print("\n" + "=" * 60)
    print("PIPELINE COMPLETE")
    print("=" * 60)
    print(f"Scout findings:   /workspace/research/scout-findings.json")
    print(f"Analyst results:  /workspace/research/analyst-results.json")
    print(f"Final ranking:    /workspace/research/FINAL-RANKED.json")


def main():
    if len(sys.argv) > 1:
        agent_name = sys.argv[1].lower()
        if agent_name in AGENTS:
            AGENTS[agent_name]()
        else:
            print(f"Unknown agent: {agent_name}")
            print(f"Available: {', '.join(AGENTS.keys())}")
            sys.exit(1)
    else:
        run_all()


if __name__ == "__main__":
    main()
