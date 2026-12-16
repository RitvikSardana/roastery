<p align="center"><img src="assets/logo.svg" width="96" alt="Roastery logo"></p>

# Roastery

Roastery is a software factory for [Claude Code](https://claude.com/claude-code). You describe a feature, and one
Claude session plans it with you, then runs many agents in parallel to build it, review it, fix what the reviews
find, and open the pull requests. You follow and steer the work on a Kanban board in your browser.

It is a Claude Code plugin with two skills (`/roastery:build` and `/roastery:pr-loop`) plus a small local web app
(the board). It was built for [Frappe](https://frappe.io/framework) benches, and some checks assume one, but the
board and the build loop work in any git repository.

![A feature on the board: cards with the screenshots their agents took, in Fixing, Testing and Done](assets/screenshots/board-right.png)

## What it does

- **Plans on the board.** The session asks its questions on the board, one at a time. You answer there, attach
  screenshots, or paste a plan you already have.
- **Builds in parallel.** Every piece of work is a card. Agents build the cards at the same time.
- **Reviews before you do.** Independent reviewers check the code and the UI. Their findings go back
  to the builders until the reviews pass. Then the related tests run, and a critic checks that nothing in the plan
  was left out.
- **Opens the pull requests.** The work is split into pull requests. Each one has its own chat on the board, with a
  session that watches CI and the review, fixes what they find, and tells you when it needs you. It works with the
  review bot your repository already uses. A rule on the Rules page can name another reviewer, for example
  "Review pull requests with the /code-review skill before each push."
- **Shows everything in one place.** One board lists every feature from every project on the machine: what is
  running, what waits on you, and the state of each pull request.

## How it works

```mermaid
flowchart TD
    A[You describe a feature] --> B[Plan on the board]
    B --> C[Build cards in parallel]
    C --> D[Review code and UI]
    D -->|findings| C
    D --> E[Tests and critic]
    E -->|gaps, if you agree| C
    E --> F[Pull requests]
    F --> G[PR loop: CI and reviewer]
    G -->|fixes| G
    G --> H[You merge]
```

1. **You describe a feature.** Run `/roastery:build <what you want>` in a project, or press **New** on the board.
   One Claude session becomes the orchestrator for that feature. It does not write the code itself.
2. **It plans with you on the board.** The session reads the code, then asks its questions on the board, one at a
   time, each with a recommended answer. The answers become the plan, and the plan becomes cards: one card for
   each piece of work.
3. **Agents build the cards in parallel.** The session starts a workflow. One agent builds each card, tests its
   own work and commits it. You watch the cards move across the board.
4. **Independent reviewers check the work.** A code reviewer and a UI reviewer look at each card with fresh eyes;
   the UI reviewer works from screenshots. Their findings go back to a fixer, and the review runs again, for up to
   two rounds.
5. **The feature is checked as a whole.** The work is put together, the tests related to the change run, and a
   critic compares what was built with the plan and reports what is missing. Each gap can become a card for
   another build round: the session asks you first.
6. **You steer at any time.** Comment on a card, attach a screenshot or write in the chat. The session hears it
   and sends the work back to an agent. Rules you save on the Rules page apply to every later feature.
7. **It opens the pull requests.** When you press **Create PRs**, the session pushes the branches and opens the
   pull requests. Each one gets its own session and its own chat on the board.
8. **The PR loop takes each one to done.** Every few minutes it reads CI and the review, fixes what the pull
   request caused, answers the reviewer and pushes. It stops when the checks are green and the reviewer is
   satisfied, or when it needs you, for example when a person comments.
9. **You merge.** Roastery never merges for you.

Everything runs on your machine: the Claude sessions in terminals (tmux), and the board as a small web server on
localhost. A feature's board is a folder in the project, `.factory/<feature>/`, so it survives restarts.

### How it learns your project

Roastery builds no index of your code. The session and its agents read the code, as any Claude Code session does.
What it keeps between features is a short **project map**, one file per app:

- **When it is written.** On the first feature in a project, before the planning questions. There is no setup
  step and no command to run.
- **What is in it.** About one page: the stack, how to run the app and its tests, where things live, how things
  are done here (with a file to copy for each common kind of change), and gotchas. It points to your `CLAUDE.md`
  and other docs and does not copy them.
- **Who reads it.** Every agent, before it reads the code. A second feature on the same app reads the map and
  does not write another.
- **How it stays right.** The code wins over the map: a line that is no longer true is fixed at the start of the
  next feature. At the end of a run the session adds what the run taught, for example a gotcha that two reviews
  found.
- **Where it is.** `<project>/.factory/map/<app>.md`. It is a plain file: edit it when you know better.

Agents also load the skills your project ships in `.claude/skills/`, when they fit building, UI work or review.

### What it looks like

<details>
<summary><b>Screenshots of one feature, from planning to pull request</b> (example data)</summary>

<br>

**1. Planning.** The session asks one question at a time, with a recommended answer. You pick one, write your own, or ask about it.

![Planning questions on the board](assets/screenshots/planning.png)

**2. The plan.** Your answers become a plan that says which parts you decided and which it assumed.

![The final plan](assets/screenshots/plan.png)

**3. The board.** The plan becomes cards. Agents build and review them at the same time, and each one leaves a tag on its card.

![Cards in Backlog, Building, Review and Feedback](assets/screenshots/board.png)

**4. A card.** Its screenshots and what each agent did on it. A comment here goes to an agent.

![A card with its screenshots and activity](assets/screenshots/card.png)

**5. Feedback on a screenshot.** Click the spot that looks wrong and say why. The agent gets the screenshot with the spot circled.

![A comment on a spot in a screenshot](assets/screenshots/viewer.png)

**6. A pull request.** Its loop, its reviewer and its own chat.

![A pull request panel after the loop fixed two findings](assets/screenshots/pull-request.png)

**7. Every feature in one place.** What waits on you, and every pull request, across all projects on the machine.

![The home page with four features](assets/screenshots/hub.png)

</details>

## Customize it with rules

A rule is a standing instruction in your own words. Roastery reads your rules before it plans, builds, reviews and
opens pull requests, and gives them word for word to every agent.

![The Rules page](assets/screenshots/rules.png)

To add one, write it on the **Rules** page and choose whether it applies to all apps or to one. You can also say it
in any chat ("add a rule: ...", "always ...", "never ..."), and the session saves it for you. Edit or remove a rule
on the same page. Rules are kept in `~/.roastery/rules.json`.

Some things a rule can change:

| To change | Example rule |
|---|---|
| Who reviews pull requests | Review pull requests with the /code-review skill before each push. |
| When a pull request counts as done | Wait for one approval from a person before a pull request is done. |
| How long the PR loop tries | Stop the PR loop after 3 fix rounds and ask me. |
| How pull requests are written | Title a PR `fix:` when it corrects existing behaviour and `feat:` only for a new capability. |
| How code is written | Every new endpoint gets a test for a user without permission. |
| Which components the UI uses | Use the `Dialog` and `Button` of the design system. Never write a custom modal. |

## Requirements

- Claude Code 2.1.275 or later, with the Workflow tool available
- Python 3 (the board server uses only the standard library)
- `git` and the GitHub CLI (`gh`)
- `tmux`. The board runs each session in a background tmux session, so no terminal window opens, and its
  **Stop**, **Nudge**, **Allow** and **Show terminal** buttons work on it. On Linux the board cannot start a session
  without it: `sudo apt install tmux`. On a Mac without it the board opens an iTerm or Terminal window for each
  session instead, and those buttons do not work: `brew install tmux`. `roastery start` tells you when it is missing.
- Node.js and Yarn only if you change the board UI: the built UI ships in the repo

## Install

One command, in Claude Code. For Frappe apps:

```
/plugin install roastery-frappe --marketplace RitvikSardana/roastery
```

It installs Roastery and the Frappe skills its agents load. For any other project, install the core
alone:

```
/plugin install roastery --marketplace RitvikSardana/roastery
```

### After the install

1. Restart Claude Code.
2. In any session, ask Claude to run `roastery start`. This starts the board.
3. Open the board in your browser: `http://127.0.0.1:8766/`

Then start a feature, in one of two ways. Both run the same thing.

**From the board (UI)**

Press **New**, pick the project and describe the feature.

**From Claude Code (CLI)**

In a session in your project:

```
/roastery:build add CSV export to the reports page
```

This also starts the board when it is not running. `/roastery:build` is the only command there is to type: it
runs `/roastery:pr-loop` for each pull request it opens.

To work on Roastery itself, clone it into your skills folder instead. Claude Code loads a plugin from there in
place, so your changes apply at the next session:

```sh
git clone https://github.com/RitvikSardana/roastery ~/.claude/skills/roastery
```

### Optional: the `roastery` command in your terminal

You do not need this to use Roastery: `/roastery:build` starts the board itself. The `roastery` command (see
[Use](#use)) is for starting, stopping and restarting the board by hand.

- **With a plugin install**, Claude already has the command. Ask it in a session: "restart the board".
- **With a clone**, link the command once so your own terminal has it too. The first line makes the folder if it
  is not there yet:

  ```sh
  mkdir -p ~/.local/bin
  ln -s ~/.claude/skills/roastery/scripts/roastery ~/.local/bin/roastery
  ```

## Skills it uses

Roastery's agents load skills while they work. The Frappe ones are plugins, so Claude Code installs them for you.
Agents carry on without a skill that is missing.

| Skill | Used by | Comes with | Source |
|---|---|---|---|
| `roastery:simplicity-review` | The code reviewer | `roastery` | In this repository, adapted from a skill by [DietrichGebert](https://github.com/DietrichGebert) (MIT) |
| `loop` | The pull request loop | Claude Code | Built in |
| `frappe-skills:frappe-app-dev` | Builders | `roastery-frappe` | [frappe/skills](https://github.com/frappe/skills) |
| `frappe-skills:frappe-code-review` | The code reviewer | `roastery-frappe` | [frappe/skills](https://github.com/frappe/skills) |
| `frappe-ui:frappe-ui` | Builders and the UI reviewer, on UI cards | `roastery-frappe` | [frappe/frappe-ui](https://github.com/frappe/frappe-ui) |
| `grilling`, `domain-modeling` | Planning, when you ask to be grilled on a plan | Not included, optional | [mattpocock/skills](https://github.com/mattpocock/skills) |

How the dependencies fit together:

- `roastery` depends on nothing. It works alone.
- `roastery-frappe` depends on `roastery`, `frappe-skills` and `frappe-ui`. It has no code of its own.
- `frappe-skills` and `frappe-ui` are Frappe's own repositories, listed as plugins in this marketplace. Claude Code
  clones them from Frappe, so they update when Frappe updates them. `frappe-skills` brings all of Frappe's skills,
  not only the two Roastery uses.

`roastery preflight` reports any of these that are missing before agents start. Outside Frappe, pass your own
skills to the workflow (its `skills` argument) or leave them out.

A reviewer for pull requests is a separate choice: see the Rules page on the board.

## Use

Start a feature from a project, in Claude Code:

```
/roastery:build add CSV export to the reports page
```

Or press **New** on the board, pick the project and describe the feature there. The first run starts the board on
`http://127.0.0.1:8766/`. The board listens on localhost only.

| Command | What it does |
|---|---|
| `roastery start` | Start the board if it is not running, and open it |
| `roastery stop` | Stop the board |
| `roastery restart` | Restart it, for example after a change to `scripts/board.py` |
| `roastery build` | Rebuild the board UI after a change in `ui/` |
| `roastery preflight` | Check a Frappe bench before agents work on it |
| `roastery claude` | Open Claude Code in this folder, to work on Roastery itself |

`FACTORY_PORT` picks another port. To run the board on another machine from a Mac, set `ROASTERY_VM` to its ssh
host and forward the port yourself.

When a session needs you to run a command yourself, its chat message gets a **Run in terminal** button. The board
opens a terminal on its own machine with the command typed: iTerm or Terminal on a Mac, a tmux session elsewhere
(the board shows the `tmux attach` command). If the board runs on another machine and you have a helper app that
opens a terminal there from a link, set `ROASTERY_TERMINAL_URL` to that link.

## Feature videos

Once every card of a feature is Done, its board shows **Generate video**. Say what the video should show, or pick
one of the suggestions made from the feature's screens. A session of its own plans the shots and shows them as a
storyboard; press **Record** and it seeds demo data on the feature's preview site, records and attaches the video.
Videos stay on the board under **Videos**, to play, download or change by chat.

Recording uses the [demo-video skill](https://github.com/surajshetty3416/demo-video-skill) by Suraj Shetty (MIT).
The first video sets up what it needs under `~/.roastery/video`: that skill, and a Python environment with Pillow,
Playwright and ffmpeg.

## Update

Roastery has no version number: every change on `main` is a new version. Claude Code does not update plugins from
a marketplace like this one by itself, so update by hand, in a terminal:

```sh
claude plugin marketplace update roastery
claude plugin update roastery@roastery
```

Or in a session: `/plugin`, the **Installed** tab, **Update now**. To get updates without asking, open `/plugin`,
go to **Marketplaces**, select `roastery` and turn auto-update on.

Then restart Claude Code and run `roastery restart` (or just start a feature: `roastery start` replaces a board
that still runs the old version). With a clone, `git pull` and `roastery restart`.

## Where things live

| Path | What it is |
|---|---|
| `.claude-plugin/` | The plugin and marketplace manifests |
| `plugins/roastery-frappe/` | The Frappe preset: only its dependencies |
| `skills/build/SKILL.md` | The instructions the Claude session follows (`/roastery:build`) |
| `skills/pr-loop/SKILL.md` | The pull request loop (`/roastery:pr-loop`) |
| `assets/factory-workflow.js` | The build, review and fix workflow the agents run |
| `scripts/board.py` | The board's command line tool and web server |
| `bin/roastery` | The `roastery` command, on Claude's shell path while the plugin is enabled |
| `ui/` | The board app (Vue 3 and frappe-ui); `ui/dist` is the built copy the board serves |
| `<project>/.factory/<feature>/` | One feature's board and its files |
| `<project>/.factory/map/<app>.md` | The project map: stack, test commands, folders, conventions and gotchas, written on the first feature and kept up to date |
| `~/.roastery/` | The list of boards on this machine, shared rules, and the log |

`CLAUDE.md` has the map for working on Roastery itself.

## Status

This is a personal tool that I use every day and change often. Expect rough edges outside a Frappe bench.

## License

MIT. See [LICENSE](LICENSE).
