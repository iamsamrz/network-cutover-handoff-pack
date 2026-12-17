"""Package a verified cutover timeline and rollback recovery report for handoff."""

import argparse
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
import sys


DECISIONS = {"proceed": "PROCEED", "hold": "HOLD", "roll_back": "ROLL BACK"}
OUTCOMES = {"recovered": "RECOVERED", "incomplete": "RECOVERY INCOMPLETE",
            "pending": "PENDING VERIFICATION"}
ACTIONS = {
    "fail": "Investigate the mismatch and collect a fresh observation after remediation.",
    "pending": "Collect a fresh post-rollback observation.",
}


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("timestamps must include a UTC offset")
    value = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("timestamps must include a UTC offset")
    return parsed.astimezone(timezone.utc)


def unique_keys(pairs):
    document = {}
    for key, value in pairs:
        if key in document:
            raise ValueError(f"duplicate JSON key: {key}")
        document[key] = value
    return document


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)


def build(timeline, recovery):
    events = timeline["steps"]
    if not isinstance(events, list) or not events:
        raise ValueError("timeline must contain at least one step")

    steps = []
    rollback_transition = None
    previous_time, previous_decision = None, None
    for step in events:
        at = timestamp(step["at"])
        decision = step["decision"]["decision"]
        if previous_time is not None and at <= previous_time:
            raise ValueError("timeline steps must be in strictly increasing order")
        if (decision not in DECISIONS or timestamp(step["decision"]["evaluated_at"]) != at
                or step["verification"]["status"] != "verified"
                or step["verification"]["recorded_decision"] != decision
                or step["verification"]["replayed_decision"] != decision
                or step["verification"]["differences"]):
            raise ValueError("timeline contains a decision without a matching verified replay")
        if decision == "roll_back" and previous_decision != decision:
            rollback_transition = at
        steps.append({"at": at.isoformat(), "decision": decision})
        previous_time, previous_decision = at, decision

    started = timestamp(recovery["rollback_decision_at"])
    completed = timestamp(recovery["rollback_completed_at"])
    evaluated = timestamp(recovery["evaluated_at"])
    if started != rollback_transition or not started <= completed <= evaluated:
        raise ValueError("recovery timestamps do not match the latest ROLL BACK transition")

    checks = recovery["checks"]
    if not isinstance(checks, dict) or not checks:
        raise ValueError("recovery report must contain baseline checks")
    open_items, confirmed, statuses = [], [], set()
    for name, check in sorted(checks.items()):
        status, reason = check["status"], check["reason"]
        if not name.strip() or status not in ("pass", "fail", "pending") or not isinstance(reason, str):
            raise ValueError("invalid recovery check name, status, or reason")
        statuses.add(status)
        if status == "pass":
            confirmed.append(name)
        else:
            open_items.append({
                "check": name, "status": status, "reason": reason,
                "expected": check["expected"], "observed": check["observed"],
                "observed_at": check["observed_at"], "action": ACTIONS[status],
            })

    outcome = "incomplete" if "fail" in statuses else "pending" if "pending" in statuses else "recovered"
    if recovery["outcome"] != outcome:
        raise ValueError("recovery outcome is inconsistent with its baseline checks")
    return {
        "outcome": outcome, "rollback_decision_at": started.isoformat(),
        "rollback_completed_at": completed.isoformat(), "evaluated_at": evaluated.isoformat(),
        "timeline": steps, "confirmed": confirmed, "open_items": open_items,
    }


def markdown_text(value):
    return "".join("\\" + char if char in "\\`*_{}[]~|" else char
                   for char in escape(" ".join(value.split()), quote=False))


def markdown(report):
    lines = [
        "# Network cutover handoff", "", f"**{OUTCOMES[report['outcome']]}**", "",
        f"- Rollback decision: {report['rollback_decision_at']}",
        f"- Rollback completed: {report['rollback_completed_at']}",
        f"- Recovery evaluated: {report['evaluated_at']}",
        "", "## Verified timeline", "",
    ]
    lines.extend(f"- {step['at']} · **{DECISIONS[step['decision']]}**" for step in report["timeline"])
    lines.extend(["", "## Confirmed recovery checks", ""])
    lines.extend([f"- {markdown_text(name)}" for name in report["confirmed"]] or ["None confirmed."])
    lines.extend(["", "## Open items", ""])
    if not report["open_items"]:
        lines.append("No open recovery items.")
    for item in report["open_items"]:
        expected = markdown_text(json.dumps(item["expected"]))
        observed = markdown_text(json.dumps(item["observed"]))
        lines.extend([
            f"- **{item['status'].upper()}** {markdown_text(item['check'])}",
            f"  - {markdown_text(item['reason'])}. Expected {expected}, observed {observed}.",
            f"  - {item['action']}",
        ])
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeline", type=Path, required=True)
    parser.add_argument("--recovery", type=Path, required=True)
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args(argv)
    try:
        report = build(read_json(args.timeline), read_json(args.recovery))
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError) as exc:
        print(f"Invalid handoff input: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps({key: report[key] for key in
                          ("outcome", "evaluated_at", "open_items")}, indent=2))
    else:
        print(markdown(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
