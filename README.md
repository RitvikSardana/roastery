<p align="center"><img src="assets/logo.svg" width="96" alt="Roastery logo"></p>

# Roastery

Roastery is a software factory for [Claude Code](https://claude.com/claude-code). You describe a feature, and one
Claude session plans it with you, then runs many agents in parallel to build it, review it, fix what the reviews
find, and open the pull requests. You follow and steer the work on a Kanban board in your browser.

It is a Claude Code skill (`/roastery`) plus a small local web app (the board). It was built for
[Frappe](https://frappe.io/framework) benches, and some checks assume one, but the board and the build loop work in
any git repository.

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

## Requirements

- Claude Code, with the Workflow tool available
- Python 3 (the board server uses only the standard library)
- Node.js and Yarn, to build the board UI once
- `git`, the GitHub CLI (`gh`) and `tmux`

## Install

```sh
git clone https://github.com/RitvikSardana/roastery ~/.claude/skills/roastery
mkdir -p ~/.local/bin
ln -s ~/.claude/skills/roastery/scripts/roastery ~/.local/bin/roastery
roastery start
```

`roastery start` builds the board UI the first time, starts the board on `http://127.0.0.1:8766/` and opens it.
The board listens on localhost only.

## Use

Start a feature from a project, in Claude Code:

```
/roastery add CSV export to the reports page
```

Or press **New** on the board, pick the project and describe the feature there.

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

## Where things live

| Path | What it is |
|---|---|
| `SKILL.md` | The instructions the Claude session follows |
| `pr-loop/SKILL.md` | The pull request loop (`/pr-loop`), linked into `~/.claude/skills` by `roastery start` |
| `assets/factory-workflow.js` | The build, review and fix workflow the agents run |
| `scripts/board.py` | The board's command line tool and web server |
| `ui/` | The board app (Vue 3 and frappe-ui) |
| `<project>/.factory/<feature>/` | One feature's board and its files |
| `~/.roastery/` | The list of boards on this machine, shared rules, and the log |

`CLAUDE.md` has the map for working on Roastery itself.

## Status

This is a personal tool that I use every day and change often. Expect rough edges outside a Frappe bench.

## License

MIT. See [LICENSE](LICENSE).
