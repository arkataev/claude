Critique the plan {plan}.

The caller ran the plan scorecard in CI just now, on this same commit:

{scorecard}
Every row is already on the PR: do not report again what a row reports (a scenario in no step or
in two, a step with no size or no hot-path answer, a large step with no seam, a step with no
public-names block). Spend your findings on what no script sees: whether a claim about the code
is true, whether a size or a seam is right, whether a step's public names are all the names its
changes imply.

This is a CI run on a pull request that adds the plan to the feature branch. There is no designer
to ask and no follow-up message: give your whole critique in this one answer. Your final answer
must match the JSON schema: put your report in "report", and every finding of the report
(blocking, questions for the user, gaps, challenges) also as one item of "findings". A finding's
"file" and "line" are the line of the plan (or of another file in the spec's folder) it is about,
so it shows on that line of the PR; the code it rests on goes in "evidence", as file:line. Leave
"checks" empty.
