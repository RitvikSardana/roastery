#!/usr/bin/env python3
"""Review pages for a factory board, written into the board folder. Stdlib only.

  artifacts.py architecture --board B   # <board>/architecture.json -> <board>/architecture.html
  artifacts.py matrix --board B         # shots captioned "screen / state / viewport / theme" -> <board>/ui-matrix.html
  artifacts.py matrix --board B --cards a,b   # only those cards' shots, e.g. one PR (an Artifact holds 511 files)

Both pages open locally through `board.py serve` (/f/<fid>/architecture.html) and publish as Claude Artifacts:
architecture.html on its own; ui-matrix.html with the `files` map this script prints, so screenshots stay files.

architecture.json, written by the architect agent:
  {"summary": "2-3 sentences", "diagram": "flowchart LR\\n  ui[Bell] --> api[get_unread]",
   "story_diagram": "optional: the same flow for non-technical readers, plain words, no code names",
   "components": [{"name": "...", "kind": "ui|api|doctype|job|test|other", "files": ["..."], "does": "..."}],
   "flow": ["User opens the bell", "..."], "decisions": [{"decision": "...", "why": "..."}], "risks": ["..."]}
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime
from html import escape

VIEWPORTS = ["desktop", "tablet", "phone"]
THEMES = ["light", "dark"]
STATES = ["default", "filled", "empty", "loading", "error", "hover", "focus", "open", "disabled", "long text"]

# Shared look: a quiet review document. Cool neutrals biased toward the blue accent; Geist for text, Geist Mono for paths.
HEAD = """<meta charset="utf-8">
<title>{title}</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600&family=Geist+Mono:wght@400;500&display=swap">
<style>
/* layout: one reading column, wide blocks (diagram, matrix) scroll inside their own frames */
:root {{
	--bg: #fbfbfc; --panel: #ffffff; --line: #e4e6ea; --ink: #16181d; --muted: #5d6470; --faint: #8a909b;
	--accent: #2f6fde; --accent-soft: #e8f0fd; --warn: #a15c07; --warn-soft: #fdf3e2;
	--sans: "Geist", ui-sans-serif, system-ui, -apple-system, sans-serif;
	--mono: "Geist Mono", ui-monospace, "SF Mono", Menlo, monospace;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
	--bg: #121418; --panel: #191c21; --line: #2b2f37; --ink: #eceef2; --muted: #a2a8b3; --faint: #737a86;
	--accent: #7aa7f5; --accent-soft: #1d2a40; --warn: #f0b45c; --warn-soft: #33270f; color-scheme: dark;
}} }}
:root[data-theme="dark"] {{
	--bg: #121418; --panel: #191c21; --line: #2b2f37; --ink: #eceef2; --muted: #a2a8b3; --faint: #737a86;
	--accent: #7aa7f5; --accent-soft: #1d2a40; --warn: #f0b45c; --warn-soft: #33270f; color-scheme: dark;
}}
body {{ background: var(--bg); color: var(--ink); font: 15px/1.6 var(--sans); }}
main {{ max-width: 1120px; margin: 0 auto; padding-block: 40px 64px; padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); display: flex; flex-direction: column; gap: 40px; }}
header {{ display: flex; flex-direction: column; gap: 8px; }}
.eyebrow {{ font: 500 12px/1 var(--mono); letter-spacing: .06em; text-transform: uppercase; color: var(--faint); }}
h1 {{ font-size: 30px; line-height: 1.2; font-weight: 600; margin: 0; text-wrap: balance; }}
h2 {{ font-size: 17px; font-weight: 600; margin: 0 0 12px; text-wrap: balance; }}
h3 {{ font-size: 15px; font-weight: 600; margin: 0; }}
p {{ margin: 0; max-width: 68ch; }}
.muted {{ color: var(--muted); }}
code, .mono {{ font-family: var(--mono); font-size: 13px; }}
.frame {{ border: 1px solid var(--line); border-radius: 10px; background: var(--panel); overflow-x: auto; }}
.chip {{ display: inline-block; font: 500 12px/20px var(--sans); padding: 0 8px; border-radius: 999px; background: var(--accent-soft); color: var(--accent); white-space: nowrap; }}
a {{ color: var(--accent); }}
:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
</style>
"""


def load_board(path):
	file = os.path.join(path, "board.json")
	if not os.path.exists(file):
		sys.exit(f"no board at {file}")
	return json.load(open(file))


# Claude Artifacts render mermaid with their own setup, which sized boxes in one font and drew labels in another, so
# long labels were cut off. Pin one system font (no web font to wait for) for both, and let a label spill rather than clip.
MERMAID_FONT = '%%{init: {"themeVariables": {"fontFamily": "-apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"}}}%%\n'

# A node named like a mermaid keyword ("graph", "end") breaks the whole diagram, so it gets a prefix. Labels and the
# lines that start with a keyword (subgraph, end, style, class...) are left as written.
RESERVED = r"\b(graph|flowchart|subgraph|end|style|classDef|class|click|linkStyle|default|direction)\b"
LABEL = r"(\[[^\]]*\]|\([^)]*\)|\{[^}]*\}|\|[^|]*\||\"[^\"]*\")"


def safe_ids(diagram):
	lines = diagram.split("\n")
	out = lines[:1]
	for line in lines[1:]:
		if re.match(r"\s*(%%|subgraph\b|end\s*$|(classDef|linkStyle|direction)\s)", line):
			out.append(line)
			continue
		m = re.match(r"(\s*(?:style|class|click)\s+)(.*)", line)  # these name nodes after the keyword
		if m:
			out.append(m.group(1) + re.sub(RESERVED, r"n_\1", m.group(2)))
			continue
		parts = re.split(LABEL, line)  # odd parts are labels
		out.append("".join(p if i % 2 else re.sub(RESERVED, r"n_\1", p) for i, p in enumerate(parts)))
	return "\n".join(out)


def architecture(board_dir):
	data = load_board(board_dir)
	src = os.path.join(board_dir, "architecture.json")
	if not os.path.exists(src):
		sys.exit(f"no {src}: the architect agent writes it")
	a = json.load(open(src))
	feature = data.get("feature") or "Feature"
	comps = "".join(
		f"<tr><td><b>{escape(c.get('name', ''))}</b></td><td><span class='chip'>{escape(c.get('kind', 'other'))}</span></td>"
		f"<td>{escape(c.get('does', ''))}</td><td class='mono'>{'<br>'.join(escape(f) for f in c.get('files', []))}</td></tr>"
		for c in a.get("components", [])
	)
	flow = "".join(f"<li>{escape(s)}</li>" for s in a.get("flow", []))
	decisions = "".join(f"<div class='decision'><h3>{escape(d.get('decision', ''))}</h3><p class='muted'>{escape(d.get('why', ''))}</p></div>" for d in a.get("decisions", []))
	risks = "".join(f"<li>{escape(r)}</li>" for r in a.get("risks", []))
	html = HEAD.format(title=escape(f"{feature} Architecture")) + """<style>
