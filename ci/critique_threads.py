"""Read a plan PR's critique threads: the critic's re-check input, and where new numbering starts.

A finding of the critique is a review comment that starts with `<!-- flow-critique C3 -->`, and
the replies on its thread are its triage. A re-check replies on the thread with
`<!-- flow-recheck C3 resolved -->` (or `not_resolved`), and a resolved finding's thread is
closed. Each run's review starts with `<!-- flow-critique-run -->`; the commit of the latest one is
where the next re-check's diff begins.
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

RUN = "<!-- flow-critique-run -->"
FINDING = re.compile(r"^<!-- flow-critique (C\d+) -->\n?")
RECHECK = re.compile(r"^<!-- flow-recheck (C\d+) (resolved|not_resolved) -->\n?")


def finding_mark(finding_id: str) -> str:
    """The first line of a finding's comment."""
    return f"<!-- flow-critique {finding_id} -->"


def recheck_mark(finding_id: str, status: str) -> str:
    """The first line of a re-check's reply on a finding's thread."""
    return f"<!-- flow-recheck {finding_id} {status} -->"


@dataclass(frozen=True)
class Reply:
    """One reply on a finding's thread."""

    author: str
    body: str
    recheck: str | None


@dataclass(frozen=True)
class Thread:
    """One finding of a critique, with the replies on its thread."""

    id: str
    comment_id: int
    path: str
    line: int | None
    body: str
    replies: tuple[Reply, ...]

    @property
    def closed(self) -> bool:
        """Whether the latest re-check found it resolved."""
        statuses = [reply.recheck for reply in self.replies if reply.recheck]
        return bool(statuses) and statuses[-1] == "resolved"


def threads(comments: list[dict[str, Any]]) -> list[Thread]:
    """The critique's findings, in order of their numbers, each with its thread's replies."""
    ordered = sorted(comments, key=lambda c: (c["created_at"], c["id"]))
    found = []
    for root in ordered:
        if root.get("in_reply_to_id") or not (match := FINDING.match(root["body"])):
            continue
        replies = tuple(_reply(c) for c in ordered if c.get("in_reply_to_id") == root["id"])
        found.append(Thread(match.group(1), root["id"], root["path"], root.get("line") or root.get("original_line"), FINDING.sub("", root["body"]).strip(), replies))
    return sorted(found, key=lambda t: int(t.id[1:]))


def since(reviews: list[dict[str, Any]]) -> str | None:
    """The commit of the latest critique run, where the re-check's diff begins."""
    runs = [r for r in reviews if (r.get("body") or "").startswith(RUN) and r.get("commit_id")]
    return max(runs, key=lambda r: r.get("submitted_at") or "")["commit_id"] if runs else None


def prompt_text(found: list[Thread]) -> str:
    """The open findings and their replies, as the re-check's prompt shows them."""
    parts = []
    for thread in (t for t in found if not t.closed):
        parts += [f"### {thread.id}, on `{thread.path}:{thread.line or '?'}`", "", thread.body, ""]
        replies = [r for r in thread.replies if not r.recheck]
        parts += ["Replies:", *[f"- {r.author}: {r.body}" for r in replies]] if replies else ["No reply on its thread."]
        parts.append("")
    return "\n".join(parts)


def main() -> int:
    """Write the threads' summary (JSON) and the re-check's view of them (Markdown)."""
    args = _arguments()
    found = threads(_flat(json.loads(Path(args.comments).read_text())))
    reviews = _flat(json.loads(Path(args.reviews).read_text()))
    summary = {
        "next": max((int(t.id[1:]) for t in found), default=0) + 1,
        "comments": {t.id: t.comment_id for t in found},
        "open": [t.id for t in found if not t.closed],
        "since": since(reviews),
    }
    Path(args.out_json).write_text(json.dumps(summary, indent=2))
    Path(args.out_md).write_text(prompt_text(found))
    print(f"{len(found)} findings, {len(summary['open'])} open, since {summary['since']}")
    return 0


def _reply(comment: dict[str, Any]) -> Reply:
    match = RECHECK.match(comment["body"])
    return Reply(comment["user"]["login"], RECHECK.sub("", comment["body"]).strip(), match.group(2) if match else None)


def _flat(pages: list[Any]) -> list[dict[str, Any]]:
    # `gh api --paginate --slurp` gives a list of pages; a single page is a list of items.
    return [item for page in pages for item in page] if pages and isinstance(pages[0], list) else pages


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comments", required=True, help="the PR's review comments (gh api --slurp)")
    parser.add_argument("--reviews", required=True, help="the PR's reviews (gh api --slurp)")
    parser.add_argument("--out-json", required=True)
    parser.add_argument("--out-md", required=True)
    return parser.parse_args()


if __name__ == "__main__":
    sys.exit(main())
