export const meta = {
  name: 'roastery',
  description: 'Software factory: build each card (or address the user\'s board comments), review it through independent lenses, fix, loop, then run the related tests and a completeness critic',
  phases: [
    { title: 'Build', detail: 'one builder per card, or one comment-fixer per card in feedback mode (a fast-lane card: one agent does it all)' },
    { title: 'Review', detail: 'code and UI lenses per card, then a fixer; a second round only after a high issue' },
    { title: 'Integrate', detail: 'related tests across the cards, regressions fixed; architecture + UI matrix pages and the completeness critic in parallel (a one-card feedback run: only the tests around its change)' },
    { title: 'Critic', detail: 'what is still missing against the goal (skipped in feedback mode)' },
  ],
}

// args: {
//   goal: "what the user asked for, in their words",
//   context: "project paths, stack, docs to read first (paths and URLs, not their contents)",
//   rules: "hard rules: test site only, how to migrate, never kill processes, private test output...",
//   board: "/abs/project/.factory/<feature-slug>", cli: "python3 /abs/path/board.py",
//   tests: { backend: "full backend command", e2e: "full e2e command" },
//   rounds: 2,                // most review rounds; a feedback run always has 1
//   feedback: false,          // true: the cards already exist; start by addressing the user's open board comments
//   lenses: [{ key, prompt, lightPrompt?, ui?, fullOnly?, skills? }],   // optional, defaults below
//   skills: { build: [...], ui: [...], review: [...] },   // optional, defaults below (Frappe); [] to skip. review: extra skills for the code lens
//   git: { repo: "/abs/app repo", trailers: ["Co-Authored-By: ..."] },  // optional: coders commit locally, per card, never push
//   agentType: "factory-agent",   // optional: a lighter agent definition, when ~/.claude/agents/factory-agent.md exists
//   cards: [{ id, title, spec, ui: true|false, level: 'light'|'full' (default full), lane: 'fast' (feedback only),
//             after: ['card id', ...] (start once those cards are built), files: "where it lives (optional)" }]
// }
const A = args
// agentType "factory-agent" (~/.claude/agents/factory-agent.md) starts each agent without the MCP tools it never uses
const AGENT = A.agentType ? { agentType: A.agentType } : {}
// A feedback run is sized by the user's comment, not the card: light review, one round, whatever the args say.
// Coders run only the tests they wrote, so review starts early; the existing tests around the change run once, on the
// final code, in Testing. With one card there is nothing to collide with: Testing covers only the files this run
// changed, and there is no architect (the orchestrator rebuilds the UI matrix page, SKILL.md section 5).
const ROUNDS = A.feedback ? 1 : (A.rounds ?? 2)
const SMALL = A.feedback && A.cards.length === 1
// Skills each agent loads with the Skill tool before working. Builders, fixers and the integrator write code.
const SKILLS = { build: ['frappe-skills:frappe-app-dev'], ui: ['frappe-ui:frappe-ui'], review: [], ...A.skills }
const CODE_REVIEW = 'Code review: correctness, permissions and guest access, injection, SSRF, N+1 queries, error handling, races, against the frappe-code-review checklist. Also report over-engineering as the simplicity-review skill finds it (what to delete and what replaces it), as medium at most.'
const UI_REVIEW = (dark) => `UI/UX review. The coder's screenshots are on the card: the board start command lists each caption with its file. Read those first, and shoot only what they don't cover, from a scratch Playwright spec: every screen this card touches, in each state it can be in (default, empty, error, plus open/long text where they apply), at desktop 1440x900 and phone 390x844, ${dark ? 'in light, and in dark only when this card changes colours, tokens or theme-dependent styles' : 'light theme only'}. Only states that LOOK different: skip hover, focus and loading unless this card changes them. A screen that does not exist at a viewport (e.g. desktop-only settings at phone width) gets ONE shot saying so, not a set. Round 2 and later: re-shoot only the screens the fix changed, under the same captions, which replaces them. LOOK at every shot you take with Read, about 20 images at most in all. Check against the frappe-ui skill (its components, semantic tokens and patterns), keyboard use and copy. When the card says to match another product or screen, open both side by side and compare computed styles (getComputedStyle: border-radius, colours, spacing, font size), not only by eye. A new component in the diff that does what one in the app's component index (CONTEXT names the file) or frappe-ui already does is a medium issue: name the one to use.`
const LENSES = A.lenses ?? [
  // On a full card the code lens is also the behaviour check: it tries what the coder's tests miss.
  { key: 'code', skills: ['frappe-skills:frappe-code-review', 'roastery:simplicity-review', ...SKILLS.review], lightPrompt: CODE_REVIEW,
    prompt: `${CODE_REVIEW} Then try the edge and abuse cases the coder's tests miss, on the test site or in a scratch test, and report only what you reproduced.` },
  { key: 'ui', ui: true, matrix: true, skills: SKILLS.ui, prompt: UI_REVIEW(true), lightPrompt: UI_REVIEW(false) },
]

