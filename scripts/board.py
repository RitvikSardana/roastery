#!/usr/bin/env python3
"""Factory Kanban boards plus a hub over all of them. Stdlib only.

Every board is a directory with board.json. `init` registers it in the hub (~/.roastery/hub.json,
or $FACTORY_HUB), and one `serve` shows every feature at / and each board at /f/<fid>/.

Orchestrator:
  board.py init     --board <project>/.factory/<feature> --feature "Notifications" [--project <repo path>]
  board.py card     --board B --id bell --title "Bell + unread badge" [--spec "..." | --spec-file ctx.md] [--column Backlog] [--level light|full]
  board.py status   --board B --state running|paused|done|failed --text "Review round 1"
  board.py serve    [--port 8766]                       # every board on this machine (scans ~ on start; FACTORY_SCAN=dir to narrow)
  board.py watch    (--board B | --all) [--interval 3]   # blocks until the user comments or marks a feature ready; prints JSON
  board.py watch    --board B --pr KEY                    # the session of one PR's chat: only that chat's messages (and its "mark ready")
  board.py ask      --board B [--text Q --context MD --option A --option B --recommend "B, because..." --card ID] [--plan] [--conflict] [--no-wait] [--default-after SECS]
                    # asks on the board page (--card: in that card's thread), blocks until answered; no --text: waits for every
                    # open question, then prints the interview. --no-wait posts and returns; --default-after takes the recommendation
  board.py discuss  --board B --qid q4 --text "..." [--option A --option B --recommend R --context MD]   # reply in a question's thread; options etc. update it
  board.py plan     --board B --file final-plan.md          # the final plan, shown on the board (Plan button)
  board.py link     --board B --label "Architecture" --url https://claude.ai/...   # shown as a button on the board
  board.py pr       --board B --key pr1 [--title T --repo helpdesk --on pr0 --branch B --base develop --cards a,b] [--state S] [--url U --number N] [--text "note"]
                    [--pass waiting|fixed-and-pushed|satisfied|needs-you]
                    # the feature's planned PRs (new ones start "planned"); after "Mark as ready" update each one's state.
                    # --pass records one pr-loop pass (and sets the state); every change lands in the PR's log.
                    # --pass needs-you --text "what the user must do" stays on the board through later "waiting" passes;
                    # any other pass, or --state, clears it
  board.py pr       --board B --key pr1 --say "Done: retitled it"   # replies in that PR's chat, answering the user's open messages
  board.py chat     --board B --say "..." [--option "Go"]  # the orchestrator (the board's session) replies in the board's own chat
  board.py chat     --board B --pr KEY --order "..."      # the orchestrator passes work on to that PR's session (starts it when none runs)
  board.py hub      [--forget B] [--scan ~]              # list every feature on this machine; --scan registers old <repo>/.factory/* boards
  board.py rule     --add "text" [--scope helpdesk] | --list [--scope helpdesk,crm] | --remove r3 | --seed
                    # the user's standing rules (rules.json next to the hub file, the hub's Rules page). --list prints the
                    # ones for every app plus the named apps. --seed adds the starter rules once; the owner runs it, one time
  board.py note     --board B --kind decision|parked --text "..." [--ref pr2] | --list | --remove n3
                    # what the user decided, and what they parked for later, on this feature (the board's Decisions button)
  board.py components --bench <bench> --app helpdesk [--out FILE]   # writes <bench>/.factory/components/<app>.md: the app's own
                    # Vue components with their props; a refresh keeps the "For" column
Agents (each agent: `start` when it begins, exactly ONE `tag` when it ends):
  board.py start    --board B --id bell --agent build:bell
  board.py tag      --board B --id bell --agent build:bell --tag "built, 6 tests green" [--column Review]
  board.py shot     --board B --id bell --agent build:bell --file /abs/shot.png [--caption "desktop"]
  board.py comments --board B --id bell [--open]
  board.py reply    --board B --id bell --agent fix:bell --to c3 --text "Fixed: ..." [--resolve]
Anyone:
  board.py move     --board B --id bell --column Done
  board.py comment  --board B --id bell --text "..." [--by orchestrator] [--relayed] [--column Feedback]   # --relayed: the user's words, from the terminal
  board.py show     --board B
"""

import argparse
import base64
import fcntl
import concurrent.futures
import glob
import gzip
import json
import mimetypes
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

COLUMNS = ["Backlog", "Building", "Review", "Feedback", "Fixing", "Testing", "Done", "Blocked"]
STATES = ["planning", "running", "paused", "done", "failed"]
# A feature ships as one or more PRs, planned on the board. "Mark as ready" turns planned ones into requested, each
# ready for review or a draft; the orchestrator opens them and runs the PR loop (CI, plus Greptile or Guard) over the ready ones. A draft's
# pill has a check that asks the orchestrator to mark it ready and loop it too.
PR_STATES = ["planned", "requested", "opening", "draft", "open", "looping", "satisfied", "needs-you", "merged", "closed", "failed"]
FINAL_PR_STATES = ("merged", "closed")
# One pr-loop pass outcome per PR, as its report line says; the board draws them as the loop's timeline
PASSES = {"waiting": "looping", "fixed-and-pushed": "looping", "satisfied": "satisfied", "needs-you": "needs-you"}
HERE = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.realpath(os.path.join(HERE, "..", "ui", "dist"))  # the frappe-ui app; rebuild with `yarn build` in ui/
HUB = os.environ.get("FACTORY_HUB") or os.path.expanduser("~/.roastery/hub.json")
SHOT_TYPES = (".png", ".jpg", ".jpeg", ".webp", ".gif")


@contextmanager
def locked_json(file, default, write=True):
	"""Lock a JSON file for a whole read-modify-write: many agents and the page write at once."""
	os.makedirs(os.path.dirname(file), exist_ok=True)
	with open(file + ".lock", "w") as lock:
		fcntl.flock(lock, fcntl.LOCK_EX)
		data = default() if not os.path.exists(file) else json.load(open(file))
		yield data
		if write:
			tmp = file + ".tmp"
			with open(tmp, "w") as f:
				json.dump(data, f, indent=1)
			os.replace(tmp, file)  # readers never see a half-written file


@contextmanager
def board(path, create=False, write=True):
	file = os.path.join(os.path.abspath(path), "board.json")
	if not create and not os.path.exists(file):
		raise LookupError(f"no board at {file}: run init first")
	with locked_json(file, lambda: {"feature": "", "cards": []}, write) as data:
		data["columns"] = COLUMNS  # boards made before a column was added pick it up
		yield data


def find(data, card_id):
	for c in data["cards"]:
		if c["id"] == card_id:
			for k in ("tags", "comments", "shots", "working"):
				c.setdefault(k, [])
			return c
	raise LookupError(f"no card {card_id!r}; cards: {', '.join(c['id'] for c in data['cards'])}")


def column(name):
	match = next((c for c in COLUMNS if c.lower() == (name or "").lower()), None)
	if not match:
		raise LookupError(f"unknown column {name!r}; use one of {', '.join(COLUMNS)}")
	return match


def now():
	"""With its UTC offset: the browser reading it may be in another timezone than the hub."""
	return datetime.now().astimezone().isoformat(timespec="seconds")


def parse(iso):
	"""A board timestamp as an aware datetime; older boards wrote the hub's local time without an offset."""
	return datetime.fromisoformat(iso).astimezone()


def touch(data, card=None):
	data["updated"] = now()
	if card is not None:
		card["updated"] = data["updated"]


def slug(text):
	return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "feature"


IMAGE_MAGIC = {"png": b"\x89PNG", "jpeg": b"\xff\xd8\xff", "gif": b"GIF8", "webp": b"RIFF"}


def decode_images(urls):
	"""data:image/...;base64 URLs from the page -> [(ext, bytes)]; anything that isn't a real image is refused."""
	out = []
	for url in (urls or [])[:6]:
		m = re.fullmatch(r"data:image/(png|jpeg|gif|webp);base64,([A-Za-z0-9+/=]+)", url if isinstance(url, str) else "")
		raw = base64.b64decode(m.group(2)) if m else b""
		if not m or not raw.startswith(IMAGE_MAGIC[m.group(1)]) or len(raw) > 8_000_000:
			raise ValueError("attachments must be PNG, JPEG, GIF or WebP images under 8 MB")
		out.append(("jpg" if m.group(1) == "jpeg" else m.group(1), raw))
	return out


def pin_of(card, pin):
	"""A spot the user clicked on one of the card's screenshots, as 0..1 fractions of its width and height."""
	file, x, y = pin.get("file"), pin.get("x"), pin.get("y")
	if file not in {s["file"] for s in card["shots"]} or not all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in (x, y)):
		raise ValueError("pin must name one of this card's screenshots, with x and y between 0 and 1")
	return {"file": file, "x": round(x, 4), "y": round(y, 4)}


def save_images(root, prefix, images):
	"""Writes decoded attachments under the board as <prefix>-<n>.<ext>; returns their board-relative paths."""
	rels = []
	for n, (ext, raw) in enumerate(images, 1):
		rel = f"{prefix}-{n}.{ext}"
		os.makedirs(os.path.join(root, os.path.dirname(rel)), exist_ok=True)
		with open(os.path.join(root, rel), "wb") as f:
			f.write(raw)
		rels.append(rel)
	return rels


def add_comment(card, by, text, reply_to=None, images=(), root=None):
	text = (text or "").strip()
	if not text and not images:
		raise LookupError("comment text is empty")
	row = {"cid": f"c{len(card['comments']) + 1}", "by": by, "text": text[:5000], "at": now()}
	if images:
		row["images"] = save_images(root, f"shots/{card['id']}/comment-{row['cid']}", images)
	if reply_to:
		row["reply_to"] = reply_to
	else:
		row.update(open=True, dispatched=False)  # a top-level comment waits for an agent to resolve it
	card["comments"].append(row)
	return row


def open_comments(card):
	return [c for c in card.get("comments", []) if c.get("open")]


def chat_steps(file):
	"""A checklist for a chat message, from a JSON file: [{"text", "url", "expect"}, ...]."""
	try:
		rows = json.load(open(file))
	except (OSError, ValueError) as e:
		raise LookupError(f"--steps: can't read {file}: {e}")
	if not isinstance(rows, list) or not rows or len(rows) > 50 or not all(isinstance(r, dict) and str(r.get("text") or "").strip() for r in rows):
		raise LookupError('--steps: a JSON list of 1 to 50 steps, each {"text": ..., "url": ..., "expect": ...}')
	steps = []
	for n, r in enumerate(rows, 1):
		url = str(r.get("url") or "").strip()
		if url and not re.match(r"https?://", url):  # the board renders it as a link
			raise LookupError(f"--steps: step {n}'s url must start with http:// or https://")
		steps.append({"n": n, "text": str(r["text"]).strip()[:1000], "url": url, "expect": str(r.get("expect") or "").strip()[:1000], "done": False, "note": ""})
	return steps


def tick_step(chat, cid, n, done):
	"""The user ticked (or unticked) step n of the checklist in message cid."""
	msg = next((m for m in chat if m.get("cid") == cid and m.get("steps")), None)
	step = next((s for s in (msg or {}).get("steps", []) if s["n"] == n), None)
	if step is None:
		raise LookupError("no such step")
	step["done"] = bool(done)
	return msg


def steps_done(chat):
	"""Checklists the user finished that the watcher hasn't reported yet: it fires once for each, like `dispatched`."""
	return [m for m in chat if m.get("steps") and not m.get("steps_dispatched") and all(s.get("done") for s in m["steps"])]


def steps_state(chat, finished=()):
	"""What a chat event says about checklists: the ones just finished, else the newest one while it is unfinished."""
	lists = [m for m in chat if m.get("steps")]
	rows = list(finished) or [m for m in lists[-1:] if not m.get("steps_dispatched")]
	return [{"cid": m["cid"], "all_done": all(s.get("done") for s in m["steps"]), "steps": [{k: s[k] for k in ("n", "text", "done")} for s in m["steps"]]} for m in rows]


def recent_chat(chat, keep=40):
	"""What the board's poll carries of a chat: its last `keep` messages, plus older ones still open."""
	cut = len(chat) - keep
	return [m for i, m in enumerate(chat) if i >= cut or m.get("open")]


def answered(chat):
	"""Handed-over messages still open though the factory replied after them: a `--ready` reply with no `--say`."""
	return [m for i, m in enumerate(chat) if m.get("open") and m.get("dispatched") and any(x.get("by") == "factory" for x in chat[i + 1:])]


def earlier_chat(chat, before, limit=100):
	"""Up to `limit` messages just before message `before`, for the chat's "Show earlier messages"."""
	at = next((i for i, m in enumerate(chat) if m.get("cid") == before), len(chat))
	return chat[max(0, at - limit) : at]


def pr_repo(root, pr):
	"""The checkout a PR's branch lives in: <bench>/apps/<app> as the preview finds it, else the project itself.
	A worktree under <bench>/.wt shares that clone's branches, so the diff is the same from here."""
	project = project_of(root)
	app = os.path.basename(pr.get("repo") or "") or (re.search(r"github\.com/[^/]+/([^/]+)/pull", pr.get("url") or "") or [None, os.path.basename(project)])[1]
	bench = project
	while bench != "/":
		if os.path.exists(os.path.join(bench, "apps", app, ".git")):
			return os.path.join(bench, "apps", app)
		bench = os.path.dirname(bench)
	return project


CHANGED = {}  # (repo, branch, base) -> {"checked", "sha", "files"}


def changed_files(repo, branch, base, stacked=False, every=15):
	"""Files the branch changes against its base, or None when git can't say. The board polls every 2 seconds, so git
	runs at most once in `every` seconds and the diff only when the branch has moved; a failure keeps the last answer."""
	c = CHANGED.setdefault((repo, branch, base), {"checked": 0, "sha": "", "files": None})
	if time.time() - c["checked"] < every:
		return c["files"]
	c["checked"] = time.time()
	git = lambda *args: subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, timeout=3)
	try:
		sha = git("rev-parse", "-q", "--verify", f"refs/heads/{branch}").stdout.strip()
		if sha and sha != c["sha"]:
			# the remote's base is the fresh one; a stacked PR's base is the branch below it, freshest here
			refs = [f"upstream/{base}", f"origin/{base}", f"fork/{base}", base]
			for ref in reversed(refs) if stacked else refs:
				r = git("diff", "--name-only", "-z", f"{ref}...{sha}")
				if r.returncode == 0:
					c.update(sha=sha, files=sorted(f for f in r.stdout.split("\0") if f))
					break
	except (OSError, subprocess.TimeoutExpired):
		pass
	return c["files"]


def pr_files(root, pr):
	"""Planned against actual files of a PR with a branch, for the board; None when there is nothing to compare."""
	if not pr.get("branch"):
		return None
	# a merged branch no longer differs from its base, so a finished PR keeps the last answer
	key = (pr_repo(root, pr), pr["branch"], pr.get("base") or "develop")
	actual = CHANGED.get(key, {}).get("files") if pr.get("state") in FINAL_PR_STATES else changed_files(*key, stacked=bool(pr.get("on")))
	if actual is None:
		return None
	planned = pr.get("planned_files") or []
	return {"planned": planned, "actual": actual, "unplanned": [f for f in actual if f not in planned] if planned else [], "missing": [f for f in planned if f not in actual]}


def pr_view(root, pr):
	"""A PR as the board's poll sends it: the recent chat only, and its planned and actual files."""
	chat, files = pr.get("chat", []), pr_files(root, pr)
	return {**pr, **({"chat": recent_chat(chat), "chat_total": len(chat)} if chat else {}), **({"files": files} if files else {})}


# ---- hub -------------------------------------------------------------------------------------------------


def register(path, feature, project):
	path = os.path.abspath(path)
	with locked_json(HUB, lambda: {"features": []}) as hub:
		row = next((f for f in hub["features"] if f["board"] == path), None)
		if row is None:
			taken = {f["fid"] for f in hub["features"]}
			fid, n = slug(feature), 2
			while fid in taken:
				fid, n = f"{slug(feature)}-{n}", n + 1
			row = {"fid": fid, "board": path, "added": now()}
			hub["features"].append(row)
		row.update(feature=feature, project=os.path.abspath(project))
		return row["fid"]


def hub_rows():
	with locked_json(HUB, lambda: {"features": []}, write=False) as hub:
		return list(hub["features"])


# ---- rules, notes, component index ------------------------------------------------------------------------

RULES = os.path.join(os.path.dirname(HUB), "rules.json")  # the user's standing rules, edited on the hub's Rules page
NOTE_KINDS = ("decision", "parked")
SEED_RULES = [
	"A heading never ends with a question mark.",
	"A `feat:` PR to frappe/frappe needs a docs.frappe.io link in its description, or `no-docs` at the end of the description. Ask the user which.",
	"Title a PR `fix:` when it corrects existing behaviour and `feat:` only for a new capability.",
	"PR descriptions carry desktop screenshots only. No phone screenshots unless the user asks.",
	"A boolean setting is a toggle (Switch) at the top of its form, not a checkbox. Turning it off asks for confirmation when it stops something working.",
	"Info and warnings inside a form use the frappe-ui banner/alert, with rounded corners.",
]


def edit_rows(rows, prefix, action, id=None, **fields):
	"""Add, edit or remove one row of a list of rules or notes, in place. A field left None stays as it is."""
	fields = {k: v for k, v in fields.items() if v is not None}
	if "text" in fields:
		fields["text"] = str(fields["text"]).strip()[:2000]
		if not fields["text"]:
			raise LookupError("write the text")
	if action == "add":
		if "text" not in fields:
			raise LookupError("write the text")
		row = {"id": f"{prefix}{max([int(r['id'][len(prefix):]) for r in rows] or [0]) + 1}", **fields, "at": now()}
		rows.append(row)
		return row
	row = next((r for r in rows if r["id"] == id), None)
	if row is None:
		raise LookupError(f"no {id!r}; ids: {', '.join(r['id'] for r in rows) or 'none'}")
	if action == "remove":
		rows.remove(row)
	elif action == "edit":
		row.update(fields)
	else:
		raise LookupError(f"unknown action {action!r}; use add, edit or remove")
	return row


def rules_for(apps=None, off=True):
	"""Every rule, or the ones that apply to these apps: scope "all" plus each app's own. Without `off`, only the
	ones switched on: what a session follows."""
	with locked_json(RULES, list, write=False) as rows:
		return [r for r in rows if (apps is None or r["scope"] in ("all", *apps)) and (off or not r.get("off"))]


def change_rule(action, id=None, text=None, scope=None, by=None, off=None):
	if scope is not None:
		scope = str(scope).strip().lower() or "all"
		if not re.fullmatch(r"[a-z0-9_-]{1,60}", scope):
			raise LookupError("a scope is `all` or one app's name, like helpdesk")
	with locked_json(RULES, list) as rows:
		if action != "add":
			return edit_rows(rows, "r", action, id, text=text, scope=scope, off=off if off is None else bool(off))
		same = next((r for r in rows if r["text"] == str(text or "").strip()), None)  # saving a rule twice keeps one
		return same or edit_rows(rows, "r", "add", text=text, scope=scope or "all", by=by)


def change_note(data, action, id=None, kind=None, text=None, ref=None, by=None):
	if kind is not None and kind not in NOTE_KINDS:
		raise LookupError(f"unknown kind {kind!r}; use {' or '.join(NOTE_KINDS)}")
	if action == "add" and not kind:
		raise LookupError(f"pass --kind {'|'.join(NOTE_KINDS)}")
	row = edit_rows(data.setdefault("notes", []), "n", action, id, kind=kind, text=text, ref=ref or None, by=by if action == "add" else None)
	touch(data)
	return row


def vue_props(src, folder=None):
	"""A Vue file's prop names, by regex: defineProps({..}), ([..]), <{..}>, <Name> declared in the file or in the
	relative module it imports Name from, or props: {..}. Props a type inherits are not followed."""
	strip = lambda text: re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
	src = strip(src)
	named = re.search(r"defineProps\s*<\s*(\w+)", src)
	if named:
		decl = r"\b(?:interface|type)\s+%s\b[^{]*" % named.group(1)
		origin = re.search(r"import[^;]*\b%s\b[^;]*?from\s*['\"](\.[^'\"]+)" % named.group(1), src)
		file = next((f for f in ((os.path.join(folder, origin.group(1) + ext)) for ext in ("", ".ts", "/index.ts")) if os.path.isfile(f)), None) if origin and folder else None
		if not re.search(decl, src) and file:
			src = strip(open(file, errors="replace").read())
		m = re.search(decl, src)
	else:
		m = re.search(r"defineProps\s*[<(]\s*|\bprops:\s*", src)
	body = src[m.end():] if m else ""
	if body[:1] == "[":
		return re.findall(r"""['"](\w+)['"]""", body[: body.find("]")])
	if body[:1] != "{":
		return []
	flat, depth = "", 0  # the text at the first level only: nested types and defaults have keys of their own
	for ch in body:
		depth += ch in "{[("
		flat += ch if depth == 1 else ""
		depth -= ch in "}])"
		if depth == 0:
			break
	return re.findall(r"""(?:^|[{,;\n])\s*['"]?(\w+)['"]?\??\s*:""", flat)


