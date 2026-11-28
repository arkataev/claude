import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI))

from critique_threads import prompt_text, since, threads  # noqa: E402
from post_critique import anchored, numbered, replies  # noqa: E402

PLAN = "specs/loans/plan.md"
DIFF = f"""diff --git a/{PLAN} b/{PLAN}
new file mode 100644
--- /dev/null
+++ b/{PLAN}
@@ -0,0 +1,3 @@
+# Loans — plan
+## Steps
+| 1 | Borrow |
"""
REFUSED_LOGIN = {"lens": "critique", "agent": "solid-critic-ci", "error": "claude: 401 Invalid bearer token", "claude": {"is_error": True, "result": "401"}}


def finding(**changes: object) -> dict[str, object]:
    return {
        "file": PLAN,
        "line": 3,
        "kind": "gap",
        "rule": "global: statement budget",
        "summary": "Borrow has no statement budget.",
        "evidence": "src/store.py:40 reads twice.",
        "fix": "Add the budget row to step 1.",
        "verified": "verified",
        "guard": "",
    } | changes


def critic(findings: list[dict[str, object]], checks: list[dict[str, object]] | None = None) -> dict[str, object]:
    structured = {"findings": findings, "checks": checks or [], "clean_areas": [], "report": "C report"}
    return {"lens": "critique", "agent": "solid-critic-ci", "error": None, "duration_s": 90.0, "claude": {"is_error": False, "total_cost_usd": 1.5, "num_turns": 20, "structured_output": structured}}


def comment(id_: int, body: str, *, reply_to: int | None = None, author: str = "github-actions[bot]", at: str = "2026-11-28T10:00:00Z") -> dict[str, object]:
    return {"id": id_, "body": body, "in_reply_to_id": reply_to, "user": {"login": author}, "created_at": at, "path": PLAN, "line": 3}


THREAD_COMMENTS = [
    comment(11, "<!-- flow-critique C1 -->\n**C1** · blocking\n\nThe claim about `book` is false."),
    comment(12, "<!-- flow-critique C2 -->\n**C2** · gap\n\nNo budget."),
    comment(13, "accept", reply_to=11, author="owner", at="2026-11-28T10:05:00Z"),
    comment(14, "reject: the budget is in step 2", reply_to=12, author="owner", at="2026-11-28T10:06:00Z"),
    comment(15, "<!-- flow-recheck C2 resolved -->\n**C2 re-check:** resolved.", reply_to=12, at="2026-11-28T10:20:00Z"),
]


class TestThreads(unittest.TestCase):
    def test_a_finding_carries_its_replies(self) -> None:
        found = threads(THREAD_COMMENTS)

        self.assertEqual([t.id for t in found], ["C1", "C2"])
        self.assertEqual([(r.author, r.body) for r in found[0].replies], [("owner", "accept")])

    def test_a_finding_the_last_recheck_resolved_is_closed(self) -> None:
        found = threads(THREAD_COMMENTS)

        self.assertEqual([t.closed for t in found], [False, True])

    def test_a_later_not_resolved_reopens_it(self) -> None:
        reopened = [*THREAD_COMMENTS, comment(16, "<!-- flow-recheck C2 not_resolved -->\n**C2 re-check:** not resolved.", reply_to=12, at="2026-11-28T11:00:00Z")]

        self.assertFalse(threads(reopened)[1].closed)

    def test_the_prompt_shows_only_open_findings_with_their_triage(self) -> None:
        text = prompt_text(threads(THREAD_COMMENTS))

        self.assertIn("### C1, on `specs/loans/plan.md:3`", text)
        self.assertIn("- owner: accept", text)
        self.assertNotIn("C2", text)

    def test_the_diff_starts_at_the_latest_critique_run(self) -> None:
        reviews = [
            {"body": "<!-- flow-critique-run -->\n### Plan critique", "commit_id": "aaa", "submitted_at": "2026-11-28T10:00:00Z"},
            {"body": "### Flow review", "commit_id": "zzz", "submitted_at": "2026-11-28T12:00:00Z"},
            {"body": "<!-- flow-critique-run -->\n### Plan re-check", "commit_id": "bbb", "submitted_at": "2026-11-28T11:00:00Z"},
        ]

        self.assertEqual(since(reviews), "bbb")
        self.assertIsNone(since([]))


