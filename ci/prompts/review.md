Review the change for the brief {brief}.

{lens}
The caller ran the gate and the step scorecard in CI just now, on this same commit:

{scorecard}
Do not run the gate again; report its row as the gate's result. Every row is already on the PR:
do not report again what a row reports (a scenario with no citing test, the size, a public name).
Spend your findings on what no script sees, such as whether a citing test really checks its
scenario.

This is a CI run on a pull request. The change under review is the working-tree diff against the
PR's base (`git diff` plus the untracked files in `git status`). There is no designer to ask and
no follow-up message: give your whole review in this one answer. Your final answer must match the
JSON schema: put the review skill's report in "report", and every finding of the report also as
one item of "findings".
