<p align="center"><img src="assets/logo.svg" width="96" alt="Roastery logo"></p>

# Roastery

Roastery is a software factory for [Claude Code](https://claude.com/claude-code). You describe a feature, and one
Claude session plans it with you, then runs many agents in parallel to build it, review it, fix what the reviews
find, and open the pull requests. You follow and steer the work on a Kanban board in your browser.

It is a Claude Code plugin with two skills (`/roastery:build` and `/roastery:pr-loop`) plus a small local web app
(the board). It was built for [Frappe](https://frappe.io/framework) benches, and some checks assume one, but the
board and the build loop work in any git repository.

![A feature on the board: cards move from Backlog to Done as agents build and review them](assets/screenshots/board.png)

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
flowchart LR
    A[You describe<br>a feature] --> B[Plan<br>on the board]
    B --> C[Build<br>cards in parallel]
    C --> D[Review<br>code and UI]
    D -->|findings| C
    D --> E[Tests<br>and critic]
    E -->|gaps, if you agree| C
    E --> F[Pull requests]
    F --> G[PR loop<br>CI and reviewer]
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

### What it looks like

The home page lists every feature on the machine, what waits on you, and every pull request:

![The home page with four features](assets/screenshots/hub.png)

A pull request opens in a panel with its loop, its reviewer and its own chat:

![A pull request panel after the loop fixed two findings](assets/screenshots/pull-request.png)

The screenshots show example data.

## Requirements

- Claude Code 2.1.275 or later, with the Workflow tool available
- Python 3 (the board server uses only the standard library)
- `git`, the GitHub CLI (`gh`) and `tmux`
- Node.js and Yarn only if you change the board UI: the built UI ships in the repo

## Install

One command, in Claude Code. For Frappe apps:

```
/plugin install roastery-frappe --marketplace RitvikSardana/roastery
```

It installs Roastery, the Frappe skills its agents load, and ponytail. For any other project, install the core
alone:

```
/plugin install roastery --marketplace RitvikSardana/roastery
```

Restart Claude Code, and `/roastery:build` and `/roastery:pr-loop` are there. If you already have ponytail from its
own marketplace, uninstall that copy, or its hook runs twice.

To work on Roastery itself, clone it into your skills folder instead. Claude Code loads a plugin from there in
place, so your changes apply at the next session:

```sh
git clone https://github.com/RitvikSardana/roastery ~/.claude/skills/roastery
```

For the `roastery` command in your own terminal, link it once (with a plugin install, Claude can already run it,
but your terminal cannot):

```sh
mkdir -p ~/.local/bin
ln -s ~/.claude/skills/roastery/scripts/roastery ~/.local/bin/roastery
```

## Skills it uses

Roastery's agents load other skills while they work. All of them are plugins, so Claude Code installs them for you.
Agents carry on without a skill that is missing.

| Skill | Used by | Comes with | Source |
|---|---|---|---|
| `ponytail:ponytail-review` | The code reviewer | `roastery` | The [ponytail](https://github.com/DietrichGebert/ponytail) plugin |
| `loop` | The pull request loop | Claude Code | Built in |
| `frappe-skills:frappe-app-dev` | Builders | `roastery-frappe` | [frappe/skills](https://github.com/frappe/skills) |
| `frappe-skills:frappe-code-review` | The code reviewer | `roastery-frappe` | [frappe/skills](https://github.com/frappe/skills) |
| `frappe-ui:frappe-ui` | Builders and the UI reviewer, on UI cards | `roastery-frappe` | [frappe/frappe-ui](https://github.com/frappe/frappe-ui) |
| `grilling`, `domain-modeling` | Planning, when you ask to be grilled on a plan | Not included, optional | [mattpocock/skills](https://github.com/mattpocock/skills) |

How the dependencies fit together:

- `roastery` depends on `ponytail`.
- `roastery-frappe` depends on `roastery`, `frappe-skills` and `frappe-ui`. It has no code of its own.
- `ponytail` is its author's repository, listed as a plugin in this marketplace, so one install is enough.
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

## Update

`/plugin update roastery`, then `roastery restart` (or just start a feature: `roastery start` replaces a board that
still runs the old version). With a clone, `git pull` and `roastery restart`.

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
| `~/.roastery/` | The list of boards on this machine, shared rules, and the log |

`CLAUDE.md` has the map for working on Roastery itself.

## Status

This is a personal tool that I use every day and change often. Expect rough edges outside a Frappe bench.

## License

MIT. See [LICENSE](LICENSE).
