"""The plan scorecard: what a script can check in a plan before the critic reads it.

Three rows, one result file each:
- coverage: every scenario of the feature's `.feature` files is in exactly one step of the Steps
  table, and every name there is a scenario (`*other:* <name>` names a scenario of the feature
  `other`; a note in parentheses at the end of a name is left out);
- steps: the steps are numbered 1 to n; each has a size (small, medium or large); each says
  whether it is a hot path (yes or no), and a hot path rests on prototype numbers; a large step
  names its seam (a line with "seam" and "step N");
- names: the section "Interface (public names) per step" has a `**Step N**` block for each step,
  a list of names or "none".

The plan's format is the one `solid-workflow-ci` asks for (§ 2, "Plan"): the Steps table has the
columns `#`, `Scenarios`, `Size` and `Hot path`, and the scenarios of a step are split by ` · `.
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from scenarios import Scenario, scenarios_in

SIZES = ("small", "medium", "large")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
STEP_BLOCK = re.compile(r"^\*\*Step (\d+)\*\*\s*$")
BOLD_LINE = re.compile(r"^\*\*[^*]+\*\*")
OTHER_FEATURE = re.compile(r"^[*_]([\w.-]+):[*_]\s*")
NOTE = re.compile(r"\s*\([^()]*\)$")
STEP_NUMBER = re.compile(r"\bstep\s+(\d+)", re.IGNORECASE)
MARKUP = str.maketrans("", "", "*_`")


@dataclass(frozen=True)
class Step:
    """One row of the plan's Steps table, as written."""

    number: str
    scenarios: tuple[str, ...]
    size: str
    hot_path: str


@dataclass(frozen=True)
class Plan:
    """The parts of a plan the scorecard reads."""

    steps: tuple[Step, ...]
    columns: tuple[str, ...]
    interface: dict[str, list[str]] | None
    text: str

    @classmethod
    def parse(cls, text: str) -> "Plan":
        """Read the Steps table and the Interface section of a plan."""
        lines = text.splitlines()
        columns, rows = _table_after(lines, "steps")
        steps = tuple(_step(dict(zip(columns, row, strict=False))) for row in rows)
        return cls(steps, columns, _interface(lines), text)


@dataclass(frozen=True)
class Result:
    """One row of the scorecard."""

    check: str
    state: str
    headline: str
    details: str

    def write(self, folder: Path) -> None:
        """Write the result file the scorecard merges."""
        (folder / f"{self.check}.json").write_text(json.dumps(self.__dict__))


def coverage(plan: Plan, own: list[Scenario], others: dict[str, list[Scenario]]) -> Result:
    """Every scenario of the feature in exactly one step, and no name that is not a scenario."""
    steps_of: dict[str, list[str]] = {}
    unknown: list[str] = []
    for step in plan.steps:
        for cited in step.scenarios:
            feature, name = _split_feature(cited)
            known = {s.name for s in (others.get(feature, []) if feature else own)}
            match = name if name in known else NOTE.sub("", name)
            if match in known:
                steps_of.setdefault(f"{feature}: {match}" if feature else match, []).append(step.number)
            else:
                unknown.append(f"step {step.number}: {cited}" + (f" (no feature `{feature}` found)" if feature and feature not in others else ""))
    missing = [s.name for s in own if s.name not in steps_of]
    twice = [f"{name} (steps {', '.join(numbers)})" for name, numbers in steps_of.items() if len(numbers) > 1]
    sections = [("In no step", missing), ("In more than one step", twice), ("Not a scenario of the spec (renamed or mistyped?)", unknown)]
    if not plan.steps:
        return Result("coverage", "fail", "no Steps table with a Scenarios column", _table_help())
    if any(names for _, names in sections):
        counts = [f"{len(names)} {title.split(' (')[0].lower()}" for title, names in sections if names]
        return Result("coverage", "fail", f"{len(own) - len(missing)} of {len(own)} scenarios in a step; " + "; ".join(counts), _listed(sections))
    other = len(steps_of) - len(own)
    return Result("coverage", "pass", f"{len(own)} of {len(own)} scenarios, each in one step" + (f"; {other} of other features" if other else ""), "")


