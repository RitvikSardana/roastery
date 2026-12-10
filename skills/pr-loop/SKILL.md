---
name: pr-loop
description: One pass of getting a pull request to done - its CI green and its reviewer satisfied. Works on any repository and with any reviewer - a review bot on the pull request, a local reviewer a rule names (an MCP server, a skill or a command), or CI only. Reads the review, fixes or answers each finding, fixes CI failures the PR caused, commits, pushes, replies, then reports one status per PR. Takes one or more PR numbers. Built to be driven by `/loop 5m /roastery:pr-loop <PR#>...` so it repeats until every PR is done. Use when the user says "pr loop", "run a loop for the PR until CI passes / the review is satisfied", "/roastery:pr-loop", "/pr-loop", or an old name ("greptile loop", "guard loop", "/greptile-loop").
---

# PR loop (CI + any reviewer)

One pass per invocation. `/loop` repeats it. Each pass ends with exactly one status per PR, so the loop knows whether to wait, go again or stop.

Args: PR numbers, e.g. `3807 3810`, and optionally the repo as `owner/name`. No number means the PR for the current branch (`gh pr view --json number`). No repo means the repo each PR is in (`gh pr view <n> --json url`): the upstream one, not a fork.

## Which reviewer

Decide on every pass; it is cheap, and a rule or the user can change it at any time. The first that applies wins:

1. **What the user said for this PR**, in this conversation or in its chat on a Roastery board ("review this one with X", "skip the review, CI is enough").
2. **A rule.** Run from a Roastery board, read the user's rules: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py rule --list --scope <app>`. A rule can name the reviewer ("Review helpdesk pull requests with X"), add a condition ("wait for one human approval"), or change a limit below. Without a board, the rules are what the user told you.
3. **The repo's review bot.** A bot is the reviewer when it submitted a review or a review comment on this PR, or on any of the repo's last 10 PRs (`gh pr list --state all --limit 10`, then `gh api repos/<o>/<r>/pulls/<n>/reviews` and `.../comments`, authors with `user.type == "Bot"`). Bots that only leave issue comments or checks (coverage, merge queue, CI) are not reviewers.
4. **None.** The loop still runs, for CI only.

A reviewer is one of three kinds:

- **A reviewer on the PR**: a bot that leaves reviews on GitHub. You read its threads.
- **A local reviewer**: whatever a rule or the user names that runs before a push: an MCP server, a skill, a command. See "Local reviewer".
- **None**: CI only.

When a rule names a reviewer this machine does not have (the MCP is not connected, the skill or command does not exist), do not skip the review silently: report `needs-you` with "The rule asks for <X>, but <X> is not available on this machine." When the tool itself says it does not cover this repo, and the rule gives no other instruction, fall back to step 3.

Name the reviewer and where the choice came from in the report, in these words: `from the <app> rule`, `you said so in the chat`, `found on this repository`, or `no review bot found on this repository`.

### Local reviewer

Run it in a checkout of the PR's branch at its HEAD with no other local changes (`git worktree add --detach <scratch dir> <branch>` when the checkout has other work in it; remove it after).

- Follow the tool's own instructions for a review: an MCP server gives them when it connects, a skill in its text, a command in its help. Give it the upstream repo, not a fork.
- A finding blocks when the tool says it blocks, or calls it a bug, an error or high severity. When the tool forbids pushing on some finding, obey it: fix the finding, or report `needs-you` if you think it is wrong. Never push around it.
- The tool itself fails (an HTTP 500, a timeout, an upload that never finishes): that is not a finding. Try once more, then stop. Do not push, and do not try again on later passes of the same HEAD. Report `needs-you` with the error in one line, and say the user can push it themselves; from a Roastery board, put the push command in the chat so the **Push** button shows (the build skill gives its exact form).
- Nothing goes to GitHub unless the tool's own flow or the user says so.
- Keep the link or id of each review for the report.

### People

A review or a review comment from a person is never yours to argue with. An unresolved thread a person started, or a "changes requested" review, means `needs-you`, with what they asked in one line. Fix it only when the user tells you to. The PR author's own comments are the user's: treat them as instructions.

## Per PR

1. **CI.** `gh pr checks <n>`, leaving out the reviewer's own check and merge-queue checks.
   - Any pending: CI is `running`.
   - A failure: open its log (`gh run view <run> --log-failed`). Find what fails, then check the same job on the base branch's latest run (`gh run list --branch <base> --workflow <file> --limit 1`).
     - It fails there too, or the failure is in code the PR doesn't touch: it isn't this PR's. Note it once in a PR comment ("fails on <base> too: <job>, <test>") and treat it as green.
     - It looks flaky (a timeout, a network error, passes when run alone locally): `gh run rerun <run> --failed` once per HEAD, CI is `running`.
     - Otherwise the PR caused it: fix it (step 6).
   - All green: CI is `green`.