class TestPosting(unittest.TestCase):
    def test_findings_are_numbered_on_from_earlier_critiques_blocking_first(self) -> None:
        found = numbered([finding(kind="challenge"), finding(kind="blocking")], first=3)

        self.assertEqual([(f["id"], f["kind"]) for f in found], [("C3", "blocking"), ("C4", "challenge")])

    def test_a_finding_off_the_diff_moves_to_the_plans_first_changed_line(self) -> None:
        changed = {PLAN: {1, 2, 3}}

        self.assertEqual(anchored(finding(line=2), changed, PLAN), (PLAN, 2))
        self.assertEqual(anchored(finding(file="src/store.py", line=40), changed, PLAN), (PLAN, 1))
        self.assertIsNone(anchored(finding(file="src/store.py"), {}, PLAN))

    def test_a_recheck_replies_on_each_known_thread(self) -> None:
        posted, unknown = replies([{"id": "C1", "status": "not_resolved", "note": "still false"}, {"id": "C9", "status": "resolved", "note": ""}], {"C1": 11})

        self.assertEqual(posted, {11: "<!-- flow-recheck C1 not_resolved -->\n**C1 re-check:** not resolved. still false"})
        self.assertEqual([c["id"] for c in unknown], ["C9"])


class TestMain(unittest.TestCase):
    def run_post(self, result: dict[str, object] | None, mode: str = "critique", earlier: dict[str, object] | None = None) -> dict[str, object]:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "pr.diff").write_text(DIFF)
            if result is not None:
                (root / "critic.json").write_text(json.dumps(result))
            if earlier is not None:
                (root / "threads.json").write_text(json.dumps(earlier))
            command = [sys.executable, str(CI / "post_critique.py"), "--result", f"{folder}/critic.json", "--threads", f"{folder}/threads.json", "--diff", f"{folder}/pr.diff", "--plan", PLAN, "--pr", "7", "--commit", "abc", "--mode", mode]
            command += ["--out", f"{folder}/findings.json", "--review", f"{folder}/review.json", "--replies", f"{folder}/replies", "--state", f"{folder}/state.txt"]
            subprocess.run(command, check=True, capture_output=True)
            return {
                "review": json.loads((root / "review.json").read_text()),
                "state": (root / "state.txt").read_text(),
                "replies": {p.name: p.read_text() for p in (root / "replies").glob("*.md")},
            }

    def test_a_refused_login_fails_the_run_and_says_so(self) -> None:
        posted = self.run_post(REFUSED_LOGIN)

        self.assertEqual(posted["state"], "failed")
        self.assertIn("FAILED: `solid-critic-ci` gave no critique", posted["review"]["body"])
        self.assertEqual(posted["review"]["comments"], [])

    def test_a_missing_result_fails_the_run(self) -> None:
        posted = self.run_post(None)

        self.assertEqual(posted["state"], "failed")
        self.assertIn("broke before it wrote a result", posted["review"]["body"])

    def test_a_critique_posts_each_finding_on_its_line(self) -> None:
        posted = self.run_post(critic([finding(), finding(kind="question", line=2)]))

        self.assertEqual(posted["state"], "ok")
        self.assertTrue(posted["review"]["body"].startswith("<!-- flow-critique-run -->\n### Plan critique (pilot): 0 blocking, 1 question, 1 gap, 0 challenge"))
        self.assertEqual([(c["line"], c["body"].splitlines()[0]) for c in posted["review"]["comments"]], [(2, "<!-- flow-critique C1 -->"), (3, "<!-- flow-critique C2 -->")])
        self.assertIn("**Options:** Add the budget row to step 1.", posted["review"]["comments"][0]["body"])

    def test_a_recheck_replies_and_counts_what_it_resolved(self) -> None:
        checks = [{"id": "C1", "status": "resolved", "note": "the claim is gone"}, {"id": "C2", "status": "not_resolved", "note": "no row yet"}]

        posted = self.run_post(critic([], checks), mode="recheck", earlier={"next": 3, "comments": {"C1": 11, "C2": 12}})

        self.assertIn("### Plan re-check (pilot): 1 of 2 resolved", posted["review"]["body"])
        self.assertEqual(sorted(posted["replies"]), ["11.md", "12.md"])
        self.assertIn("**C2 re-check:** not resolved. no row yet", posted["replies"]["12.md"])


if __name__ == "__main__":
    unittest.main()
