Re-check the revised plan {plan}.

This is your agent's re-check, as a new run: you have not read the plan before in this session,
so read what the findings below need. Your earlier findings on this plan, each with the replies
on its PR thread (the designer's triage, and the user's answers to questions), are:

{threads}
Since the last critique, the spec's folder changed by this diff:

```diff
{plan_diff}
```

The plan scorecard on this commit:

{scorecard}
Check only these findings and the sections the diff changed. Give one item of "checks" for each
finding listed: resolved, or not_resolved with what is still wrong. A finding the designer
rejected stays rejected, and is resolved, unless the reason it gives is false about the plan or
the code: then it is not_resolved, with the evidence. A question is resolved when the user
answered it and the plan follows the answer. Something the revision newly broke is a new item of
"findings", on the plan's line. Do not report again what a scorecard row reports.

This is a CI run on a pull request. There is no designer to ask and no follow-up message: give
your whole re-check in this one answer, as the JSON schema asks, with your re-check report (15
lines or fewer) in "report".