2. **Is the review current?** (skip with no reviewer)
   - On the PR: the bot's newest review must be of the head commit (`gh pr view <n> --json headRefOid` against the review's `commit_id`; a bot that edits one summary comment names the commit there). If not, the review is `waiting`. If the bot's own comments say how to ask for a review (a mention, a command), post that once per HEAD, when the PR is a draft or the HEAD was pushed more than 20 minutes ago.
   - Local: current when you reviewed this HEAD (step 7 reviews before every push). If not, review now; it takes minutes, not a wait.
3. **Collect open findings.**
   - On the PR: the review threads through GraphQL (`pullRequest.reviewThreads`, with `isResolved` and comments). A finding is open when the thread is unresolved, the reviewer started it, and its last word is not the reviewer conceding.
   - Local: the findings of your review of HEAD that aren't fixed yet, plus any the tool still lists as open on the PR.
4. **Done?** CI is green, and either there is no reviewer, or the review of HEAD is current with no open blocking finding and every smaller one fixed or answered, and every condition a rule adds is met. Report `satisfied` and stop touching this PR.
5. **Triage each open finding.** Read the code it points at before you judge it.
   - **Fix** a real bug, a missed edge case or a correct standards point.
   - **Push back** on a false positive: reply on the thread with the concrete reason and how you verified it. For a local reviewer, drop a wrong finding of your own review, and use the tool's feedback call when it has one.
   - **Needs the user** for product calls, scope growth, or anything that changes behaviour beyond the finding. Leave it untouched and report `needs-you`.
6. **Fix, then verify.** Keep the diff to what the finding or the failing check asks, with no drive-by refactors. Run the tests for the touched code, the way the repo's own docs say. If tests fail and the cause is not obvious, stop with `needs-you`.
7. **Commit, review, push.** Invoking this skill authorises fix commits and pushes to that PR's branch only, for review findings and CI failures the PR caused only. One conventional, subject-only commit per pass (`fix(<area>): ...`) unless the repo or a rule says otherwise. Stage only the files you changed and leave unrelated local changes alone. With a local reviewer, review the new HEAD before pushing and fix what blocks in the same pass; a second `fix` commit is fine.
8. **Close the loop on threads.** Reply on each fixed thread with one line saying what changed and the short SHA, and resolve it. Leave pushback threads unresolved so the reviewer can answer.
9. Report `fixed-and-pushed`. Nothing to fix but CI running or the review pending: report `waiting`.

## Stop rules

A rule can change these numbers.

- A finding that comes back after you fixed it twice, or that the reviewer raises again after your pushback without conceding: `needs-you`. Do not argue twice.
- More than 5 fix rounds on one PR: `needs-you`. Something is ping-ponging.
- A reviewer on the PR that has said nothing on a HEAD for 30 minutes, after you asked it when you could: `needs-you`.
- A finding or a failing check that needs a change to a file outside the PR's diff: `needs-you`.

## Report

End every pass with one line per PR, and nothing else after it. Name the reviewer, where the choice came from, and CI:

```
#3807 satisfied | <reviewer> (from the helpdesk rule) clean on 8246291 <review link> | 0 open | CI green
#3810 waiting | <reviewer> (found on this repository) review pending on a1b2c3d | CI running
#3811 fixed-and-pushed | no reviewer (no review bot found on this repository) | CI: fixed sla.spec timeout | e4f5a6b
#3812 needs-you | <reviewer> (you said so in the chat) "..." is a product call <review link> | CI green
#3813 needs-you | a person asked for a change: "..." | CI green
```

Asked to loop ("loop till it's done", "keep going") but not running under `/loop`: start it with `/loop 5m /roastery:pr-loop <n>...` (the Skill tool, skill `loop`) instead of ending after one pass, and never end a pass on a question the user has already answered.

Under `/loop`, when every PR is `satisfied`, or any is `needs-you` and the rest are satisfied, end the loop. If anything is `waiting` or `fixed-and-pushed`, the next pass is in 5 minutes, never longer: start the loop as `/loop 5m /roastery:pr-loop ...`, and if it was started self-paced, schedule each wakeup at 300 seconds. A slower pace leaves a finished review sitting unanswered.
