"""Turn the critic's result into one PR review of the plan and one reply per re-checked finding.

Each finding is an inline comment, numbered on from the PR's earlier critiques (C1, C2, ...), so
its triage is the replies on its thread. A finding on a line the PR did not change is anchored on
the plan's first changed line, since GitHub refuses a comment outside the diff. A re-check's verdict
on an earlier finding is a reply on that finding's thread.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from critique_threads import RUN, finding_mark, recheck_mark
from merge_findings import changed_lines

KINDS = ("blocking", "question", "gap", "challenge")
BODY_LIMIT = 60_000


def outcome(result: dict[str, Any] | None) -> tuple[dict[str, Any], str | None]:
    """The critic's structured answer, and why there is none."""
    if result is None:
        return {}, "the critic job broke before it wrote a result (see the run)"
    structured = (result.get("claude") or {}).get("structured_output") or {}
    error = result.get("error") or (None if structured else "no structured output")
    return structured, error


def numbered(findings: list[dict[str, Any]], first: int) -> list[dict[str, Any]]:
    """The findings with their ids, blocking first."""
    ordered = sorted(findings, key=lambda f: KINDS.index(f["kind"]) if f["kind"] in KINDS else len(KINDS))
    return [{"id": f"C{first + index}", **finding, "verdict": None} for index, finding in enumerate(ordered)]


def anchored(finding: dict[str, Any], changed: dict[str, set[int]], plan: str) -> tuple[str, int] | None:
    """Where the finding's comment goes: its own line when the PR changed it, else the plan's first changed line."""
    if finding["line"] in changed.get(finding["file"], set()):
        return finding["file"], finding["line"]
    if changed.get(plan):
        return plan, min(changed[plan])
    return None


def comment(finding: dict[str, Any], moved: bool) -> str:
    """A finding's inline comment."""
    label = "Options" if finding["kind"] == "question" else "Fix"
    lines = [
        finding_mark(finding["id"]),
        f"**{finding['id']}** · {finding['kind']} · {finding['rule']} · {finding['verified'].replace('_', ' ')}",
        "",
    ]
    if moved:
        lines += [f"*(about `{finding['file']}:{finding['line']}`, a line this PR did not change)*", ""]
    lines += [finding["summary"], "", f"**Evidence:** {finding['evidence']}", f"**{label}:** {finding['fix']}"]
    if finding.get("guard"):
        lines.append(f"**Guard:** {finding['guard']}")
    return "\n".join(lines)


def replies(checks: list[dict[str, Any]], comments: dict[str, int]) -> tuple[dict[int, str], list[dict[str, Any]]]:
    """One reply per re-checked finding, by the comment it answers; the checks of an id with no thread."""
    posted: dict[int, str] = {}
    unknown = []
    for check in checks:
        if check["id"] not in comments:
            unknown.append(check)
            continue
        status = "resolved" if check["status"] == "resolved" else "not resolved"
        posted[comments[check["id"]]] = f"{recheck_mark(check['id'], check['status'])}\n**{check['id']} re-check:** {status}. {check['note']}"
    return posted, unknown


def headline(mode: str, findings: list[dict[str, Any]], checks: list[dict[str, Any]], error: str | None, agent: str) -> str:
    """The review's first line."""
    name = "re-check" if mode == "recheck" else "critique"
    if error:
        return f"### Plan {name} (pilot) FAILED: `{agent}` gave no {name}"
    counts = ", ".join(f"{sum(f['kind'] == kind for f in findings)} {kind}" for kind in KINDS)
    if mode != "recheck":
        return f"### Plan critique (pilot): {counts}"
    resolved = sum(c["status"] == "resolved" for c in checks)
    return f"### Plan re-check (pilot): {resolved} of {len(checks)} resolved; new: {counts}"


def review(summary: dict[str, Any], changed: dict[str, set[int]], unknown: list[dict[str, Any]]) -> dict[str, Any]:
    """The GitHub review payload."""
    inline, elsewhere = [], []
    for finding in summary["findings"]:
        if place := anchored(finding, changed, summary["plan"]):
            moved = place != (finding["file"], finding["line"])
            inline.append({"path": place[0], "line": place[1], "side": "RIGHT", "body": comment(finding, moved)})
        else:
            elsewhere.append(finding)
    return {"commit_id": summary["commit"], "event": "COMMENT", "body": _body(summary, elsewhere, unknown), "comments": inline}