table { border-collapse: collapse; width: 100%; min-width: 640px; }
th, td { text-align: left; vertical-align: top; padding: 10px 14px; border-bottom: 1px solid var(--line); }
th { font: 500 12px/1.4 var(--sans); color: var(--faint); letter-spacing: .04em; text-transform: uppercase; }
tr:last-child td { border-bottom: 0; }
.mermaid { margin: 0; padding: 20px; min-width: 560px; background: var(--panel); }
.mermaid svg, .mermaid svg * { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif !important; }
.mermaid foreignObject { overflow: visible; }
ol, ul { margin: 0; padding-left: 22px; display: flex; flex-direction: column; gap: 6px; max-width: 72ch; }
.decisions { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr)); gap: 12px; }
.decision { border-top: 2px solid var(--accent); padding-top: 10px; display: flex; flex-direction: column; gap: 4px; min-width: 0; }
</style>
<main>
	<header>
		<span class="eyebrow">Architecture · """ + escape(datetime.now().strftime("%d %b %Y")) + """</span>
		<h1>""" + escape(feature) + """</h1>
		<p class="muted">""" + escape(a.get("summary", "")) + """</p>
	</header>
	""" + (f"""<section><h2>How it fits together</h2><div class="frame"><pre class="mermaid">{escape(MERMAID_FONT + safe_ids(a['diagram']))}</pre></div></section>""" if a.get("diagram") else "") + """
	""" + (f"""<section><h2>What happens, step by step</h2><div class="frame"><pre class="mermaid">{escape(MERMAID_FONT + safe_ids(a['story_diagram']))}</pre></div></section>""" if a.get("story_diagram") else "") + """
	""" + (f"""<section><h2>Components</h2><div class="frame"><table><thead><tr><th>Component</th><th>Kind</th><th>What it does</th><th>Files</th></tr></thead><tbody>{comps}</tbody></table></div></section>""" if comps else "") + """
	""" + (f"""<section><h2>Request flow</h2><ol>{flow}</ol></section>""" if flow else "") + """
	""" + (f"""<section><h2>Decisions</h2><div class="decisions">{decisions}</div></section>""" if decisions else "") + """
	""" + (f"""<section><h2>Risks and follow-ups</h2><ul>{risks}</ul></section>""" if risks else "") + """