def steps(plan: Plan) -> Result:
    """Numbered steps, each with a size and a hot-path answer, a hot path with numbers, a large step with its seam."""
    if not plan.steps:
        return Result("steps", "fail", "no Steps table", _table_help())
    problems: list[str] = []
    warnings: list[str] = []
    for missing in sorted({"#", "size", "hot path"} - set(plan.columns)):
        problems.append(f"the Steps table has no `{missing}` column")
    numbers = [step.number for step in plan.steps]
    if numbers != [str(n) for n in range(1, len(numbers) + 1)]:
        problems.append(f"the steps are numbered {', '.join(numbers)}, not 1 to {len(numbers)}")
    seams = _steps_with_a_seam(plan.text)
    numbers_given = "prototype" in plan.text.lower()
    for step in plan.steps:
        problems += _step_problems(step, seams, numbers_given)
        if not step.scenarios:
            warnings.append(f"step {step.number} names no scenario: a step adds behavior a scenario asks for")
    sizes = ", ".join(f"{step.number}: {step.size or '?'}" for step in plan.steps)
    if problems:
        return Result("steps", "fail", f"{len(problems)} problems in {len(plan.steps)} steps", "\n".join(f"- {p}" for p in problems + warnings))
    if warnings:
        return Result("steps", "warn", f"{len(plan.steps)} steps; {len(warnings)} with no scenario", "\n".join(f"- {w}" for w in warnings))
    hot = [step.number for step in plan.steps if _answer(step.hot_path) == "yes"]
    return Result("steps", "pass", f"{len(plan.steps)} steps ({sizes}); hot path: {', '.join(hot) or 'none'}", "")


def names(plan: Plan) -> Result:
    """A public-names block for each step: a list, or "none"."""
    if plan.interface is None:
        return Result("names", "fail", "no section `Interface (public names) per step`", "Add the section, with a `**Step N**` block for each step: its public names, or `none`.")
    numbers = [step.number for step in plan.steps]
    problems = [f"step {n} has no `**Step {n}**` block" for n in numbers if n not in plan.interface]
    problems += [f"`**Step {n}**` is not a step of the table" for n in plan.interface if n not in numbers]
    problems += [f"step {n}'s block is empty: list its names, or write `none`" for n, block in plan.interface.items() if n in numbers and not block]
    if problems:
        return Result("names", "fail", f"{len(problems)} problems in the public names per step", "\n".join(f"- {p}" for p in problems))
    changing = [n for n in numbers if _answer(" ".join(plan.interface[n])) != "none"]
    return Result("names", "pass", f"public names listed for every step; {len(changing)} of {len(numbers)} change any", "")


def feature_files(root: Path, feature: str) -> list[Scenario]:
    """The scenarios of every `.feature` file in a `specs/<feature>/` folder under root."""
    found: list[Scenario] = []
    for path in sorted(root.rglob("*.feature")):
        if path.parent.name == feature and path.parent.parent.name == "specs" and not _hidden(path.relative_to(root)):
            found += scenarios_in(path.read_text(), path.relative_to(root).as_posix())
    return found


def main() -> int:
    """Write the three result files of the plan scorecard."""
    args = _arguments()
    root, out = Path(args.root), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    plans = [p for p in root.rglob("plan.md") if p.parent.name == args.feature and p.parent.parent.name == "specs" and not _hidden(p.relative_to(root))]
    if len(plans) != 1:
        found = ", ".join(p.relative_to(root).as_posix() for p in plans) or "none"
        for check in ("coverage", "steps", "names"):
            Result(check, "fail", f"not one plan of `{args.feature}` (found: {found})", "").write(out)
        return 0
    plan = Plan.parse(plans[0].read_text())
    others = {feature: feature_files(root, feature) for feature in _other_features(plan)}
    for result in (coverage(plan, feature_files(root, args.feature), {f: s for f, s in others.items() if s}), steps(plan), names(plan)):
        result.write(out)
        print(f"{result.check}: {result.state}: {result.headline}")
    return 0