def main() -> int:
    """Write the review, the replies, findings.json and the run's state."""
    args = _arguments()
    result_path, threads_path = Path(args.result), Path(args.threads)
    result = json.loads(result_path.read_text()) if result_path.exists() else None
    earlier = json.loads(threads_path.read_text()) if threads_path.exists() else {"next": 1, "comments": {}}
    structured, error = outcome(result)
    checks = structured.get("checks", []) if args.mode == "recheck" else []
    posted, unknown = replies(checks, earlier["comments"])
    summary = {
        "pr": args.pr,
        "commit": args.commit,
        "plan": args.plan,
        "mode": args.mode,
        "agent": (result or {}).get("agent") or "solid-critic-ci",
        "error": error,
        "cost_usd": ((result or {}).get("claude") or {}).get("total_cost_usd"),
        "turns": ((result or {}).get("claude") or {}).get("num_turns"),
        "duration_s": (result or {}).get("duration_s"),
        "findings": numbered(structured.get("findings", []), earlier["next"]),
        "checks": checks,
        "report": structured.get("report", ""),
    }
    Path(args.out).write_text(json.dumps(summary, indent=2))
    Path(args.review).write_text(json.dumps(review(summary, changed_lines(Path(args.diff).read_text()), unknown)))
    folder = Path(args.replies)
    folder.mkdir(parents=True, exist_ok=True)
    for comment_id, body in posted.items():
        (folder / f"{comment_id}.md").write_text(body)
    Path(args.state).write_text("failed" if error else "ok")
    print(f"{args.mode}: {len(summary['findings'])} findings, {len(posted)} replies, error: {error}")
    return 0


def _body(summary: dict[str, Any], elsewhere: list[dict[str, Any]], unknown: list[dict[str, Any]]) -> str:
    parts = [RUN, headline(summary["mode"], summary["findings"], summary["checks"], summary["error"], summary["agent"]), ""]
    if summary["error"]:
        parts += [f"**Error:** {summary['error']}", "", f"Fix the error and comment `/critique {summary['plan']}` again.", ""]
    parts += [
        f"`{summary['agent']}` on `{summary['plan']}`: {_money(summary['cost_usd'])} API-equivalent (not a charge), {summary['turns'] or '?'} turns, {summary['duration_s'] or '?'} s.",
        "",
    ]
    if summary["checks"]:
        parts += ["| finding | re-check | note |", "|---|---|---|"]
        parts += [f"| {c['id']} | {c['status'].replace('_', ' ')} | {c['note']} |" for c in summary["checks"]]
        parts.append("")
    if unknown:
        parts += ["**Re-checked ids with no thread on this PR:** " + ", ".join(c["id"] for c in unknown), ""]
    if elsewhere:
        parts += ["**Findings with no line to sit on**", ""]
        parts += [f"- **{f['id']}** · {f['kind']} · `{f['file']}:{f['line']}`: {f['summary']} Fix: {f['fix']}" for f in elsewhere]
        parts.append("")
    if not summary["error"]:
        parts += [
            "Triage: reply on a finding with `accept` or `reject: <reason>`; the user answers a question in its thread.",
            f"After the revision, comment `/critique {summary['plan']} recheck`.",
        ]
    if summary["report"]:
        parts += ["", "<details><summary>critic report</summary>", "", "```", summary["report"], "```", "</details>"]
    return "\n".join(parts)[:BODY_LIMIT]


def _money(cost: float | None) -> str:
    return "?" if cost is None else f"${cost:.2f}"


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result", required=True, help="the critic's result file (run_lens.py); may be missing")
    parser.add_argument("--threads", required=True, help="the earlier threads (critique_threads.py); may be missing")
    parser.add_argument("--diff", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--pr", required=True, type=int)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--mode", required=True, choices=("critique", "recheck"))
    parser.add_argument("--out", required=True)
    parser.add_argument("--review", required=True)
    parser.add_argument("--replies", required=True, help="folder: one <comment id>.md per reply")
    parser.add_argument("--state", required=True, help="written: ok, or failed when the critic gave no answer")
    return parser.parse_args()


if __name__ == "__main__":
    sys.exit(main())