const COMMON = `You are an agent in a software factory building: ${A.goal}
CONTEXT: ${A.context}
RULES: ${A.rules}
${A.git ? '- Git: only the COMMIT step you are given. Never switch branches, stash, reset, rebase, amend or push.' : '- No git commits.'} Do not message the orchestrator mid-run; decide and note it in your report.
- Code comments and doc comments: at most 2 lines. Say why or the non-obvious constraint, not what the name already says.
- UI boxes: every bordered or filled box, card, notice or panel has rounded corners, never square. frappe-ui 1.0 has no \`rounded\`, \`rounded-sm/md/lg/xl\` (they build nothing, so the box stays square): use the numbered \`rounded-1\`…\`rounded-7\` (lg = \`rounded-6\`) and check the corner in the screenshot.
- UI reuse, in this order: a component the app already has (CONTEXT names its index, a \`.factory/components/<app>.md\` file: path, what it is for, props), then a frappe-ui component, then a new one. When you add a component, add its row to that index with what it is for.
- Copy in a shared UI package (e.g. \`@whatsapp/ui\`) names no host-app thing (ticket, lead, deal): several apps render it.
- Simplest solution that works. Read the code the change touches first, then stop at the first of these that holds: the code is not needed (say so in your report); the codebase already has it (reuse it); the standard library or the framework does it; the platform does it (CSS over JS, a database constraint over app code); an installed dependency does it. Only then write new code, as little as works.
- No abstraction with one implementation, no setting for a value that never changes, nothing built "for later". A bug fix goes at the root cause, where every caller passes, not at the one path the report names.
- Never simplify away input validation, permission checks, error handling that prevents data loss, accessibility, or anything the card asks for.
- A deliberate shortcut with a known limit (a global lock, a scan of every row) gets a plain comment that names the limit.
- Shared files other agents may also edit: re-read right before editing, keep edits minimal, and list them in your report.
- Tests: send each run's output to a file in your scratch folder and read only its summary and failures (\`> <scratch>/<name>.log 2>&1; tail -30\`, grep for the failures); never let a whole run print into your context. Tests listed in ${A.board}/known_failing.txt (if it exists) already fail on the base branch: don't fix them, and don't re-run them to check.
- Shell commands that need no answer from the user, who is not at the terminal: Claude Code stops and asks when it can't tell what a command deletes. So never \`rm\` in the same command as a \`cd\`, never \`rm\` with a wildcard or a relative path, and never \`rm -rf\` a folder you did not make. Delete a named file by its absolute path, as a command of its own; for a clean run, write into a new folder instead of emptying an old one.
- Keep your context small: read the parts of a file you need, not whole large files, and don't re-read what you already read.
- The bench was checked before this run. If the dev server or site doesn't answer, check once more after 2 minutes; still down (or an import from another app fails), tag "blocked: bench, <what>" with --column Blocked and stop. Never poll longer, and don't build workarounds: the orchestrator fixes the bench and re-runs you.
AUTHORIZATION: the user asked for this build, with independent build, review, fix and test loops, in their own words: "${A.goal}". Comments the user leaves on the Kanban board are their instructions for that card. Do the task below.`