def component_index(bench, app, out=None):
	"""Write the index of an app's own Vue components (path, what it is for, props), for agents to reuse them."""
	bench = os.path.abspath(os.path.expanduser(bench))
	root = os.path.join(bench, "apps", app)
	if not os.path.isdir(root):
		raise LookupError(f"no app at {root}")
	out = out or os.path.join(bench, ".factory", "components", f"{app}.md")
	old = {}  # a refresh keeps what someone wrote in "For"
	if os.path.exists(out):
		old = dict(re.findall(r"^\| `(.+?)` \| (.*?) \| .*\|$", open(out).read(), re.M))
	rows = []
	# a frontend is <app>/<name>/src/components (helpdesk: desk, frappe: ui); a frappe-ui checkout in the app is not its own
	for top in sorted(glob.glob(os.path.join(root, "*", "src", "components"))):
		if os.path.basename(os.path.dirname(os.path.dirname(top))) in ("frappe-ui", "node_modules"):
			continue
		for dirpath, dirs, files in os.walk(top):
			dirs[:] = sorted(d for d in dirs if d != "node_modules")
			for name in sorted(f for f in files if f.endswith(".vue")):
				src = open(os.path.join(dirpath, name), errors="replace").read()
				rel = os.path.relpath(os.path.join(dirpath, name), root)
				lead = re.match(r"\s*<!--(.*?)-->", src, re.S)  # a comment that opens the file says what it is
				what = old.get(rel) or (" ".join(lead.group(1).split()).replace("|", "/")[:140] if lead else "")
				rows.append(f"| `{rel}` | {what} | {', '.join(dict.fromkeys(vue_props(src, dirpath)))} |")
	os.makedirs(os.path.dirname(out), exist_ok=True)
	with open(out, "w") as f:
		f.write(f"# {app}: its own components\n\nUse one of these before a frappe-ui component, and that before a new one. `board.py components` refreshes this file and keeps the For column.\n\n| Component | For | Props |\n|---|---|---|\n" + "\n".join(rows) + "\n")
	return out, len(rows)


def threads(cards):
	"""Comment threads for the hub's activity feed: each comment with its latest reply, newest activity first."""
	out = []
	for c in cards:
		comments = c.get("comments", [])
		for m in comments:
			if m.get("reply_to"):
				continue
			replies = sorted((r for r in comments if r.get("reply_to") == m.get("cid")), key=lambda r: r["at"])
			last = replies[-1] if replies else None
			out.append(
				{"card": c["id"], "card_title": c["title"], "text": m["text"][:300], "images": len(m.get("images", [])), "pin": bool(m.get("pin"))}
				| {k: m[k] for k in ("cid", "by", "at", "open", "dispatched") if k in m}
				| {"replies": len(replies), "reply": last and {"by": last["by"], "text": last["text"][:300], "at": last["at"]}}
				| {"last_at": last["at"] if last else m["at"]}
			)
	return sorted(out, key=lambda t: t["last_at"], reverse=True)


def one_line(text, limit=200):
	"""The first line of a markdown text, without its markers."""
	line = next((l.strip() for l in str(text or "").splitlines() if l.strip()), "")
	return re.sub(r"^[#>\s]+|[*`]", "", line).strip()[:limit]  # underscores stay: names like HD_TEST_KEY have them


def needs(fid, data, permit=None, root=None):
	"""What waits for the user on this board, one row each for the hub's inbox: {"kind", "text", "link"}. `permit` is
	the session's permission prompt (session_permit), when it waits on one. `root` is the board's folder: with it, a
	session that sits on unread messages after the hub nudged it is listed too (see wake)."""
	base, out = f"/f/{fid}", []
	for who, name, link in [(None, "The session", f"{base}?chat=1")] + [(f"pr-{p['key']}", pr_name(p)[0].upper() + pr_name(p)[1:], f"{base}?pr={quote(p['key'])}") for p in data.get("prs", [])] + ([(VIDEO, "The video session", f"{base}?video=1")] if data.get("video") else []):
		if root and WAKES.get((root, who), (0, 0, False))[2]:
			out.append({"kind": "stuck", "text": f"{name} stopped reading your messages, and a nudge did not wake it", "link": link})
	if permit:
		out.append({"kind": "permission", "text": one_line(permit), "link": base})
	asked = set()
	for q in data.get("interview", []):
		if "a" not in q:  # a card's question is answered in that card's thread
			asked.add(q.get("card"))
			out.append({"kind": "question", "text": one_line(q.get("q")), "link": f"{base}?card={quote(q['card'])}" if q.get("card") else f"{base}?thread={q['qid']}"})
	for p in data.get("prs", []):
		if p.get("state") in ("needs-you", "failed"):
			name = f"#{p['number']} {p['title']}" if p.get("number") else p["title"]
			why = p.get("needs") or p.get("note") or ("Failed to open" if p["state"] == "failed" else "Needs you")
			out.append({"kind": "pr", "text": f"{name}: {one_line(why)}", "link": f"{base}?pr={quote(p['key'])}"})
	for c in data["cards"]:
		if c["column"] == "Blocked" and c["id"] not in asked:
			tag = (c.get("tags") or [{}])[-1].get("tag") or "blocked"
			out.append({"kind": "blocked", "text": f"{c['title']}: {one_line(tag)}", "link": f"{base}?card={quote(c['id'])}"})
	for v in (data.get("video") or {}).get("items", []):
		if v.get("state") == "storyboard":
			out.append({"kind": "question", "text": f"Video storyboard ready: record it or change it ({one_line(v.get('prompt'), 80)})", "link": f"{base}?video=1"})
	if data.get("state") in ("failed", "paused"):
		out.append({"kind": "stopped", "text": one_line(data.get("status")) or ("The run failed" if data["state"] == "failed" else "The run is paused"), "link": base})
	return out


_panes = (0.0, frozenset())


def tmux_panes():
	"""Every open tmux pane id, from one tmux call kept for two seconds: the hub page polls every board."""
	global _panes
	if time.time() - _panes[0] > 2:
		try:
			out = subprocess.run(["tmux", "list-panes", "-a", "-F", "#{pane_id}"], capture_output=True, text=True, timeout=5).stdout
		except (OSError, subprocess.SubprocessError):
			out = ""
		_panes = (time.time(), frozenset(out.split()))
	return _panes[1]


def session_open(root, data):
	"""A cheap first check for the hub: a tmux pane this board recorded is still open. Only then is its session
	asked anything (that costs several tmux calls a board)."""
	try:
		with open(os.path.join(root, ".watcher")) as f:
			watcher = f.read().strip()
	except OSError:
		watcher = ""
	return bool({watcher, (data.get("started") or {}).get("pane"), (data.get("chat_session") or {}).get("pane")} & tmux_panes())


def summary(row):
	"""What the hub page shows for one feature."""
	out = {k: row[k] for k in ("fid", "feature", "project", "board")} | {k: True for k in ("archived", "completed") if row.get(k)}
	try:
		with board(row["board"], write=False) as data:
			pass
	except (LookupError, ValueError, OSError):
		return {**out, "state": "missing", "cards": 0, "columns": {}, "working": []}
	cards = data["cards"]
	shots = [s | {"card": c["id"]} for c in cards for s in c.get("shots", [])]
	on = session_open(row["board"], data)
	return {
		**out,
		"feature": data.get("feature") or row["feature"],
		"state": state_of(data, on and state_of(data) == "done" and (session_status(row["board"]) or {}).get("status") == "busy"),
		"needs": needs(row["fid"], data, session_permit(row["board"]) if on else None, row["board"]),
		"status": data.get("status", ""),
		"status_at": data.get("status_at"),
		"updated": data.get("updated") or max((c.get("updated", "") for c in cards), default=""),
		"cards": len(cards),
		"columns": {col: sum(c["column"] == col for c in cards) for col in COLUMNS},
		"open_comments": sum(len(open_comments(c)) for c in cards),
		"working": [w | {"card": c["id"], "title": c["title"]} | pace(row["board"], w) for c in cards for w in c.get("working", [])],
		# a "blocked: ..." tag is stale once its card has left Blocked, so the hub doesn't show it
		"last_tag": max(
			(t | {"card": c["id"]} for c in cards for t in c.get("tags", []) if c["column"] == "Blocked" or not t["tag"].lower().startswith("blocked")),
			key=lambda t: t["at"],
			default=None,
		),
		"thumb": f"/f/{row['fid']}/{max(shots, key=lambda s: s['at'])['file']}" if shots else None,
		"prs": [{k: v for k, v in p.items() if k != "chat"} for p in data.get("prs", [])],
		"threads": threads(cards)[:8],
		"ready": data.get("ready"),
		"questions": sum("a" not in q for q in data.get("interview", [])),
	}


def scan(root, max_depth=7):
	"""Register every <repo>/.factory board under root, including ones made before the hub existed."""
	root, found = os.path.expanduser(root), []
	skip = {"node_modules", "Library", "env", "venv", "sites", "dist", "build", "logs"}
	known = {r["board"] for r in hub_rows()}
	for dirpath, dirs, files in os.walk(root):
		depth = dirpath[len(root):].count(os.sep)
		dirs[:] = [] if depth >= max_depth else [d for d in dirs if d not in skip and (not d.startswith(".") or d == ".factory")]
		parts = dirpath.split(os.sep)
		if "board.json" not in files or ".factory" not in parts[-2:] or dirpath in known:
			continue
		try:
			with board(dirpath, write=False) as data:  # read only: another session may own this board
				feature = data.get("feature") or os.path.basename(dirpath)
		except (ValueError, OSError):
			continue
		register(dirpath, feature, project_of(dirpath))
		found.append(dirpath)
	return found


def project_of(path):
	"""<repo>/.factory/<feature> or <repo>/.factory -> <repo>"""
	parts = os.path.abspath(path).split(os.sep)
	return os.sep.join(parts[: len(parts) - 1 - parts[::-1].index(".factory")]) if ".factory" in parts else os.path.dirname(os.path.abspath(path))


def state_of(data, busy=False):
	"""Boards from before `status` existed have no state: infer it from the cards. A board marked done is "working"
	while its session is busy or a card is outside Done."""
	cards = data["cards"]
	if data.get("state"):
		state = data["state"]
	elif cards and all(c["column"] == "Done" for c in cards):
		state = "done"
	else:
		state = "running" if any(c.get("tags") or c.get("working") for c in cards) else "planning"
	return "working" if state == "done" and (busy or any(c["column"] != "Done" for c in cards)) else state


# Agent stats come from Claude Code's own records of each workflow run: <session>/workflows/<run>.json once it ends,
# and <session>/subagents/workflows/<run>/ (journal + one transcript per agent) while it runs.
PROJECTS = os.path.expanduser("~/.claude/projects")
_run_boards, _agent_cache = {}, {}


def run_board(run):
	"""The board a workflow run works on: its args, or the --board its agents were told to use."""
	if run in _run_boards:
		return _run_boards[run]
	session = os.path.dirname(os.path.dirname(os.path.dirname(run)))
	try:
		with open(os.path.join(session, "workflows", os.path.basename(run) + ".json")) as f:
			found = json.load(f)["args"]["board"]
	except (OSError, ValueError, KeyError, TypeError):
		found = None
		for t in sorted(glob.glob(os.path.join(run, "agent-*.jsonl")))[:1]:
			with open(t) as f:
				m = re.search(r"--board (/[^\s`\"'\\]+)", f.read(300_000))
			found = m.group(1) if m else ""
		if found is None:
			return ""  # no agent yet; look again next time
	_run_boards[run] = os.path.realpath(found) if found else ""
	return _run_boards[run]


def agent_usage(path):
	"""Tokens, tool calls and timing from one agent transcript; reparsed only when the file changes."""
	st = os.stat(path)
	key = (st.st_mtime_ns, st.st_size)
	hit = _agent_cache.get(path)
	if hit and hit[0] == key:
		return hit[1]
	usage, tools, first, last, model = {}, 0, None, None, None
	with open(path) as f:
		for line in f:
			try:
				r = json.loads(line)
			except ValueError:
				continue
			first, last = first or r.get("timestamp"), r.get("timestamp") or last
			m = r.get("message")
			if r.get("type") == "assistant" and isinstance(m, dict):
				if m.get("id") and m.get("usage"):
					usage[m["id"]] = m["usage"]  # a message spans several lines; each carries its usage
				model = m.get("model") or model
				tools += sum(isinstance(c, dict) and c.get("type") == "tool_use" for c in m.get("content") or [])
	out = {
		"output": sum(u.get("output_tokens", 0) for u in usage.values()),
		"input": sum(u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) for u in usage.values()),
		"cached": sum(u.get("cache_read_input_tokens", 0) for u in usage.values()),
		"turns": len(usage),
		# the most context one turn carried: what decides whether the agent nears auto-compaction
		"peak": max((u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0) for u in usage.values()), default=0),
		"tools": tools,
		"model": model,
		"started": first,
		"secs": (parse(last) - parse(first)).total_seconds() if first and last else 0,
	}
	_agent_cache[path] = (key, out)
	return out


def finished(run):
	"""Agent IDs of a workflow run that returned a result."""
	try:
		with open(os.path.join(run, "journal.jsonl")) as f:
			return {r.get("agentId") for r in map(json.loads, f) if r.get("type") == "result"}
	except (OSError, ValueError):
		return set()


_timing = (0.0, {}, {}, {})


def timing():
	"""When each board's agents last wrote to their transcripts, and how long each kind of agent usually takes.
	Every workflow run on the machine counts; cached for 15s since the hub polls."""
	global _timing
	if time.time() - _timing[0] < 15:
		return _timing[1:]
	last, spans, paths = {}, {}, {}
	for run in glob.glob(os.path.join(PROJECTS, "*", "*", "subagents", "workflows", "wf_*")):
		root, done = run_board(run), finished(run)
		for t in glob.glob(os.path.join(run, "agent-*.jsonl")):
			try:
				with open(t[: -len(".jsonl")] + ".meta.json") as f:
					label = json.load(f).get("description", "")
				mtime = os.path.getmtime(t)
			except (OSError, ValueError):
				continue
			if mtime > last.get((root, label), 0):
				last[root, label], paths[root, label] = mtime, t
			if os.path.basename(t)[len("agent-") : -len(".jsonl")] in done and (secs := agent_usage(t)["secs"]):
				parts = label.split(":")  # "review:ui:bell:r1" is a "review:ui"; "fix:bell:r1" is a "fix"
				spans.setdefault(":".join(parts[:2]) if parts[0] == "review" else parts[0], []).append(secs)
	_timing = (time.time(), last, {k: sorted(v)[len(v) // 2] for k, v in spans.items()}, paths)
	return _timing[1:]


_steps = {}


def agent_steps(transcript):
	"""What an agent has done so far, in words: one {"at", "text"} per tool call, from its description ("Run the
	banner e2e spec") or the tool and file. The hub polls every few seconds and transcripts reach megabytes, so each
	call reads only what the file gained since the last one."""
	offset, steps = _steps.get(transcript, (0, []))
	try:
		with open(transcript, "rb") as f:
			f.seek(offset)
			chunk = f.read()
	except OSError:
		return steps
	end = chunk.rfind(b"\n") + 1  # a line still being written waits for the next call
	for line in chunk[:end].decode(errors="replace").splitlines():
		try:
			m = json.loads(line)
		except ValueError:
			continue
		content = (m.get("message") or {}).get("content")
		for c in content if isinstance(content, list) else []:
			if isinstance(c, dict) and c.get("type") == "tool_use":
				i = c.get("input") or {}
				target = i.get("file_path") or i.get("skill") or i.get("pattern") or ""
				text = (i.get("description") or f"{c.get('name')} {os.path.basename(str(target))}".strip())[:120]
				if not steps or steps[-1]["text"] != text:  # parallel calls with one description count once
					steps.append({"at": m.get("timestamp"), "text": text})
	_steps[transcript] = (offset + end, steps)
	return steps


def pace(root, w):
	"""A working agent's `usual` minutes for its kind, and `last`, when its transcript last moved (a dead session
	never clears "working", so the board can say it stalled)."""
	last, usual, paths = timing()
	parts = w["agent"].split(":")
	out = {"usual": usual.get(":".join(parts[:2]) if parts[0] == "review" else parts[0])}
	mtime = last.get((os.path.realpath(root), w["agent"]))
	if mtime and mtime >= parse(w["since"]).timestamp():
		out["last"] = datetime.fromtimestamp(mtime).astimezone().isoformat(timespec="seconds")
		steps = agent_steps(paths[os.path.realpath(root), w["agent"]])
		out["steps"] = steps[-200:]
		out["step"] = steps[-1]["text"] if steps else None
	return out


def stats(root):
	"""Every workflow run on this board and every agent it spawned."""
	root = os.path.realpath(root)
	runs, agents = [], []
	for run in glob.glob(os.path.join(PROJECTS, "*", "*", "subagents", "workflows", "wf_*")):
		if run_board(run) != root:
			continue
		rid = os.path.basename(run)
		try:
			with open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(run))), "workflows", rid + ".json")) as f:
				meta = json.load(f)
		except (OSError, ValueError):
			meta = None
		done = finished(run)
		files = glob.glob(os.path.join(run, "agent-*.jsonl"))
		# no summary file yet: running if an agent wrote in the last 15 minutes, else it was stopped
		live = meta is None and any(time.time() - os.path.getmtime(t) < 900 for t in files)
		rows = []
		for t in files:
			aid = os.path.basename(t)[len("agent-"):-len(".jsonl")]
			try:
				with open(t[: -len(".jsonl")] + ".meta.json") as f:
					info = json.load(f)
				u = agent_usage(t)
			except (OSError, ValueError):
				continue
			state = "done" if aid in done else "running" if live else "stopped"
			rows.append({"id": aid, "run": rid, "label": info.get("description", aid), "phase": info.get("workflowPhase"), "state": state, **u})
		agents += rows
		starts = sorted(a["started"] for a in rows if a["started"])
		runs.append({
			"id": rid,
			"status": meta.get("status", "done") if meta else "running" if live else "stopped",
			"started": starts[0] if starts else None,
			"secs": (meta or {}).get("durationMs", 0) / 1000 or max((a["secs"] for a in rows), default=0),
			"agents": len(rows),
		})
	runs.sort(key=lambda r: r["started"] or "")
	return {"runs": runs, "agents": agents}


# benches the factory never offers for a new feature
HIDDEN_BENCHES = {os.path.expanduser("~/Dev/tap/taply-bench")}


def benches():
	"""Frappe benches under ~ (or FACTORY_SCAN), up to three levels down: the places a new feature can live.
	Never inside a Mac's media and system folders: listing them makes macOS ask for access to Photos, Music and more."""
	root = os.path.expanduser(os.environ.get("FACTORY_SCAN", "~"))
	found = []
	tops = [d for d in os.listdir(root) if not d.startswith(".") and d not in ("Pictures", "Music", "Movies", "Library", "Public", "Applications")] if os.path.isdir(root) else []
	for top, depth in ((t, d) for t in tops for d in range(3)):
		for conf in glob.glob(os.path.join(root, glob.escape(top), *["*"] * depth, "sites", "common_site_config.json")):
			bench = os.path.dirname(os.path.dirname(conf))
			apps = os.path.join(bench, "apps")
			if os.path.isdir(apps) and os.path.realpath(bench) not in {os.path.realpath(h) for h in HIDDEN_BENCHES}:
				found.append({"path": bench, "name": os.path.basename(bench), "apps": sorted(a for a in os.listdir(apps) if not a.startswith(".") and os.path.isdir(os.path.join(apps, a)))})
	return sorted(found, key=lambda b: b["path"])


