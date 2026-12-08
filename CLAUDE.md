# Working on Roastery itself

This folder is Roastery, a software factory: a Claude Code plugin (`.claude-plugin/`) with two skills. Cloned
into `~/.claude/skills/roastery`, Claude Code loads it in place as `roastery@skills-dir`. A session started here (`roastery claude`) is for
improving the factory, not for building a feature with it.

## Map

| File | What it is | After a change |
|---|---|---|
| `skills/build/SKILL.md` | `/roastery:build`, the orchestrator's instructions: scoping, preflight, board, comment loop, PR chat, PRs | next factory session |
| `skills/simplicity-review/SKILL.md` | `roastery:simplicity-review`: the over-engineering review the code lens loads | next run |
| `skills/pr-loop/SKILL.md` | `/roastery:pr-loop`: one pass of CI plus any reviewer | next pass |
| `.claude-plugin/` | `plugin.json` (name; no dependencies) and `marketplace.json` (this repo is its own marketplace; it also lists Frappe's skill repos, so one install brings them) | new sessions |
| `plugins/roastery-frappe/` | the Frappe preset: no code, only dependencies on `roastery`, `frappe-skills` and `frappe-ui` (the last two are Frappe's repos, listed as plugins in `marketplace.json`) | new installs |
| `assets/factory-workflow.js` | the Workflow template: build, review lenses, fix loop, integrate + architect, critic | next run |
| `scripts/board.py` | board CLI and hub server (stdlib only), every board registers in `~/.roastery/hub.json` | `roastery restart` |
| `ui/` | the board app: Vue 3 + frappe-ui 1.0, served from `ui/dist`, which is committed so an install needs no Node | `roastery build`, reload the page, commit `ui/dist` with the change |
| `scripts/artifacts.py` | architecture and UI-matrix review pages | next time it runs |
| `scripts/preview.py` | a preview site per PR (worktree + copied e2e site, own port, tailnet only); the hub's `/preview/<fid>/<key>` runs it | next click |
| `scripts/preflight.py` | `roastery preflight`: bench checks, `--fix`, `--migrate`, `--watch` watchdog | immediate |
| `~/.claude/agents/factory-agent.md` | the lighter agent type workflows pass as `agentType` (no unused MCP tools) | new sessions only |
| `scripts/roastery` | the `roastery` CLI (start/stop/restart/build/claude), also linked as `bin/roastery` for Claude's Bash PATH; it finds its own folder | immediate |

## Rules

- The VM (`ritvik-dev`) is where the factory runs; edit it here. The Mac has an older copy.
- `roastery restart` interrupts every open board for a moment; boards of running features recover on reload.
- `board.py` stays stdlib only. In skill text, name files as `${CLAUDE_PLUGIN_ROOT}/...`: an install lives in Claude Code's plugin cache, not here. Keep `SKILL.md` instructions short and concrete; every line costs every session.
- Check a `board.py` change against a real board (`board.py show --board <dir>`) before restarting the hub.
