"""Read labeled, chronological JSONL from an explicit local file. No trading integration."""

import argparse
import json
from datetime import datetime
from pathlib import Path

from btc_os.intel.research import Outcome, calibration_report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("outcomes", type=Path)
    args = parser.parse_args()
    rows = []
    with args.outcomes.open(encoding="utf-8") as source:
        for line in source:
            data = json.loads(line)
            observed = data["priced_in"]
            start, end = [
                datetime.fromisoformat(data[key]) for key in ("timestamp", "outcome_known_at")
            ]
            if type(observed) is not bool or not start.tzinfo or not end.tzinfo:
                raise ValueError("Use boolean outcomes and timestamps with explicit timezone")
            rows.append(Outcome(start, end, float(data["score"]), observed))
    print(json.dumps(calibration_report(rows), indent=2))


if __name__ == "__main__":
    main()
