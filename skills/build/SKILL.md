---
name: build
description: Roastery, a software factory. Builds a feature (or a whole app) with many parallel agents through build → independent review lenses (code, UI) → fix loops → related test run → completeness critic, tracked on a live Kanban board where every agent adds one tag to its card. Use when the user says "/roastery:build", "/roastery", "use the roastery", "use the factory", "build this with the factory", "software factory", or asks for a feature built with parallel agents and review loops.
---

# roastery

You are the orchestrator. Agents do the building, reviewing, fixing and testing in a Workflow. You scope the work,
keep the board, run the tests related to the feature (CI runs the full suites on the PR), and report. Invoking this skill is the user's opt-in to run the Workflow tool.

Opened by the board for a PR chat (the prompt says "The user wrote in a PR's chat on the board at <dir>"): that is not a new feature. Skip scoping; set `$B` to that dir, start its watcher in the background and answer what it reports, as **PR chat** in §2 says, then keep the watcher running.

Opened as the session of one pull request (the prompt says "You are the session for one pull request"): that is not a new feature either. Skip scoping and do only what **A PR chat with its own session** in §2 says.

Files in this skill:
- Every path below is inside this plugin's folder, `${CLAUDE_PLUGIN_ROOT}`.
- `scripts/board.py` is the Kanban CLI and server (stdlib only).
  - Commands: `init`, `card`, `status`, `start`, `tag`, `shot`, `move`, `comment`, `comments`, `reply`, `link`,
    `show`, `hub`, `watch`, `ask`, `serve`, `rule`, `note`, `components`.
  - Every board registers in one hub for the whole machine (`~/.roastery/hub.json`), so a single `serve`
    shows every feature of every project. On start, `serve` also scans `~` for `<repo>/.factory` boards made before
    the hub existed.
  - `serve` takes the page's comments and moves through POST, accepting JSON from the same origin only.
- `ui/` is the board app: Vue 3 + frappe-ui 1.0 (DesktopShell/MobileShell, Sidebar, PageHeader, Badge, Progress,
  Select, Textarea, Dialog, TabButtons) with frappe-ui tokens, light and dark. `serve` hosts `ui/dist`.
- `scripts/artifacts.py` turns a board into two review pages: `architecture.html` and `ui-matrix.html`. The board's own copy of
  the matrix (`/f/<fid>/ui-matrix.html`) takes pinned comments: a click on a shot sends it to that shot's card and
  moves the card to Feedback, so the watcher fires as for a card-panel comment. The published Artifact can't reach the board.
- `assets/factory-workflow.js` is the workflow template: build, review lenses, fix loop, then integrate, architect
  and critic in parallel. Don't read it: its args are in §4.
- `scripts/preflight.py` (`roastery preflight`) checks a bench, and with `--watch` is the bench watchdog.

## 1. Scope (inline, before any agent)

1. Read the request and the code it touches. Find the project's stack, its test commands, its dev server and its docs
   (ARCHITECTURE, UI standard, FEATURES). If the feature copies another product, look at that product first; the
   `replica-recon` skill helps with that.
   - **Project map.** `<project>/.factory/map/<app>.md` (`<app>` is the app in a bench, else the repo's folder
     name) is what a newcomer needs before changing this app, on about one page, under these headings: **Stack**;
     **Run and test** (dev server, the backend and e2e test commands, the test sites); **Where things live** (the
     main folders, one line each); **How we do things** (what a reviewer here rejects, and a file to copy for each
     common kind of change: "a new report copies `reports/sales.py`"); **Gotchas** (what looks harmless and is
     not). It points, it doesn't repeat: name `CLAUDE.md`, `CONTEXT.md` and other docs by path. Its first line is
     `Checked <date> on <branch>`.
     - **No map yet** (the first feature in this app): write it now from what you just read, before the planning
       questions, and say so in your first message on the board.
     - **A map exists:** read it first and skip what it already answers. The code wins over the map: when a line
       is wrong (a command that fails, a folder that moved), fix that line now.
     - Name its path first in the Workflow's `context`: every agent reads it before the code.
   - **The project's own skills.** Look at the skills the project ships (`<project>/.claude/skills/`, and the same
     folder in each app's repo; they are in your skill list). Agents load only the skills the Workflow names, so
     pick the ones that fit and pass them in its `skills` (§3): `build` for how code is written here, `ui` for the
     project's UI standard, `review` for its review checklist. Tell the user which ones you picked, in the plan.
   - **Open PRs.** Run `gh pr list --state open --search "<area keywords>"` in each repo, and tell the user about
     open PRs on the same area before you plan new ones.
   - **Pre-commit.** If the app has a `.pre-commit-config.yaml`, make sure `pre-commit` is installed
     (`pre-commit --version`, else `brew install pre-commit`) and run `pre-commit install` in the app's repo before
     any agent commits, so every agent commit runs the hooks CI runs. Agents never commit with `--no-verify`.
   - **Preflight: make the bench work before any agent does.** Run it right after the board exists, while the user
     answers questions, and again just before the Workflow call (hours can pass in between). A broken bench costs
     every agent 20 minutes of workarounds and leaves e2e blocked, so it's never "good enough to start". Run
     `roastery preflight --bench <bench> --app <app> --site <test site> --site <e2e site> --url <desk base url> --url
     <portal base url> --fix --migrate` (the URLs the e2e command uses). It starts the bench when it's down, migrates
     the sites in parallel and checks redis, workers, branches against CI, disk, Playwright, the skills agents load
     and the gh rules, in one status. Then run one backend test and one e2e spec yourself. Also check:
     - `~/.claude/settings.json` allows `Bash(gh pr create:*)`, `Bash(gh pr ready:*)` and `Bash(gh pr edit:*)`.
       Auto mode only takes approval to post on GitHub when it's typed in the terminal. A click or a message on
       the board doesn't count, so without these rules Create PRs and the board's PR chat can't open or update
       PRs. You can't add the rules yourself (auto mode blocks self-modification). If any is missing, tell the user
       in the terminal now, while they're there, with the one command that adds them (the `/permissions` dialog, or
       `! python3 -c ...` editing the file), not at Create PRs.
     Fix what fails yourself, then check again. `PREFLIGHT OK except e2e` doesn't hold the Workflow: start it and
     fix the e2e problems while builders build (they write code first), without asking the user to wait:
     - **Without asking:** `yarn install`, linking missing workspace packages, `bench setup requirements`,
       migrating the test sites, building, restarting this bench's own processes, pulling the current branch.
     - **Switching an app's branch:** do it yourself (`git -C apps/<app> switch <branch> && git pull`, then
       requirements, migrate, build, restart) when that checkout has no uncommitted changes (`git status
       --porcelain` is empty) and no other board on this bench is running (`curl -s 127.0.0.1:8766/api/hub`).
       Commits stay on the old branch, so it's reversible. Then `cli comment` on the board what you switched
       from, with the command to switch back.
     - **Ask with `cli ask` instead** when the checkout has uncommitted changes, another board on this bench is
       running, or the fix touches anything outside this bench (other benches, the main site, system packages).