const loadSkills = (names) => names?.length ? `
SKILLS: right after the board start command, before you read or change code, load each of these with the Skill tool and follow it: ${names.map((n) => `\`${n}\``).join(', ')}. If one is unavailable, say so in your report and carry on.` : ''
const coderSkills = (card) => [...SKILLS.build, ...(card?.ui ? SKILLS.ui : [])]

const cli = (rest) => `${A.cli} ${rest} --board ${A.board}`
const pages = A.cli.replace(/board\.py\b/, 'artifacts.py')
const SHOT_CAPTION = '"<Screen> / <state> / <desktop|phone> / <light|dark>", e.g. "Bell popover / empty / phone / dark"'
const boardRules = (card, label, column, { shots = false, comments = false, matrix = false, light = false } = {}) => `
KANBAN BOARD (card "${card.id}"):
- First thing, so the board shows you as working: \`${cli(`start --id ${card.id} --agent "${label}"`)}\`${comments ? `
- The user's open comments on this card: \`${cli(`comments --id ${card.id} --open`)}\`. Address every one. Read every image path a comment lists, first: when a comment has a "pin", the user clicked that spot on a screenshot and the first image shows it circled in red, so fix exactly what is there. For each, reply with what you did and resolve it:
  \`${cli(`reply --id ${card.id} --agent "${label}" --to <cid> --text "<what you changed, or why not>" --resolve`)}\`
  If you can't do it, reply without --resolve and explain.` : ''}${shots ? `
- Attach screenshots of the result${matrix ? ': each matrix cell you shot, one shot per combination' : ' of the screens you changed, under the captions already on the card where they match' + (light ? ' (desktop and phone, light theme)' : ' (desktop and phone, light, plus dark when the change touches colours or theme)')}. Take them with Playwright into your private scratch folder, LOOK at them, then attach each with the caption exactly ${SHOT_CAPTION}, which builds the UI matrix page:
  \`${cli(`shot --id ${card.id} --agent "${label}" --file <abs path.png> --caption "<Screen> / <state> / <viewport> / <theme>"`)}\`` : ''}
- When you finish, add exactly ONE tag for yourself: a short result of 2-6 words, e.g. "built, 8 tests green", "2 issues (1 high)", "fixed 3, green":
  \`${cli(`tag --id ${card.id} --agent "${label}" --tag "<result>"${column ? ` --column ${column}` : ''}`)}\`
  If you are blocked, tag it "blocked: <why>" with --column Blocked instead. Write <why> in plain words a user understands without your context: the thing that stops you, e.g. "blocked: Helpdesk build is old, no WhatsApp screen", not "blocked: bench, e2e has no WhatsApp UI".
- Write every reply on the board in ASD-STE100 Simplified Technical English: short sentences, one fact each, active voice, plain words, no jargon the user did not use.`

const DONE = {
  type: 'object',
  properties: {
    changed_files: { type: 'array', items: { type: 'string' } },
    not_done: { type: 'array', items: { type: 'object', properties: { title: { type: 'string' }, why: { type: 'string' } }, required: ['title', 'why'] } },
    tests: { type: 'string', description: 'exact commands run and their final results' },
  },
  required: ['changed_files', 'not_done', 'tests'],
}
const FAST = { ...DONE, properties: { ...DONE.properties, escalate: { type: 'string', description: 'set only when the job is bigger than a small change: why' } } }
const REVIEW = {
  type: 'object',
  properties: {
    issues: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          title: { type: 'string' },
          severity: { type: 'string', enum: ['high', 'medium', 'low'] },
          evidence: { type: 'string', description: 'how you reproduced it: command, file:line, screenshot path, or "user comment <cid>"' },
          fix: { type: 'string' },
        },
        required: ['title', 'severity', 'evidence', 'fix'],
      },
    },
    verdict: { type: 'string' },
  },
  required: ['issues', 'verdict'],
}

