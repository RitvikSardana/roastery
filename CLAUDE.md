# Working on Roastery itself

This folder is Roastery, a software factory (the `roastery` skill). A session started here (`roastery claude`) is for
improving the factory, not for building a feature with it.

## Map

| File | What it is | After a change |
|---|---|---|
| `SKILL.md` | the orchestrator's instructions: scoping, preflight, board, comment loop, PR chat, PRs | next factory session |
| `pr-loop/SKILL.md` | the PR loop skill (`/pr-loop`): one pass of CI plus any reviewer; `roastery start` links it into `~/.claude/skills` | next pass |
| `assets/factory-workflow.js` | the Workflow template: build, review lenses, fix loop, integrate + architect, critic | next run |
| `scripts/board.py` | board CLI and hub server (stdlib only), every board registers in `~/.roastery/hub.json` | `roastery restart` |
| `ui/` | the board app: Vue 3 + frappe-ui 1.0, served from `ui/dist` | `roastery build`, reload the page |
| `scripts/artifacts.py` | architecture and UI-matrix review pages | next time it runs |
| `scripts/preview.py` | a preview site per PR (worktree + copied e2e site, own port, tailnet only); the hub's `/preview/<fid>/<key>` runs it | next click |
| `scripts/preflight.py` | `roastery preflight`: bench checks, `--fix`, `--migrate`, `--watch` watchdog | immediate |
| `~/.claude/agents/factory-agent.md` | the lighter agent type workflows pass as `agentType` (no unused MCP tools) | new sessions only |
| `scripts/roastery` | the `roastery` CLI (start/stop/restart/build/claude); on the Mac it forwards to the VM | immediate |
| `FUTURE.md` | parked plans: board as front door, plugin packaging, Tailscale | — |

## Rules

- The VM (`ritvik-dev`) is where the factory runs; edit it here. The Mac has an older copy.
- `roastery restart` interrupts every open board for a moment; boards of running features recover on reload.
- `board.py` stays stdlib only. Keep `SKILL.md` instructions short and concrete; every line costs every session.
- Check a `board.py` change against a real board (`board.py show --board <dir>`) before restarting the hub.
