import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from plan_checks import Plan, coverage, names, steps  # noqa: E402
from scenarios import scenarios_in  # noqa: E402

FEATURE = """Feature: Loans

  Scenario: A member borrows a copy
    Given a book

  Scenario: A member returns a copy
    Given a loan

  @documented-only
  Scenario: A librarian reads the overdue list aloud
    Given a list
"""

OTHER = """Feature: Catalog

  Scenario: A book is added
    Given a title
"""

PLAN = """# Loans — plan

## Prototype numbers
| size | time |

## Steps
| # | What | Layers | Scenarios | Size | Hot path |
|---|------|--------|-----------|------|----------|
| 1 | Borrow | domain, store | A member borrows a copy · *catalog:* A book is added (changed line) | large | yes, for the count (numbers above) |
| 2 | Return and read | domain | A member returns a copy · A librarian reads the overdue list aloud | small | no |

**The step 1 seam.** Borrow alone is the smallest behavior; there is no seam inside it.

### Interface (public names) per step

**Step 1**
- `library.models`: adds `Loan`.

**Step 2**
none

**Docs per step:**
- the design doc.
"""


def checked(plan: str) -> dict[str, object]:
    parsed = Plan.parse(plan)
    own = scenarios_in(FEATURE, "specs/loans/loans.feature")
    others = {"catalog": scenarios_in(OTHER, "specs/catalog/catalog.feature")}
    return {"coverage": coverage(parsed, own, others), "steps": steps(parsed), "names": names(parsed)}


class TestAGoodPlan(unittest.TestCase):
    def test_every_row_passes(self) -> None:
        results = checked(PLAN)

        self.assertEqual({check: result.state for check, result in results.items()}, {"coverage": "pass", "steps": "pass", "names": "pass"})

    def test_the_headlines_give_the_counts(self) -> None:
        results = checked(PLAN)

        self.assertEqual(results["coverage"].headline, "3 of 3 scenarios, each in one step; 1 of other features")
        self.assertEqual(results["steps"].headline, "2 steps (1: large, 2: small); hot path: 1")
        self.assertEqual(results["names"].headline, "public names listed for every step; 1 of 2 change any")


class TestCoverage(unittest.TestCase):
    def test_a_scenario_in_no_step_fails(self) -> None:
        result = checked(PLAN.replace("A member returns a copy · ", ""))["coverage"]

        self.assertEqual(result.state, "fail")
        self.assertIn("- A member returns a copy", result.details)

    def test_a_scenario_in_two_steps_fails(self) -> None:
        result = checked(PLAN.replace("| A member returns a copy ·", "| A member borrows a copy · A member returns a copy ·"))["coverage"]

        self.assertEqual(result.state, "fail")
        self.assertIn("A member borrows a copy (steps 1, 2)", result.details)

    def test_a_mistyped_name_fails(self) -> None:
        result = checked(PLAN.replace("A member returns a copy ·", "A member returns the copy ·"))["coverage"]

        self.assertEqual(result.state, "fail")
        self.assertIn("step 2: A member returns the copy", result.details)

    def test_a_scenario_of_an_unknown_feature_fails(self) -> None:
        result = checked(PLAN.replace("*catalog:*", "*shelves:*"))["coverage"]

        self.assertEqual(result.state, "fail")
        self.assertIn("(no feature `shelves` found)", result.details)

    def test_a_plan_with_no_steps_table_fails(self) -> None:
        result = checked("# Loans — plan\n\n## Job\nLend books.\n")["coverage"]

        self.assertEqual(result.state, "fail")


class TestSteps(unittest.TestCase):
    def test_a_size_in_lines_fails(self) -> None:
        result = checked(PLAN.replace("| small | no |", "| 300 lines | no |"))["steps"]

        self.assertEqual(result.state, "fail")
        self.assertIn("step 2: size `300 lines` is not small, medium or large", result.details)

    def test_a_hot_path_cell_with_no_answer_fails(self) -> None:
        result = checked(PLAN.replace("| small | no |", "| small | maybe |"))["steps"]

        self.assertIn("step 2: the hot-path cell does not start with yes or no", result.details)

    def test_a_hot_path_with_no_numbers_fails(self) -> None:
        result = checked(PLAN.replace("## Prototype numbers", "## Measurements").replace("(numbers above)", "(see above)"))["steps"]

        self.assertIn("step 1 is a hot path with no prototype numbers in the plan", result.details)

    def test_a_large_step_with_no_seam_fails(self) -> None:
        result = checked(PLAN.replace("**The step 1 seam.** Borrow alone is the smallest behavior; there is no seam inside it.\n", ""))["steps"]

        self.assertIn("step 1 is large and names no seam", result.details)

    def test_steps_out_of_order_fail(self) -> None:
        result = checked(PLAN.replace("| 2 | Return", "| 3 | Return"))["steps"]

        self.assertIn("the steps are numbered 1, 3, not 1 to 2", result.details)

    def test_a_step_with_no_scenario_warns(self) -> None:
        plan = PLAN.replace("A member returns a copy · A librarian reads the overdue list aloud", "—")

        self.assertEqual(checked(plan)["steps"].state, "warn")


class TestNames(unittest.TestCase):
    def test_a_step_with_no_block_fails(self) -> None:
        result = checked(PLAN.replace("**Step 2**\nnone\n", ""))["names"]

        self.assertEqual(result.state, "fail")
        self.assertIn("step 2 has no `**Step 2**` block", result.details)

    def test_an_empty_block_fails(self) -> None:
        result = checked(PLAN.replace("**Step 2**\nnone\n", "**Step 2**\n"))["names"]

        self.assertIn("step 2's block is empty", result.details)

    def test_a_plan_with_no_interface_section_fails(self) -> None:
        result = checked(PLAN.replace("### Interface (public names) per step", "### Public API"))["names"]

        self.assertEqual(result.state, "fail")


class TestMain(unittest.TestCase):
    def test_it_writes_three_result_files_from_the_specs_folders(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for path, text in {"specs/loans/plan.md": PLAN, "specs/loans/loans.feature": FEATURE, "specs/catalog/catalog.feature": OTHER}.items():
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_text(text)

            subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / "plan_checks.py"), "--root", folder, "--feature", "loans", "--out", f"{folder}/out"], check=True, capture_output=True)

            states = {p.stem: json.loads(p.read_text())["state"] for p in (root / "out").glob("*.json")}
            self.assertEqual(states, {"coverage": "pass", "steps": "pass", "names": "pass"})

    def test_no_plan_fails_every_row(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / "plan_checks.py"), "--root", folder, "--feature", "loans", "--out", f"{folder}/out"], check=True, capture_output=True)

            states = {json.loads(p.read_text())["state"] for p in (Path(folder) / "out").glob("*.json")}
            self.assertEqual(states, {"fail"})


if __name__ == "__main__":
    unittest.main()