// Coders commit their own files as they finish, so the work is in git before "Mark as ready" pushes it.
// The Factory-Card trailer lets the orchestrator cherry-pick a PR's cards onto its branch.
const GIT_LOCK = `${A.board.replace(/\/[^/]+\/?$/, '')}/git.lock`
const commitStep = (id) => A.git ? `
COMMIT: last, once your tests are green (or you stop), commit only the files YOU changed, as one commit on the current branch of ${A.git.repo}. Write the subject the way \`git -C ${A.git.repo} log -5 --oneline\` does:
  \`cd ${A.git.repo} && flock ${GIT_LOCK} sh -c 'git add -- <your files> && git commit -m "<subject>" --trailer "Factory-Card: ${id}"${(A.git.trailers || []).map((t) => ` --trailer "${t}"`).join('')} -- <your files>'\`
  The pre-commit hook runs on it: if a hook fails or reformats, add its fixes and commit again. Never --no-verify. A subject for a breaking change uses \`type!:\`.
  Nothing changed: skip it. A file that also holds another card's edits still goes in; name it in your report.
  Only what this feature needs goes in. Anything else you changed (an unrelated test, another module's bug, test data fixes) is reverted with \`git checkout -- <file>\` and named in your report as a follow-up, never committed.` : ''

const cardText = (c) => `CARD ${c.id}: ${c.title}\n${c.spec}${c.files ? `\nWhere: ${c.files}` : ''}`
const nearbyTests = (what) => `the backend tests of the modules ${what} touches (\`${A.tests.backend}\` narrowed with --module / --doctype) and the e2e specs that cover its screens (grep e2e/ for their routes and components; \`${A.tests.e2e}\` with those spec files)`
const nearbyRule = 'A failing test in code you didn\'t touch: check it on the base branch; if it fails there too, append it to ' + `${A.board}/known_failing.txt` + ' (one per line), list it as "already failing" in your report and move on. Never edit files outside the feature\'s diff to make a test pass.'

// A card waits for the cards in its `after` to be built (not reviewed), so dependent cards don't poll for each other.
const built = {}
for (const c of A.cards) {
  let done
  built[c.id] = { promise: new Promise((r) => { done = r }), done: () => done() }
}

// Fast lane, for a small comment: one agent changes, tests, shoots, self-reviews, commits and resolves.
// It hands back (escalate) when the job turns out bigger, and the card goes through the normal review from there.
const fastLane = (card) => agent(`${COMMON}

The user left a small comment on this already-built card. Do the whole job yourself, end to end:
${cardText(card)}
Before you start: \`${cli(`move --id ${card.id} --column Fixing`)}\`
1. Reproduce what the comments describe and fix the app. Write or update the tests for the change and run only those (desktop + phone for e2e).${card.ui ? ' Screenshot the screens you changed and LOOK at them.' : ''}
2. Review your own diff (\`git diff\`) as a strict reviewer would: permissions and guest access, injection, N+1 queries, error handling, frappe-ui components and semantic tokens, a new component where an existing one would do, phone layout, copy. Fix what you find.
3. If the job is bigger than a small change (it touches permissions, a migration, an API other code calls, or more than about 3 files), stop before committing: tag "escalated: <why>" with --column Review and return escalate with why. Everything else below is then done by the normal review.
4. Otherwise commit (below), reply to each comment and resolve it, then run ${nearbyTests('your change')} once. ${nearbyRule} Fix what your change broke.
5. Tag with --column Done when green, else Blocked.
${loadSkills(coderSkills(card))}
${boardRules(card, `fast:${card.id}`, 'Done', { shots: !!card.ui, comments: true, light: true })}${commitStep(card.id)}`, { ...AGENT, label: `fast:${card.id}`, phase: 'Build', schema: FAST })

