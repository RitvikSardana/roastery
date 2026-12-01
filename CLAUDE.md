# Working on the factory itself

This folder is the factory (the `ritvik-factory` skill). A session started here (`factory claude`) is for
improving the factory, not for building a feature with it.

## Map

| File | What it is | After a change |
|---|---|---|
| `SKILL.md` | the orchestrator's instructions: scoping, preflight, board, comment loop, PR chat, PRs | next factory session |
| `assets/factory-workflow.js` | the Workflow template: build, review lenses, fix loop, integrate + architect, critic | next run |
| `scripts/board.py` | board CLI and hub server (stdlib only), every board registers in `~/.ritvik-factory/hub.json` | `factory restart` |
| `ui/` | the board app: Vue 3 + frappe-ui 1.0, served from `ui/dist` | `factory build`, reload the page |
| `scripts/artifacts.py` | architecture and UI-matrix review pages | next time it runs |
| `scripts/preview.py` | a preview site per PR (worktree + copied e2e site, own port, tailnet only); the hub's `/preview/<fid>/<key>` runs it | next click |
| `scripts/preflight.py` | `factory preflight`: bench checks, `--fix`, `--migrate`, `--watch` watchdog | immediate |
| `~/.claude/agents/factory-agent.md` | the lighter agent type workflows pass as `agentType` (no unused MCP tools) | new sessions only |
| `scripts/factory` | the `factory` CLI (start/stop/restart/build/claude); on the Mac it forwards to the VM | immediate |
| `FUTURE.md` | parked plans: board as front door, plugin packaging, Tailscale | — |

## Rules

- The VM (`ritvik-dev`) is where the factory runs; edit it here. The Mac has an older copy.
- `factory restart` interrupts every open board for a moment; boards of running features recover on reload.
- `board.py` stays stdlib only. Keep `SKILL.md` instructions short and concrete; every line costs every session.
- Check a `board.py` change against a real board (`board.py show --board <dir>`) before restarting the hub.