2. **Grill the user on the board, not in the terminal.** Find or make the board first (§2). `cli ask --board $B`
   waits until nothing on the board page is unanswered, then prints the interview so far: a board made from the hub
   opens with "What are you making?", and that answer is the brief (an answer's `images` are files the user attached: Read them). Then run a grill-with-docs session: load the
   `grilling` and `domain-modeling` skills (grill-with-docs is just those two, and only the user can invoke it).
   - Ask only what changes the build; state the rest as assumptions. Post the questions together with
     `cli ask ... --no-wait`, one call each, then wait for all of them with `cli ask --board $B --default-after 900`
     (a Bash timeout of 600000; on "no answer yet", run it again). An unanswered question takes its recommendation
     after 15 minutes and the board says so, so a lunch break never holds the build. Give each part its own flag:
     ```bash
     cli ask --board $B --text "Where does the builder UI live?" \
       --context "CRM's builder is ~6.7k lines and ~90% generic: it reads everything from \`get_automation_capabilities\`." \
       --option "Copy it into helpdesk/desk: fast, one repo, but two forks drift" \
       --option "Extract it into @framework/ui; Helpdesk uses it, CRM moves later" \
       --recommend "B. One builder to maintain, and this feature isn't blocked on CRM."
     ```
     `--text` is one short question. `--context` is markdown: a few lines of what the user needs to know, a list
     when there are several facts. Each `--option` is one choice, without its letter (the page adds A, B, C and the
     user clicks one). `--recommend` starts with the option's letter, then why.
   - **Write everything the user reads on the board in ASD-STE100 Simplified Technical English** (questions, thread
     replies, card comments and replies, PR chat, and tags: `blocked: the e2e site has no WhatsApp pages`, not
     `blocked: bench, e2e has no WhatsApp UI`): short sentences, one
     fact each, active voice, plain words. Explain with one concrete case as numbered steps (at 10:00 ...,
     at 10:05 ...), then one line on what the option changes. Keep jargon out unless the user asks for it.
   - **Answer shape** (questions, threads, PR chat, terminal). The first two lines answer the question. Then one
     concrete example. Details only when asked. Fields to fill or options to compare go in a table. A place to go
     is a direct URL. One subject per message: when a thread has drifted to a second subject, say so and offer to
     split it.
   - **Outside services** (Meta, Google, Stripe, any third-party console). Read the service's official docs before
     you tell the user what to click, and link the page. Say which steps you could not confirm before the user does
     them, not after they fail.
   - **Steps that cannot be undone** carry the words "This cannot be undone". Never propose to remove, revoke or
     delete something on a live account as a debugging step without that mark and what will break.
   - **Commands for the user.** Before you give one, check that every path in it exists and that it works from the
     directory you name.
   - **Threads.** The user can ask about a question instead of answering. `cli ask` then prints `{"discuss": [...]}`
     with the thread. Reply with `cli discuss --board $B --qid q4 --text "..."` (add `--option`s, `--recommend` or
     `--context` to change the question; `--option`s replace the list), then run the same `cli ask` again. Never end
     your turn while a question is open: `cli ask` is the only way the board reaches you, and an answer that comes
     while nothing waits sits unread under a spinner. An answer
     arrives with its thread: read both. A question with a thread never defaults. A message in the board's chat that comes in
     while you wait arrives the same way (`{"master_chat": [...]}`): answer it as in **Orchestrator chat**, then ask again.
   - The board's `apps` (picked in the New dialog, also in the start command; an older board has one `app`) are the
     apps the feature lives in; ask which only when none is set. Answer from the code whatever the code can answer, and ask about the Frappe
     side too: which DocTypes, desk or portal or a frappe-ui page, roles and permissions, what has to keep working, and which site versions or editions it applies to when the code
     has such a split.
   - The glossary and ADRs go in the app the feature belongs to (`apps/<app>/CONTEXT.md`, `apps/<app>/docs/adr/`).
   - Stop when every branch is settled or the user says to go, then state your remaining assumptions in one line.
   - **End the grill with the plan question:** `cli ask --board $B --plan --text "That's all my questions.
     Continue, or upload a plan?" --option "Continue"`, and wait (it never defaults; the page adds Upload a plan).
   - **A plan.** The user can share one in place of the brief (q1's answer is then "See the shared plan") or at the
     plan question. Read `$B/plan.md` with the code and the answers so far. Merge without asking what only adds to
     the answers or skips what they settled. A **conflict** is where the plan and an answer (or the code) would build
     different things: post one question per conflict with `--no-wait`, then wait for them together. Conflicts never
     default.
     ```bash
     cli ask --board $B --conflict --no-wait --text "Where does the builder UI live?" \
       --context "Your answer: extract it into @framework/ui. Your plan: copy it into helpdesk/desk." \
       --option "Your answer: @framework/ui" --option "Your plan: helpdesk/desk" --recommend "B. <why>"
     ```
     Recommend the plan (it's newer) unless the code says otherwise. Ask what the plan leaves open like any question.
   - **The final plan.** Write `$B/final-plan.md`, the plan the cards come from, each point marked (your answer),
     (your plan), (your pick) or (assumption). It lists every new DocType (why it is needed, what it stores) and, per
     PR, the files it expects to change. Show it with `cli plan --board $B --file $B/final-plan.md`. Make
     the cards and PRs (step 3), then hold the build for the user's go: `cli ask --board $B --text "Cards are ready.
     Start the build?" --context "<n> cards in <m> PRs, from the final plan. Write what to change instead, if
     anything." --option "Start the build"`, waiting without `--default-after` (rerun on "no answer yet"). Any
     other answer is a change: make it, update the final plan, ask again.
3. Split the work into **cards**. Each card is one vertical slice that one agent can build and test alone, with
   `{id, title, spec, ui, level, files}`.
   - The spec holds acceptance criteria a reviewer can check.
   - `ui: true` turns on the UI lens.
   - `level` is `full` or `light`, decided per card from what it touches, by reading the code, not by its size:
     - **full:** code other parts of the app call (check how many places import it), a DocType's schema or a
       migration, permissions or auth, money, or an API something else calls. When unsure, full.
     - **light:** only a screen, copy or layout, a page nothing else uses, tests or docs. It skips the edge-case
       checks and dark-theme shots. A high review issue makes it full for the rest of the run.
     - An app can list areas that look small but run everywhere (in helpdesk, the SLA clock or assignment) under
       a "Hot spots" heading in its `CONTEXT.md`. A card touching one is always full; add one when you find it.
     - Pass `level` in the Workflow's `cards` and on the board (`cli card --level`), so its badge shows it.
   - Aim for 3–12 cards, and keep cards from sharing files where possible.
   - **Plan the PRs.** Decide which cards ship in which PR (often one PR; a refactor that must land first makes
     two or three) and record each one with `cli pr` (below). The board shows them, and "Create PRs" opens them.
   - **A feature that adds to a pull request already open on GitHub** is planned the same way: record that PR as
     `--state planned` with its `--url`, `--number` and `--branch`, never as `draft` or `looping`. Only a planned
     PR gets the header button, which then reads **Update PR**; recorded in any other state, the user has no
     button to ship the work and is stuck. Its real state (draft, looping) comes after the push.
   - PR titles and commits are conventional commits. A breaking change gets `!`: `refactor!:` or `feat!:` when it
     removes or renames a field, DocType, API or setting, or changes behaviour existing sites rely on.

## 2. Board

The user can create a feature from the hub's **New** button: it makes a planning board at
`<bench>/.factory/<feature-slug>`, asks them there what they're making, and once they answer opens a terminal (iTerm, else Terminal) running you
there (`$B/start.sh`). Started that way, your first command, before you read any code, is
`cli status --board $B --state planning --text "Reading the code"`: the board waits for a sign from you, and after
three minutes without one it tells the user to look at your terminal.
If `<project>/.factory/` already has a board whose `feature` matches the request (`cli show --board <dir>`), use
that folder as `$B` instead of making a new one. Its project is the bench, so find the app the feature belongs to under `apps/` while scoping.
Its `apps` are the ones the user picked; any in `install` aren't on this bench yet, so get each before scoping:
`bench get-app <url>` (the URL of that app's `upstream` remote, else `origin`, in its clone on another bench under ~),
then `bench --site <site> install-app <app>` on this bench's dev sites. Say in one line what you installed where.

```bash
cli() { python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py "$@"; }   # zsh won't word-split "$CLI"
B=<project>/.factory/<feature-slug>          # one folder per feature; a project can run several at once
cli init --board $B --feature "<feature name>"   # safe on an existing board; keeps its cards
cli card --board $B --id <id> --title "<title>" --spec-file ctx.md --level light   # per card; level: light|full
cli status --board $B --state running --text "Building 6 cards"   # planning|running|paused|done|failed, keep it current
cli pr --board $B --key pr1 --title "refactor!: replace via_customer_portal with ticket source" --branch refactor/ticket-source --base develop --cards refactor
cli pr --board $B --key pr2 --title "feat: WhatsApp channel" --repo helpdesk --branch feat/whatsapp --on pr1 --cards inbound,api   # per PR
```

- **Repos and stacks.** Give every PR `--repo <app>` (its app folder: `frappe`, `helpdesk`); the board groups PRs by
  it. A PR whose cards need another PR's code **in the same repo** stacks on it: `--on <key>` sets its base to that
  PR's branch, and its branch starts from that branch, so each PR shows only its own diff. Stack only a real
  dependency: a PR that doesn't need the one below targets the base branch on its own, so its review isn't held up.
  A PR that needs code in another repo can't stack (GitHub stacks are one repo): it targets the base branch and says
  "Depends on <repo>#<n>".
- **Planned files.** When the PRs are planned, record the files each one is expected to change:
  `cli pr --board $B --key <k> --files "app/api.py,ui/src/Connect.vue"`. The PR's panel shows what changed outside
  that list. Before opening or updating a PR, when files outside its plan changed, say why in one line in its chat.

- **One server for everything.** If `curl -s 127.0.0.1:8766/api/hub` answers, a hub is already running: reuse it.
  Otherwise run `roastery start` (`scripts/roastery`; the plugin's `bin/` puts it on your Bash PATH): it starts the hub detached, so it
  outlives this session, builds `ui/dist` first if it's missing, and opens the board in the browser. The user also
  has `roastery stop`, `roastery restart` (after board.py changes) and `roastery build` (after ui/ changes).
- Give the user `http://127.0.0.1:8766/` (every feature on the machine, grouped by project, with live status,
  agents working and what needs them) and `http://127.0.0.1:8766/f/<fid>` for this board. The columns are
  Backlog (scoped, waiting), Building (a builder is on it), Review (code and UI lenses), Feedback (the
  user commented, waiting for an agent), Fixing (a fixer on review issues or comments), Testing (the tests related to the feature),
  Done (clean and green) and Blocked (needs the user).
- **Card context.** Write each card's spec so the user understands the card from its side panel: what it is, the
  acceptance criteria and where it lives. For long context use `card --spec-file ctx.md`.
- **Card panel.** Clicking a card opens a panel from the right, like GitHub's, with the description, the
  screenshots, the activity (agent tags and comment threads) and a comment box. The user can attach, paste or drop
  images on a comment, or open a screenshot and **click the spot that is wrong**: that pins a comment there, and
  agents get the screenshot with the spot circled plus its coordinates. A comment moves the card (to Feedback by
  default) and waits for an agent. `?card=<id>` opens a card directly. By hand a card only drags to a new place inside its column; your work
  sets its column.
- **Live status.** Agents run `start` when they begin (the card pulses with their name) and exactly one `tag` when
  they end (a retried agent replaces its own tag). You keep `status` current at each phase.
- **Screenshots.** Builders, UI reviewers and fixers attach them with `shot`, captioned
  `"<Screen> / <state> / <desktop|phone> / <light|dark>"`. The board keeps its own copy, so agents can still delete
  their scratch folders. A shot with a caption already on the card replaces that one, and `start` lists the
  captions, so later rounds re-shoot what changed instead of piling up near-copies. A screen or state that no
  longer exists comes off with `shot --id <card> --caption "<Screen>" --drop` (or `"<Screen> / <state>"`).
  On Linux, launch the browser that takes them with `--font-render-hinting=none` (Playwright:
  `launchOptions: { args: ["--font-render-hinting=none"] }`, or `chromium.launch({ args })`), and say so in every
  UI agent's prompt: without it headless Chromium snaps each letter to a whole pixel, so the text in a shot is
  spaced wider than the real app's.
- **The UI matrix is never stale.** Whoever changes UI (a feedback run, a PR chat fix, your own commit) re-shoots
  every screen it touched before telling the user it's done. Run the specs that cover it with their screenshot env
  set (`SCREENS_DIR`/`FACTORY_SCREENS`); portal pages need the Frappe web port, not Vite. Attach the shots under
  the captions already on the card, drop the states the change removed, rebuild with
  `artifacts.py matrix --board $B --cards <the open PR's cards>`, and republish to the board's "UI matrix" link
  (its `url`; at most 250 `files` per publish, so send the rest as further publishes to the same `url`). It shows
  the open PR's screens, not a merged one's. Say in the reply that the matrix is updated.
- **Terminal view.** `board.py show --board $B` prints the board in the terminal.

### The user's rules and decisions

The session compacts often and loses what the user said in chat, so both live on the board:
- **Read them** at session start, again after every compaction, and again before each push (the user switches a
  rule on or off on the Rules page while you work; a rule that is no longer listed no longer applies): `cli rule --list --scope <the feature's apps,
  comma-separated>` and `cli note --board $B --list`. Follow the rules in your own work too (plans, answers, PR
  titles and descriptions). Never ask again what a note already decides.
- **Save a rule** when the user says "add a rule", "always…", "never…" or "this is a repeated mistake", or corrects
  the same thing twice: `cli rule --add "<their words, made general>" [--scope <app>]`. Confirm in one line that it
  is saved on the Rules page (`/rules` on the hub), where the user can edit it, remove it or switch it off (`--list`
  leaves out a rule that is off).
- **Save a decision** when the user decides something in a thread or chat ("okay do it", "A is fine", "go with
  option 2"): `cli note --board $B --kind decision --text "…" [--ref <pr key, qid or card id>]`. "Keep this in
  mind", "remember it for later" and "not now" are `--kind parked`. The board's Decisions button shows both lists;
  `cli note --board $B --remove <id>` when one is done or no longer holds.

### Comment loop (keep it running for the whole session)

1. Start the watcher in the background:
   `board.py watch --board $B` (with run_in_background), or `watch --all` when you run several features. Only ever
   with run_in_background: never with `&`, `nohup` or its output sent to a file, or its report reaches nobody. A new
   watcher takes over from an older one on the same chat, so never `pkill` one. It exits,
   printing JSON, as soon as the user leaves a comment, and marks those comments as dispatched so each one is
   reported once. Comments carry `images` (absolute paths) and an optional `pin` on a screenshot. It also fires
   once for each card an agent tagged `blocked:` that no question asks the user about yet (`{"blocked": {...}}`).
   A question you asked with `--no-wait` reaches you here too: `{"discuss": [...]}` when the user writes under it
   (reply with `cli discuss`, as in the interview), `{"answers": [...]}` when they answer it (act on the answer).
2. When it fires:
   - **A block is a question, or it's yours.** If you can clear it yourself (start the bench, rebuild, pull, wait
     for another card), do it now and say what you did in the card's thread (`cli comment --agent orchestrator`).
     Otherwise ask right away with `cli ask --card <id> --no-wait`: `--context` says in numbered steps what the
     agent tried, what stopped it, and why the factory can't clear it alone; each `--option` says what it costs;
     `--recommend` picks one. A Blocked card never sits without a question or a fix under way: the user reads the
     board, not your terminal. A discuss comment that asks what a block needs gets the same question.
   - **A comment's `mode`:** `discuss` means talk, don't build: answer it yourself with `cli reply --resolve` and
     start nothing unless the user then asks for the change. `full` means the whole review line, never the fast lane.
   - **No workflow is running:** run the template with `feedback: true` and `cards` set to the commented cards.
     Give a card `lane: "fast"` when its comments are a small change (copy, layout, one screen's behaviour) that
     touches no permissions, migration or API other code calls, in about 3 files at most, and no comment says
     `full`. One agent then changes, tests, shoots, reviews itself, commits and resolves; it hands back to the
     review line if the job grows. Otherwise the card's first agent addresses the comments (running only the tests
     it writes), then a light review (code and UI lenses, one round), a fix if it finds something, and Testing:
     the existing tests around the change, once, on the final code. Restart the watcher right away.
   - **A workflow is running:** its reviewers already treat open user comments as high-severity issues and its
     fixers resolve them. Cards that already finished in that run (Done or Feedback) are queued, and you start a
     feedback run for them when it ends.
   - **The comment is about the bench, not the card's code** ("pull frappe", "restart vite", "the site is down"):
     fix it yourself (the preflight rules apply), reply and resolve. Then re-run only what it blocked: cards
     whose integrate tag is blocked on tests get those tests run by you, not a new Workflow. Start a feedback run
     only for cards whose last fixer was blocked, with the review issues it couldn't finish.
3. Tell the user in one line which card picked up their comment. A question about a card's work (while handling its
   comment, or blocked on it) goes to `cli ask` with `--card <id>`, so it shows in that card's thread. When the user
   says in the terminal what a card should change, post it with `cli comment --relayed`, so it reads as theirs.
   Never tell the user a screenshot is old without opening the card's current one (the board folds superseded
   shots away, marked "Older").
4. **Keep your own context small.** When no workflow is running and your context is past about 30% (the status
   line's Ctx), write `$B/RESUME.md` (state, PRs, open work), `rm $B/.watcher $B/.session` and stop: the next comment or chat
   message on the board, or its **Resume session** button, opens a fresh session that reads it.

**Pushing.** Push a PR's branch only with `cli push --board $B --key <k>` (add `--force` after a rebase), never
plain `git push`, from the repo with that branch checked out. It fetches the upstream base, runs the repo's pre-commit
hooks (the ones CI's linter runs) and, for a Frappe app, frappe's semgrep rules (`uv tool install semgrep` once) on
everything the branch changes, and refuses to push if they change, reject or flag a file. A reviewed false positive
gets a bare `# nosemgrep` (text after the colon is read as a rule id). It runs them because rebases and cherry-picks skip the commit hook, so this is the one place lint is caught. Commit what it fixed
(`style: ...`) and run it again. If black can't parse newer syntax, its environment is on an older Python than CI's;
check those files with CI's Python instead. After every push, drafts included, run `gh pr checks <n> --repo <upstream>
--watch` in the background. When a check fails, read its log (`gh run view <id> --log-failed`), fix the cause, run
that test on the test site, and push again before telling the user it's done. Don't leave the user to find a red CI.
A rebase onto a newer base or a frappe pull can break tests the branch never touched: CI runs every suite, so a
failure outside the PR's files is still the PR's to fix.

**PR chat.** Each PR's panel has a chat. A message there makes the watcher fire with `"pr_chat"` (the PR's key,
number, url, branch, base, state and cards) and its `messages`; a message's `images` are files the user attached, so Read them.
A message with `"mode": "discuss"` is talk only: answer and propose, and do not edit files, commit, push or run
migrations until a later message without it says to. A normal message that starts or ends with "discuss", "don't
build yet" or "wdyt" means the same. Do what it asks yourself, on that PR only: retitle
it, rewrite its description, fix something on its branch (the scope and commit rules still hold), rebase it, move
it out of draft. A PR it opens, or a change it makes to a PR's UI, puts screenshots in that PR's description (item 4
of the PR body under **Create PRs**). Asking a question gets an answer. A fix that is really a card's work goes to that card as a
feedback run. Push only to that PR's branch, and only with `cli push` (see **Pushing** above). Any other PR the board
asks you to open (a dependency PR on another app included) goes on the board the moment it exists. Never backfill
PRs opened outside the board:
`cli pr --key <k> --repo <app> --branch <b> --base <base> --cards <ids> --state <draft|looping> --url <u> --number <n>`. The user is waiting on the
spinner, so a chat fix takes minutes, not twenty:
- Fix it on the PR's branch where it is checked out. No new branch, no test merge or cherry-pick: switching
  branches under the user's dev server leaves vite serving stale modules.
- An e2e run gets its own dev server on a free port, started first. Never restart or reuse the user's. **Fresh
  vite** and **Fail fast** (in the agents' rules below) apply here too.
- Size the run to what the change touches, at desktop width (phone size only when the fix changes layout), with
  screenshots only for a screen the UI matrix shows that changed:
  - **Copy** (a placeholder, label or message): the one test that reads the text, or none if no test does. A
    renamed locator that many tests share still needs one of them, not the spec.
  - **Style** (spacing, colour, icon): no e2e. A screenshot of the screen if the matrix shows it.
  - **Behaviour in one component**: the tests that use that component (`--grep`).
  - **A shared helper, API, schema or hook**: the specs of the feature it serves, with `-x`.
  Run it without the fix first only when the message reports a bug. The whole suite is CI's, watched in the
  background as in **Pushing**.
- **Ready first, then verify.** A fix the user can see answers as soon as the edit is in and their dev server shows
  it (it serves this branch, so vite hot-reloads it), with `cli pr --board $B --key <k> --ready "<text>"`: "Ready to
  try", where to look, and what the run will check. `--ready` leaves the message open, so the chat keeps showing the
  steps and a Stop button while the rest runs. Restart the watcher, then run the tests above, update the UI matrix, and push. A message the user sends while that
  runs and that is about the same change goes into it before the push, so nothing they've turned down gets pushed.
  Then `--say` once it's pushed (that closes the message): test passed and CI running, or what failed and the fix. A fix with nothing to see
  (a rebase, a retitle, a backend change only a test shows) answers once it's pushed, naming what still runs.
- **Checklist.** When the user must do three or more steps himself (an outside console, a manual test), post them
  as one checklist, never as prose: `cli pr --board $B --key <k> --steps steps.json --say "<one intro line>"`, the
  file being `[{"text": "Open the app's Use cases page", "url": "<direct link>", "expect": "You see a row named WhatsApp"}]`.
  He ticks the steps on the board, so don't ask "are you there" for each. The watcher fires once when all are
  ticked (`checklists`, no `messages`), and his next message carries `checklists` with each step's `done`; a
  message starting "Step 3:" is him stuck on step 3.
- A command only the user can run (auto mode blocked it, or it needs their password) goes in its own fenced block
  starting with `! `. The chat puts a **Run in terminal** button under it, and the result comes back as a chat
  message, so carry on from that. A push you may not make yourself (a reviewer's rule, auto mode) goes on one line,
  exactly `! cd <repo> && python3 <board.py> push --board $B --key <k>`: the chat puts a **Push** button under it,
  which pushes with no terminal, and the result comes back the same way. Give this line every time a push is
  blocked, the reviewer's tool failing included: never end on "I did not push" without it.

A fix that changes
UI also updates the UI matrix (**The UI matrix is never stale**, above) before the push. Answer in the chat with
`cli pr --board $B --key <k> --say "<what you did, or the answer>"` (when the reply asks the user to choose, never write
"send go" or "write tags only": add each choice as a button, `--option "Go" --option "Tags only"`, at most four, and a
click sends that text back as a normal message, not discuss-only), which closes the user's open messages (a second
`--say` just adds a message), and restart the watcher. A board nobody has watched for half an hour opens a session for a new chat message by itself (`$B/start.sh`). The chat renders markdown, so write the reply to be scanned: lead with the answer, short
paragraphs, a list for options or steps, `code` for names and paths, a fenced block for code. Never one long paragraph.

**A PR chat with its own session.** Every PR's chat has a session of its own. The board starts it on the first message and resumes it after a reboot. Your
watcher and `cli ask` then never report that chat: leave it alone. When you are that session:
- Run `board.py watch --board $B --pr <key>` in the background instead of the board's watcher. It reports only that
  PR's `pr_chat` and `mark_ready`. Everything in **PR chat** above holds, with this watcher.
- You own that PR: its branch, description, PR loop and chat. Never touch another PR's branch, the cards, the board's
  questions or a Workflow. Work that belongs to a card goes there as a comment (`cli comment --board $B --id <card>
  --text "…"`): the board's session picks it up.
- Other sessions use this bench at the same time. Edit in the app's checkout only while it is on this PR's branch;
  otherwise work in a worktree of the branch (`git worktree add`), never `git switch` in the shared checkout. Migrate
  only under the lock (**Serialized migrations**).
- Tell the rest of the feature what it must know (a decision, a changed API, a new PR, a push that changes what
  another PR builds on) in one line: `cli pr --board $B --key <key> --tell "…"`. The board's session hears it.
- When you are the board's session, your watcher reports these as `"pr_update"` (the PR's key and the lines). You
  keep track of the whole feature: pass on what another PR needs to its session (`cli chat --board $B --pr <other>
  --order "…"`), move or comment the cards it touches, and save a decision as a note. Nothing to do: restart the watcher.

**Orchestrator chat.** The board's session is the orchestrator: the board has one Chat button, and what the user writes there
reaches your watcher (or `cli ask`) as `"master_chat"` with its `messages`. The user does not pick a PR; you do.
- About the feature as a whole (what is left, how it works, a comparison): answer it yourself with
  `cli chat --board $B --say "…"`, written like a PR chat reply. A choice gets `--option` buttons.
- Work or a question that belongs to one PR: pass it on with `cli chat --board $B --pr <key> --order "<what to do,
  with everything that session needs to know>"`. It starts that PR's session when none runs, and the user sees
  where it went. That session answers in its own chat; do not repeat its answer.
- It touches several PRs: decide first (ask the user when the choice is theirs), save the decision with
  `cli note --board $B --kind decision --text "…"`, then one `--order` per PR.
- You never change a PR's branch yourself once its session exists: you answer, decide and pass on. Cards, the plan
  and a Workflow stay yours.
- Close every message with a `--say` (one line is enough after an `--order`: where it went and what happens next),
  then restart the watcher. A `discuss` message is passed on as a question, never as an order to change code.

**Linked PRs.** Every PR that belongs to a feature goes on its board, whichever repo it is in and whoever opened it:
an upstream fix in another app, a follow-up split out of a PR, one the user opened by hand. Record it with `cli pr`
(`--title` ending in the repo when it isn't the feature's, `--url`, `--number`, `--branch`, `--base`, and `--text` naming
the PR it came from) the moment it exists. The hub checks GitHub every 2 minutes and marks a PR `merged` or `closed` by
itself; you keep the rest current (`looping` only while a PR loop runs on it). Before answering in a PR chat, check `gh pr list --author @me --state all` in each repo the feature
touched for a PR the board doesn't list yet, and read `cli note --board $B --list`.

The same watcher also fires when the user clicks **Create PRs** (see below). Its JSON then has `"ready": true`
and the feature's `prs`, with no card comments.

### Create PRs → PRs → PR loop

The board header has a **Create PRs** button (**Create PR** for one, **Update PR** when the planned PRs are already open on GitHub; shown only while a planned PR is not created yet). Its dialog lists the planned PRs, each with a "ready for review"
checkbox, and the hub lists every feature's PRs with their state and links. When the watcher reports
`"ready": true` for a feature:

1. The click is the user's go-ahead to commit and push that feature's work, open its planned PRs, and run the
   PR loop (CI, plus the PR's reviewer) on the ones opened ready for review. It does not cover merging, or anything outside those PRs.
   Each PR in `prs` has `draft`: true means the user unchecked it, so open it as a draft and leave it out of the loop.
2. If `prs` is empty, decide the split from the cards (by default, one PR of every card from the current branch)
   and record each PR with `cli pr ... --state requested`. They are all drafts if `draft_default` is true.
3. For each PR, in dependency order:
   - `cli pr --board $B --key <k> --state opening`;
   - get its commits on its branch. The agents already committed on the feature branch (§4); commit your own
     leftover fixes there first. One PR of every card: the feature branch is its branch. Several PRs: make each
     branch from its base and cherry-pick, in order, its cards' commits:
     `git log --reverse --format=%H -E --grep '^Factory-Card: (<id>|<id>)$' <base>..<feature branch>`.
     An `integrate` commit goes with the PR whose files it touches; split one that spans PRs with
     `git cherry-pick -n`. Resolve conflicts from shared files yourself;
   - every push goes through `cli push` (see **Pushing** above), which runs CI's pre-commit hooks first;
   - when a rule or the user names a reviewer that runs before a push (an MCP server, a skill, a command), review
     the branch with it now, as "Local reviewer" in the PR loop skill says. Fix what blocks yourself (a fix that is
     really a card's work goes back to that card), re-run the related tests, commit (`fix(<area>): ...`), and review
     again until the HEAD you push is clean. Record it on the PR:
     `cli pr --board $B --key <k> --review-url <its link> --review "<result>"`. No such rule: skip this step;
   - a PR that already has a `number` is open on GitHub (the button read **Update PR**): push with
     `cli push --board $B --key <k>`, bring its title and body up to date with `gh pr edit`, and don't open another;
   - any other PR: push with `cli push --board $B --key <k>` and run
     `gh pr create --repo <upstream> --base <base> --head <fork owner>:<branch>`, adding `--draft` for a draft.
     A stack's branches live in the upstream repo itself (a stack can't span a fork), and `cli push` pushes them
     there. Open a stack bottom up with `gh pr create --repo <upstream> --base <the lower PR's branch> --head <branch>`,
     then in the repo run `gh stack link --base <base> <bottom branch> <next branch> ...` so GitHub shows and merges
     them as one stack. If `gh stack` is missing or exits 9 (stacks are off for the repo), the PRs still work chained
     by base: say so once on the board. When a lower PR changes, rebase the ones above onto it and
     `cli push --force` them, bottom up;
   - write the PR body in this order, dropping any section marked "only" when it would be empty (no "N/A"
     headings), and keep it under about 40 lines not counting screenshots and the diff block:
     1. One or two sentences: the problem it solves and for whom. Never "This PR…".
     2. "Stacked on #<n>" for a PR in a stack; "Depends on <repo>#<n>" only for one that needs a PR in another repo,
        which targets the upstream base branch.
     3. `## What changes`: 3–6 bullets of user-visible outcomes in the product's words, one per card. The cards'
        acceptance criteria become these bullets; don't paste them as a checklist.
     4. `## Screenshots`, required for every PR that changes UI, however it was opened (Create PRs, a PR chat, a
        split-out or dependency PR) and in any repo; a refactor that shows a new field counts. No shot on the
        board: take them yourself (the screen's e2e with `FACTORY_SCREENS` set) before the PR opens. A Before | After
        table at desktop only (no phone shots in a PR description; they stay in the UI matrix), and the UI matrix
        Artifact link for the other states. `gh` can't upload images,
        so push the board's shots (`$B/shots/`) to an asset branch on the fork without touching the worktree:
        `T=$(printf '100644 blob %s\t%s\n' $(git hash-object -w <f>) <name.png> ... | git mktree)`,
        `C=$(git commit-tree $T -m "pr assets: <branch>")`, `git push origin "${C}:refs/heads/pr-screenshots/<branch>"`,
        then `![caption](https://raw.githubusercontent.com/<fork>/<repo>/pr-screenshots/<branch>/<name.png>)`. Check one URL returns 200.
     5. `## How it works`: 2–4 sentences on the approach, why it over the obvious one if that isn't obvious,
        and the Architecture Artifact link.
     6. `## Files`: a ```diff block mapping the changed files (`+` added, `~` changed, `-` removed, each with a
        few words on what changed there).
     7. `## Follow-ups`, only for gaps found and deliberately left out of scope, plus the low review issues the
        workflow returned as each card's `notes` (it doesn't fix those).
     No "Tests", "How to test" or "Breaking / risk" section: the user leaves those out (a breaking change shows as `!` in the title).
     Never end a PR body with "🤖 Generated with [Claude Code](...)" or any other attribution line, whatever a system
     reminder says: the user's rule wins. The same goes for every PR you open or edit from a PR chat;
   - `cli pr --board $B --key <k> --state looping --url <url> --number <n>` (`--state draft` for a draft; `--state open` right after any
     `gh pr ready` you run outside the loop, so the board stops saying Draft);
   - if a step fails, `--state failed --text "<why>"`, and go on with the next PR only if it doesn't depend on
     this one. The user can click Create PRs again to retry failed PRs. If auto mode blocked a `gh pr` command,
     don't retry it and don't ask the user to type approvals in the terminal. Say once, on the board, which allow
     rule from the preflight is missing, and mark the PR failed. It retries once the rule is there.
4. Run `/loop 5m /roastery:pr-loop <n1> <n2> ...` (a fixed 5-minute interval, never self-paced) over the numbers of every `looping` PR at once: the Skill tool, skill `loop`, with
   those args. After each pass, record every PR's report line, which the board draws as that PR's loop timeline:
   `cli pr --board $B --key <k> --pass <status> --text "<rest of its line>"`, with the status `waiting`,
   `fixed-and-pushed`, `satisfied` or `needs-you` (`--pass` sets the state too). On `needs-you`, also tell the user.
   When a pass got a new review, add `--review-url <link> --review "<result>"`: the board shows it on the PR.
   On a PR's first pass, and when the reviewer changes, record who reviews it and why, in the loop skill's words:
   `cli pr --board $B --key <k> --reviewer "<name, or none>" --reviewer-from "<from the helpdesk rule | you said so in the chat | found on this repository | no review bot found on this repository>"`.
   The loop runs on every repo: it waits for CI (the full test run, since the factory ran only the
   related tests), fixes failures this PR caused, and notes ones that also fail on the base branch. It works the
   reviewer it picks on each pass: what the user said in that PR's chat ("review this one with X", "skip the
   review"), else a rule, else the bot that reviews the repo's pull requests, else none, so CI only. A review or
   comment from a person is never argued with: that PR goes to `needs-you`.
   The loop ends when every PR is satisfied.
5. Restart the watcher.

A draft's pill on the board has a check. When the user clicks it, the watcher reports `"mark_ready": [prs]`. That
click is the go-ahead for those PRs: run `gh pr ready <n> --repo <upstream>`, then
`cli pr --board $B --key <k> --state looping --text "marked ready for review"`, and restart the loop over every
`looping` PR, this one included.

## 3. Rules you put into the workflow's `rules` arg

These came from real failures. Include every one that applies to the project:
- **The user's rules.** Every line of `cli rule --list --scope <apps>`, word for word.
- **Plain words on the board.** Tags, comments and replies are in ASD-STE100: short sentences, one fact each, plain
  words. A `blocked:` tag says what is missing and where (`blocked: the e2e site has no WhatsApp pages`), and its
  comment says why and what would unblock it, as numbered steps. Tag `blocked:` only what you can't get past and
  shouldn't: the orchestrator turns each one into a question for the user. Anything else, finish the rest of the
  card and say in a comment what you left.
- **Short code comments.** A code comment or doc comment is at most 2 lines. It says why, or a constraint a
  later edit could break; it never restates the name. The same rule applies to your own commits.
- **Rounded boxes, always.** Every bordered or filled box, card, notice or panel has rounded corners. frappe-ui 1.0
  builds no `rounded`, `rounded-sm/md/lg/xl` (the box stays square without an error): use `rounded-1`…`rounded-7`
  (lg = `rounded-6`). The UI lens fails a square box, and you check the corner in every shot before a push.
- **Neutral copy in shared UI.** A shared package (`@whatsapp/ui`) names no host-app thing (ticket, lead, deal).
- **Test environment only.** Tests, probes and seed data go to a test site or database, never the user's main one.
  On the main one, run schema migrations only.
- **No process kills by pattern.** Other projects run on the same machine. If a restart is needed, the agent says
  so and you do it, killing PIDs only after checking `lsof -a -p PID -d cwd` is inside the project.
- **Dev server, not builds.** Use the hot-reloading dev server (`yarn dev`); never `bench build` or `yarn build`
  per change.
- **Fresh vite after a linked package moves.** Vite caches the packages it pre-bundles (`@framework/ui`,
  `@whatsapp/ui`, frappe-ui) and keeps serving the old copy after a pull, rebase or branch switch in the app they
  come from. Then restart your own dev server with `--force`, and open the page once and check its console before
  any e2e run.
- **Fail fast.** Playwright runs pass `-x` (stop at the first failure): a broken page fails every test the same way,
  20 seconds each. Leave it off only for a run whose failures you want all at once.
- **Serialized migrations.** One at a time per site: `flock <bench>/.factory/migrate-<site>.lock bench --site <site>
  migrate` (`lockf -k` on macOS). Different sites can migrate at once.
- **Private test output.** Playwright runs pass `--output <project>/tests/.scratch/<agent>` and `--trace off`, and
  the agent deletes it afterwards, because the disk fills up. Put `--trace off` in `tests.e2e` too.
- **Wait out a down stack.** If the stack is down or the queues are overloaded, wait and retry; don't restart it.
- **UI work** follows the project's UI standard. For Frappe apps that means frappe-ui 1.0 components and semantic
  tokens, plus the shell primitives; settings go in a modal. **Reuse before writing**, in this order: a component
  the app already has, a frappe-ui component, a new one. `<bench>/.factory/components/<app>.md` indexes the app's
  own components (path, what it is for, props). `cli components --bench <bench> --app <app>` writes it before the
  first build in an app and refreshes it after a build that adds a component (it keeps the "For" text). Name its
  path in `context`: builders look there first, and the UI lens flags a new component that duplicates one in it.
- **Skills every agent loads** (with the Skill tool, before touching code):
  - builders, fixers and the integrator: `frappe-skills:frappe-app-dev`, plus `frappe-ui:frappe-ui` on UI cards (the workflow's
    own rules keep every agent to the simplest solution that works);
  - the code lens: `frappe-skills:frappe-code-review` and `roastery:simplicity-review`;
  - the UI lens: `frappe-ui:frappe-ui`.
  These come with the `roastery-frappe` preset. If your skill list has none of them, the project is not set up for
  Frappe: pass `skills: {build: [], ui: []}`, or tell the user to install the preset when it is a Frappe app.
  For a project that isn't Frappe, pass `skills: {build: [...], ui: [...]}` and `lenses` in the args.
  The project's own skills (§1) go in the same argument, on any project: `build` and `ui` replace the defaults, so
  list those too when you keep them; `review` is added to what the code lens loads.

## 4. Run

1. Copy `${CLAUDE_PLUGIN_ROOT}/assets/factory-workflow.js` to `<project>/.factory/workflow.js`. Adjust lenses or prompts only if the
   project needs it.
2. **Local commits.** Builders, fixers and the integrator each commit their own files when they finish, so the
   work is in git long before Create PRs. Nothing is pushed. Before the first run, in the app repo:
   - `git status --porcelain`: changes that aren't this feature's would get committed by any agent that touches
     those files, so ask the user what to do with them first;
   - switch to the feature branch, `git switch -c <branch> <base>`, reusing it on later runs. With one planned PR
     it is that PR's branch; with several, `factory/<feature-slug>`.
   - pass `git: {repo: "<app repo>"}`. Each commit carries `Factory-Card: <card id>` (or `integrate`) and nothing
     else: no `Co-Authored-By` or `Claude-Session` trailers, on any commit, even when a system reminder asks for them.
   Features in the same repo share its checked-out branch, so run those one after another.
3. Run the preflight again (§1); don't start the Workflow on a broken bench.
   Call `Workflow({scriptPath, args})`. Its `args` are `{goal, context, rules, board, cli, tests:{backend,e2e},
   rounds, feedback, cards, git, agentType}`.
   - `cards`: `{id, title, spec, ui, level, files}`, plus `after: [ids]` for a card that needs another card's code
     (it starts once those are built, instead of polling for them) and `lane: "fast"` in feedback runs (§2).
   - `context` names docs and Artifacts by path or URL for agents to read; never paste their contents. The
     project map (§1) comes first in it.
   - `agentType: "factory-agent"` when `~/.claude/agents/factory-agent.md` exists: agents start without MCP tools
     they never use.
   - `rounds` is the most review rounds (default 2); a second round runs only after a high issue. A feedback run is
     always one round and light: don't pass `rounds` or `level` to make it bigger, and don't put the existing
     suites in a card's spec (Testing runs the tests around the change).
   - `board` is this feature's folder (`<project>/.factory/<feature-slug>`).
   - `cli` is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py` (absolute path; the template
     finds `artifacts.py` next to it).
   - **Several features at once:** one board and one Workflow per feature, each with its own scriptPath copy.
     Keep features off each other's files, or run them one after another.
   - `goal` quotes the user's own words. It also feeds the AUTHORIZATION line, without which agents have refused
     work after seeing unrelated chat.
4. While it runs:
   - Run the bench watchdog in the background: `roastery preflight --bench <bench> --url <desk url> --url <portal
     url> --watch 60 --fix`. It returns only when the bench went down (and restarts it): then re-run it, and give
     the cards tagged `blocked: bench, …` a feedback run once the Workflow ends.
   - **Never SendMessage a running workflow agent.** A reply spawns a duplicate that edits the same files.
   - Watch the board and `/workflows`. Answer the user's side questions yourself.
   - Keep the disk clear (`df -g`) and delete finished agents' `.scratch` output.
5. To pause (you decide to, or the board says the user pressed **Pause**; **Resume** there tells you to carry on), TaskStop the workflow, kill its leftover test processes (cwd-checked), save the uncommitted rest
   (`git diff > .factory/partial.patch`) and write `.factory/RESUME.md` with the state, the run ID, the work list
   and the next steps. To resume, use the same scriptPath; `resumeFromRunId` replays the agents that finished.

## 5. After the workflow

**A one-card feedback run** (the result has `small: true`) has no architect or critic, and its Testing pass already
ran the tests around the change and moved the card to Done or Blocked. So this section shrinks to:
`artifacts.py matrix --board $B` and republish the UI matrix to its Artifact; push and update the open PR's body
(step 2). Don't run the tests again; CI runs the full suites.

1. Read the result. Each card has its history (build, reviews, fixes) and `notes` (low issues, for the PR), plus
   the integration report, the architect's pages and the critic's gaps. `stopped` lists cards whose agent died:
   tag each Blocked and give it a feedback run.
2. **Review pages as Claude Artifacts.** The architect wrote `$B/architecture.json` and ran `artifacts.py`, so
   `$B/architecture.html` exists, plus `$B/ui-matrix.html` when any card is UI (every screen × state × viewport ×
   theme the UI reviewers captured, with gaps marked "Not captured"). Publish them with the Artifact tool:
   - `architecture.html` on its own (mermaid renders natively there);
   - `ui-matrix.html` with `files` set to the map `artifacts.py matrix` prints, so the screenshots stay files;
   - then `cli link --board $B --label "Architecture" --url <artifact url>` (and `--label "UI matrix"`), which
     puts both as buttons on the board. Before publishing, both pages already open locally at
     `/f/<fid>/architecture.html` and `/f/<fid>/ui-matrix.html`.
   - A later run (feedback, work list) republishes to the same Artifacts: pass the `url` from the board's link,
     never a new page and a second link.
   - **Cards already in an open PR:** push its branch, then `gh pr edit <n> --body-file` so the body covers the
     new work: its "What changes" bullet, the Screenshots table, the Files block. Keep the rest as written; same
     body rules as when it was opened.
3. **Check the branch is only this feature.** `git log --stat <base>..<branch>`: a commit
   that touches files no card is about (an unrelated test, another module's bug) is dropped from the branch
   (`git rebase --onto <commit>~1 <commit>`, or `git reset --keep HEAD~1` when it's the tip), without asking. Tell
   the user what you dropped and offer it as its own PR. Same for the board: a status line still describing a
   step that ended gets set to what's happening now. The user should never have to point these out.
4. Restart services whose code doesn't hot-reload, then migrate everything.
5. Run the tests related to the feature yourself (its modules' backend tests and the e2e specs for the screens
   it changed). Don't trust agent claims alone. Not the full suites: locally the helpdesk e2e suite runs one spec
   at a time for about an hour, and CI runs every suite on the PR (sharded, about 12 minutes). A test failing in
   code the feature didn't touch is checked on the base branch; if it fails there too, it's "already failing", not
   the feature's, and nobody edits code outside the feature's diff for it.
   - Failures that aren't your own one-line fixes go into a work list (`.factory/worklist.json`, grouped by
     card or area).
   - Run another factory round on that list with the same template, cards = groups. Repeat until green or the user
     stops it.
6. The critic's gaps become the next run's cards. Ask the user before starting a new round of gaps.
7. **Preview site.** The board's own Preview button shows the whole feature in one site (`/preview/<fid>` on the
   hub): every app of the feature on its feature branch, which is its one open PR, else the branch its bench checkout
   is on. Point the user there first. Every PR on the board with a branch also has its own Preview button, for that
   PR alone: the hub builds the branch's preview
   on the first click (`scripts/preview.py`: a worktree of the branch, its UI built, a copy of the bench's clean
   `preview-base.localhost` (the test site's apps, set up, no records; made on first use) migrated, served on its own port to the tailnet), then each click logs the user in as Administrator. It follows
   the branch: a click after a push updates it. Once the tests are green, build it yourself so the first click is
   instant, and check it before telling the user:
   - `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/preview.py up --bench <bench> --app <app> --branch <branch> --name <fid>-<pr key>`, then
     open `preview.py login --name …` in a browser and each changed screen once: no error toast, no 500s.
   - A PR that needs an unmerged branch of another app (a Frappe change the Helpdesk PR builds on): add
     `--with <other app>=<its checkout or worktree>` once. The preview keeps it, so the Preview button uses it too,
     and it rebuilds when that checkout's commit changes. `--with <other app>=` drops it after the other PR merges.
   - Never seed a preview or run tests against it: tests run only on the bench's test sites (`tests`,
     `e2e.localhost`), and the preview shows no test data. Add data to a preview only when the user asks for it,
     with `bench --site <name>.localhost execute` run from `~/.roastery/previews/<name>/sites` with
     `PYTHONPATH` set to the worktree, or through the UI. Test users only, never real people's data.
   - When the PR merges or closes: `preview.py drop --name …`.
8. **Update the project map** (§1) with what this run taught, re-reading it right before you edit (another board on
   the same app may have changed it): a gotcha when reviewers raised the same kind of issue on two cards or an
   agent was blocked by something the map didn't say; a test command or folder that changed; a new file worth
   copying. Change lines, don't add a log, and keep it to about a page. Nothing learned: leave it, but set the
   `Checked` line.
9. `cli status --board $B --state done --text "<one line>"` (or `failed`). The agents' local commits (§4) are the only commits before Create PRs; push nothing until then. Then report to the user:
   - what shipped, per card;
   - test numbers (passed, failed, skipped);
   - what is still open and why;
   - what to try first on the preview (one line per card); it opens from the board's Preview button;
   - the board link and the two Artifact links.

## Scaling

The default is 2 lenses (code, which also tries edge cases on full cards, and UI) and a second round only after a
high issue: 1 build + 2 reviews + 1 fix ≈ 4 agents per card. "Thorough" or "as many agents as you want" allows 3
rounds plus extra lenses: security, accessibility, performance, a parity check against the reference app. Concurrency
is capped per workflow, so many cards just queue.