// A light card (UI-only, nothing else depends on it) gets the short code lens and light-theme shots only.
// A high issue on it makes it full for the rest of the run, so a wrong guess costs speed, never checks.
async function runCard(card) {
  await Promise.all((card.after || []).filter((id) => built[id] && id !== card.id).map((id) => built[id].promise))
  const history = []
  const notes = []
  let level = card.level === 'light' || A.feedback ? 'light' : 'full'
  const first = A.feedback ? `feedback:${card.id}` : `build:${card.id}`
  let start = null
  if (A.feedback && card.lane === 'fast') {
    start = await fastLane(card)
    history.push({ step: 'fast', ...start })
    if (start && !start.escalate) {
      built[card.id].done()
      return { card: card.id, level, lane: 'fast', history, notes }
    }
    if (start) log(`${card.id}: the fast lane handed back (${start.escalate}), so it gets the normal review`)
  }
  if (!start) {
    start = await agent(`${COMMON}

${A.feedback
    ? `The user left comments on this already-built card. Address them: reproduce what they describe, fix the app, and keep the card's tests green.
${cardText(card)}
Before you start: \`${cli(`move --id ${card.id} --column Fixing`)}\`
Run only the tests you write or change for this, not the suites around it: the existing tests around your change run once in Testing, after review.`
    : `Build this card end to end:
${cardText(card)}
Before you start: \`${cli(`move --id ${card.id} --column Building`)}\`
Write backend tests and an e2e spec (desktop + phone) for it and make them pass.${card.ui ? ` Screenshot your UI (desktop and phone, light${level === 'light' ? '' : ', plus dark when the card touches colours or theme'}) and LOOK at it.` : ''} Other builders are working on the other cards in parallel: stay inside yours.`}
${loadSkills(coderSkills(card))}
${boardRules(card, first, 'Review', { shots: !!card.ui, comments: true, light: level === 'light' })}${commitStep(card.id)}`, { ...AGENT, label: first, phase: 'Build', schema: DONE })
    history.push({ step: A.feedback ? 'feedback' : 'build', ...start })
  }
  built[card.id].done()
  if (!start) {
    log(`${card.id}: its first agent died, so the card stops here`)
    return { card: card.id, level, history, notes, stopped: `${first} died` }
  }

  let stopped = null
  for (let round = 1; round <= ROUNDS; round++) {
    const lenses = LENSES.filter((l) => (!l.ui || card.ui) && !(l.fullOnly && level === 'light'))
    const reviews = await parallel(lenses.map((l) => () => {
      const rl = `review:${l.key}:${card.id}:r${round}`
      return agent(`${COMMON}

You are an independent ${l.key} reviewer, round ${round}. Do NOT edit app source (scratch tests under a private folder are fine).
${cardText(card)}
Last report on this card (its tests already ran: don't re-run them): ${JSON.stringify(history[history.length - 1])}
${level === 'light' && l.lightPrompt ? l.lightPrompt : l.prompt}${A.feedback && l.ui ? '\nThis is a feedback run: shoot only the screens the user\'s comments changed, under the captions already on the card where they match.' : ''}${loadSkills(l.skills)}
Also read the user's open comments on the card (\`${cli(`comments --id ${card.id} --open`)}\`): if one falls under your ${l.key} lens and is still not handled, report it as a HIGH issue with evidence "user comment <cid>".
Return concrete issues with evidence; an empty list only if it is genuinely solid. Never report an issue you could not reproduce or point to in code.
${boardRules(card, rl, null, { shots: l.ui && card.ui, matrix: !!l.matrix && level === 'full', light: level === 'light' })}`, { ...AGENT, label: rl, phase: 'Review', schema: REVIEW }).then((r) => ({ lens: l.key, ...(r || { issues: [], verdict: 'reviewer failed' }) }))
    }))
    const issues = reviews.filter(Boolean).flatMap((r) => r.issues.map((i) => ({ lens: r.lens, ...i })))
    const high = issues.filter((i) => i.severity === 'high')
    const todo = issues.filter((i) => i.severity !== 'low')
    // Low issues aren't fixed: they go in the PR as notes.
    notes.push(...issues.filter((i) => i.severity === 'low').map((i) => `${i.title} (${i.lens})`))
    history.push({ step: `review r${round}`, issues: issues.length, todo: todo.length, verdicts: reviews.filter(Boolean).map((r) => `${r.lens}: ${r.verdict}`) })
    log(`${card.id} r${round}: ${issues.length} issues (${high.length} high, ${todo.length - high.length} medium)`)
    if (!todo.length) break
    const escalated = level === 'light' && high.length > 0
    if (escalated) {
      level = 'full'
      log(`${card.id}: a high issue on a light card, so it gets the full process from here`)
    }
    const fl = `fix:${card.id}:r${round}`
    const fixed = await agent(`${COMMON}

Fix these review issues on the card below. Reproduce each first; if one does not reproduce, say so instead of changing code. Then re-run only the tests that cover what you fixed (one test by name, or a spec file, desktop + phone for e2e) to green; the card's other tests ran already, and the tests around it run in Testing.
If the fix isn't done after about 40 tool calls, commit what is green and return the rest in not_done: a fresh agent picks it up.
${cardText(card)}
Before you start: \`${cli(`move --id ${card.id} --column Fixing`)}\`${escalated ? `
Then, because a high issue turned up on this light card: \`${cli(`card --id ${card.id} --level full`)}\`` : ''}
ISSUES:
${JSON.stringify(todo, null, 1)}
${loadSkills(coderSkills(card))}
${boardRules(card, fl, 'Review', { shots: !!card.ui, comments: true, light: level === 'light' })}${commitStep(card.id)}`, { ...AGENT, label: fl, phase: 'Review', schema: DONE })
    history.push({ step: `fix r${round}`, ...fixed })
    if (!fixed) {
      stopped = `${fl} died`
      log(`${card.id}: its fixer died, so the card stops here instead of being reviewed again`)
      break
    }
    // Medium issues get one fix pass; only a high issue (or unfinished work) earns another review round.
    if (!high.length && !fixed.not_done?.length) break
  }
  return { card: card.id, level, history, notes, ...(stopped ? { stopped } : {}) }
}

phase('Build')
const cards = await pipeline(A.cards, (c) => runCard(c))

const live = cards.filter((c) => c && !c.stopped)
const reviewed = live.filter((c) => c.lane !== 'fast')
const ids = A.cards.map((c) => c.id).join(' ')
const anyUi = A.cards.some((c) => c.ui)
// Only the tests related to these cards run here; the full suites run in CI on the PR (locally they take an hour)
const ownTests = reviewed.map((c) => `${c.card}: ${c.history.filter((h) => h?.tests).at(-1)?.tests || 'no report'}`).join('\n')
const runFiles = [...new Set(reviewed.flatMap((c) => c.history.flatMap((h) => h?.changed_files || [])))]
const scope = SMALL ? `the files this run changed (${runFiles.join(', ') || 'see the coders\' reports'})` : 'the feature\'s diff'
const testIds = reviewed.map((c) => c.card).join(' ')
const testRun = `Run only the tests related to these cards, not the full suites (CI runs those on the PR):
- the tests the cards' coders wrote and ran, from their reports:\n${ownTests}
- ${nearbyTests(scope)}.
${nearbyRule}`

let integrated = null, architect = null, critic = null
if (reviewed.length) {
  phase('Integrate')
  const integrate = () => agent(`${COMMON}

These cards are built and reviewed: ${testIds}. First: \`${cli(`status --state running --text "Related test run"`)}\`. Move each card to Testing (\`${cli('move --id <id> --column Testing')}\`).
${testRun} For each failure: reproduce alone, find the root cause (regressions between cards are likely), fix the app (or the test only if it is wrong, saying why), and re-run only what failed until green or you can say exactly why not.
Then for EACH card add one tag as agent "integrate", with --column Done if its tests are green and it has no open user comments, otherwise --column Blocked (failing) or Feedback (open comments):
  \`${cli(`tag --id <id> --agent integrate --tag "<related tests green | blocked: why>" --column <Done|Blocked|Feedback>`)}\`
Last: \`${cli(`status --state running --text "Tests done, wrapping up"`)}\`, so the board doesn't keep saying a test run is going.${loadSkills([...SKILLS.build, ...(anyUi ? SKILLS.ui : [])])}${commitStep('integrate')}`,
    { ...AGENT, label: 'integrate', phase: 'Integrate', schema: DONE })
  const architectRun = () => agent(`${COMMON}

You are the architect. Do NOT edit app code or the board's cards. Read the code these cards built or changed (${ids}; the card specs are on the board: \`${cli('show')}\`) and write ${A.board}/architecture.json for the user, in this shape:
{"summary": "2-3 plain sentences: what was built and how it hangs together",
 "diagram": "a mermaid flowchart (LR) of the real components and the data/calls between them; use <br/> for a second line in a node",
 "components": [{"name": "...", "kind": "ui|api|doctype|job|test|other", "files": ["repo-relative paths"], "does": "one sentence"}],
 "flow": ["the main user or request flow, one step per line"],
 "decisions": [{"decision": "...", "why": "..."}],
 "risks": ["known limits and follow-ups"]}
Name only things that exist in the code. Then build the page: \`${pages} architecture --board ${A.board}\`${anyUi ? `, and the UI matrix page from the reviewers' screenshots: \`${pages} matrix --board ${A.board}\`` : ''}. Return the page paths in your report.`,
    { ...AGENT, label: 'architect', phase: 'Integrate', schema: { type: 'object', properties: { pages: { type: 'array', items: { type: 'string' } }, notes: { type: 'string' } }, required: ['pages'] } })
  // The critic reads code, not test results, so it runs alongside the test pass instead of after it.
  const criticRun = () => agent(`${COMMON}

You are the completeness critic. Compare what was built (cards: ${ids}; read the code) against the goal above, and find what isn't there: behaviour the goal implies that nobody built, paths with no test, edge cases and states nobody handled (records made before this change, other ways the same data comes in, optional parts that are missing). Defects in the code that exists aren't yours: the reviewers and the pull request review catch those.
The integrator is running the related tests right now: don't run them. Run something only to prove a gap you suspect, and keep it to that one test or check.
Not gaps: splitting or opening PRs, shipping steps, anything already in an open user comment on the board, and the environment (a server down, a rerun needed). The orchestrator handles those.
Do NOT edit code. For each gap give a card-sized title and spec, so it can become the next run's card. No gaps is a fine answer. Do not touch the board.`,
    { ...AGENT, label: 'critic', phase: 'Critic', schema: { type: 'object', properties: { gaps: { type: 'array', items: { type: 'object', properties: { id: { type: 'string' }, title: { type: 'string' }, spec: { type: 'string' }, ui: { type: 'boolean' } }, required: ['id', 'title', 'spec'] } }, verdict: { type: 'string' } }, required: ['gaps', 'verdict'] } })
  ;[integrated, architect, critic] = SMALL ? [await integrate(), null, null]
    : await parallel([integrate, architectRun, ...(A.feedback ? [] : [criticRun])])
}

const stopped = cards.filter((c) => c?.stopped).map((c) => `${c.card}: ${c.stopped}`)
if (stopped.length) log(`stopped cards, for the orchestrator to re-run: ${stopped.join('; ')}`)
return { cards, integrated, architect, critic: critic || null, small: SMALL, stopped }