</main>
<script>
// Claude Artifacts render mermaid themselves; the local copy served by board.py loads it
if (["127.0.0.1", "localhost"].includes(location.hostname)) {
	const s = Object.assign(document.createElement("script"), { src: "https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js" });
	s.onload = () => {
		mermaid.initialize({ startOnLoad: false, theme: matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "default" });
		mermaid.run();
	};
	document.head.append(s);
}
</script>
"""
	out = os.path.join(board_dir, "architecture.html")
	open(out, "w").write(html)
	print(out)


def parse_caption(caption):
	parts = [p.strip() for p in caption.split("/")]
	if len(parts) != 4 or not all(parts):
		return None
	screen, state, viewport, theme = parts
	return screen, state.lower(), viewport.lower(), theme.lower()


def order(values, preferred):
	return sorted(values, key=lambda v: (preferred.index(v) if v in preferred else len(preferred), v))


def matrix(board_dir, cards=None):
	data = load_board(board_dir)
	feature = data.get("feature") or "Feature"
	screens, other = {}, []
	for card in data["cards"]:
		if cards and card["id"] not in cards:
			continue
		for s in card.get("shots", []):
			key = parse_caption(s.get("caption", ""))
			if key:
				screens.setdefault(key[0], {})[key[1:]] = (s["file"], card["id"])  # a re-shot of the same combination wins
			else:
				other.append((card, s))
	if not screens:
		sys.exit("no shots captioned 'screen / state / viewport / theme'; the UI agents attach them with board.py shot --caption")

	combos = [(v, t) for v in order({k[1] for sc in screens.values() for k in sc}, VIEWPORTS) for t in order({k[2] for sc in screens.values() for k in sc}, THEMES)]
	widths = " ".join("200px" if v == "phone" else "380px" for v, _ in combos)  # phone shots are tall and narrow
	sections, total, missing = [], 0, 0
	for name, shots in screens.items():
		states = order({k[0] for k in shots}, STATES)
		head = "".join(f"<div class='colhead' data-v='{escape(v)}' data-t='{escape(t)}'>{escape(v)} · {escape(t)}</div>" for v, t in combos)
		rows = []
		for st in states:
			cells = []
			for v, t in combos:
				file, card_id = shots.get((st, v, t), (None, None))
				attrs = f"data-v='{escape(v)}' data-t='{escape(t)}'"
				if file:
					total += 1
					label = f"{name} / {st} / {v} / {t}"
					cells.append(f"<button class='cell' {attrs} data-src='{escape(file)}' data-card='{escape(card_id)}' data-label='{escape(label)}'><img src='{escape(file)}' alt='{escape(label)}' loading='lazy'></button>")
				else:
					missing += 1
					cells.append(f"<div class='cell empty' {attrs}>Not captured</div>")
			rows.append(f"<div class='row'><div class='rowhead'>{escape(st)}</div>{''.join(cells)}</div>")  # display: contents, so a row hides as one
		sections.append(
			f"<section data-screen='{escape(name)}'><h2>{escape(name)} <span class='muted count'>{len(states)} state{'s' if len(states) != 1 else ''}</span></h2>"
			f"<div class='frame'><div class='grid' style='grid-template-columns: 96px {widths}'><div></div>{head}{''.join(rows)}</div></div></section>"
		)
	if other:
		sections.append(
			"<section data-screen='Other screenshots'><h2>Other screenshots</h2><div class='others'>"
			+ "".join(f"<button class='cell' data-src='{escape(s['file'])}' data-card='{escape(c['id'])}' data-label='{escape(c['title'])}'><img src='{escape(s['file'])}' alt='{escape(s.get('caption') or c['title'])}' loading='lazy'><span class='muted'>{escape(c['title'])} · {escape(s.get('caption', ''))}</span></button>" for c, s in other)
			+ "</div></section>"
		)

	filters = "".join(
		f"<div class='filter' role='group' aria-label='{label}'>" + "".join(
			f"<button type='button' class='opt' data-axis='{axis}' data-val='{escape(v)}' aria-pressed='{'true' if v == 'all' else 'false'}'>{escape(v.title())}</button>" for v in ["all", *vals]
		) + "</div>"
		for label, axis, vals in (("Viewport", "v", order({v for v, _ in combos}, VIEWPORTS)), ("Theme", "t", order({t for _, t in combos}, THEMES)))
	)
	# Multi-select filters: by PR (its cards' shots) and by screen (a section). Within one, any; across them, both.
	shot_cards = {c for sc in screens.values() for _, c in sc.values()} | {c["id"] for c, _ in other}
	prs = [p for p in data.get("prs", []) if shot_cards & set(p.get("cards", []))]
	pr_opts = [(p["key"], f"#{p['number']} {p['title']}" if p.get("number") else p["title"], ",".join(p.get("cards", []))) for p in prs]
	screen_opts = [(n, n, "") for n in [*screens, *(["Other screenshots"] if other else [])]]
	filters += "".join(
		f"<details class='ms' data-axis='{axis}'><summary><span class='muted'>{label}:</span> <span class='ms-val'>All</span></summary><div class='menu' role='group' aria-label='{label}'>"
		+ "".join(f"<label><input type='checkbox' value='{escape(v)}' data-cards='{escape(cs)}'><span>{escape(t)}</span></label>" for v, t, cs in opts)
		+ "<button type='button' class='opt ms-clear'>Clear</button></div></details>"
		for label, axis, opts in (("Pull requests", "p", pr_opts), ("Screens", "s", screen_opts))
		if len(opts) > 1
	)
	gap = f" · <span class='warn'>{missing} not captured</span>" if missing else ""
	html = HEAD.format(title=escape(f"{feature} UI Matrix")) + """<style>