def checkout(repo):
	"""An app's branch and whether it has uncommitted changes (untracked files don't count: they don't block a switch)."""
	try:
		out = subprocess.run(["git", "-C", repo, "status", "--porcelain", "--branch", "-uno"], capture_output=True, text=True, timeout=5).stdout
	except (OSError, subprocess.TimeoutExpired):
		return {"branch": "", "dirty": False}
	head, *rest = out.splitlines() or [""]
	branch = head[3:].split("...")[0] if head.startswith("## ") else ""
	stamp = git_out(repo, "log", "-1", "--format=%ct")
	return {"branch": "detached" if branch.startswith("HEAD") else branch, "dirty": bool(rest), "days": int((time.time() - int(stamp)) // 86400) if stamp.isdigit() else 0}


def benches_detail():
	"""benches() plus what the New feature dialog needs to suggest one: each app's checkout, and the features running there."""
	running = []  # (project, feature); a project can be the bench or an app inside it
	done = set()  # branches whose work is over: of a finished feature, or of a merged or closed PR
	for row in hub_rows():
		try:
			with board(row["board"], write=False) as data:
				if state_of(data) in ("running", "working"):
					running.append((os.path.realpath(row["project"]), data.get("feature") or row["feature"]))
				done |= {p["branch"] for p in data.get("prs", []) if p.get("branch") and (state_of(data) == "done" or p.get("state") in ("merged", "closed"))}
		except (LookupError, ValueError, OSError):
			pass
	out = benches()
	repos = [os.path.join(b["path"], "apps", a) for b in out for a in b["apps"]]
	with concurrent.futures.ThreadPoolExecutor(16) as pool:
		git = dict(zip(repos, pool.map(checkout, repos)))
	for b in out:
		b["git"] = {a: {**git[os.path.join(b["path"], "apps", a)], "done": git[os.path.join(b["path"], "apps", a)]["branch"] in done} for a in b["apps"]}
		root = os.path.realpath(b["path"])
		b["running"] = [f for p, f in running if p == root or p.startswith(root + os.sep)]
	return out


def new_feature(feature, bench, apps=()):
	"""A planning board at <bench>/.factory/<slug>, for a factory session to pick up. An app the bench doesn't have
	yet (it is on another bench) goes in "install": the session gets it onto this bench first."""
	every = benches()
	found = next((b for b in every if b["path"] == bench), None)
	if found is None:
		raise LookupError("pick one of the listed benches")
	known = {a for b in every for a in b["apps"]}
	apps = list(dict.fromkeys(apps))
	if unknown := [a for a in apps if a not in known]:
		raise LookupError(f"no bench has {', '.join(unknown)}")
	install = [a for a in apps if a not in found["apps"]]
	path, n = os.path.join(bench, ".factory", slug(feature)), 2
	while os.path.exists(os.path.join(path, "board.json")):
		path, n = os.path.join(bench, ".factory", f"{slug(feature)}-{n}"), n + 1
	with board(path, create=True) as data:
		data.update(feature=feature, state="planning", **({"apps": apps} if apps else {}), **({"install": install} if install else {}), interview=[{"qid": "q1", "q": "What are you making?", "at": now()}])
		touch(data)
	fid = register(path, feature, bench)
	with board(path) as data:
		data["fid"] = fid
	return fid


BASE_BRANCH = re.compile(r"(develop|main|master|version-\d+)$")


def feature_code(root, data):
	"""(app, branch) for the code this feature has on its bench: the branches of its open PRs, or before any PR is
	split, the feature branch each of its apps is checked out on."""
	bench = bench_of(root)
	own = [(pr_app(root, p, data), p["branch"]) for p in data.get("prs", []) if p.get("branch") and p.get("state") not in ("merged", "closed")]
	if not any(p.get("branch") for p in data.get("prs", [])) and data["cards"] and bench:
		own = [(a, checkout(os.path.join(bench, "apps", a))["branch"]) for a in dict.fromkeys([*(data.get("apps") or []), pr_app(root, {}, data)]) if os.path.isdir(os.path.join(bench, "apps", a))]
		own = [(a, br) for a, br in own if br and not BASE_BRANCH.match(br)]
	return list(dict.fromkeys(own))


def move_blockers(root, data):
	"""What a move to another bench would leave behind: commits that are on no remote, and uncommitted changes."""
	bench, out = bench_of(root), []
	for app, branch in feature_code(root, data) if bench else []:
		repo = os.path.join(bench, "apps", app)
		tip = git_out(repo, "rev-parse", "-q", "--verify", f"refs/heads/{branch}")
		if not tip:
			continue
		if not git_out(repo, "branch", "-r", "--contains", tip):
			out.append(f"{app}: branch {branch} has commits that are not pushed")
		for tree, on in re.findall(r"^worktree (.+)\n(?:.+\n)*?branch refs/heads/(.+)$", git_out(repo, "worktree", "list", "--porcelain"), re.M):
			if on == branch and git_out(tree, "status", "--porcelain", "-uno"):
				out.append(f"{app}: uncommitted changes on {branch} in {tree}")
	return out


def fetch_branches(pairs, old, new):
	"""Bring a moved feature's branches to its new bench, from the remote each was pushed to. A branch the new bench
	already has ahead of the remote is left as it is."""
	for app, branch in pairs:
		src, dst = os.path.join(old, "apps", app), os.path.join(new, "apps", app)
		url = git_out(src, "remote", "get-url", git_out(src, "config", f"branch.{branch}.remote") or "origin")
		if url and os.path.isdir(dst):
			subprocess.run(["git", "-C", dst, "fetch", "-q", url, f"{branch}:{branch}"], capture_output=True, timeout=600)


def move_feature(fid, bench=None, check=False):
	"""Move a feature's board to another bench (the header's Change bench). `check` only says where it is and what
	stops a move. Its sessions are closed: a conversation cannot follow to another folder, so the board's session
	starts afresh there and the others start on their next message."""
	row = next((r for r in hub_rows() if r["fid"] == fid), None)
	if not row:
		raise LookupError("no such feature")
	root = row["board"]
	with board(root, write=False) as data:
		old, blockers, code = bench_of(root), move_blockers(root, data), feature_code(root, data)
		apps = list(dict.fromkeys([*(data.get("apps") or []), *(a for a, _ in code), *([pr_app(root, {}, data)] if os.path.basename(os.path.dirname(project_of(root))) == "apps" else [])]))
		whos = [None, VIDEO, *(f"pr-{p['key']}" for p in data.get("prs", []))]
		on = [w for w in whos if live(root, data, w)]
		shown = feature_preview(root, data, fid)
	if check:
		return {"bench": old, "apps": apps, "blockers": blockers, "branches": [b for _, b in code], "live": bool(on)}
	found = next((b for b in benches() if b["path"] == bench), None)
	if found is None or (old and os.path.realpath(bench) == os.path.realpath(old)):
		raise LookupError("pick another one of the listed benches")
	if blockers:
		raise LookupError("; ".join(blockers))
	for who in on:
		try:
			subprocess.run(["tmux", "kill-pane", "-t", pane_of(root, who)], capture_output=True, timeout=5)
		except (OSError, subprocess.SubprocessError):
			pass
	if not isinstance(shown, str):  # its preview site runs the old bench's code
		subprocess.Popen([sys.executable, os.path.join(HERE, "preview.py"), "drop", "--name", shown[0]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
	new, n = os.path.join(bench, ".factory", fid), 2
	while os.path.exists(new):
		new, n = os.path.join(bench, ".factory", f"{fid}-{n}"), n + 1
	os.makedirs(os.path.dirname(new), exist_ok=True)
	shutil.move(root, new)
	for kind in ("watcher", "session", "watchpid"):  # they name terminals and conversations of the old bench
		for f in glob.glob(os.path.join(new, f".{kind}*")):
			os.remove(f)
	with locked_json(HUB, lambda: {"features": []}) as hub:
		next(f for f in hub["features"] if f["fid"] == fid).update(board=new, project=bench)
	if old:
		threading.Thread(target=fetch_branches, args=(code, old, bench), daemon=True).start()
	with board(new) as data:
		install = [a for a in apps if a not in found["apps"]]
		data.update(apps=apps, moved={"from": old, "at": now()}, status=f"Moved here from {old}", status_at=now())
		data.pop("install", None)
		if install:
			data["install"] = install
		for holder in [data, data.get("video") or {}, *data.get("prs", [])]:
			holder.pop("started", None)
		for c in data["cards"]:
			c["working"] = []
		if None in on:
			code_line = f" Its code is pushed: fetch and check out {', '.join(f'{b} in {a}' for a, b in code)} here before anything else." if code else ""
			data["started"] = start_session(new, data, f"{session_prompt(new, data, None)} The user moved this feature from the bench {old} to this one, {bench}.{code_line}{f' Install {chr(44).join(install)} on this bench first.' if install else ''} Worktrees and sites of the old bench are not here: make what you need again.")
		touch(data)
	return {"board": new, "bench": bench}


def feature_ask(data):
	"""The feature as the session is started with: its name, its apps, and any it installs first."""
	apps = data.get("apps") or ([data["app"]] if data.get("app") else [])
	install = f"; install {', '.join(data['install'])} on this bench first" if data.get("install") else ""
	return data.get("feature", "") + (f" (app{'s' if len(apps) > 1 else ''}: {', '.join(apps)}{install})" if apps else "")


PLUGIN = os.path.dirname(HERE)  # the plugin this hub runs from
if not shutil.which("tmux"):  # a hub started outside a login shell on a Mac misses Homebrew's folder
	os.environ["PATH"] += os.pathsep + "/opt/homebrew/bin" + os.pathsep + "/usr/local/bin"


def session_script(folder, ask, resume=None):
	"""What a session's terminal runs: `claude '<ask>'` in the folder, or `claude --resume <id> '<ask>'` to carry on
	a stopped conversation. Quoted for the shell: the feature name is whatever the user typed. The session loads
	this hub's own plugin, so `/roastery:build` is there also when the plugin isn't enabled for that folder."""
	own = f"--plugin-dir {shlex.quote(PLUGIN)} " if os.path.isfile(os.path.join(PLUGIN, ".claude-plugin", "plugin.json")) else ""
	return f"#!/bin/zsh -il\ncd {shlex.quote(folder)} && exec claude {own}{f'--resume {shlex.quote(resume)} ' if resume else ''}{shlex.quote(ask)}\n"


def no_show(root, data, after=180):
	"""The hub opened a terminal for this board's session over three minutes (`after`) ago and nothing has come from it: no
	status line (the skill's first step there), no question, no watcher. Its terminal shows why: it waits at a
	prompt (trust this folder, a login), or Claude Code doesn't know `/roastery:build` there."""
	started = data.get("started") or {}
	try:
		at = parse(started["at"]).timestamp()
		if started.get("error") or time.time() - at < after or parse(data.get("status_at") or started["at"]).timestamp() > at:
			return False
	except (KeyError, ValueError, TypeError):
		return False
	marks = [mark(root), mark(root, kind="session")]
	return not any(os.path.exists(p) and os.path.getmtime(p) >= at for p in marks)


def start_session(root, data, ask=None, resume=None, cwd=None, who=None):
	"""Open a terminal running `claude "/roastery:build <feature>"` (or `ask`) in the board's project. `resume` is
	the Claude session id to carry on, in the folder it ran in (`cwd`); `who` is the chat it is for (see mark)."""
	feature = feature_ask(data)
	script = os.path.join(root, f"start-{safe(who)}.sh" if who else "start.sh")  # one each: several may start at once
	with open(script, "w") as f:
		f.write(session_script(cwd or project_of(root), ask or "/roastery:build " + feature, resume))
	os.chmod(script, 0o755)
	return {"at": now(), **{k: v for k, v in open_terminal(script).items() if k != "tmux"}}


def open_terminal(script, window=False):
	"""Run a script in a terminal on this machine: a detached tmux session, which the board can read and type into
	(Stop, Nudge, Allow), or with `window` a window the user sees. A Mac without tmux gets the window (iTerm or
	Terminal); elsewhere there is no desktop to open one on. Returns the tmux pane and session name
	(`tmux attach -t <name>` shows it), {"window": True}, or the error."""
	mac = sys.platform == "darwin"
	if shutil.which("tmux") and not (mac and window):
		cmd = ["tmux", "new-session", "-d", "-P", "-F", "#{pane_id} #{session_name}", script]
	elif not mac:
		return {"error": "tmux is not installed on the board's machine. Install it (sudo apt install tmux) and start again"}
	elif os.path.isdir("/Applications/iTerm.app"):
		path = script.replace("\\", "\\\\").replace('"', '\\"')
		cmd = ["osascript", "-e", f'tell application "iTerm" to create window with default profile command "{path}"', "-e", 'tell application "iTerm" to activate']
	else:
		cmd = ["open", "-a", "Terminal", script]
	try:
		out = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=20).stdout.split()
		return {"pane": out[0], "tmux": out[1]} if len(out) == 2 and out[0].startswith("%") else {"window": True}
	except (OSError, subprocess.SubprocessError) as e:
		err = getattr(e, "stderr", "") or ""
		return {"error": (err.decode() if isinstance(err, bytes) else err).strip() or str(e)}


def my_pane():
	"""The tmux pane this process runs in: the pane whose shell is one of our ancestors (shells may drop TMUX_PANE)."""
	r = subprocess.run(["tmux", "list-panes", "-a", "-F", "#{pane_pid} #{pane_id}"], capture_output=True, text=True)
	panes = dict(line.split() for line in r.stdout.splitlines() if line.count(" ") == 1)
	pid = os.getpid()
	while pid > 1:
		if str(pid) in panes:
			return panes[str(pid)]
		try:
			pid = int(open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[1])
		except (OSError, ValueError, IndexError):
			break
	return os.environ.get("TMUX_PANE", "")


def my_session():
	"""The Claude session this process runs under, as "<session id>\\n<its folder>": from the status file of the
	nearest ancestor that has one. Empty when there is none."""
	pid = os.getpid()
	while pid > 1:
		try:
			with open(os.path.expanduser(f"~/.claude/sessions/{pid}.json")) as f:
				st = json.load(f)
			return f"{st['sessionId']}\n{st.get('cwd', '')}"
		except (OSError, ValueError, KeyError):
			pass
		try:
			pid = int(open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[1])
		except (OSError, ValueError, IndexError):
			break
	return ""


def safe(text):
	return re.sub(r"[^A-Za-z0-9_-]", "-", text)


def mark(root, who=None, kind="watcher"):
	"""A session's marker file on the board: .watcher holds its tmux pane, .session its Claude session id. `who` names
	a chat with a session of its own ("pr-<key>"); without it, the board's session."""
	return os.path.join(root, f".{kind}" + (f"-{safe(who)}" if who else ""))


def mark_watching(root, pane, session, who=None):
	"""A watcher (or `ask`) says it runs: see watched and pane_of. The session id lets the board resume it later."""
	with open(mark(root, who), "w") as f:
		f.write(pane)
	if session:
		with open(mark(root, who, "session"), "w") as f:
			f.write(session)


def watcher_turn(root, who=None, claim=False):
	"""One watcher for each chat. Two would each take a message the other never reports: the newest claims the chat
	(`claim`), and an older one learns here that it lost it. True while this process is the chat's watcher."""
	path = mark(root, who, "watchpid")
	if claim:
		with open(path, "w") as f:
			f.write(str(os.getpid()))
	try:
		with open(path) as f:
			return f.read() == str(os.getpid())
	except OSError:
		return True


def pr_name(pr):
	"""How a PR is named to the user: its number when it has one."""
	return f"{pr.get('repo') or 'PR'}#{pr['number']}" if pr.get("number") else f"the PR {pr.get('title') or pr['key']}"


def chat_of(data, who):
	"""The PR that "pr-<key>" names, the board's own chat (with the master session) for "master-…", or None."""
	kind, _, key = (who or "").partition("-")
	if kind == "video":
		return data.get("video")
	return data.get("master") if kind == "master" else next((x for x in data.get("prs", []) if kind == "pr" and x["key"] == key), None)


VIDEO = "video-main"  # the one session that makes a feature's videos, as `who`
VIDEO_STATES = ["planning", "storyboard", "recording", "ready", "failed"]


def video_of(data):
	"""The feature's videos ("items") and the chat with their session."""
	return data.setdefault("video", {"key": "main", "title": "Feature videos", "chat": [], "items": []})


def can_video(data):
	"""Something finished to film: every card is Done and at least one shows UI (it has a screenshot)."""
	cards = data["cards"]
	return bool(cards) and all(c["column"] == "Done" for c in cards) and any(c.get("shots") for c in cards)


def video_presets(data):
	"""Prompt buttons for the Generate video dialog, from the screens the feature's screenshots name."""
	count = {}
	for c in data["cards"]:
		for s in c.get("shots", []):
			name = (s.get("caption") or "").split(" / ")[0].strip()
			if name:
				count[name] = count.get(name, 0) + 1
	screens = sorted(count, key=lambda n: -count[n])  # the screens with the most shots are the feature's main ones
	out = ["A full walkthrough of the feature"]
	if any(re.search(r"setting|setup|config", s, re.I) for s in screens):
		out.append("The setup first, then the feature in use")
	return out + [f"Show {s}" for s in screens[:6]]


VIDEO_STAGES = ["preview", "record", "render"]  # of a recording, after the plan


def storyboard_of(file, before=None):
	"""A storyboard file as the board keeps it: {"storyboard": markdown, "shots": [...], "demo": {...}}. A .json file
	holds {"shots": [{"screen", "text", "captions": [..], "seconds"}], "demo": {"summary", "text"}}; anything else is
	markdown, kept as written. A shot that differs from the one in its place in `before` is marked updated."""
	raw = open(file).read()[:60000]
	if not file.endswith(".json"):
		return {"storyboard": raw[:20000], "shots": None, "demo": None}
	try:
		doc = json.loads(raw)
		shots = [{"screen": str(s["screen"])[:200], "text": str(s.get("text") or "")[:1000], "captions": [str(c)[:300] for c in s.get("captions") or []][:4], "seconds": int(s.get("seconds") or 0)} for s in doc["shots"]][:40]
	except (ValueError, KeyError, TypeError) as e:
		raise LookupError(f"storyboard json needs {{\"shots\": [{{\"screen\", \"text\", \"captions\", \"seconds\"}}]}}: {e}") from e
	if not shots:
		raise LookupError("the storyboard has no shots")
	old = [{k: s.get(k) for k in ("screen", "text", "captions", "seconds")} for s in before or []]
	for i, s in enumerate(shots):
		if old and (i >= len(old) or old[i] != s):
			s["updated"] = True
	demo = doc.get("demo") if isinstance(doc.get("demo"), dict) else {}
	lines = [f"{i}. **{s['screen']}** ({s['seconds']}s) {s['text']}" + "".join(f"\n   - Caption: {c}" for c in s["captions"]) for i, s in enumerate(shots, 1)]
	return {"storyboard": "\n".join(lines), "shots": shots, "demo": {"summary": str(demo.get("summary") or "")[:200], "text": str(demo.get("text") or "")[:5000]}}


def video_ask(root, data, text, vid):
	"""A request the board makes of the video session for one video (Generate, Record), as a message in its chat.
	Starts that session when none is live."""
	chat = video_of(data)["chat"]
	chat.append({"cid": f"m{len(chat) + 1}", "by": "user", "text": text, "at": now(), "open": True, "video": vid, "auto": True})
	if not live(root, data, VIDEO):
		revive(root, data, VIDEO)


def session_of(data, kind, chat):
	"""Which session answers this chat, as `who`: every PR has its own; the board's chat is the master session's."""
	return None if kind == "master" else VIDEO if kind == "video" else f"pr-{chat['key']}"


def chats_for(data, who=None):
	"""The chats one session answers: the PR chat `who` names, or for the board's session (the master) its own chat."""
	return [c for c in [chat_of(data, who) if who else data.get("master")] if c]


def who_of(body):
	"""The PR chat a request names ({"pr": key}), as mark and pane_of take it. None: the board's session."""
	return f"pr-{body['pr']}" if body.get("pr") else VIDEO if body.get("video") else None


def watch_cmd(root, who=None):
	"""The watcher a session runs: the board's, or the one of a chat with its own session."""
	kind, _, key = (who or "").partition("-")
	return f"board.py watch --board {root}" + (f" --{kind} {key}" if who else "")


def waiting(data, who=None):
	"""Whether something still waits for the session: an open question, comment or chat message, a card that isn't
	Done, or a PR on its way. A finished, quiet feature needs no session."""
	if any(m.get("open") for p in chats_for(data, who) for m in p.get("chat", [])):
		return True
	if who:
		return False
	return (
		any("a" not in q for q in data.get("interview", []))
		or any(c["column"] != "Done" or open_comments(c) for c in data["cards"])
		or any(p.get("state") in ("requested", "opening", "looping", "needs-you") for p in data.get("prs", []))
	)


def stopped(root, data, who=None, alive=None):
	"""A session was here, is gone (a reboot, a closed terminal), and something still waits for it: the board offers
	to resume it."""
	if live(root, data, who) if alive is None else alive:
		return False
	holder = (chat_of(data, who) if who else data) or {}
	had = holder.get("started") or (not who and data.get("chat_session")) or os.path.exists(mark(root, who, "session"))
	return bool(had) and waiting(data, who)


def saved_session(root, who=None):
	"""(session id, its folder) as the watcher last noted them, while Claude still has that conversation; else
	(None, None)."""
	try:
		sid, _, cwd = open(mark(root, who, "session")).read().strip().partition("\n")
	except OSError:
		return None, None
	if not re.fullmatch(r"[0-9a-f-]{8,}", sid) or not glob.glob(os.path.expanduser(f"~/.claude/projects/*/{sid}.jsonl")):
		return None, None
	return sid, cwd if os.path.isdir(cwd) else None


def session_prompt(root, data, who=None):
	"""What a fresh session is started with: for a chat with its own session, or when a stopped one can't be resumed."""
	if who == VIDEO:
		return f"/roastery:video You are the video session of the feature on the board at {root}. This is not a new feature. Run `{watch_cmd(root, who)}` in the background and do what it reports, as the skill says."
	if who:
		pr = chat_of(data, who)
		return (
			f"/roastery:build You are the session for one pull request, {pr['key']} ({pr.get('title', '')}), on the board at {root}. This is not a new feature. "
			f"Run `{watch_cmd(root, who)}` in the background and answer what it reports, as the skill's PR chat section says. "
			f"Earlier messages of this chat are in {root}/board.json (prs, {pr['key']}, chat): read the last few first. "
			"Other sessions work on this bench at the same time: use the PR's worktree and the bench locks as the skill says. "
			"When something changes that the rest of the feature must know (a decision, a changed API, a new PR), record it on the board with "
			f"`board.py pr --board {root} --key {pr['key']} --tell '<one line>'`: the board's session hears it."
		)
	if not data["cards"]:
		return f"/roastery:build {data.get('feature', '')}. Continue planning on the board at {root}: `cli ask --board {root}` prints the interview so far. Pick up where it stopped, as the skill's scope steps say."
	return f"/roastery:build The session on the board at {root} stopped and the user resumed it from the board. This is not a new feature. Read {root}/RESUME.md if it exists, start its watcher in the background ({watch_cmd(root)}) and pick up what waits there, as the skill's comment loop says."


def revive(root, data, who=None):
	"""Bring back a stopped session: carry on the conversation its watcher last noted, else start a fresh one. The
	new terminal is recorded as "started", where pane_of and live look."""
	sid, cwd = saved_session(root, who)
	if sid:
		ask = f"This session had stopped (a reboot, or its terminal was closed) and the board at {root} started it again. Run `{watch_cmd(root, who)}` in the background again and pick up what waits on the board, starting with anything you had begun and not answered."
	else:
		# a new session knows nothing of what the old one was handed: the watcher reports it all again
		handed = [m for p in chats_for(data, who) for m in p.get("chat", [])]
		if not who:
			handed += [m for c in data["cards"] for m in c.get("comments", [])] + [m for q in data.get("interview", []) if "a" not in q for m in q.get("thread", [])]
		for m in handed:
			if m.get("open"):
				m.pop("dispatched", None)
		ask = session_prompt(root, data, who)
	holder = chat_of(data, who) if who else data
	holder["started"] = start_session(root, data, ask, resume=sid, cwd=cwd, who=who)
	return holder["started"]


def slug(text):
	return re.sub(r"-+", "-", re.sub(r"[^a-z0-9-]", "-", text.lower()))[:61].strip("-")


def asked_about(x):
	"""A question the user wrote under instead of answering, with a message no session was handed yet."""
	return "a" not in x and any(m.get("open") and not m.get("dispatched") for m in x.get("thread", []))


def unheard(x):
	"""An answer no session has read. A waiting `ask` reads it within seconds; the watcher takes what is left after 15."""
	return x.get("unheard") and (datetime.now().astimezone() - parse(x["answered"])).total_seconds() > 15


def git_out(repo, *args):
	return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True).stdout.strip()


def pr_app(root, pr, data=None):
	"""The app a PR changes: its repo, else the one in its URL, else the project's (the board's first app when the
	project is the bench itself)."""
	project = project_of(root)
	own = os.path.basename(project) if os.path.basename(os.path.dirname(project)) == "apps" else ((data or {}).get("apps") or [os.path.basename(project)])[0]
	return os.path.basename(pr.get("repo") or "") or (re.search(r"github\.com/[^/]+/([^/]+)/pull", pr.get("url") or "") or [None, own])[1]


def bench_of(root):
	bench = project_of(root)
	while bench != "/" and not (os.path.isdir(os.path.join(bench, "sites")) and os.path.isdir(os.path.join(bench, "apps"))):
		bench = os.path.dirname(bench)
	return bench if bench != "/" else None


def feature_preview(root, data, fid):
	"""What the board's Preview shows: one site with every app of the feature on its feature branch. Returns
	(name, bench, app, branch, {other app: its checkout}), or a line saying why not. An app's feature branch is its
	one open PR (the top of a stack). With none or several (PRs not split yet, or two side by side) it is the branch
	the bench's checkout is on, which is right while the feature builds and can be another feature's later. An app
	whose PRs all merged runs from the bench as it is."""
	import preview as pv

	bench = bench_of(root)
	if not bench:
		return "Couldn't find this feature's bench."
	prs = [p for p in data.get("prs", []) if p.get("branch")]
	apps = [a for a in dict.fromkeys([*(data.get("apps") or []), *(pr_app(root, p, data) for p in prs), pr_app(root, {}, data)]) if os.path.exists(os.path.join(bench, "apps", a, ".git"))]
	chosen = {}  # app -> (branch, the PR's key when it is one PR's branch)
	for app in apps:
		repo = os.path.join(bench, "apps", app)
		mine = [p for p in prs if pr_app(root, p, data) == app]
		open_ = [p for p in mine if p["state"] not in ("merged", "closed")]
		tops = [p for p in open_ if not any(q.get("on") == p["key"] for q in open_)]
		if len(tops) == 1 and git_out(repo, "rev-parse", "-q", "--verify", f"refs/heads/{tops[0]['branch']}"):
			chosen[app] = (tops[0]["branch"], tops[0]["key"])
		elif (open_ or not mine) and git_out(repo, "branch", "--show-current"):
			chosen[app] = (git_out(repo, "branch", "--show-current"), None)
	if not chosen:
		return "Nothing to preview: no app of this feature has an open branch."
	app = next((a for a in chosen if a != "frappe"), "frappe")
	branch, key = chosen[app]
	# one app, one PR: the feature's preview is that PR's, so they share a site
	name = slug(f"{fid}-{key}" if len(chosen) == 1 and key else fid)
	withs = {}
	for other, (b, _) in chosen.items():
		if other == app:
			continue
		repo = os.path.join(bench, "apps", other)
		trees = re.findall(r"^worktree (.+)\n(?:.+\n)*?branch refs/heads/(.+)$", git_out(repo, "worktree", "list", "--porcelain"), re.M)
		withs[other] = next((p for p, on in trees if on == b), None)
		if not withs[other]:  # nothing has the branch checked out: the preview keeps its own copy, moved on each click
			withs[other], tip = pv.path(name, "with", other), git_out(repo, "rev-parse", f"refs/heads/{b}")
			if os.path.isdir(withs[other]):
				git_out(withs[other], "checkout", "--force", "--detach", tip)
			else:
				git_out(repo, "worktree", "add", "--detach", "--force", withs[other], tip)
	return name, bench, app, branch, withs


def with_moved(state, withs=None):
	"""Whether another app's checkout the preview runs from has new commits (or is new to it)."""
	import preview as pv

	try:
		return pv.with_key({"with": state.get("with", {}) | (withs or {})}) != state.get("live_with", "")
	except Exception:  # a checkout that is gone: the next build says so
		return False


def start_preview(name, bench, app, branch, withs=None):
	import preview as pv

	os.makedirs(pv.path(name), exist_ok=True)
	return subprocess.Popen([sys.executable, pv.__file__, "up", "--bench", bench, "--app", app, "--branch", branch, "--name", name, *(x for a, p in (withs or {}).items() for x in ("--with", f"{a}={p}"))], stdout=open(pv.path(name, "up.out"), "w"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)


def refresh_previews():
	"""Rebuild a running preview as soon as its branch moves, so the next click doesn't wait on the UI build.
	One build at a time: they share the machine with the factory's agents."""
	import preview as pv

	while True:
		time.sleep(30)
		try:
			states = [pv.load(n) for n in pv.names()]
			if any(s.get("status") == "building" and pv.alive(s.get("upid")) for s in states):
				continue
			for s in states:
				if not pv.running(s):
					continue
				tip = subprocess.run(["git", "-C", os.path.join(s["bench"], "apps", s["app"]), "rev-parse", "-q", "--verify", f"refs/heads/{s['branch']}"], capture_output=True, text=True).stdout.strip()
				if tip and (tip != s.get("sha") or with_moved(s)):
					start_preview(s["name"], s["bench"], s["app"], s["branch"]).wait()
					break
		except Exception as e:  # never take the hub down over a preview
			print(f"preview refresh: {e}", flush=True)


def sync_prs():
	"""Mark PRs merged, closed, marked ready or made a draft on GitHub as such on every board, whoever did it and
	whether a session runs."""
	while True:
		try:
			for row in hub_rows():
				sync_board_prs(row["board"])
		except Exception as e:  # never take the hub down over GitHub
			print(f"pr sync: {e}", flush=True)
		time.sleep(int(os.environ.get("FACTORY_PR_SYNC", 120)))


def sync_board_prs(root):
	with board(root, write=False) as data:
		urls = [p["url"] for p in data.get("prs", []) if p.get("url") and p.get("state") not in FINAL_PR_STATES]
	found = {url: github_pr_state(url) for url in urls}
	moved = lambda pr: synced_state(pr, found.get(pr.get("url")))
	with board(root, write=False) as data:
		if not any(moved(pr) for pr in data.get("prs", [])):
			return
	with board(root) as data:
		for pr in data.get("prs", []):
			state, note = moved(pr) or (None, None)
			if state:
				pr.update(state=state, note=note, at=now())
				pr.pop("undraft", None)
				pr.setdefault("log", []).append({"at": pr["at"], "state": state, "note": note})
		touch(data)


def synced_state(pr, github):
	"""(state, note) when GitHub's answer moves this PR on the board, else None. Done PRs stay done. An open PR
	only swaps Draft and Open: its loop states are the session's, and a pending Mark ready is the session's too."""
	state, note = github or (None, None)
	now_ = pr.get("state")
	if not state or now_ in FINAL_PR_STATES:
		return None
	if state in FINAL_PR_STATES:
		return state, note
	return (state, note) if {now_, state} == {"draft", "open"} and not pr.get("undraft") else None


def github_pr_state(url):
	"""What GitHub says of the PR: ("merged" | "closed" | "draft" | "open", note), or None when gh fails."""
	out = subprocess.run(["gh", "pr", "view", url, "--json", "state,mergeCommit,isDraft"], capture_output=True, text=True, timeout=30)
	if out.returncode:
		return None
	pr = json.loads(out.stdout)
	if pr["state"] == "MERGED":
		return "merged", f"Merged as {(pr.get('mergeCommit') or {}).get('oid', '')[:9]}".strip()
	if pr["state"] == "CLOSED":
		return "closed", "Closed without merging"
	return ("draft", "Made a draft on GitHub") if pr.get("isDraft") else ("open", "Marked ready on GitHub")


def loop_status(pr, at=None):
	"""For a PR in the loop, its last pass: {"at", "pass", "note", "stalled"}; "pass" is None before the first one,
	"stalled" once nothing ran for 15 minutes (the loop runs every 5). None for a PR outside the loop."""
	log = pr.get("log") or []
	if pr.get("state") not in ("looping", "needs-you") or not log:
		return None
	last = next((s for s in reversed(log) if s.get("pass")), None)
	since = (last or log[-1])["at"]
	age = ((at or datetime.now().astimezone()) - parse(since)).total_seconds()
	return {"at": since, "pass": last and last["pass"], "note": last and last.get("note"), "stalled": age > 900}


def review_of(pr):
	"""A PR's review as {"by", "url", "text", "at", "from"}: what `pr --review-url/--review` recorded, else the newest
	loop note that starts with "Guard:" or "Greptile:" (boards from before those flags). `pr --reviewer` names who
	reviews ("by", empty for CI only) and why ("from"), also before any review exists. None when there is nothing."""
	who = pr.get("reviewer")
	if who and not who["name"]:
		return {"by": "", "from": who["from"]}
	r = pr.get("review")
	if r:
		named = re.match(r"(Guard|Greptile):\s*(.*)", r.get("text") or "", re.S)
		by = named[1] if named else who["name"] if who else "Greptile" if "greptile" in (r.get("url") or "").lower() else "Guard"
		return {**r, "by": by, "text": named[2] if named else r.get("text") or "", **({"from": who["from"]} if who else {})}
	if who:
		return {"by": who["name"], "from": who["from"]}
	for s in reversed(pr.get("log") or []):
		m = re.match(r"(Guard|Greptile):\s*(https?://\S+)?\s*(.*)", s.get("note") or "", re.S)
		if m:
			result = re.match(r"\(([^)]*)\)", m[3])  # "(no P0/P1). Depends on ...": the result is in the brackets
			return {"by": m[1], "url": m[2] or "", "text": result[1] if result else m[3].strip(), "at": s["at"]}
	return None


def pane_of(root, who=None):
	"""The tmux pane of the session on this board: the one its watcher last ran in, else the one the hub opened
	(a resumed session hasn't run its watcher yet). Raises OSError when there is none: `tmux -t ""` would pick
	whatever pane was used last. tmux numbers panes afresh when its server restarts (a reboot), so a pane
	recorded before that is someone else's now. `who` picks the session of one chat (see mark)."""
	try:
		server = int(subprocess.run(["tmux", "display-message", "-p", "#{start_time}"], capture_output=True, text=True, timeout=5).stdout)
	except (ValueError, subprocess.SubprocessError) as e:
		raise OSError("no tmux server") from e
	path = mark(root, who)
	try:
		watcher = open(path).read().strip() if os.path.getmtime(path) >= server else ""
	except OSError:
		watcher = ""
	try:
		with open(os.path.join(root, "board.json")) as f:
			data = json.load(f)
		opened = [(chat_of(data, who) or {}).get("started")] if who else [data.get("started"), data.get("chat_session")]
		opened = [s.get("pane", "") for s in opened if s and parse(s["at"]).timestamp() >= server]
	except (OSError, ValueError, KeyError):
		opened = []
	for pane in (watcher, *opened):
		if pane and subprocess.run(["tmux", "display-message", "-p", "-t", pane, "#{pane_id}"], capture_output=True, text=True, timeout=5).stdout.strip() == pane:
			return pane
	raise OSError("no session pane on this board")


def stop_session(root, say, who=None):
	"""Interrupt the session watching this board (Escape in its tmux pane), then tell it why. Returns an error or None."""
	try:
		pane = pane_of(root, who)
	except OSError:
		pane = ""
	if not pane or subprocess.run(["tmux", "display-message", "-p", "-t", pane, "#{pane_id}"], capture_output=True, text=True).stdout.strip() != pane:
		return "can't reach the roastery's session from here: stop it in its terminal"
	subprocess.run(["tmux", "send-keys", "-t", pane, "Escape"])
	time.sleep(1.5)
	subprocess.run(["tmux", "send-keys", "-t", pane, "-l", say])
	time.sleep(0.3)
	subprocess.run(["tmux", "send-keys", "-t", pane, "Enter"])
	return None


def session_status(root, who=None):
	"""The status file Claude Code keeps for the session on this board ({"status", "sessionId", ...}), or None.
	Follows the .watcher tmux pane to the Claude process, then its ~/.claude/sessions file."""
	try:
		pane = pane_of(root, who)
		pid = subprocess.run(["tmux", "display-message", "-p", "-t", pane, "#{pane_pid}"], capture_output=True, text=True, timeout=5).stdout.strip()
		# a session the hub started runs under its start script: Claude is then the child of the pane's process
		kids = subprocess.run(["pgrep", "-P", pid], capture_output=True, text=True, timeout=5).stdout.split()
		for one in (pid, *kids):
			path = os.path.expanduser(f"~/.claude/sessions/{one}.json")
			if os.path.exists(path):
				with open(path) as f:
					return json.load(f)
	except (OSError, ValueError, subprocess.SubprocessError):
		pass
	return None


def session_screen(root, data):
	"""The screen of the board's session while it waits at something the board has no name for: {"text", "trust"}.
	That is a session the hub started which is not up yet (Claude Code asks to trust the folder, or to log in,
	before it keeps a status file), or one Claude Code marks as waiting on anything but a permission prompt (that
	has its own bar). None while it works: `press` types into this screen, so it shows only while it waits."""
	started = data.get("started") or {}
	try:
		st = session_status(root)
		early = st is None and started.get("pane") and no_show(root, data, after=8)
		if not early and not (st and st.get("status") == "waiting" and st.get("waitingFor") != "permission prompt"):
			return None
		out = subprocess.run(["tmux", "capture-pane", "-p", "-J", "-t", pane_of(root)], capture_output=True, text=True, timeout=5).stdout
	except (OSError, subprocess.SubprocessError):
		return None
	lines = [l.rstrip() for l in out.splitlines() if l.strip()][-40:]
	return {"text": "\n".join(lines), "trust": any("Yes, I trust this folder" in l for l in lines)} if lines else None


KEYS = {"enter": "Enter", "esc": "Escape", "up": "Up", "down": "Down", "1": "1", "2": "2"}


def press(root, data, key):
	"""The board's keys under the session's screen: type one key into its terminal, only while session_screen shows
	it. "trust" answers the trust question: it moves the cursor to Yes, wherever it starts, and confirms. Returns
	the error, or None."""
	screen = session_screen(root, data)
	if not screen:
		return "The session isn't waiting at its terminal any more"
	if key == "trust":
		rows = screen["text"].splitlines()
		at = next((i for i, l in enumerate(rows) if l.lstrip().startswith("❯")), None)
		yes = next((i for i, l in enumerate(rows) if "Yes, I trust this folder" in l), None)
		if at is None or yes is None:
			return "The trust question isn't on its screen any more"
		keys = ["Down" if yes > at else "Up"] * abs(yes - at) + ["Enter"]
	elif key in KEYS:
		keys = [KEYS[key]]
	else:
		return "unknown key"
	pane = pane_of(root)
	for k in keys:
		subprocess.run(["tmux", "send-keys", "-t", pane, k])
		time.sleep(0.2)
	return None


def read_tail(path):
	"""The last megabyte of a transcript, as lines: enough, one tool result rarely tops a megabyte."""
	with open(path, "rb") as f:
		f.seek(max(0, os.path.getsize(path) - 1048576))
		lines = f.read().decode(errors="replace").splitlines()
	return lines[1:] if os.path.getsize(path) > 1048576 else lines  # the first line of a cut tail is partial


def session_tail(root, who=None):
	"""(status, transcript path, its tail's lines) of the session on this board, or None. The board's page reads it
	once a request and hands it to session_step and session_context."""
	try:
		session = session_status(root, who)
		path = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{session['sessionId']}.jsonl"))[0]
		return session, path, read_tail(path)
	except (OSError, TypeError, KeyError, IndexError):
		return None


def session_error(tail):
	"""What ended the session's last turn when Claude Code could not reach the model: a usage limit, a lost connection,
	an expired login. {"text": Claude Code's own line, "login": only /login fixes it}, or None once the session works again."""
	if not tail or tail[0].get("status") not in ("idle", "shell"):  # shell: the turn ended, background shells still run
		return None
	for line in reversed(tail[2]):
		try:
			entry = json.loads(line)
		except ValueError:
			continue
		if not isinstance(entry, dict) or entry.get("isSidechain") or entry.get("type") not in ("assistant", "user"):
			continue
		if not entry.get("isApiErrorMessage"):
			return None
		content = (entry.get("message") or {}).get("content") or []
		text = " ".join(b.get("text", "") for b in content if isinstance(b, dict)).strip()
		return {"text": text or "Claude Code could not reach the model", "login": entry.get("error") == "authentication_failed"}
	return None


RETRIES = {}  # (board, who) -> (tries, time of the next one): a failed turn is retried after 10, 20, 40, then every 60 minutes


def retry_due(key, failed, now_):
	"""Whether to tell a session whose turn failed to carry on now. Forgets the session once it works again."""
	if not failed:
		RETRIES.pop(key, None)
		return False
	tries, at = RETRIES.get(key, (0, now_ + 600))
	if now_ < at:
		RETRIES.setdefault(key, (tries, at))
		return False
	RETRIES[key] = (tries + 1, now_ + min(600 * 2 ** (tries + 1), 3600))
	return True


WAKES = {}  # (board, who) -> [nudges sent, time of the next one, stuck]: see wake
WAKE_WAITS = (60, 240, 600)  # seconds a message waits unread before the first nudge, then between nudges: three in all


def unread_since(data, who=None):
	"""When the user wrote the oldest message that no watcher has handed to this session yet (a timestamp), or None.
	A PR's session reads its chat; the board's reads its own chat, the card comments and the question threads."""
	rows = [m for p in chats_for(data, who) for m in p.get("chat", [])]
	if not who:
		rows += [m for c in data["cards"] for m in open_comments(c)] + [m for q in data.get("interview", []) if "a" not in q for m in q.get("thread", [])]
	return min((parse(m["at"]).timestamp() for m in rows if m.get("open") and m.get("by") == "user" and not m.get("dispatched")), default=None)


def wake(key, since, idle, now_):
	"""Whether to nudge now a session that ended its turn without a watcher while messages wait for it (`since`:
	unread_since). A session can end a turn that way when its commands were refused for a while. After a nudge
	that didn't help, the chat counts as stuck and the hub lists it under "Needs you" (needs)."""
	if since is None:
		WAKES.pop(key, None)
		return False
	w = WAKES.setdefault(key, [0, since + WAKE_WAITS[0], False])
	w[2] = bool(idle and w[0] and now_ >= w[1])
	if not idle or now_ < w[1] or w[0] >= len(WAKE_WAITS):
		return False
	w[0] += 1
	w[1] = now_ + WAKE_WAITS[min(w[0], len(WAKE_WAITS) - 1)]
	return True


def retry_failed():
	"""A session stopped by a usage limit or a lost connection carries on by itself once that is over: the hub tells
	it to, and a try that fails again costs nothing. An expired login is left to the user. A session that sits idle
	on unread messages is nudged the same way (wake)."""
	while True:
		time.sleep(60)
		try:
			for row in hub_rows():
				root = row["board"]
				with board(root, write=False) as data:
					whos = [None] + [f"pr-{p['key']}" for p in data.get("prs", []) if p.get("started")] + ([VIDEO] if (data.get("video") or {}).get("started") else [])
					whos = [w for w in whos if live(root, data, w)]
					unread = {w: unread_since(data, w) for w in whos}
				for key in [k for k in list(WAKES) if k[0] == root and k[1] not in whos]:
					WAKES.pop(key, None)  # its session is gone: the board offers Resume instead
				for who in whos:
					err = session_error(session_tail(root, who))
					if not err and wake((root, who), unread[who], unread[who] is not None and session_idle(root, who), time.time()):
						nudge_session(root, who, auto=True)
					if retry_due((root, who), err and not err["login"], time.time()):
						tell(pane_of(root, who), CARRY_ON)
		except Exception as e:  # never take the hub down over a retry
			print(f"retry: {e}", flush=True)


_compactions = {}  # transcript path -> (bytes read, boundaries seen): each call reads only what was added


def compactions(path):
	"""How many times the session of this transcript compacted its context."""
	done, n = _compactions.get(path, (0, 0))
	if os.path.getsize(path) < done:
		done, n = 0, 0
	with open(path, "rb") as f:
		f.seek(done)
		for line in f:
			if not line.endswith(b"\n"):  # still being written
				break
			done += len(line)
			n += b'"subtype":"compact_boundary"' in line
	_compactions[path] = (done, n)
	return n


def context_tokens(lines):
	"""The tokens in a session's context now: what its newest answer was sent (new, cached and newly cached input)."""
	for line in reversed(lines):
		try:
			entry = json.loads(line)
		except ValueError:
			continue
		usage = (entry.get("message") or {}).get("usage") if isinstance(entry, dict) and entry.get("type") == "assistant" and not entry.get("isSidechain") else None
		if usage:
			n = sum(int(usage.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
			if n:  # an answer Claude Code wrote itself (an API error) counts nothing
				return n
	return None


def session_context(root, tail=None):
	"""How much the session on this board holds in its context: {"tokens", "compactions"}, or None."""
	tail = session_tail(root) if tail is None else tail
	tokens = context_tokens(tail[2]) if tail else None
	if not tokens:
		return None
	try:
		return {"tokens": tokens, "compactions": compactions(tail[1])}
	except OSError:
		return {"tokens": tokens}


def session_step(root, since=None, tail=None, who=None):
	"""What the session on this board is doing now, while it's busy: its last tool call, as {"text", "at"}, plus
	"steps": every tool call since `since` (the user's latest message), oldest first, the last 60 at most.
	`tail` is session_tail(root) when the caller has it already (() for no session)."""
	tail = session_tail(root, who) if tail is None else tail
	if not tail or tail[0].get("status") != "busy":
		return None
	lines = tail[2]
	steps = []
	for line in reversed(lines):
		try:
			entry = json.loads(line)
		except ValueError:
			continue
		content = (entry.get("message") or {}).get("content") if entry.get("type") == "assistant" else None
		calls = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_use"] if isinstance(content, list) else []
		try:
			before = since and entry.get("timestamp") and parse(entry["timestamp"]) < since
		except ValueError:
			before = False
		if before or len(steps) >= 60 or (calls and since is None and steps):
			break
		for call in reversed(calls):
			inp = call.get("input") or {}
			target = os.path.basename(str(inp.get("file_path") or inp.get("path") or ""))
			text = inp.get("description") or ("Agents are working on the cards" if call.get("name") == "Workflow" else f"{call.get('name')} {target}".strip())
			steps.append({"text": str(text)[:200], "at": entry.get("timestamp")})
	if not steps:
		return None
	steps.reverse()
	return {**steps[-1], "steps": steps}


def mid_turn(chat, status):
	"""The session replied in this chat and is still in that same turn: an "I'm on it" reply closed the message, but
	the work goes on. `status` is its Claude Code status file; statusUpdatedAt is when it last became busy."""
	last = chat[-1] if chat else None
	try:
		return bool(last and last.get("by") == "factory" and status and status.get("status") == "busy" and status["statusUpdatedAt"] / 1000 <= parse(last["at"]).timestamp())
	except (KeyError, TypeError, ValueError):
		return False


SESSION_STATES = {}  # (board, who) -> (when, state)


def session_state(root, data, who):
	"""A chat's own session as the board shows it. Nothing is asked of tmux or read from a transcript for a chat that
	never had a session or whose session is gone, and the answer is kept for 2 seconds: every open tab polls that often."""
	chat = chat_of(data, who)
	if not chat.get("started") and not os.path.exists(mark(root, who)):
		return {"live": False, "stopped": False}
	at, state = SESSION_STATES.get((root, who), (0, None))
	if time.time() - at < 2:
		return state
	if live(root, data, who):
		turn = mid_turn(chat.get("chat"), session_status(root, who))
		working = turn or any(m.get("open") and m.get("dispatched") for m in chat.get("chat", []))
		state = {"live": True, "stopped": False, "turn": turn, "idle": session_idle(root, who), "error": session_error(session_tail(root, who)), "compacting": session_compacting(root, who), "permit": session_permit(root, who), "step": session_step(root, chat_since(data, who), who=who) if working else None}
	else:
		state = {"live": False, "stopped": stopped(root, data, who, alive=False)}
	SESSION_STATES[(root, who)] = (time.time(), state)
	return state


def chat_since(data, who=None):
	"""When the user wrote the PR chat message the factory is on (the oldest still open; newer ones are queued
	behind it), or the factory's later "ready to try" reply to it: its steps are listed from there."""
	chats = [p.get("chat", []) for p in chats_for(data, who)]
	ats = [parse(m["at"]) for c in chats for m in c if m.get("open") and m.get("by") == "user"]
	if not ats:  # nothing open: a reply sent mid-turn (see mid_turn), and the steps since it
		return max([parse(c[-1]["at"]) for c in chats if c and c[-1].get("by") == "factory"], default=None)
	start = min(ats)
	return max([parse(m["at"]) for c in chats for m in c if m.get("by") == "factory" and parse(m["at"]) > start], default=start)


def live(root, data, who=None):
	"""Whether a factory session is on this board (or, with `who`, on that chat): its tmux pane still runs, or the hub
	opened it a moment ago, or, for a session outside tmux, it watched or asked lately."""
	try:
		pane_of(root, who)
		return True
	except OSError:
		pass
	started = ((chat_of(data, who) if who else data) or {}).get("started") or {}
	if started.get("at") and not started.get("error") and time.time() - parse(started["at"]).timestamp() < 120:
		return True
	# a watcher in tmux names its pane, and that pane is gone (a reboot, a closed terminal): the session is too
	try:
		return watched(root, who) and not open(mark(root, who)).read().startswith("%")
	except OSError:
		return False


def unasked_block(data, card):
	"""The card's latest tag when it is a block nobody has asked the user about yet: not reported to the session, and
	no open question on the board is about this card."""
	tag = (card.get("tags") or [None])[-1]
	if not tag or not str(tag.get("tag", "")).startswith("blocked") or tag.get("dispatched"):
		return None
	return None if any(q.get("card") == card["id"] and "a" not in q for q in data.get("interview", [])) else tag


def session_permit(root, who=None):
	"""The permission prompt the session on this board waits on, as the text it shows (what it wants to run and why), or
	None. Claude Code marks it in the session's status file; the text comes from its pane."""
	try:
		pane = pane_of(root, who)
		st = session_status(root, who) or {}
		if st.get("status") != "waiting" or st.get("waitingFor") != "permission prompt":
			return None
		lines = subprocess.run(["tmux", "capture-pane", "-p", "-J", "-t", pane], capture_output=True, text=True, timeout=5).stdout.splitlines()
	except (OSError, ValueError, subprocess.SubprocessError):
		return None
	# the prompt box: from the last full rule to its question; drop the dashed rules and the box edge
	top = max((i for i, l in enumerate(lines) if l.startswith("────")), default=-1)
	box = []
	for l in lines[top + 1:]:
		if "Do you want to proceed?" in l or l.strip().startswith("❯"):
			break
		l = l.strip().removeprefix("│").strip()
		if l and not l.startswith("╌") and not l.startswith("/permissions") and not l.startswith("Ask rule"):
			box.append(l)
	return "\n".join(box) or "A command, in its terminal"


def permit_session(root, allow, who=None):
	"""Answer the session's permission prompt: allow once, or deny. Returns an error or None."""
	if not session_permit(root, who):
		return "the roastery isn't waiting on a permission prompt"
	pane = pane_of(root, who)
	subprocess.run(["tmux", "send-keys", "-t", pane, "1" if allow else "Escape"])
	return None


def session_compacting(root, who=None):
	"""Whether the session on this board is compacting its context: Claude Code shows "Compacting conversation…" in
	its pane, and it goes quiet for a minute or two."""
	try:
		pane = pane_of(root, who)
		out = subprocess.run(["tmux", "capture-pane", "-p", "-t", pane], capture_output=True, text=True, timeout=5).stdout
	except (OSError, subprocess.SubprocessError):
		return False
	return "Compacting conversation…" in "\n".join(out.rstrip().splitlines()[-15:])


def session_idle(root, who=None):
	"""The session on this board ended its turn with nothing waiting on the board (no `ask` or `watch` running for
	it), so what the user writes there sits unread until something nudges it."""
	try:
		# session_status follows the pane to Claude, also when the hub's start script is the pane's process
		if (session_status(root, who) or {}).get("status") not in ("idle", "shell"):  # shell: the turn ended, background shells still run
			return False
		waiting = subprocess.run(["pgrep", "-af", r"board\.py (ask|watch)"], capture_output=True, text=True, timeout=5).stdout
	except (OSError, ValueError, subprocess.SubprocessError):
		return False
	here = os.path.abspath(root).rstrip("/")
	# a chat's own watcher (`--pr <key>`) keeps that chat's session busy, not the board's, and the other way round
	kind, _, key = (who or "").partition("-")
	mine = lambda line: f" --{kind} {key} " in line + " " if who else " --pr " not in line
	# only python running board.py: a claude whose prompt quotes the command matches the pattern too
	return not any(here in line and mine(line) and os.path.basename(line.split()[1]).startswith("python") for line in waiting.splitlines() if len(line.split()) > 1)


CARRY_ON = "The last turn stopped on an error from Claude Code, not from your work. Carry on from where you stopped."


PAUSE_SAY = "The user pressed Pause on the board. Pause the run now, as the build skill's \"To pause\" step says: stop the workflow and its agents, kill its leftover test processes, save uncommitted work and write RESUME.md. Don't commit or push half-done work. The board already shows the feature as paused. Keep `board.py watch` running, start nothing new, and wait: the board tells you when the user presses Resume."
UNPAUSE_SAY = "The user pressed Resume on the board. Carry on the run from where you paused it (RESUME.md, and resumeFromRunId for a workflow), and keep the board's status current."


def tell(pane, say):
	"""Type a line into a session's pane and send it."""
	subprocess.run(["tmux", "send-keys", "-t", pane, "-l", say])
	time.sleep(0.3)
	subprocess.run(["tmux", "send-keys", "-t", pane, "Enter"])


def nudge_session(root, who=None, auto=False):
	"""Tell an idle session on this board to pick up what waits for it. Returns an error or None. `auto`: the hub
	does it by itself (wake), not the user's Nudge button."""
	err = session_error(session_tail(root, who))
	if err and not err["login"] and not auto:  # the Try again button of a failed turn: the same words as the hub's own retry
		return tell(pane_of(root, who), CARRY_ON)
	if not session_idle(root, who):
		return "the roastery is already on it, or no session here can be nudged"
	pane = pane_of(root, who)
	why = "Your turn ended with no watcher running, and the user has written since" if auto else "The user pressed Nudge"
	say = (f"{why} on the board at {root}: something there waits for you. Run `board.py ask --board {root}` "
		"(or its watcher) to pick it up, and keep it running while a question or message is open.")
	if who:
		say = f"{why} in your chat on the board at {root}: a message there waits for you. Run `{watch_cmd(root, who)}` in the background to pick it up, read it before you go on with other work, and keep the watcher running."
	return tell(pane, say)


def watched(root, who=None):
	"""Whether a factory session watched this board in the last half hour. A session stops its watcher while it
	handles an event, so a shorter window would start a second session beside a busy one."""
	try:
		return time.time() - os.path.getmtime(mark(root, who)) < 1800
	except OSError:
		return False


SAYS_TERMINAL = re.compile(r"\b(run|paste|type)\b[^.\n]*\bterminal\b", re.I)


def bang_commands(text):
	"""The `! command`s of a chat message, in order: each fenced block that starts with "! ", and each line outside
	a fence that does (sessions forget the fence). PrPanel.vue's `runs` counts them the same way."""
	out = []
	for block, line in re.findall(r"```[^\n]*\n(.*?)```|^(! [^\n]+)$", text or "", re.S | re.M):
		block = (block or line).strip()
		if block.startswith("! "):
			out.append(re.sub(r"\s*\n\s*", " && ", re.sub(r"\\\n\s*", " ", block[2:].strip())))
	if not out and SAYS_TERMINAL.search(text or ""):  # the session left out the "! ": every fenced block, and every line that is one `code` span
		out = [re.sub(r"\s*\n\s*", " && ", (block or line).strip()) for block, line in re.findall(r"```[^\n]*\n(.*?)```|^\s*`([^`\n]+)`\s*$", text, re.S | re.M)]
	return out


def lacks_bang(text):
	"""A reply that tells the user to run something in the terminal, with no `! command` for the chat to put a button under."""
	return bool(SAYS_TERMINAL.search(text or "")) and not bang_commands(text)


def push_command(cmd, root, key):
	"""(folder, force) when a chat command is this board's own `push` of PR `key`, which the Push button runs
	without a terminal; None for any other command. PrPanel.vue's `runs` matches the same shape."""
	m = re.fullmatch(r"cd (\S+) && python3 \S*board\.py push --board (\S+) --key (\S+)( --force)?", cmd or "")
	if m and m.group(3) == key and os.path.realpath(os.path.expanduser(m.group(2))) == os.path.realpath(root):
		return os.path.expanduser(m.group(1)), bool(m.group(4))


def board_for(fid):
	row = next((r for r in hub_rows() if r["fid"] == fid), None)
	if row is None:
		raise LookupError(f"no feature {fid!r}")
	return row["board"]


class Handler(BaseHTTPRequestHandler):
	"""The frappe-ui app at / and /f/<fid>, its JSON at /api/hub and /api/f/<fid>, and board shots."""

	def log_message(self, *args):
		pass

	def do_GET(self):
		path = unquote(urlparse(self.path).path)
		try:
			if path == "/api/benches":
				return self.reply(200, {"benches": benches_detail()})
			if path == "/api/rules":
				return self.reply(200, {"rules": rules_for()})
			if path == "/api/hub":
				return self.reply(200, {"features": [summary(r) for r in hub_rows()], "now": now()})
			m = re.fullmatch(r"/api/f/([a-z0-9-]+)", path)
			if m:
				with board(board_for(m.group(1)), write=False) as data:
					root = board_for(m.group(1))
					pages = [n for n in ("architecture.html", "ui-matrix.html") if os.path.isfile(os.path.join(root, n))]
					for c in data["cards"]:
						c["working"] = [w | pace(root, w) for w in c.get("working", [])]
					for p in data.get("prs", []):
						p["loop"], p["review"] = loop_status(p), review_of(p)
					tail = session_tail(root) or ()  # one transcript read for the step, the Now line and the context
					turn = mid_turn((data.get("master") or {}).get("chat"), tail and tail[0])
					working = turn or any(c.get("open") and c.get("dispatched") for p in chats_for(data) for c in p.get("chat", []))
					for p in data.get("prs", []):
						p["session"] = session_state(root, data, f"pr-{p['key']}")
					if data.get("video"):
						data["video"]["session"] = session_state(root, data, VIDEO)
					data["can_video"], data["video_presets"] = can_video(data), video_presets(data)
					doing = session_step(root, tail=tail)
					return self.reply(200, {**data, "fid": m.group(1), "columns": COLUMNS, "state": state_of(data, bool(doing)), "turn": turn, "board": os.path.abspath(root), "run_url": os.environ.get("ROASTERY_TERMINAL_URL"), "error": session_error(tail), "pages": pages, "no_show": no_show(root, data), "screen": session_screen(root, data), "project": project_of(root), "live": (alive := live(root, data)), "stopped": stopped(root, data, alive=alive), "idle": session_idle(root), "compacting": session_compacting(root), "permit": session_permit(root), "step": session_step(root, chat_since(data), tail) if working else None, "now": doing, "context": session_context(root, tail), "prs": [pr_view(root, p) for p in data.get("prs", [])]})
			m = re.fullmatch(r"/api/f/([a-z0-9-]+)/pr-chat", path)
			if m:
				q = parse_qs(urlparse(self.path).query)
				with board(board_for(m.group(1)), write=False) as data:
					pr = next((p for p in data.get("prs", []) if p["key"] == q.get("key", [""])[0]), None)
				if not pr:
					return self.reply(404, {"error": "no such PR"})
				limit = q.get("limit", ["100"])[0]
				return self.reply(200, {"messages": earlier_chat(pr.get("chat", []), q.get("before", [""])[0], min(int(limit), 500) if limit.isdigit() else 100)})
			m = re.fullmatch(r"/api/f/([a-z0-9-]+)/stats", path)
			if m:
				return self.reply(200, stats(board_for(m.group(1))))
			m = re.fullmatch(r"/f/([a-z0-9-]+)/(shots/.+|videos/.+|architecture\.html|ui-matrix\.html)", path)
			if m:
				root = os.path.realpath(board_for(m.group(1)))
				file = os.path.realpath(os.path.join(root, m.group(2)))
				if not file.startswith(root + os.sep):
					return self.reply(404, {"error": "not found"})  # serve the board's shots, never the rest of the repo
				return self.file(file)
			if path.startswith("/assets/"):
				file = os.path.realpath(os.path.join(DIST, path.lstrip("/")))
				return self.file(file) if file.startswith(DIST + os.sep) else self.reply(404, {"error": "not found"})
			m = re.fullmatch(r"/preview/([a-z0-9-]+)(?:/([A-Za-z0-9_.-]+))?", path)
			if m:
				query = urlparse(self.path).query
				return self.preview(m.group(1), m.group(2), "retry" in query, "current" in query)
			if path in ("/", "/rules") or re.fullmatch(r"/f/[a-z0-9-]+/?", path):
				return self.file(os.path.join(DIST, "index.html"))  # the app routes / and /f/<fid> itself
			return self.reply(404, {"error": "not found"})
		except LookupError as e:
			return self.reply(404, {"error": str(e)})

	def do_POST(self):
		# JSON only and same origin: a drive-by page can't post here without a CORS preflight we never answer
		origin = self.headers.get("Origin")
		if self.headers.get("Content-Type", "").split(";")[0] != "application/json" or (origin and origin != f"http://{self.headers.get('Host')}"):
			return self.reply(403, {"error": "forbidden"})
		if urlparse(self.path).path == "/api/new":
			try:
				body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10_000)) or b"{}")
				feature = str(body.get("feature", "")).strip()
				if not feature or len(feature) > 120:
					return self.reply(400, {"error": "give the feature a name, up to 120 characters"})
				return self.reply(200, {"fid": new_feature(feature, str(body.get("bench", "")), [str(a) for a in (body.get("apps") or ([body["app"]] if body.get("app") else [])) if a])})
			except (LookupError, ValueError) as e:
				return self.reply(400, {"error": str(e)})
		if urlparse(self.path).path == "/api/move":  # the header's Change bench
			body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10_000)) or b"{}")
			try:
				return self.reply(200, move_feature(str(body.get("fid", "")), str(body.get("bench", "")), bool(body.get("check"))))
			except (LookupError, ValueError, OSError) as e:
				return self.reply(409, {"error": str(e)})
		if urlparse(self.path).path in ("/api/archive", "/api/complete"):  # the sidebar's menu: an archived or completed feature moves to its own section
			flag = "archived" if self.path.endswith("archive") else "completed"
			body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10_000)) or b"{}")
			with locked_json(HUB, lambda: {"features": []}) as hub:
				row = next((f for f in hub["features"] if f["fid"] == body.get("fid")), None)
				if not row:
					return self.reply(400, {"error": "no such feature"})
				row[flag] = body.get("on") is not False
			return self.reply(200, {flag: row[flag]})
		if urlparse(self.path).path == "/api/rules":  # the Rules page: add, edit or remove one
			try:
				body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10_000)) or b"{}")
				change_rule(str(body.get("action", "")), body.get("id"), body.get("text"), body.get("scope"), "user", body.get("off"))
				return self.reply(200, {"rules": rules_for()})
			except (LookupError, ValueError) as e:
				return self.reply(400, {"error": str(e)})
		m = re.fullmatch(r"/api/f/([a-z0-9-]+)/(note|comment|move|ready|pr-ready|pr-chat|pr-step|pr-stop|answer|plan|resume|discuss|nudge|permit|revive|master-chat|master-stop|run|push|show|key|pause|unpause|video-chat|video-stop|video-new|video-record|video-delete)", urlparse(self.path).path)
		if not m:
			return self.reply(404, {"error": "not found"})
		try:
			size = int(self.headers.get("Content-Length") or 0)
			if size > 50_000_000:
				return self.reply(413, {"error": "too large"})
			body = json.loads(self.rfile.read(size) or b"{}")
			root = board_for(m.group(1))
			if m.group(2) == "nudge":  # outside the board lock: it only types into the session's pane
				err = nudge_session(root, who_of(body))
				return self.reply(409, {"error": err}) if err else self.reply(200, {"ok": True})
			if m.group(2) == "permit":  # the same: it answers the prompt in the session's pane
				err = permit_session(root, bool(body.get("allow")), who_of(body))
				return self.reply(409, {"error": err}) if err else self.reply(200, {"ok": True})
			if m.group(2) == "push":  # the chat's Push button: the session may not push (a reviewer's rule, auto mode), the user may
				key, cid, n = str(body.get("key") or ""), str(body.get("cid") or ""), body.get("n")
				with board(root, write=False) as data:
					pr = next((p for p in data.get("prs", []) if p["key"] == key), None)
					msg = next((c for c in (pr or {}).get("chat", []) if c["cid"] == cid and c.get("by") == "factory"), None)
				cmds = bang_commands(msg and msg["text"])
				found = push_command(cmds[n], root, key) if isinstance(n, int) and 0 <= n < len(cmds) else None
				if not found:
					return self.reply(400, {"error": "that message has no push of this pull request"})
				cmd = f"python3 {shlex.quote(os.path.abspath(__file__))} push --board {shlex.quote(root)} --key {shlex.quote(key)}{' --force' if found[1] else ''}"
				try:  # a login shell, as the session has: pre-commit, gh and the git credentials are on its PATH
					r = subprocess.run(["zsh", "-ilc", f"cd {shlex.quote(found[0])} && {cmd}"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=900)
					rc, out = r.returncode, r.stdout + r.stderr
				except subprocess.TimeoutExpired:
					rc, out = 124, "no answer after 15 minutes"
				tail = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", "\n".join(out.strip().splitlines()[-25:]))[-3000:]
				text = f"I pressed Push on the board. It {'finished' if rc == 0 else f'failed (exit {rc})'}." + (f"\nLast lines:\n````\n{tail}\n````" if tail else "")
				import urllib.request
				req = urllib.request.Request(f"http://127.0.0.1:{self.server.server_address[1]}/api/f/{m.group(1)}/pr-chat", data=json.dumps({"key": key, "text": text}).encode(), headers={"Content-Type": "application/json"}, method="POST")
				urllib.request.urlopen(req, timeout=10)  # as a chat message, so the session carries on from the result
				return self.reply(200, {"ok": True}) if rc == 0 else self.reply(409, {"error": (tail.splitlines() or ["the push failed"])[-1][:300]})
			if m.group(2) == "run":  # a Mac opens a terminal with the chat's command typed (`run` below) and the user's Enter runs it; with no desktop the press runs it, out of sight in tmux
				key, cid, n = str(body.get("key") or ""), str(body.get("cid") or ""), body.get("n")
				if not (re.fullmatch(r"[A-Za-z0-9_.-]+", key) and re.fullmatch(r"m[0-9]+", cid) and isinstance(n, int)):
					return self.reply(400, {"error": "bad request"})
				if sys.platform != "darwin":  # the press runs it, so one press per command: the chat shows it as run
					with board(root) as data:
						msg = next((c for p in data.get("prs", []) if p["key"] == key for c in p.get("chat", []) if c["cid"] == cid), None)
						if not msg or n in msg.get("ran", []):
							return self.reply(409, {"error": "That command was already run from the board." if msg else "That message isn't in the chat any more."})
						msg["ran"] = msg.get("ran", []) + [n]
				script = os.path.join(root, f"run-{key}.sh")
				with open(script, "w") as f:
					f.write(f"#!/bin/zsh -il\n{'' if sys.platform == 'darwin' else 'export ROASTERY_RUN_GO=1\n'}exec python3 {shlex.quote(os.path.abspath(__file__))} run --fid {m.group(1)} --key {key} --cid {cid} --n {n}\n")
				os.chmod(script, 0o755)
				out = open_terminal(script, window=True)  # the user types in this one
				return self.reply(500, out) if out.get("error") else self.reply(200, ({"attach": f"tmux attach -t {out['tmux']}"} if sys.platform == "darwin" else {"running": True}) if out.get("tmux") else {})
			if m.group(2) == "key":  # a key into the session's terminal, under the screen the board shows (press)
				with board(root, write=False) as data:
					pass
				err = press(root, data, str(body.get("key") or ""))
				return self.reply(409, {"error": err}) if err else self.reply(200, {"ok": True})
			if m.group(2) == "show":  # the session runs out of sight in tmux: a window on it (a Mac), or the command that shows it
				try:
					name = subprocess.run(["tmux", "display-message", "-p", "-t", pane_of(root, who_of(body)), "#{session_name}"], capture_output=True, text=True, timeout=5).stdout.strip()
				except (OSError, subprocess.SubprocessError):
					name = ""
				if not name:
					return self.reply(409, {"error": "This session doesn't run in tmux: look for its terminal window"})
				attach = f"tmux attach -t {shlex.quote(name)}"
				if sys.platform != "darwin":
					return self.reply(200, {"attach": attach})
				script = os.path.join(root, "show.sh")
				with open(script, "w") as f:
					f.write(f"#!/bin/zsh -il\nexec {attach}\n")
				os.chmod(script, 0o755)
				out = open_terminal(script, window=True)
				return self.reply(500, out) if out.get("error") else self.reply(200, {})
			with board(root) as data:
				if m.group(2) == "note":  # the Decisions dialog: add, remove, or move one to the other list
					change_note(data, str(body.get("action", "")), body.get("id"), body.get("kind"), body.get("text"), by="user")
					return self.reply(200, {"notes": data["notes"]})
				if m.group(2) == "ready":
					prs = data.setdefault("prs", [])
					if data.get("ready") and not any(p["state"] == "failed" for p in prs):
						return self.reply(409, {"error": "already marked ready"})
					review = body.get("review") if isinstance(body.get("review"), dict) else {}
					default = body.get("default") is not False
					for p in prs:
						if p["state"] in ("planned", "failed"):
							p.update(state="requested", at=now(), draft=review.get(p["key"], default) is False)
							p.pop("note", None)
							p.setdefault("log", []).append({"at": p["at"], "state": "requested", **({"note": "as a draft"} if p["draft"] else {})})
					data["ready"] = {"at": now(), "draft": not default}  # no planned PRs: the orchestrator decides the split
					touch(data)
					return self.reply(200, {"ready": data["ready"], "prs": prs})
				if m.group(2) == "pr-ready":
					pr = next((p for p in data.get("prs", []) if p["key"] == body.get("key")), None)
					if not pr or pr["state"] != "draft" or pr.get("undraft"):
						return self.reply(409, {"error": "that PR isn't a draft waiting to be marked ready"})
					if any(find(data, c)["column"] != "Done" for c in pr.get("cards", [])):
						return self.reply(409, {"error": "its cards aren't built yet"})
					pr["undraft"] = {"at": now()}
					pr.setdefault("log", []).append({"at": pr["undraft"]["at"], "state": "draft", "event": "marked-ready"})
					touch(data)
					return self.reply(200, {"pr": pr})
				kind = m.group(2).split("-")[0]  # the board's chat with the master works as a PR's does
				if m.group(2) in ("pr-chat", "master-chat", "video-chat"):
					pr = data.setdefault("master", {"key": "master", "title": "Chat", "chat": []}) if kind == "master" else video_of(data) if kind == "video" else chat_of(data, f"pr-{body.get('key')}")
					text = str(body.get("text", "")).strip()
					images = decode_images(body.get("images"))
					if not pr or not (text or images):
						return self.reply(400, {"error": "write a message" if pr else "no such PR"})
					chat = pr.setdefault("chat", [])
					row = {"cid": f"m{len(chat) + 1}", "by": "user", "text": text[:5000], "at": now(), "open": True}
					if body.get("mode") == "discuss":  # talk, don't build: the watcher passes it on
						row["mode"] = "discuss"
					if kind == "video":  # each video has its own thread; one session answers them all
						if not any(i["vid"] == body.get("vid") for i in pr.get("items", [])):
							return self.reply(400, {"error": "no such video"})
						row["video"] = body["vid"]
					if images:
						row["images"] = save_images(root, f"shots/{kind}-{re.sub(r'[^A-Za-z0-9_-]', '-', pr['key'])}/chat-{row['cid']}", images)
					chat.append(row)
					# its session answers it (the PR's own, or the master): start that one (or carry it on) when none is live
					who = session_of(data, kind, pr)
					if not live(root, data, who):
						revive(root, data, who)
					touch(data)
					return self.reply(200, {"message": row})
				if m.group(2) == "pr-step":  # a tick on a checklist; the watcher tells the session once all are done
					pr = next((p for p in data.get("prs", []) if p["key"] == body.get("key")), None)
					msg = tick_step((pr or {}).get("chat", []), body.get("cid"), body.get("n"), body.get("done"))
					touch(data)
					return self.reply(200, {"message": msg})
				if m.group(2) in ("pr-stop", "master-stop", "video-stop"):
					pr = chat_of(data, f"{kind}-{body.get('key')}")
					say = f"board.py chat --board {root} --say ..." if kind == "master" else f"board.py video --board {root} --say ..." if kind == "video" else f"board.py pr --board {root} --key {pr['key']} --say ..." if pr else ""
					working = [m for m in (pr or {}).get("chat", []) if m.get("open")]
					if not working:
						return self.reply(409, {"error": "the roastery isn't working on anything in this chat"})
					err = stop_session(root, f"The user pressed Stop in the board's chat of {'PR ' + pr['key'] if kind == 'pr' else 'the feature videos' if kind == 'video' else 'the orchestrator'}. Stop what you were doing for it and don't start the rest. Don't commit or push half-done work: leave it uncommitted and say so. Then say in that chat what you stopped and where the branch is ({say}), and start the watcher again.", session_of(data, kind, pr))
					if err:
						return self.reply(409, {"error": err})
					for m in working:
						m.pop("open", None)
					chat = pr["chat"]
					chat.append({"cid": f"m{len(chat) + 1}", "by": "user", "text": "Stop", "stop": True, "at": now()})
					touch(data)
					return self.reply(200, {"pr": pr})
				if m.group(2) == "plan":  # the user's own plan in place of the interview: cards from it, then wait for their go
					text = str(body.get("text", "")).strip()
					if not text or len(text) > 200_000:
						return self.reply(400, {"error": "paste or attach a plan" if not text else "that plan is too long (200,000 characters at most)"})
					if data["cards"]:
						return self.reply(409, {"error": "this feature already has cards: comment on them instead"})
					with open(os.path.join(root, "plan.md"), "w") as f:
						f.write(text + "\n")
					data["plan"] = {"text": text, "at": now()}
					for q in data.get("interview", []):
						if "a" not in q:  # a session waiting in `ask` gets this and reads the plan
							q.update(a="See the shared plan (plan.md on the board).", answered=now())
					if not watched(root):
						data["started"] = start_session(root, data, f"/roastery:build {data.get('feature', '')}. The user shared their plan on the board at {root} ({root}/plan.md) (`cli ask --board {root}` prints the interview so far): follow the skill's plan steps, then wait for their go before building.")
					touch(data)
					return self.reply(200, {"plan": data["plan"], "started": data.get("started")})
				if m.group(2) == "discuss":  # the user talks a question through; it stays open
					q = next((q for q in data.get("interview", []) if q["qid"] == body.get("qid") and "a" not in q), None)
					text = str(body.get("text", "")).strip()
					images = decode_images(body.get("images"))
					if not q or not (text or images):
						return self.reply(409 if not q else 400, {"error": "that question is already answered" if not q else "write a message"})
					row = {"by": "user", "text": text[:5000], "at": now(), "open": True}
					if images:
						row["images"] = save_images(root, f"shots/interview/{re.sub(r'[^A-Za-z0-9_-]', '-', q['qid'])}-t{len(q.get('thread', [])) + 1}", images)
					q.setdefault("thread", []).append(row)
					if not live(root, data):  # as a chat message: nobody is here to read it, so start the session (or carry it on)
						revive(root, data)
					touch(data)
					return self.reply(200, {"question": q})
				if m.group(2) == "video-new":  # Generate video: the video session storyboards it, then waits for Record
					prompt = str(body.get("text", "")).strip()[:3000]
					if not prompt:
						return self.reply(400, {"error": "say what the video should show"})
					if not can_video(data):
						return self.reply(409, {"error": "every card has to be Done before a video"})
					items = video_of(data)["items"]
					vid = f"v{max([int(i['vid'][1:]) for i in items] or [0]) + 1}"
					items.append({"vid": vid, "prompt": prompt, "state": "planning", "at": now()})
					video_ask(root, data, f"New feature video {vid}. What it should show: {prompt}", vid)
					touch(data)
					return self.reply(200, {"vid": vid})
				if m.group(2) in ("video-record", "video-delete"):
					items = video_of(data)["items"]
					item = next((i for i in items if i["vid"] == body.get("vid")), None)
					if not item:
						return self.reply(400, {"error": "no such video"})
					if m.group(2) == "video-delete":
						items.remove(item)
						file = os.path.realpath(os.path.join(root, item.get("file") or "videos/none"))
						if file.startswith(os.path.realpath(os.path.join(root, "videos")) + os.sep) and os.path.isfile(file):
							os.remove(file)
					elif item["state"] not in ("storyboard", "failed"):  # failed: the card's Retry
						return self.reply(409, {"error": "this video has no storyboard waiting"})
					else:
						item.update(state="recording", step="Starting", stage="preview", recording_at=now())
						for s in item.get("shots") or []:
							s.pop("updated", None)  # the user has seen the changes and approved
						item.pop("error", None)
						video_ask(root, data, f"Record video {item['vid']} as its storyboard says. With every step, say the stage and the minutes left for the whole video: --stage preview|record|render --left <minutes>.", item["vid"])
					touch(data)
					return self.reply(200, {"ok": True})
				if m.group(2) == "pause":  # the header's Pause: the session stops the run and waits; Resume (unpause) carries it on
					if data.get("state") in ("paused", "done"):
						return self.reply(409, {"error": f"this feature is already {data['state']}"})
					if live(root, data):
						err = stop_session(root, PAUSE_SAY)
						if err:
							return self.reply(409, {"error": err})
					data.update(state="paused", status="Paused from the board", status_at=now())
					for c in data["cards"]:
						c["working"] = []
					touch(data)
					return self.reply(200, {"state": "paused"})
				if m.group(2) == "unpause":
					if data.get("state") != "paused":
						return self.reply(409, {"error": "this feature is not paused"})
					if live(root, data):
						tell(pane_of(root), UNPAUSE_SAY)
					else:
						started = revive(root, data)
						if started.get("error"):
							return self.reply(500, {"error": f"The terminal didn't open: {started['error']}"})
					data.update(state="running", status="Resumed from the board", status_at=now())
					touch(data)
					return self.reply(200, {"state": "running"})
				if m.group(2) == "resume":  # every answer is in and no session is left to read them
					if live(root, data):
						return self.reply(409, {"error": "a roastery session is already on this board"})
					data["started"] = start_session(root, data, f"/roastery:build {data.get('feature', '')}. Continue planning on the board at {root}: `cli ask --board {root}` prints the interview so far. Pick up where it stopped, as the skill's scope steps say.")
					touch(data)
					return self.reply(200, {"started": data["started"]})
				if m.group(2) == "revive":  # the session died with work waiting: carry it on, or start a fresh one
					who = who_of(body)
					if who and not chat_of(data, who):
						return self.reply(400, {"error": "no such chat"})
					if live(root, data, who):
						return self.reply(409, {"error": "a session is already running here"})
					started = revive(root, data, who)
					touch(data)
					return self.reply(500, {"error": f"The terminal didn't open: {started['error']}"}) if started.get("error") else self.reply(200, {"started": started})
				if m.group(2) == "answer":
					q = next((q for q in data.get("interview", []) if q["qid"] == body.get("qid") and "a" not in q), None)
					text = str(body.get("text", "")).strip()
					if not q or not text:
						return self.reply(409, {"error": "that question is already answered"} if not q else {"error": "write an answer"})
					images = decode_images(body.get("images"))
					q.update(a=text[:5000], answered=now(), unheard=True)
					if images:
						q["images"] = save_images(root, f"shots/interview/{re.sub(r'[^A-Za-z0-9_-]', '-', q['qid'])}", images)
					for msg in q.get("thread", []):  # the answer settles the thread
						msg.pop("open", None)
					if q["qid"] == "q1" and not data.get("started") and not data["cards"]:  # the brief is in: start the session that asks the rest
						data["started"] = start_session(root, data)
					touch(data)
					return self.reply(200, {"question": q, "started": data.get("started")})
				card = find(data, str(body.get("id", "")))
				if m.group(2) == "comment":
					row = add_comment(card, "user", body.get("text"), images=decode_images(body.get("images")), root=root)
					if body.get("mode") in ("full", "discuss"):  # full: the whole review line, not the fast lane; discuss: talk, don't build
						row["mode"] = body["mode"]
					if not watched(root):
						last = data.get("chat_session", {}).get("at")
						if not last or (datetime.now().astimezone() - parse(last)).total_seconds() > 1800:
							data["chat_session"] = start_session(root, data, f"/roastery:build The user commented on a card on the board at {root}. Read {root}/RESUME.md if it exists, start its watcher in the background (board.py watch --board {root}) and handle what it reports, as the skill's comment loop says.")
					if body.get("pin"):
						row["pin"] = pin_of(card, body["pin"])
					if body.get("column"):
						card["column"] = column(body["column"])
					result = {"comment": row, "column": card["column"]}
				else:
					# by hand a card only changes place inside its column: the column says what the roastery's work
					# did, and a hand move would tell no agent anything. A comment is how the user sends a card back.
					if column(body.get("column")) != card["column"]:
						raise LookupError("The roastery moves cards between columns as it works. To send a card back, comment on it")
					# the board UI drops a card at a spot: before the index-th other card of that column
					if isinstance(body.get("index"), int):
						others = [c for c in data["cards"] if c["column"] == card["column"] and c is not card]
						data["cards"].remove(card)
						at = others[body["index"]] if 0 <= body["index"] < len(others) else None
						data["cards"].insert(data["cards"].index(at) if at else len(data["cards"]), card)
					result = {"column": card["column"]}
				touch(data, card)
		except (LookupError, ValueError) as e:
			return self.reply(400, {"error": str(e)})
		self.reply(200, result)

	def file(self, path):
		if not os.path.isfile(path):
			msg = "UI not built: run `yarn install && yarn build` in the skill's ui/ folder" if path.startswith(DIST) else "not found"
			return self.reply(404, {"error": msg})
		raw = open(path, "rb").read()
		rng = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
		if rng and (rng.group(1) or rng.group(2)) and raw:  # a video player asks for parts; Safari plays nothing without them
			size = len(raw)
			start = int(rng.group(1)) if rng.group(1) else max(0, size - int(rng.group(2)))
			end = min(int(rng.group(2)), size - 1) if rng.group(1) and rng.group(2) else size - 1
			if start > end:
				return self.reply(416, {"error": "range not satisfiable"})
			raw = raw[start : end + 1]
			self.send_response(206)
			self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
		else:
			self.send_response(200)
		self.send_header("Accept-Ranges", "bytes")
		self.send_header("Content-Type", mimetypes.guess_type(path)[0] or "application/octet-stream")
		self.send_header("Content-Length", str(len(raw)))
		self.send_header("Cache-Control", "no-store")
		self.end_headers()
		self.wfile.write(raw)

	def redirect(self, to):
		self.send_response(302)
		self.send_header("Location", to)
		self.end_headers()

	def preview(self, fid, key, retry, current=False):
		"""A preview site (scripts/preview.py), built on the first click, then each click logs you in: a PR's own with
		`key`, the whole feature's without."""
		import html
		import socket

		import preview as pv

		root = board_for(fid)
		with board(root, write=False) as data:
			pr = next((p for p in data.get("prs", []) if p["key"] == key), None)
		if key is None:
			plan = feature_preview(root, data, fid)
			if isinstance(plan, str):
				return self.page(404, "No preview", html.escape(plan))
			name, bench, app, branch, withs = plan
			title = data.get("feature") or fid
		else:
			if not pr or not pr.get("branch"):
				return self.page(404, "No preview", "This PR has no branch on the board yet.")
			app, bench, branch, withs = pr_app(root, pr, data), bench_of(root), pr["branch"], {}
			if not bench or not os.path.isdir(os.path.join(bench, "apps", app)):
				return self.page(404, "No preview", f"Couldn't find the bench with {app} for {html.escape(project_of(root))}.")
			name = slug(f"{fid}-{key}")
			title = f"PR #{pr['number']} {pr.get('title', '')}" if pr.get("number") else pr.get("title", key)
		state = pv.load(name)
		tip = git_out(os.path.join(bench, "apps", app), "rev-parse", "-q", "--verify", f"refs/heads/{branch}")
		building = state.get("status") == "building" and pv.alive(state.get("upid"))
		serving = pv.running(state)
		if serving and (current or not building and (not tip or state.get("sha") == tip) and not with_moved(state, withs)):
			# the page's own host: the Mac's ssh tunnel forwards the preview ports (8100-8109) to localhost too
			host = self.headers.get("Host", "").rsplit(":", 1)[0] or socket.gethostname()
			r = subprocess.run([sys.executable, pv.__file__, "login", "--name", name, "--host", host], capture_output=True, text=True)
			if r.returncode == 0:
				self.send_response(302)
				self.send_header("Location", r.stdout.strip())
				self.send_header("Content-Length", "0")
				self.end_headers()
				return
			state.update(status="failed", error=r.stderr.strip()[-800:])
		old = f'<p><a href="?current=1">Open the current version ({html.escape(state.get("sha", "")[:9])}) now</a></p>' if serving else ""
		if state.get("status") == "failed" and not retry and not building:
			return self.page(500, f"Preview of {title} failed", f"<pre>{html.escape(state.get('error', ''))}</pre><p>Log: {html.escape(pv.path(name, 'up.log'))}</p><p><a href=\"?retry=1\">Try again</a></p>{old}")
		if not building:
			start_preview(name, bench, app, branch, withs)
			time.sleep(1)
			state = pv.load(name)
		if state.get("sha"):
			heading, note = f"Updating the preview of {title}", f"<p>Moving it to the branch's latest commit{f' ({tip[:9]})' if tip else ''}; this page opens it when it's ready.</p>"
		else:
			heading, note = f"Preparing the preview of {title}", "<p>The first time takes about two minutes: the branch's UI is built and a copy of the test site is migrated.</p>"
		return self.page(200, heading, f"<p>{html.escape(state.get('step') or 'Starting')}…</p>{note}{old}", refresh=f"/preview/{fid}/{key}" if key else f"/preview/{fid}")

	def page(self, status, title, body, refresh=None):
		import html

		raw = f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{html.escape(title)}</title>{f'<meta http-equiv="refresh" content="3;url={refresh}">' if refresh else ''}
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:640px;margin:15vh auto;padding:0 16px;color:#222}}pre{{white-space:pre-wrap;background:#f4f4f4;padding:12px;border-radius:6px;font-size:12px}}@media(prefers-color-scheme:dark){{body{{background:#171717;color:#ddd}}pre{{background:#262626}}a{{color:#8ab4ff}}}}</style>
<h2>{html.escape(title)}</h2>{body}""".encode()
		self.send_response(status)
		self.send_header("Content-Type", "text/html; charset=utf-8")
		self.send_header("Content-Length", str(len(raw)))
		self.end_headers()
		self.wfile.write(raw)

	def reply(self, status, payload):
		raw = json.dumps(payload).encode()
		self.send_response(status)
		self.send_header("Content-Type", "application/json")
		# a board is polled every 2 seconds and can be half a megabyte: unpacked, one open tab fills a slow link (a tunnel, a phone)
		if len(raw) > 1024 and "gzip" in self.headers.get("Accept-Encoding", ""):
			raw = gzip.compress(raw, 5)
			self.send_header("Content-Encoding", "gzip")
		self.send_header("Content-Length", str(len(raw)))
		self.end_headers()
		self.wfile.write(raw)


def push_pr(root, key, force=False):
	"""Pushes a PR's branch from the current repo once CI's pre-commit hooks pass on all it changes; rebases and cherry-picks skip them."""
	with board(root, write=False) as data:
		pr = next((p for p in data.get("prs", []) if p["key"] == key), None)
		stacked = bool(pr and (pr.get("on") or any(p.get("on") == key for p in data.get("prs", []))))
	if not pr or not pr.get("branch"):
		raise LookupError(f"no PR {key!r} with a branch on this board")
	git = lambda *args: subprocess.run(["git", *args], capture_output=True, text=True)
	if git("branch", "--show-current").stdout.strip() != pr["branch"]:
		raise LookupError(f"check out {pr['branch']} first")
	remote = "upstream" if git("remote", "get-url", "upstream").returncode == 0 else "origin"
	base = pr.get("base") or "develop"
	if git("fetch", "-q", remote, base).returncode:
		raise LookupError(f"couldn't fetch {remote}/{base}")
	top = git("rev-parse", "--show-toplevel").stdout.strip()
	if os.path.isfile(os.path.join(top, ".pre-commit-config.yaml")):
		if subprocess.run(["pre-commit", "run", "--from-ref", f"{remote}/{base}", "--to-ref", "HEAD"]).returncode:
			raise LookupError("not pushed: the pre-commit hooks CI runs changed or rejected files above. Commit the fixes (style: ...) and push again")
	semgrep(top, git("merge-base", f"{remote}/{base}", "HEAD").stdout.strip())
	lease = [f"--force-with-lease={pr['branch']}"] if force else []
	fork = "origin" if git("remote", "get-url", "origin").returncode == 0 else "fork"
	if subprocess.run(["git", "push", remote if stacked else fork, pr["branch"], *lease]).returncode:
		raise LookupError("git push failed")
	print(f"pushed {pr['branch']}. Watch its CI in the background and fix what fails: gh pr checks {pr.get('number') or pr['branch']} --repo <upstream> --watch")


def semgrep(top, since):
	"""A Frappe app's linter also runs frappe's semgrep rules on what changed since the base; pre-commit doesn't."""
	flows = glob.glob(os.path.join(top, ".github", "workflows", "*.y*ml"))
	if not any("frappe/semgrep-rules" in open(f).read() for f in flows):
		return
	rules = os.path.join(os.path.dirname(HUB), "semgrep-rules")
	if os.path.isdir(rules):
		subprocess.run(["git", "-C", rules, "pull", "-q"])
	else:
		subprocess.run(["git", "clone", "-q", "--depth", "1", "https://github.com/frappe/semgrep-rules.git", rules], check=True)
	cmd = ["semgrep", "scan", "--config", os.path.join(rules, "rules"), "--config", "r/python.lang.correctness", "--baseline-commit", since, "--error", "--quiet", "--metrics=off"]
	try:
		failed = subprocess.run(cmd, cwd=top).returncode
	except FileNotFoundError:
		raise LookupError("not pushed: CI's linter runs semgrep, which isn't installed. Run `uv tool install semgrep` and push again")
	if failed:
		raise LookupError("not pushed: semgrep, which CI's linter runs, found the issues above. Fix them, or mark a reviewed false positive with `# nosemgrep` (no text after it), and push again")


# ---- CLI -------------------------------------------------------------------------------------------------


def main(argv=None):
	p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	sub = p.add_subparsers(dest="cmd", required=True)
	cmds = {
		"init": ["board", "feature", "project"],
		"card": ["board", "id", "title", "spec", "spec_file", "column", "level"],
		"status": ["board", "state", "text"],
		"start": ["board", "id", "agent"],
		"tag": ["board", "id", "agent", "tag", "column"],
		"shot": ["board", "id", "agent", "file", "caption", "drop"],
		"move": ["board", "id", "column"],
		"comment": ["board", "id", "text", "by", "agent", "relayed", "column"],
		"comments": ["board", "id", "open"],
		"reply": ["board", "id", "agent", "by", "to", "text", "resolve"],
		"show": ["board"],
		"serve": ["port", "board"],
		"watch": ["board", "all", "interval", "pr", "video"],
		"video": ["board", "id", "say", "option", "storyboard", "file", "state", "text", "stage", "left", "seconds"],
		"chat": ["board", "say", "option", "pr", "order"],
		"hub": ["forget", "scan"],
		"link": ["board", "label", "url"],
		"ask": ["board", "text", "context", "option", "recommend", "card", "plan", "conflict", "timeout", "no_wait", "default_after"],
		"plan": ["board", "file"],
		"discuss": ["board", "qid", "text", "option", "recommend", "context"],
		"pr": ["board", "key", "title", "repo", "on", "branch", "base", "cards", "state", "url", "number", "text", "tell", "pass", "say", "option", "ready", "steps", "files", "review", "review_url", "reviewer", "reviewer_from"],
		"push": ["board", "key", "force"],
		"run": ["fid", "key", "cid", "n"],
		"rule": ["add", "scope", "list", "remove", "seed"],
		"note": ["board", "kind", "text", "ref", "list", "remove"],
		"components": ["bench", "app", "out"],
	}
	required = {"label", "url", "board", "feature", "id", "title", "agent", "tag", "file", "text", "to", "state", "qid"}
	for name, fields in cmds.items():
		s = sub.add_parser(name)
		for f in fields:
			flag = "--" + f.replace("_", "-")
			if f in ("open", "resolve", "all", "relayed", "no_wait", "force", "drop", "plan", "conflict", "list", "seed"):
				s.add_argument(flag, action="store_true")
			elif f == "option":
				s.add_argument(flag, action="append", dest="options")  # repeat it, one per choice
			elif f in ("port", "interval", "timeout", "default_after"):
				s.add_argument(flag, type=int, default={"port": 8766, "interval": 3, "timeout": 540, "default_after": None}[f])
			else:
				# reply takes --by for --agent and comment --agent for --by: agents mix the two up
				need = (f in required and not (name == "shot" and f == "file") and not (name in ("watch", "serve") and f == "board") and not (name == "card" and f == "title") and not (name == "reply" and f == "agent") and name not in ("pr", "ask", "comment", "note", "chat", "video")) or (name == "comment" and f in ("board", "id", "text")) or (name == "pr" and f in ("board", "key")) or (name == "chat" and f == "board") or (name == "move" and f == "column")
				s.add_argument(flag, required=need, dest="pass_" if f == "pass" else None)
	a = p.parse_args(argv)
	try:
		run(a)
	except LookupError as e:
		sys.exit(str(e))


def run(a):
	if a.cmd == "init":
		with board(a.board, create=True) as data:
			data["feature"] = a.feature
			data.setdefault("state", "planning")
			touch(data)
		project = a.project or project_of(a.board)
		fid = register(a.board, a.feature, project)
		with board(a.board) as data:
			data["fid"] = fid
		print(f"board ready: {os.path.abspath(a.board)}  (hub: /f/{fid}/)")
	elif a.cmd == "card":
		spec = open(a.spec_file).read() if a.spec_file else a.spec
		with board(a.board) as data:
			card = next((c for c in data["cards"] if c["id"] == a.id), None)
			if card is None and not a.title:
				raise LookupError("a new card needs --title")
			if a.level not in (None, "light", "full"):
				raise LookupError(f"unknown level {a.level!r}; use light or full")
			if card is None:
				card = {"id": a.id, "tags": [], "comments": [], "shots": [], "working": []}
				data["cards"].append(card)
			card.update(title=a.title or card["title"], spec=spec or card.get("spec", ""), column=column(a.column or card.get("column", "Backlog")), level=a.level or card.get("level", "full"))
			touch(data, card)
	elif a.cmd == "status":
		if a.state not in STATES:
			raise LookupError(f"unknown state {a.state!r}; use one of {', '.join(STATES)}")
		with board(a.board) as data:
			data.update(state=a.state, status=a.text or "", status_at=now())
			if a.state in ("paused", "done", "failed"):
				for c in data["cards"]:
					c["working"] = []  # nothing is running any more
			touch(data)
	elif a.cmd == "start":
		with board(a.board) as data:
			card = find(data, a.id)
			card["working"] = [w for w in card["working"] if w["agent"] != a.agent] + [{"agent": a.agent, "since": now()}]
			if data.get("state") in (None, "planning", "paused"):
				data["state"] = "running"
			touch(data, card)
		if card["shots"]:  # so a later agent re-shoots under the same caption instead of adding a near-copy
			print("Screenshots already on this card (caption -> file); a shot with the same caption replaces the old one:")
			print("\n".join(f"  {s['caption']} -> {os.path.join(os.path.abspath(a.board), s['file'])}" for s in card["shots"]))
	elif a.cmd == "tag":
		with board(a.board) as data:
			card = find(data, a.id)
			# one tag per agent: a retried agent replaces its own tag instead of stacking duplicates
			since = next((w["since"] for w in card["working"] if w["agent"] == a.agent), None)
			for t in card["tags"]:  # tagged before this agent started: an earlier run's, kept as history
				if t["agent"] == a.agent and since and t["at"] < since:
					t["old"] = True
			card["tags"] = [t for t in card["tags"] if t["agent"] != a.agent or t.get("old")] + [{"agent": a.agent, "tag": a.tag[:120], "at": now()}]
			card["working"] = [w for w in card["working"] if w["agent"] != a.agent]
			if a.column:
				card["column"] = column(a.column)
			touch(data, card)
	elif a.cmd == "shot" and a.drop:
		# drops a screen or state that no longer exists: "Screen / state" takes every viewport and theme of it
		key = re.sub(r"[\s_-]+", " ", (a.caption or "").lower()).strip()
		if not key:
			raise LookupError("--drop needs the --caption to drop")
		with board(a.board) as data:
			card = find(data, a.id)
			norm = lambda c: re.sub(r"[\s_-]+", " ", c.lower()).strip()
			kept = [s for s in card["shots"] if norm(s["caption"]) != key and not norm(s["caption"]).startswith(key + " / ")]
			print(f"dropped {len(card['shots']) - len(kept)}")
			card["shots"] = kept
			touch(data, card)
	elif a.cmd == "shot":
		if not a.file or not a.file.lower().endswith(SHOT_TYPES) or not os.path.isfile(a.file):
			raise LookupError(f"not an image file: {a.file}")
		with board(a.board) as data:
			card = find(data, a.id)
			folder = os.path.join(a.board, "shots", a.id)
			os.makedirs(folder, exist_ok=True)
			# numbered by files on disk, not shots on the card: a replaced shot's file stays for comments pinned on it
			rel = f"shots/{a.id}/{len(os.listdir(folder)) + 1:02d}-{re.sub(r'[^A-Za-z0-9._-]', '-', os.path.basename(a.file))}"
			shutil.copy(a.file, os.path.join(a.board, rel))  # the board keeps its own copy: agents delete their scratch output
			key = re.sub(r"[\s_-]+", " ", (a.caption or "").lower()).strip()
			card["shots"] = [s for s in card["shots"] if not key or re.sub(r"[\s_-]+", " ", s["caption"].lower()).strip() != key]
			card["shots"].append({"file": rel, "caption": a.caption or "", "by": a.agent, "at": now()})
			touch(data, card)
		print(rel)
	elif a.cmd == "discuss":  # the factory's reply in a question's thread; --option/--recommend/--context also change the question
		with board(a.board) as data:
			x = next((x for x in data.get("interview", []) if x["qid"] == a.qid), None)
			if x is None:
				raise LookupError(f"no question {a.qid!r}")
			thread = x.setdefault("thread", [])
			for m in thread:  # this reply answers everything the user said so far
				m.pop("open", None)
				m.pop("dispatched", None)
			changed = [k for k, v in (("options", a.options), ("recommend", a.recommend), ("context", a.context)) if v]
			for k in changed:
				x[k] = getattr(a, k)
			thread.append({"by": "factory", "text": a.text, "at": now(), **({"updated": changed} if changed else {})})
			touch(data)
	elif a.cmd == "plan":  # the final plan the cards come from, shown on the board
		with open(a.file) as f:
			text = f.read().strip()
		with board(a.board) as data:
			data["final_plan"] = {"text": text, "at": now()}
			touch(data)
	elif a.cmd == "link":
		with board(a.board) as data:
			data["links"] = [l for l in data.get("links", []) if l["label"] != a.label] + [{"label": a.label, "url": a.url}]
			touch(data)
	elif a.cmd == "pr":
		if a.state and a.state not in PR_STATES:
			raise LookupError(f"unknown PR state {a.state!r}; use one of {', '.join(PR_STATES)}")
		if a.pass_ and a.pass_ not in PASSES:
			raise LookupError(f"unknown pass {a.pass_!r}; use one of {', '.join(PASSES)}")
		steps = chat_steps(a.steps) if a.steps else None
		with board(a.board) as data:
			prs = data.setdefault("prs", [])
			pr = next((p for p in prs if p["key"] == a.key), None)
			if pr is None:
				pr = {"key": a.key, "title": a.title or a.key, "state": "planned", "cards": []}
				prs.append(pr)
			state = a.state or PASSES.get(a.pass_)
			# what it needs from the user stays up until something changes: a later "waiting" pass (no change) keeps it
			if a.pass_ == "needs-you":
				pr["needs"] = a.text or pr.get("needs") or ""
			elif "needs" in pr and a.pass_ == "waiting" and not a.state:
				state = "needs-you"
			elif state:
				pr.pop("needs", None)
			fields = {"title": a.title, "repo": a.repo, "branch": a.branch, "base": a.base, "url": a.url, "note": a.text, "state": state}
			if a.on:  # stacked: its base is the branch of the PR below it, and GitHub stacks are one repo
				below = next((p for p in prs if p["key"] == a.on and p is not pr), None)
				if below is None or not below.get("branch"):
					raise LookupError(f"no PR {a.on!r} with a branch to stack on")
				repo = a.repo or pr.get("repo")
				if repo and below.get("repo") and repo != below["repo"]:
					raise LookupError(f"{a.on} is in {below['repo']}, not {repo}: a stack is one repo. Target the base branch and say Depends on")
				fields.update(on=a.on, base=a.base or below["branch"])
			if a.cards is not None:
				fields["cards"] = [find(data, c.strip())["id"] for c in a.cards.split(",") if c.strip()]
			if a.number is not None:
				fields["number"] = int(a.number)
			if a.files is not None:  # what the plan expects this PR to change; the board shows what else did
				fields["planned_files"] = sorted({f.strip() for f in a.files.split(",") if f.strip()})
			if lacks_bang(a.say):
				raise LookupError("Not posted. This reply tells the user to run a command in the terminal, but no command is in a `! ` block, so the chat shows no button and they would have to copy it. Put each command in its own fenced block that starts with `! ` (a blocked push of this PR: one line, exactly `! cd <repo> && python3 <board.py> push --board <board> --key <key>`), then post again.")
			if a.say or a.ready or steps:  # --say answers the messages the watcher handed over; newer ones stay open for the next pass
				chat = pr.setdefault("chat", [])
				for m in chat:
					if (a.say or steps) and m.get("dispatched"):  # --ready leaves them open: the chat keeps its spinner while tests run
						m.pop("open", None)
				chat.append({"cid": f"m{len(chat) + 1}", "by": "factory", "text": a.say or a.ready or "", "at": now(), **({"steps": steps} if steps else {}), **({"options": a.options} if a.options else {})})
			if a.reviewer:  # who reviews this PR ("none": CI only) and where the choice came from, shown in its panel
				pr["reviewer"] = {"name": "" if a.reviewer.lower() == "none" else a.reviewer, "from": a.reviewer_from or ""}
			if a.review or a.review_url:  # the latest review of this PR, shown in its panel
				pr["review"] = {k: v for k, v in {"url": a.review_url, "text": a.review, "at": now()}.items() if v}
			pr.update({k: v for k, v in fields.items() if v is not None}, at=now())
			if pr["state"] != "draft":
				pr.pop("undraft", None)
			if state or a.pass_ or a.text or a.tell:
				step = {k: v for k, v in {"at": pr["at"], "state": pr["state"], "pass": a.pass_, "note": a.text or a.tell, "tell": bool(a.tell)}.items() if v}
				log = pr.setdefault("log", [])
				last = log[-1] if log else {}
				if a.pass_ == "waiting" and last.get("pass") == "waiting":  # the loop polls every few minutes; keep one step
					last.setdefault("since", last["at"])  # the pill says how long it has been waiting
					last.update(at=step["at"], n=last.get("n", 1) + 1, **({"note": a.text} if a.text else {}))
				else:
					log.append(step)
					del log[:-60]
			touch(data)
	elif a.cmd == "chat":  # the master in the board's own chat: --say replies, --pr K --order passes work on to that PR's session
		root = os.path.abspath(a.board)
		with board(a.board) as data:
			chat = data.setdefault("master", {"key": "master", "title": "Chat", "chat": []})["chat"]
			if a.order:
				pr = chat_of(data, f"pr-{a.pr}")
				if not pr:
					raise LookupError(f"no PR {a.pr!r}; PRs: {', '.join(p['key'] for p in data.get('prs', [])) or 'none'}")
				to = pr.setdefault("chat", [])
				to.append({"cid": f"m{len(to) + 1}", "by": "user", "via": "master", "text": a.order, "at": now(), "open": True})
				if not live(root, data, f"pr-{pr['key']}"):
					revive(root, data, f"pr-{pr['key']}")
				chat.append({"cid": f"m{len(chat) + 1}", "by": "factory", "text": f"Passed to {pr_name(pr)}: {a.order}", "to": pr["key"], "at": now()})
			if a.say:  # answers the messages the watcher handed over, as `pr --say` does
				for m in chat:
					if m.get("dispatched"):
						m.pop("open", None)
				chat.append({"cid": f"m{len(chat) + 1}", "by": "factory", "text": a.say, "at": now(), **({"options": a.options} if a.options else {})})
			touch(data)
	elif a.cmd == "video":  # the video session: --say replies in its chat; --id V sets that video's storyboard, step, state or file
		if not a.board:
			raise LookupError("pass --board")
		root = os.path.abspath(a.board)
		with board(a.board) as data:
			v = video_of(data)
			if a.id:
				item = next((i for i in v["items"] if i["vid"] == a.id), None)
				if not item:
					raise LookupError(f"no video {a.id!r}; videos: {', '.join(i['vid'] for i in v['items']) or 'none'}")
				if a.state and a.state not in VIDEO_STATES:
					raise LookupError(f"unknown state {a.state!r}; use one of {', '.join(VIDEO_STATES)}")
				if a.storyboard:  # the shots in order (see storyboard_of); the user presses Record or asks for changes
					item.update(storyboard_of(a.storyboard, item.get("shots")), state="storyboard")
				if a.file:  # the finished mp4: the board keeps its own copy, one per version
					os.makedirs(os.path.join(root, "videos"), exist_ok=True)
					n = item.get("version", 0) + 1
					shutil.copyfile(a.file, os.path.join(root, "videos", f"{a.id}-{n}.mp4"))
					item.update(file=f"videos/{a.id}-{n}.mp4", version=n, state="ready", done=now())
					if (a.seconds or "").replace(".", "", 1).isdigit():
						item["seconds"] = round(float(a.seconds))
				if a.state:
					item["state"] = a.state
				if a.stage and a.stage not in VIDEO_STAGES:
					raise LookupError(f"unknown stage {a.stage!r}; use one of {', '.join(VIDEO_STAGES)}")
				for k in ("step", "error", *(("stage", "left", "left_at") if item["state"] != "recording" else ())):
					item.pop(k, None)
				if item["state"] == "recording":
					if a.stage:
						item["stage"] = a.stage
					if (a.left or "").isdigit():  # minutes to go for the whole video, as the session guesses
						item.update(left=int(a.left), left_at=now())
				if a.text and item["state"] in ("recording", "failed"):  # what it is doing now, or why it failed
					item["step" if item["state"] == "recording" else "error"] = a.text[:500]
					if item["state"] == "recording":
						item.setdefault("recording_at", now())  # a recording begun before the board kept this
			if a.say:  # answers the messages the watcher handed over, as `pr --say` does; it shows in that video's thread
				chat = v["chat"]
				about = a.id or next((m.get("video") for m in reversed(chat) if m.get("open") and m.get("dispatched") and m.get("video")), None)
				for m in chat:
					if m.get("dispatched"):
						m.pop("open", None)
				chat.append({"cid": f"m{len(chat) + 1}", "by": "factory", "text": a.say, "at": now(), "video": about, **({"options": a.options} if a.options else {})})
			touch(data)
	elif a.cmd == "run":
		# The board's "Run in terminal" button (the hub, or a helper on the user's laptop, opens a terminal with this): the nth `! command` of a
		# factory chat message, typed at a prompt for the user to run, edit or cancel. The command comes from the board,
		# never from the link, and nothing runs without the user's Enter. Its exit code and last lines go back to the chat.
		if not (a.fid and re.fullmatch(r"[a-z0-9-]+", a.fid) and a.key and a.cid and (a.n or "0").isdigit()):
			sys.exit("usage: board.py run --fid F --key K --cid C --n N")
		with board(board_for(a.fid), write=False) as data:
			pr = next((p for p in data.get("prs", []) if p["key"] == a.key), None)
			msg = next((m for m in (pr or {}).get("chat", []) if m["cid"] == a.cid and m.get("by") == "factory"), None)
		cmds = bang_commands(msg and msg["text"])
		n = int(a.n or 0)
		if n >= len(cmds):
			sys.exit("That command isn't in the chat any more.")
		if os.environ.get("ROASTERY_RUN_GO"):  # no desktop to show a prompt on: the press on the board was the go
			cmd = cmds[n]
			print(f"$ {cmd}")
		else:
			import readline
			readline.set_startup_hook(lambda: readline.insert_text(cmds[n]))
			print(f"From the roastery's message on {pr.get('title') or a.key}. Enter runs it here; edit it first, or Ctrl+C to cancel.")
			try:
				cmd = input("$ ").strip()
			except (KeyboardInterrupt, EOFError):
				return print("\nCancelled.")
			finally:
				readline.set_startup_hook()
		if not cmd:
			return
		log = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"factory-run-{os.getpid()}.log")
		# script keeps a terminal, so prompts (sudo, a pager) still work, and logs the output for the reply
		rc = subprocess.run(["script", "-qefc", f"zsh -ilc {shlex.quote(cmd)}", log]).returncode
		try:
			lines = open(log, errors="replace").read().replace("\r\n", "\n").splitlines()[1:-1][-25:]
			os.remove(log)
		except OSError:
			lines = []
		tail = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", "\n".join(lines)).strip()[-3000:]
		text = f"I ran it in the terminal. It {'finished' if rc == 0 else f'failed (exit {rc})'}:\n````\n{cmd}\n````" + (f"\nLast lines:\n````\n{tail}\n````" if tail else "")
		import urllib.request
		req = urllib.request.Request(f"http://127.0.0.1:8766/api/f/{a.fid}/pr-chat", data=json.dumps({"key": a.key, "text": text}).encode(), headers={"Content-Type": "application/json"}, method="POST")
		try:
			urllib.request.urlopen(req, timeout=10)
			print(f"\n{'Done' if rc == 0 else f'Exit {rc}'}. Posted to the chat, so the roastery carries on.")
		except OSError as e:
			print(f"\nCouldn't post to the chat ({e}): tell the roastery yourself.")
	elif a.cmd == "push":
		push_pr(a.board, a.key, a.force)
	elif a.cmd == "ask":
		# the user answers on the board page; this waits for it, so a session asks one question at a time
		with board(a.board) as data:
			qs = data.setdefault("interview", [])
			q = next((q for q in qs if q["q"] == a.text and "a" not in q), None) if a.text else None
			if a.text and q is None:  # re-running the same command after a timeout waits on the same question
				extra = {"context": a.context, "options": a.options, "recommend": a.recommend, "card": a.card and find(data, a.card)["id"], "plan": a.plan, "conflict": a.conflict}
				q = {"qid": f"q{len(qs) + 1}", "q": a.text, **{k: v for k, v in extra.items() if v}, "at": now()}
				qs.append(q)
				touch(data)
		if a.no_wait:  # batch: post several, then one `ask` without --text waits for them all
			print(q["qid"] if q else "pass --text")
			return
		end = time.time() + a.timeout
		pane, session = my_pane() or "", my_session()
		while True:
			mark_watching(a.board, pane, session)  # see watched; the board's Stop reaches the session through it
			if a.default_after is not None:  # an unanswered question with a recommendation takes it after this many seconds
				with board(a.board) as data:
					for x in data.get("interview", []):
						if "a" not in x and x.get("recommend") and not (x.get("plan") or x.get("conflict") or x.get("thread")) and (q is None or x["qid"] == q["qid"]) and (datetime.now().astimezone() - parse(x["at"])).total_seconds() > a.default_after:
							x.update(a=x["recommend"], answered=now(), defaulted=True)
							touch(data)
			with board(a.board, write=False) as data:
				qs = data.get("interview", [])
				chatting = any(m.get("open") and not m.get("dispatched") for p in chats_for(data) for m in p.get("chat", []))
			# a PR chat message while the session waits here: watch only runs during the build, and a watched board
			# never opens a second session, so hand it over (once) instead of leaving it unread
			if chatting:
				with board(a.board) as data:
					found = []
					for p in chats_for(data):
						ms = [m for m in p.get("chat", []) if m.get("open") and not m.get("dispatched")]
						for m in ms:
							m["dispatched"] = True
						if ms:
							found.append({"pr": {k: p.get(k) for k in ("key", "title", "repo", "branch", "base", "state", "cards")},
								"messages": [{"cid": m["cid"], "text": m["text"], **({"images": [os.path.join(os.path.abspath(a.board), i) for i in m["images"]]} if m.get("images") else {})} for m in ms]})
					touch(data)
				print(json.dumps({"master_chat": found, "next": "answer in the board's chat with `board.py chat --board B --say ...` (SKILL.md, Orchestrator chat), then run this ask again"}, indent=1))
				return
			# the user asked about a question instead of answering: hand the thread over, once per message
			new = lambda x: "a" not in x and (q is None or x["qid"] == q["qid"]) and any(m.get("open") and not m.get("dispatched") for m in x.get("thread", []))
			if any(new(x) for x in qs):
				with board(a.board) as data:
					talk = [x for x in data.get("interview", []) if new(x)]
					for x in talk:
						for m in x["thread"]:
							if m.get("open"):
								m["dispatched"] = True
					touch(data)
				# Read the images: the user attached them to the message
				full = lambda m: {**m, "images": [os.path.join(os.path.abspath(a.board), i) for i in m["images"]]} if m.get("images") else m
				print(json.dumps({"discuss": [{"qid": x["qid"], "question": x["q"], "thread": [full(m) for m in x["thread"]]} for x in talk],
					"next": "reply in each thread with `board.py discuss --board B --qid Q --text ...`, then run this ask again"}, indent=1))
				return
			# Read these: the user attached them to the answer
			seen = lambda x: {**x, "images": [os.path.join(os.path.abspath(a.board), i) for i in x["images"]]} if x.get("images") else x
			if q:  # this question's answer
				done = next(x for x in qs if x["qid"] == q["qid"])
				if done.get("a") is not None:
					with board(a.board) as data:
						next(x for x in data["interview"] if x["qid"] == q["qid"]).pop("unheard", None)
					print(json.dumps({"qid": q["qid"], "answer": done["a"], **({"images": seen(done)["images"]} if done.get("images") else {}), **({"thread": done["thread"]} if done.get("thread") else {})}, indent=1))
					return
			elif all("a" in x for x in qs):  # no --text: the whole interview, once nothing is open
				with board(a.board) as data:
					for x in data.get("interview", []):
						x.pop("unheard", None)
				print(json.dumps([seen(x) for x in qs], indent=1))
				return
			if time.time() > end:
				sys.exit("no answer yet; run the same command again to keep waiting")
			time.sleep(2)
	elif a.cmd == "move":
		with board(a.board) as data:
			card = find(data, a.id)
			card["column"] = column(a.column)
			touch(data, card)
	elif a.cmd == "comment":
		with board(a.board) as data:
			card = find(data, a.id)
			# the CLI is the factory's voice; the user's own comments come from the board page. A relayed one is
			# the user's words that reached the session in the terminal.
			row = add_comment(card, "user" if a.relayed else a.by or a.agent or "orchestrator", a.text)
			if a.relayed:
				row["relayed"] = True
			if a.column:
				card["column"] = column(a.column)
			touch(data, card)
		print(row["cid"])
	elif a.cmd == "comments":
		with board(a.board, write=False) as data:
			card = find(data, a.id)
			rows = [c for c in open_comments(card) if c.get("mode") != "discuss"] if a.open else [c for c in card["comments"] if not c.get("reply_to")]
			out = [{k: c[k] for k in ("cid", "by", "text", "at", "open", "mode") if k in c} for c in rows]
			for o, c in zip(out, rows):
				if c.get("pin"):
					o["pin"] = {**c["pin"], "file": os.path.join(os.path.abspath(a.board), c["pin"]["file"]), "note": "the user clicked this spot (x, y as fractions of width, height); the first image shows it circled"}
				if c.get("images"):
					o["images"] = [os.path.join(os.path.abspath(a.board), i) for i in c["images"]]  # Read these: the user attached them
			print(json.dumps(out, indent=1))
	elif a.cmd == "reply":
		with board(a.board) as data:
			card = find(data, a.id)
			parent = next((c for c in card["comments"] if c["cid"] == a.to and not c.get("reply_to")), None)
			if parent is None:
				raise LookupError(f"no comment {a.to} on {a.id}")
			who = a.agent or a.by
			if not who:
				raise LookupError("pass --agent")
			add_comment(card, who, a.text, reply_to=a.to)
			if a.resolve:
				parent.update(open=False, resolved_by=who, resolved_at=now())
			touch(data, card)
	elif a.cmd == "show":
		with board(a.board, write=False) as data:
			print(f"{data.get('feature')}  [{data.get('state', 'planning')}] {data.get('status', '')}")
			for col in COLUMNS:
				cards = [c for c in data["cards"] if c["column"] == col]
				if cards:
					print(f"{col}:")
					for c in cards:
						extra = f"  {len(open_comments(c))} open comments" if open_comments(c) else ""
						busy = f"  working: {', '.join(w['agent'] for w in c.get('working', []))}" if c.get("working") else ""
						print(f"  {c['id']}  {c['title']}  [{', '.join(t['tag'] for t in c.get('tags', []))}]{extra}{busy}")
	elif a.cmd == "rule":
		if a.seed:
			for text in SEED_RULES:
				change_rule("add", text=text, by="user")  # they are the owner's own rules
		elif a.add:
			print(f"saved {change_rule('add', text=a.add, scope=a.scope, by='factory')['id']}: it is on the hub's Rules page")
		elif a.remove:
			change_rule("remove", a.remove)
		if a.list or a.seed or not (a.add or a.remove):
			for r in rules_for(a.scope.split(",") if a.scope else None, off=False):  # a rule switched off on the Rules page is not listed
				print(f"{r['id']} [{r['scope']}] {r['text']}")
	elif a.cmd == "note":
		if not a.board:
			raise LookupError("pass --board")
		with board(a.board, write=bool(a.text or a.remove)) as data:
			if a.remove:
				change_note(data, "remove", a.remove)
			elif a.text:
				print(change_note(data, "add", kind=a.kind, text=a.text, ref=a.ref, by="factory")["id"])
			if a.list or not (a.text or a.remove):
				for kind, title in zip(NOTE_KINDS, ("Decided", "Parked for later")):
					for n in [n for n in data.get("notes", []) if n["kind"] == kind]:
						print(f"{title}: {n['id']} {n['at'][:10]}{' [' + n['ref'] + ']' if n.get('ref') else ''} {n['text']}")
	elif a.cmd == "components":
		if not (a.bench and a.app):
			raise LookupError("pass --bench and --app")
		print("%s  (%d components)" % component_index(a.bench, a.app, a.out))
	elif a.cmd == "hub":
		if a.scan:
			for path in scan(a.scan):
				print(f"registered {path}")
		if a.forget:
			path = os.path.abspath(a.forget)
			with locked_json(HUB, lambda: {"features": []}) as hub:
				hub["features"] = [f for f in hub["features"] if f["board"] != path]
		for s in map(summary, hub_rows()):
			print(f"{s['fid']:<28} {s['state']:<9} {s['columns'].get('Done', 0)}/{s['cards']} done  {len(s['working'])} working  {s.get('open_comments', 0)} open comments  {s['board']}")
	elif a.cmd == "watch":
		if not a.all and not a.board:
			raise LookupError("pass --board or --all")
		# the session of one chat hears only that chat; the board's hears everything else
		who = f"pr-{a.pr}" if a.pr else VIDEO if a.video else None
		if who:
			if a.all or not a.board:
				raise LookupError("--pr goes with --board")
			with board(a.board, write=False) as data:
				if not chat_of(data, who):
					raise LookupError(f"no PR {a.pr!r} on this board")
		code = os.path.getmtime(__file__)
		pane, session = my_pane(), my_session()
		if a.board:
			watcher_turn(a.board, who, claim=True)
		while True:
			if a.board and not watcher_turn(a.board, who):
				print("A newer watcher took over this chat, so this one stopped. Do not start another.")
				return
			# a watcher runs for hours: when board.py changes under it, restart on the new code so new events reach the session
			if os.path.getmtime(__file__) != code:
				os.execv(sys.executable, [sys.executable, os.path.abspath(__file__), *sys.argv[1:]])
			boards = [(r["fid"], r["board"]) for r in hub_rows()] if a.all else [(None, a.board)]
			found = []
			for fid, path in boards:
				try:
					# tells the server a session is on this board (see watched), and where, so the board's Stop reaches it
					mark_watching(path, pane, session, who)
					with board(path, write=False) as data:
						waiting = not who and any(not m.get("dispatched") for c in data["cards"] for m in open_comments(c))
						ready = not who and bool(data.get("ready")) and not data["ready"].get("dispatched")
						undraft = any(p.get("undraft") and not p["undraft"].get("dispatched") for p in (chats_for(data, who) if who else data.get("prs", [])))
						chat = any(m.get("open") and not m.get("dispatched") for p in chats_for(data, who) for m in p.get("chat", [])) or any(steps_done(p.get("chat", [])) for p in chats_for(data, who))
						blocked = not who and (any(unasked_block(data, c) for c in data["cards"]) or any(s.get("tell") and not s.get("dispatched") for p in data.get("prs", []) for s in p.get("log", [])))
						stale = any(answered(p.get("chat", [])) for p in chats_for(data, who))
						# a question left open after the session stopped waiting on it: no `ask` is there to hear the user
						asked = not who and any(asked_about(x) or unheard(x) for x in data.get("interview", []))
					# the turn ended after a --ready reply and --say never came: close the message, or its chat spins for ever
					if stale and (session_status(path, who) or {}).get("status") in ("idle", "shell"):
						with board(path) as data:
							for p in chats_for(data, who):
								for m in answered(p.get("chat", [])):
									m.pop("open", None)
							touch(data)
					if not (waiting or ready or undraft or chat or blocked or asked):
						continue
					with board(path) as data:
						here = {"fid": fid or data.get("fid"), "board": os.path.abspath(path), "feature": data.get("feature")}
						full = lambda m: {**m, "images": [os.path.join(os.path.abspath(path), i) for i in m["images"]]} if m.get("images") else m
						talk = [x for x in data.get("interview", []) if asked_about(x)] if not who else []
						for x in talk:
							for m in x["thread"]:
								if m.get("open"):
									m["dispatched"] = True
						if talk:
							found.append({**here, "discuss": [{"qid": x["qid"], "question": x["q"], "thread": [full(m) for m in x["thread"]]} for x in talk], "next": f"reply in each thread with `board.py discuss --board {here['board']} --qid Q --text ...`"})
						said = [x for x in data.get("interview", []) if unheard(x)] if not who else []
						for x in said:
							x.pop("unheard")
						if said:
							found.append({**here, "answers": [full({k: x.get(k) for k in ("qid", "q", "a", "card", "images") if x.get(k)}) for x in said]})
						if ready:
							data["ready"]["dispatched"] = True  # once; the orchestrator opens the PRs from here
							found.append({"fid": fid or data.get("fid"), "board": os.path.abspath(path), "project": project_of(path), "feature": data.get("feature"), "ready": True, "draft_default": data["ready"].get("draft", False), "prs": [p for p in data.get("prs", []) if p["state"] == "requested"]})
						marked = [p for p in (chats_for(data, who) if who else data.get("prs", [])) if p.get("undraft") and not p["undraft"].get("dispatched")]
						for p in marked:
							p["undraft"]["dispatched"] = True
						if marked:
							found.append({"fid": fid or data.get("fid"), "board": os.path.abspath(path), "project": project_of(path), "feature": data.get("feature"), "mark_ready": marked})
						for p in chats_for(data, who):
							ms = [m for m in p.get("chat", []) if m.get("open") and not m.get("dispatched")]
							for m in ms:
								m["dispatched"] = True  # once, like card comments
							ticked = steps_done(p.get("chat", []))
							for m in ticked:
								m["steps_dispatched"] = True  # a finished checklist fires once too, with no message
							if ms or ticked:
								found.append({"fid": fid or data.get("fid"), "board": os.path.abspath(path), "project": project_of(path), "feature": data.get("feature"), "pr_chat": {k: p.get(k) for k in ("key", "title", "number", "url", "branch", "base", "state", "cards")}, "messages": [{"cid": m["cid"], "text": m["text"], **({"mode": m["mode"]} if m.get("mode") else {}), **({"images": [os.path.join(os.path.abspath(path), i) for i in m["images"]]} if m.get("images") else {})} for m in ms], **({"checklists": steps_state(p["chat"], ticked)} if steps_state(p.get("chat", []), ticked) else {})})
						for p in [] if who else data.get("prs", []):
							told = [s for s in p.get("log", []) if s.get("tell") and not s.get("dispatched")]
							for s in told:
								s["dispatched"] = True  # once: the board's session keeps track of what each PR's session changed
							if told:
								found.append({"fid": fid or data.get("fid"), "board": os.path.abspath(path), "feature": data.get("feature"), "pr_update": {"key": p["key"], "title": p.get("title")}, "updates": [s["note"] for s in told]})
						for c in [] if who else data["cards"]:
							tag = unasked_block(data, c)
							if tag:
								tag["dispatched"] = True  # once: the session asks the user (or clears it) from here
								found.append({"fid": fid or data.get("fid"), "board": os.path.abspath(path), "feature": data.get("feature"), "blocked": {"id": c["id"], "title": c["title"], "tag": tag["tag"], "agent": tag.get("agent")}})
						for c in [] if who else data["cards"]:
							ms = [m for m in open_comments(c) if not m.get("dispatched")]
							for m in ms:
								m["dispatched"] = True  # report each comment once; the orchestrator owns it from here
							if ms:
								found.append({"fid": fid or data.get("fid"), "board": os.path.abspath(path), "feature": data.get("feature"), "id": c["id"], "title": c["title"], "column": c["column"], "comments": [{"cid": m["cid"], "text": m["text"], **({"mode": m["mode"]} if m.get("mode") else {}), **({"images": [os.path.join(os.path.abspath(path), i) for i in m["images"]]} if m.get("images") else {}), **({"pin": m["pin"]} if m.get("pin") else {})} for m in ms]})
				except (LookupError, ValueError, OSError):
					continue  # a board that was deleted or is mid-write; check it next time
			for e in found if who == VIDEO else []:  # the video session: its chat, and where each video stands
				if e.pop("pr_chat", None):
					with board(e["board"], write=False) as data:
						e["videos"] = [{k: i.get(k) for k in ("vid", "prompt", "state", "storyboard", "shots", "demo", "file")} for i in (data.get("video") or {}).get("items", [])]
						about = {m["cid"]: m.get("video") for m in (data.get("video") or {}).get("chat", [])}
					for msg in e.get("messages", []):
						msg["video"] = about.get(msg["cid"])  # the video the user wrote it under
					e["video_chat"] = True
					e["reply"] = f"board.py video --board {e['board']} --id <the message's video> --say '<reply>'"
			for e in found if not who else []:  # the board's session hears one chat: its own, with the user
				if e.pop("pr_chat", None):
					e["master_chat"] = True
					e["reply"] = f"board.py chat --board {e['board']} --say '<reply>'; work for one PR goes on with --pr <key> --order '<what to do>'"
			if found:
				print(json.dumps(found, indent=1))
				return
			time.sleep(a.interval)
	elif a.cmd == "serve":
		if a.board:  # older callers served one board; register it so it shows in the hub
			with board(a.board, write=False) as data:
				register(a.board, data.get("feature") or os.path.basename(os.path.abspath(a.board)), project_of(a.board))
		print(f"factory hub: http://127.0.0.1:{a.port}/", flush=True)
		# every repo's factory on this machine shows up, not just the ones made since the hub existed
		threading.Thread(target=scan, args=(os.environ.get("FACTORY_SCAN", "~"),), daemon=True).start()
		threading.Thread(target=refresh_previews, daemon=True).start()
		threading.Thread(target=sync_prs, daemon=True).start()
		threading.Thread(target=retry_failed, daemon=True).start()
		ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()


if __name__ == "__main__":
	main()