def _table_after(lines: list[str], heading: str) -> tuple[tuple[str, ...], list[list[str]]]:
    start = next((i for i, line in enumerate(lines) if (m := HEADING.match(line)) and m.group(2).lower() == heading), None)
    if start is None:
        return (), []
    table = []
    for line in lines[start + 1 :]:
        if HEADING.match(line):
            break
        if line.strip().startswith("|"):
            table.append([cell.strip() for cell in line.strip().strip("|").split("|")])
        elif table:
            break
    if len(table) < 2:
        return (), []
    return tuple(cell.lower().translate(MARKUP) for cell in table[0]), table[2:]


def _step(row: dict[str, str]) -> Step:
    cell = row.get("scenarios", "").strip()
    cited = () if cell.translate(MARKUP).lower() in {"", "—", "-", "none"} else tuple(name.strip() for name in cell.split("·") if name.strip())
    return Step(row.get("#", "").translate(MARKUP).strip(), cited, row.get("size", "").translate(MARKUP).strip().lower(), row.get("hot path", ""))


def _step_problems(step: Step, seams: set[str], numbers_given: bool) -> list[str]:
    problems = []
    if step.size not in SIZES:
        problems.append(f"step {step.number}: size `{step.size or 'empty'}` is not small, medium or large (no line counts)")
    answer = _answer(step.hot_path)
    if answer not in {"yes", "no"}:
        problems.append(f"step {step.number}: the hot-path cell does not start with yes or no")
    elif answer == "yes" and not (numbers_given or re.search(r"\d", step.hot_path)):
        problems.append(f"step {step.number} is a hot path with no prototype numbers in the plan")
    if step.size == "large" and step.number not in seams:
        problems.append(f"step {step.number} is large and names no seam: a line with `seam` and `step {step.number}`, the seam or why there is none")
    return problems


def _interface(lines: list[str]) -> dict[str, list[str]] | None:
    start = next((i for i, line in enumerate(lines) if (m := HEADING.match(line)) and m.group(2).lower().startswith("interface")), None)
    if start is None:
        return None
    blocks: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines[start + 1 :]:
        if HEADING.match(line):
            break
        if match := STEP_BLOCK.match(line.strip()):
            current = match.group(1)
            blocks[current] = []
        elif BOLD_LINE.match(line.strip()):
            current = None
        elif current and line.strip():
            blocks[current].append(line.strip())
    return blocks


def _steps_with_a_seam(text: str) -> set[str]:
    return {number for line in text.splitlines() if "seam" in line.lower() for number in STEP_NUMBER.findall(line)}


def _other_features(plan: Plan) -> set[str]:
    return {feature for step in plan.steps for cited in step.scenarios if (feature := _split_feature(cited)[0])}


def _split_feature(cited: str) -> tuple[str | None, str]:
    if match := OTHER_FEATURE.match(cited):
        return match.group(1), cited[match.end() :].strip()
    return None, cited


def _answer(cell: str) -> str:
    words = cell.translate(MARKUP).strip().lower().split()
    return words[0].rstrip(":,.;") if words else ""


def _listed(sections: list[tuple[str, list[str]]]) -> str:
    lines: list[str] = []
    for title, entries in sections:
        if entries:
            lines += [f"**{title}**", *[f"- {entry}" for entry in sorted(entries)], ""]
    return "\n".join(lines) + "A step's Scenarios cell names each scenario exactly, split by ` · `."


def _table_help() -> str:
    return "The plan needs `## Steps` with a table: `| # | What | Layers | Scenarios | Size | Hot path |`."


def _hidden(relative: Path) -> bool:
    return any(part.startswith(".") for part in relative.parts)


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, help="the PR's checkout")
    parser.add_argument("--feature", required=True, help="the feature's name: its folder under specs/")
    parser.add_argument("--out", required=True, help="the folder of the result files")
    return parser.parse_args()


if __name__ == "__main__":
    sys.exit(main())
