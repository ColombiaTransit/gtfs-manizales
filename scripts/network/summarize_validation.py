#!/usr/bin/env python3
"""Summarize a MobilityData GTFS validator report.json into counts per notice."""
import json
import sys
from pathlib import Path


def main(report, out):
    report, out = Path(report), Path(out)
    if not report.exists():
        summary = {"status": "validator did not produce report.json"}
    else:
        data = json.loads(report.read_text(encoding="utf-8"))
        notices = sorted(({"code": n.get("code"), "severity": n.get("severity"),
                           "total": n.get("totalNotices"),
                           "example": (n.get("sampleNotices") or [None])[0]}
                          for n in data.get("notices", [])),
                         key=lambda n: ({"ERROR": 0, "WARNING": 1}.get(n["severity"], 2), n["code"]))
        totals = {}
        for n in notices:
            totals[n["severity"]] = totals.get(n["severity"], 0) + (n["total"] or 0)
        summary = {"validator_version": (data.get("summary") or {}).get("validatorVersion"),
                   "totals": totals, "notices": notices}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "notices"}, indent=2))
    for n in summary.get("notices", []):
        print(n["severity"], n["code"], n["total"])


if __name__ == "__main__":
    main(*sys.argv[1:3])