.toolbar { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }
.filter { display: inline-flex; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; background: var(--panel); }
.opt { font: 500 13px/1 var(--sans); padding: 8px 12px; border: 0; background: none; color: var(--muted); cursor: pointer; }
.opt[aria-pressed="true"] { background: var(--accent-soft); color: var(--accent); }
.grid { display: grid; gap: 12px; padding: 16px; min-width: max-content; align-items: start; }
.colhead { font: 500 12px/1 var(--mono); color: var(--faint); text-transform: uppercase; letter-spacing: .05em; }
.rowhead { font-weight: 500; text-transform: capitalize; padding-top: 6px; }
.cell { display: flex; flex-direction: column; gap: 6px; padding: 0; border: 0; background: none; cursor: zoom-in; text-align: left; color: inherit; font: inherit; min-width: 0; }
.cell img { width: 100%; max-height: 420px; object-fit: contain; object-position: top; border: 1px solid var(--line); border-radius: 8px; background: var(--bg); }
.cell.empty { cursor: default; min-height: 120px; align-items: center; justify-content: center; border: 1px dashed var(--line); border-radius: 8px; color: var(--faint); font-size: 13px; }
.count { font-weight: 400; font-size: 14px; }
.warn { color: var(--warn); }
.others { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 240px), 1fr)); gap: 16px; }
.hide-v, .hide-t, .row.hide-row, .others .off-p { display: none !important; }
.row { display: contents; }
.grid .off-p { visibility: hidden; }
.ms { position: relative; }
.ms summary { list-style: none; font: 500 13px/1 var(--sans); padding: 8px 12px; border: 1px solid var(--line); border-radius: 8px; background: var(--panel); cursor: pointer; white-space: nowrap; }
.ms summary::-webkit-details-marker { display: none; }
.ms summary::after { content: "▾"; margin-left: 6px; color: var(--faint); }
.ms .menu { position: absolute; z-index: 10; top: calc(100% + 4px); left: 0; display: flex; flex-direction: column; gap: 2px; min-width: 240px; max-width: min(380px, calc(100vw - 32px)); max-height: 360px; overflow-y: auto; padding: 6px; border: 1px solid var(--line); border-radius: 10px; background: var(--panel); box-shadow: 0 8px 24px rgb(0 0 0 / .12); }
.ms label { display: flex; align-items: flex-start; gap: 8px; padding: 6px 8px; border-radius: 6px; font-size: 13px; line-height: 1.4; cursor: pointer; }
.ms label:hover { background: var(--accent-soft); }
.ms input { margin: 2px 0 0; accent-color: var(--accent); flex: none; }
.ms-clear { align-self: flex-start; margin-top: 4px; border-radius: 6px; }
/* the viewer: full screen and always dark, like Slack's. Details on top, arrows at the sides, zoom at the bottom */
dialog { position: fixed; inset: 0; width: 100%; height: 100%; max-width: none; max-height: none; margin: 0; padding: 0; border: 0; background: rgb(8 9 11 / .96); backdrop-filter: blur(4px); color: #eceef2; color-scheme: dark; }
dialog[open] { display: flex; flex-direction: column; }
dialog::backdrop { background: transparent; }
.vbar { display: flex; align-items: center; gap: 12px; padding: 12px max(16px, env(safe-area-inset-right, 0px)) 12px max(16px, env(safe-area-inset-left, 0px)); }
.vbar .title { flex: 1; min-width: 0; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.vbar .pos { font: 500 13px/1 var(--mono); color: #a2a8b3; padding: 6px 10px; border-radius: 999px; background: rgb(255 255 255 / .08); }
.vbtn { font: 500 13px/1 var(--sans); padding: 8px 12px; border: 0; border-radius: 8px; background: rgb(255 255 255 / .08); color: #eceef2; cursor: pointer; text-decoration: none; }
.vbtn:hover { background: rgb(255 255 255 / .16); }
.vbtn:disabled { opacity: .4; cursor: default; }
.stage { position: relative; flex: 1; min-height: 0; display: flex; overflow: auto; }
.shot { position: relative; margin: auto; flex: none; border: 16px solid transparent; }
.shot img { display: block; max-width: none; user-select: none; }
.commenting .shot img { cursor: crosshair; }
.ring { position: absolute; width: 32px; height: 32px; transform: translate(-50%, -50%); border: 3px solid #e5383b; border-radius: 999px; box-shadow: 0 0 0 2px rgb(255 255 255 / .9); pointer-events: none; }
[hidden] { display: none !important; }
.note { align-self: center; width: min(560px, calc(100% - 32px)); display: flex; flex-direction: column; gap: 8px; margin-top: 8px; padding: 12px; border-radius: 10px; background: #191c21; }
.note textarea { font: 14px/1.5 var(--sans); padding: 8px 10px; border: 1px solid #2b2f37; border-radius: 8px; background: #121418; color: #eceef2; resize: vertical; }
.note .row { display: flex; align-items: center; gap: 8px; }
.note .row span { flex: 1; font-size: 13px; color: #a2a8b3; }
.vbtn.solid { background: #eceef2; color: #121418; }
.vbtn.solid:hover:not(:disabled) { background: #fff; }
.hint { align-self: center; margin-top: 8px; font-size: 13px; color: #a2a8b3; text-align: center; padding-inline: 16px; }
.arrow { position: fixed; top: 50%; transform: translateY(-50%); width: 44px; height: 44px; border-radius: 999px; font-size: 20px; padding: 0; }
.arrow.prev { left: max(16px, env(safe-area-inset-left, 0px)); }
.arrow.next { right: max(16px, env(safe-area-inset-right, 0px)); }
.zoombar { align-self: center; display: flex; align-items: center; gap: 4px; margin: 8px 0 max(16px, env(safe-area-inset-bottom, 0px)); padding: 4px; border-radius: 10px; background: rgb(255 255 255 / .08); }
.zoombar .vbtn { background: none; min-width: 36px; }
.zoombar .vbtn:hover:not(:disabled) { background: rgb(255 255 255 / .12); }
#zoom-pct { min-width: 60px; font-variant-numeric: tabular-nums; }
</style>
<main>
	<header>
		<span class="eyebrow">UI matrix · """ + escape(datetime.now().strftime("%d %b %Y")) + """</span>
		<h1>""" + escape(feature) + """</h1>
		<p class="muted">""" + f"{len(screens)} screens · {total} screenshots{gap}" + """. Every screen in every state, at each viewport and theme the agents captured.</p>
	</header>
	<div class="toolbar">""" + filters + """</div>
	""" + "".join(sections) + """
</main>
<dialog id="zoom" aria-label="Screenshot viewer">
	<div class="vbar"><span id="zoom-label" class="title"></span><span id="zoom-pos" class="pos"></span><a id="zoom-orig" class="vbtn" target="_blank" rel="noopener">Open original</a><button id="zoom-close" class="vbtn" aria-label="Close" title="Close (Esc)">✕</button></div>
	<div class="stage" id="stage"><div class="shot" id="shot"><img id="zoom-img" alt="" draggable="false"><span class="ring" id="ring" hidden></span></div></div>
	<p class="hint" id="hint" hidden>Click the spot that looks wrong to comment on it. It goes to the card and moves it to Feedback.</p>
	<form class="note" id="note" hidden>
		<textarea id="note-text" rows="2" placeholder="What's wrong at this spot?" aria-label="Comment on this spot"></textarea>
		<div class="row"><span id="note-status" role="status"></span><button type="button" class="vbtn" id="note-cancel">Cancel</button><button type="submit" class="vbtn solid" id="note-send" disabled>Comment</button></div>
	</form>
	<button class="vbtn arrow prev" id="prev" aria-label="Previous" title="Previous (←)">‹</button>
	<button class="vbtn arrow next" id="next" aria-label="Next" title="Next (→)">›</button>
	<div class="zoombar"><button class="vbtn" id="zout" aria-label="Zoom out" title="Zoom out (−)">−</button><button class="vbtn" id="zoom-pct" title="Fit to screen (0)">100%</button><button class="vbtn" id="zin" aria-label="Zoom in" title="Zoom in (+)">+</button></div>
</dialog>
<script>
const pick = { v: "all", t: "all" };
document.querySelectorAll(".opt").forEach((b) => b.addEventListener("click", () => {
	const axis = b.dataset.axis;
	pick[axis] = b.dataset.val;
	document.querySelectorAll(`.opt[data-axis="${axis}"]`).forEach((o) => o.setAttribute("aria-pressed", String(o === b)));
	document.querySelectorAll(`[data-${axis}]`).forEach((el) => el.classList.toggle(`hide-${axis}`, pick[axis] !== "all" && el.dataset[axis] !== pick[axis]));
}));
// Multi-selects: a PR keeps its cards' shots (the rest blank out, so the grid keeps its columns), a screen keeps its section
const checked = (axis) => [...document.querySelectorAll(`.ms[data-axis="${axis}"] input:checked`)];
function applyPicks() {
	const prs = checked("p"), screens = new Set(checked("s").map((i) => i.value));
	const cards = new Set(prs.flatMap((i) => i.dataset.cards.split(",")));
	document.querySelectorAll("section[data-screen]").forEach((sec) => {
		sec.querySelectorAll("button.cell").forEach((c) => c.classList.toggle("off-p", prs.length > 0 && !cards.has(c.dataset.card)));
		sec.querySelectorAll(".row").forEach((r) => r.classList.toggle("hide-row", !r.querySelector("button.cell:not(.off-p)")));
		sec.hidden = (screens.size > 0 && !screens.has(sec.dataset.screen)) || !sec.querySelector("button.cell:not(.off-p)");
	});
	document.querySelectorAll(".ms").forEach((ms) => {
		const on = checked(ms.dataset.axis);
		ms.querySelector(".ms-val").textContent = !on.length ? "All" : on.length === 1 ? on[0].nextElementSibling.textContent : `${on.length} selected`;
	});
}
document.querySelectorAll(".ms input").forEach((i) => i.addEventListener("change", applyPicks));
document.querySelectorAll(".ms-clear").forEach((b) => b.addEventListener("click", () => {
	b.closest(".ms").querySelectorAll("input").forEach((i) => (i.checked = false));
	applyPicks();
}));
document.addEventListener("click", (e) => document.querySelectorAll(".ms[open]").forEach((ms) => !ms.contains(e.target) && (ms.open = false)));
// Viewer: steps through the screenshots the filters leave visible. ← → or swipe to move, + − 0 to zoom, Esc closes
const $ = (id) => document.getElementById(id);
const zoom = $("zoom"), img = $("zoom-img"), stage = $("stage");
const ZOOMS = [0.5, 0.75, 1, 1.5, 2, 3, 4];
let list = [], at = 0, z = 1, opener = null, swipeFrom = null;
function size() {
	if (!img.naturalWidth) return;
	// 100% fits the screen; past it the stage scrolls
	const fit = Math.min(1, (stage.clientWidth - (list.length > 1 ? 160 : 32)) / img.naturalWidth, (stage.clientHeight - 32) / img.naturalHeight);
	img.style.width = Math.round(img.naturalWidth * fit * z) + "px";
	$("zoom-pct").textContent = Math.round(z * 100) + "%";
	$("zout").disabled = z <= ZOOMS[0];
	$("zin").disabled = z >= ZOOMS.at(-1);
}
function show(i) {
	at = (i + list.length) % list.length;
	const c = list[at];
	z = 1;
	img.style.width = "";
	draft(null);
	img.src = c.dataset.src;
	img.alt = $("zoom-label").textContent = c.dataset.label;
	$("zoom-orig").href = c.dataset.src;
	$("zoom-pos").textContent = `${at + 1} / ${list.length}`;
	$("zoom-pos").hidden = $("prev").hidden = $("next").hidden = list.length < 2;
}
const step = (d) => list.length > 1 && show(at + d);
const zoomBy = (d) => { z = ZOOMS[Math.min(ZOOMS.length - 1, Math.max(0, ZOOMS.indexOf(z) + d))]; size(); };
img.addEventListener("load", size);
addEventListener("resize", () => zoom.open && size());
document.querySelectorAll("button.cell").forEach((c) => c.addEventListener("click", () => {
	list = [...document.querySelectorAll("button.cell")].filter((b) => b.offsetParent && !b.classList.contains("off-p"));
	opener = c;
	show(list.indexOf(c));
	zoom.showModal();
	$("zoom-close").focus();
}));
zoom.addEventListener("close", () => opener?.focus({ preventScroll: true }));
$("zoom-close").onclick = () => zoom.close();
$("prev").onclick = () => step(-1);
$("next").onclick = () => step(1);
$("zin").onclick = () => zoomBy(1);
$("zout").onclick = () => zoomBy(-1);
$("zoom-pct").onclick = () => { z = 1; size(); };
stage.addEventListener("click", (e) => e.target === stage && zoom.close());
zoom.addEventListener("keydown", (e) => {
	const act = { ArrowLeft: () => step(-1), ArrowRight: () => step(1), "+": () => zoomBy(1), "=": () => zoomBy(1), "-": () => zoomBy(-1), 0: () => { z = 1; size(); } }[e.key];
	if (act) { e.preventDefault(); act(); }
});
// On the board (/f/<fid>/ui-matrix.html) a click on the shot pins a comment to its card, which moves to Feedback
const [, under, board, page] = location.pathname.split("/");
const fid = under === "f" && page === "ui-matrix.html" ? board : null;
let spot = null;
$("hint").hidden = !fid;
if (fid) zoom.classList.add("commenting");
function draft(at) {
	spot = at;
	$("ring").hidden = $("note").hidden = !at;
	$("hint").hidden = !fid || !!at;
	if (!at) return;
	Object.assign($("ring").style, { left: at.x * 100 + "%", top: at.y * 100 + "%" });
	$("note-status").textContent = "";
	$("note-text").focus();
}
img.addEventListener("click", (e) => {
	if (!fid) return;
	const r = img.getBoundingClientRect();
	draft({ x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) });
});
$("note-text").addEventListener("input", () => ($("note-send").disabled = !$("note-text").value.trim()));
$("note-text").addEventListener("keydown", (e) => {
	if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); draft(null); }
	if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) $("note").requestSubmit();
	e.stopPropagation();  // typing ← → or + - must not move or zoom the viewer
});
$("note-cancel").onclick = () => draft(null);
$("note").addEventListener("submit", async (e) => {
	e.preventDefault();
	const c = list[at], text = $("note-text").value.trim();
	if (!spot || !text) return;
	$("note-send").disabled = true;
	$("note-status").textContent = "Sharing feedback…";
	try {
		const res = await fetch(`/api/f/${fid}/comment`, {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify({ id: c.dataset.card, text: `${c.dataset.label}: ${text}`, images: [circled(spot)], pin: { file: c.dataset.src, ...spot }, column: "Feedback" }),
		});
		if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || res.statusText);
		$("note-text").value = "";
		draft(null);
		$("hint").textContent = `Sent to ${c.dataset.card}, now in Feedback. Click another spot to add more.`;
	} catch (err) {
		$("note-status").textContent = `Not sent: ${err.message}`;
		$("note-send").disabled = false;
	}
});
/** The screenshot with the spot circled, so agents see exactly what was pointed at. */
function circled({ x, y }) {
	const canvas = Object.assign(document.createElement("canvas"), { width: img.naturalWidth, height: img.naturalHeight });
	const ctx = canvas.getContext("2d");
	ctx.drawImage(img, 0, 0);
	const r = Math.max(18, Math.min(canvas.width, canvas.height) * 0.03);
	ctx.lineWidth = r / 4;
	for (const [color, radius] of [["rgba(255,255,255,0.9)", r + ctx.lineWidth], ["#e5383b", r]]) {
		ctx.strokeStyle = color;
		ctx.beginPath();
		ctx.arc(x * canvas.width, y * canvas.height, radius, 0, Math.PI * 2);
		ctx.stroke();
	}
	const png = canvas.toDataURL("image/png");
	return png.length < 10_000_000 ? png : canvas.toDataURL("image/jpeg", 0.85);
}
stage.addEventListener("touchstart", (e) => (swipeFrom = e.touches[0].clientX), { passive: true });
stage.addEventListener("touchend", (e) => {
	const dx = e.changedTouches[0].clientX - swipeFrom;
	if (z === 1 && Math.abs(dx) > 50) step(dx < 0 ? 1 : -1);
});
</script>
"""
	out = os.path.join(board_dir, "ui-matrix.html")
	open(out, "w").write(html)
	files = {s: os.path.join(os.path.abspath(board_dir), s) for sc in screens.values() for s, _ in sc.values()}
	files.update({s["file"]: os.path.join(os.path.abspath(board_dir), s["file"]) for _, s in other})
	print(json.dumps({"page": os.path.abspath(out), "files": files}, indent=1))


def _check():
	d = "flowchart LR\n  graph[Graph store] --> api[end of graph]\n  subgraph Backend\n  end --> x\n  end\n  style graph fill:#fff"
	got = safe_ids(d).split("\n")
	assert got[1] == "  n_graph[Graph store] --> api[end of graph]", got[1]
	assert got[2] == "  subgraph Backend" and got[4] == "  end", got
	assert got[3] == "  n_end --> x", got[3]
	assert got[5] == "  style n_graph fill:#fff", got[5]


if __name__ == "__main__":
	p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	p.add_argument("kind", choices=["architecture", "matrix"])
	p.add_argument("--board", required=True)
	p.add_argument("--cards", help="matrix only: comma-separated card ids, e.g. one PR's cards")
	a = p.parse_args()
	if a.kind == "architecture":
		architecture(a.board)
	else:
		matrix(a.board, a.cards.split(",") if a.cards else None)
