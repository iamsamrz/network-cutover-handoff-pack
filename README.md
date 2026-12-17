# Network Cutover Handoff Pack

[![Tests](https://github.com/iamsamrz/network-cutover-handoff-pack/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/iamsamrz/network-cutover-handoff-pack/actions/workflows/tests.yml)
[![Latest release](https://img.shields.io/github/v/release/iamsamrz/network-cutover-handoff-pack)](https://github.com/iamsamrz/network-cutover-handoff-pack/releases/latest)
[![MIT license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.9%2B-blue)](#quick-start)
[![Coverage](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fiamsamrz%2Fnetwork-cutover-handoff-pack%2Fcoverage-badge%2Fcoverage-badge.json)](https://github.com/iamsamrz/network-cutover-handoff-pack/actions/workflows/tests.yml)

Build an offline handoff from a verified cutover timeline and a post-rollback recovery report. The Markdown tells the receiving operator what happened, which checks confirmed recovery, and what still needs attention. The JSON export lists the unresolved checks and proposed follow-up actions.

## Quick start

Use Python 3.9 or later from the repository root. The CLI uses only the standard library.

```sh
python3 handoff.py --timeline examples/timeline-report.json \
  --recovery examples/pending.json > handoff.md
python3 handoff.py --timeline examples/timeline-report.json \
  --recovery examples/pending.json --format json > open-items.json
```

The fictional two-site migration called ROLL BACK at 10:35 p.m. local time (UTC−05:00), completed rollback at 10:38 p.m., and evaluated recovery at 10:42 p.m. Switch the recovery file to replay each handoff.

| Recovery report | Site B routing neighbor | Open items |
| --- | --- | --- |
| `pending.json` | Only a stale reading is available | Collect a fresh post-rollback observation |
| `incomplete.json` | A fresh reading still shows it down | Investigate the mismatch and recheck after remediation |
| `recovered.json` | A fresh reading confirms it is established | None |

## Input and output

Use the JSON reports from [Timeline Replayer](https://github.com/iamsamrz/network-cutover-timeline-replayer) and [Rollback Outcome Checker](https://github.com/iamsamrz/network-cutover-rollback-outcome-checker) for the same change. The handoff checks that the recovery report points to the latest ROLL BACK transition and that each recorded decision agrees with its verified replay. It also checks that the recovery outcome agrees with its check statuses.

The Markdown presents timestamps in UTC. JSON includes the recovery outcome, evaluation time, and `open_items`. Each open item includes its check name, status, reason, expected and observed values, observation time, and proposed action. Exit 0 means the handoff was generated, including when open items remain. Invalid inputs exit 2 with an error on stderr.

CI regenerates all three recovery inputs from the pinned v1.0.0 Rollback Outcome Checker and Check Evaluator. See the [changelog](CHANGELOG.md) and [contribution guide](CONTRIBUTING.md).
