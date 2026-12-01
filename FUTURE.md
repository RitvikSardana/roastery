# Factory: what's next

Written 7 Nov 2026, after the factory moved to the dev VM (`ritvik-dev`).

## What the factory is

Three layers. The skill is the product; the board and the VM serve it.

| Layer | What | Where |
|---|---|---|
| Brain | the skill: scope, parallel build, review lenses, fix loop, related tests, critic | `SKILL.md`, `assets/factory-workflow.js` |
| Cockpit | the board: hub + Kanban, PR chat | `scripts/board.py serve` on :8766, `ui/` |
| Floor | where agents run | the dev VM, 24/7 |

## 1. Make the board the front door (next)

Today a feature starts from a terminal (`/ritvik-factory build …`) and the board only shows it.
Next: a "New feature" box on the board that starts the factory on the VM, so a feature can be
started, watched, commented on and reviewed from the board alone (laptop or phone), no terminal.

## 2. Package it as a Claude Code plugin (teammates asked)

Open decisions:
- **Name.** "roastery" was proposed, but it is already the AI builder app in `~/factory/bench/apps/roastery`.
  Pick a new name, fold the factory into Roastery, or take the name and rename the app.
- **Repo.** Private repo on my GitHub, the frappe org, or public.

First step either way: put the factory in git. It is not in any repo today; it only exists in
`~/.claude/skills/ritvik-factory` on the Mac and on the VM.

What the docs say (code.claude.com/docs/en/plugins, checked 7 Nov 2026):
- One repo can be both the plugin and its marketplace: `.claude-plugin/plugin.json` +
  `.claude-plugin/marketplace.json` with `"source": "./"`; skills in `skills/<name>/SKILL.md`.
- Teammates: `/plugin marketplace add <owner>/<repo>`, then `/plugin install <plugin>@<marketplace>`.
  Private repos work with their own git credentials (SSH, or `gh auth setup-git` for HTTPS).
- Skills are namespaced `/<plugin>:<skill>`, so name the skill so it reads well (e.g. `/factory:build`).
- `bin/` executables reach Claude's Bash tool only, not the teammate's own terminal; the `factory`
  CLI needs a setup step (or the skill starts the board itself).
- Script paths in SKILL.md: use `${CLAUDE_SKILL_DIR}` / `${CLAUDE_PLUGIN_ROOT}` (substituted in the markdown).
- Updates reach teammates only when `version` in plugin.json changes (or omit it to track commits);
  they run `/plugin update`.
- Personal bits to make generic: the `ritvik-factory` name and `~/.ritvik-factory` hub dir, the VM
  alias `ritvik-dev` in `scripts/factory`, iTerm in `board.py` (tmux fallback exists).

Not a platform (accounts, hosting, billing) unless people outside the team ask for it.

## 3. Tailscale (board part done 9 Nov 2026)

Done: VM, Mac and iPhone are on one tailnet (sardanaritvik1211@gmail.com, Personal plan). The board is shared
to the tailnet only with `tailscale serve --bg --http 8766 http://127.0.0.1:8766` on the VM: open
http://ritvik-dev:8766 on the phone. Undo: `tailscale serve --http=8766 off`.
Mac: the ritvik-dev ssh entries (so the menu tunnel, `factory`, VS Code, `cs --vm`) go over Tailscale when it is
up on the Mac (a Match exec nc check in ~/.ssh/config), else the public IPv6. Still open: *.localhost sites on the phone.


Puts the VM, Mac and phone on one private network.
- Phone: open the board (`http://ritvik-dev:8766`) and the `*.localhost` sites; today the board is
  only reachable from the Mac's SSH tunnel and the VM firewall allows SSH only.
- Mac: the VM has only an IPv6 address, so the tunnel fails on Wi-Fi without IPv6 (some hotels,
  offices, hotspots). Over Tailscale the menu, `factory`, VS Code and the sites work on any network.
- Cost: the Personal plan is free (6 users, unlimited devices) but non-commercial only; work use is
  Standard at $8/user/month (tailscale.com/pricing, Nov 2026). First ask whether Frappe already has
  a Tailscale account to join.
- Setup when it's time: install on VM, Mac and phone with one account; point the ssh config, the
  menu's tunnel, `factory` and VS Code at the VM's Tailscale name; phones need a way to reach the
  `*.localhost` sites, since they don't resolve those names to the VM.

Until then: Claude from the phone works through Remote Control (Claude app → Code → ritvik-dev),
so the factory can already be started and asked for status from the phone.
