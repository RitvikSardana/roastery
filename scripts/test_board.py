"""Checks for board.py. Run: python3 scripts/test_board.py (plain asserts, a temp dir, its own hub)."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.request

TMP = tempfile.mkdtemp(prefix="factory-test-")
os.environ["FACTORY_HUB"] = os.path.join(TMP, "hub.json")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board  # noqa: E402
from datetime import timedelta  # noqa: E402

b = board

board.start_session = lambda *a, **k: {"at": board.now(), "error": "stubbed in tests"}  # never open a real session
board.my_pane = lambda: ""


def cli(*args):
	out = io.StringIO()
	with contextlib.redirect_stdout(out):
		board.main([str(a) for a in args])
	return out.getvalue()


def new_board(name):
	root = os.path.join(TMP, name, ".factory", "demo")
	cli("init", "--board", root, "--feature", name, "--project", os.path.join(TMP, name))
	return root


def read(root):
	with board.board(root, write=False) as data:
		return data


def watch(root, pr="pr1"):
	"""One pass of the watcher of one PR's session: its events, or [] when nothing waits (it would sleep)."""

	class Quiet(Exception):
		pass

	def stop(_):
		raise Quiet

	sleep, board.time.sleep = board.time.sleep, stop
	try:
		return json.loads(cli("watch", "--board", root, "--pr", pr))
	except Quiet:
		return []
	finally:
		board.time.sleep = sleep


@contextlib.contextmanager
def server():
	httpd = board.ThreadingHTTPServer(("127.0.0.1", 0), board.Handler)
	threading.Thread(target=httpd.serve_forever, daemon=True).start()
	base = f"http://127.0.0.1:{httpd.server_address[1]}"

	def call(path, body=None):
		req = urllib.request.Request(base + path, data=body and json.dumps(body).encode(), headers={"Content-Type": "application/json"})
		return json.load(urllib.request.urlopen(req, timeout=10))

	try:
		yield call
	finally:
		httpd.shutdown()


def steps_file(n):
	path = os.path.join(TMP, f"steps{n}.json")
	json.dump([{"text": f"Do thing {i}", "url": "https://example.com/x", "expect": f"You see {i}"} for i in range(1, n + 1)], open(path, "w"))
	return path


def test_steps_stored_and_ticked():
	root = new_board("steps")
	cli("pr", "--board", root, "--key", "pr1", "--steps", steps_file(3), "--say", "Three steps in the Meta dashboard")
	msg = read(root)["prs"][0]["chat"][0]
	assert msg["by"] == "factory" and msg["text"] == "Three steps in the Meta dashboard"
	assert msg["steps"][1] == {"n": 2, "text": "Do thing 2", "url": "https://example.com/x", "expect": "You see 2", "done": False, "note": ""}
	fid = read_fid(root)
	with server() as call:
		out = call(f"/api/f/{fid}/pr-step", {"key": "pr1", "cid": "m1", "n": 2, "done": True})
		assert [s["done"] for s in out["message"]["steps"]] == [False, True, False]
		call(f"/api/f/{fid}/pr-step", {"key": "pr1", "cid": "m1", "n": 2, "done": False})
		assert not any(s["done"] for s in read(root)["prs"][0]["chat"][0]["steps"])
		try:
			call(f"/api/f/{fid}/pr-step", {"key": "pr1", "cid": "m1", "n": 9, "done": True})
			raise AssertionError("a step that isn't there was ticked")
		except urllib.error.HTTPError as e:
			assert e.code == 400
	# a link the board would render must be a web link
	bad = os.path.join(TMP, "bad.json")
	json.dump([{"text": "x", "url": "javascript:alert(1)"}], open(bad, "w"))
	try:
		cli("pr", "--board", root, "--key", "pr1", "--steps", bad)
		raise AssertionError("a javascript: url was stored")
	except SystemExit:
		pass


def read_fid(root):
	return next(r["fid"] for r in board.hub_rows() if r["board"] == root)


def test_all_done_fires_once():
	root = new_board("fires")
	cli("pr", "--board", root, "--key", "pr1", "--steps", steps_file(2))
	assert watch(root) == []  # a new checklist is not an event
	with board.board(root) as data:
		chat = data["prs"][0]["chat"]
		board.tick_step(chat, "m1", 1, True)
	assert watch(root) == []  # one tick of two: still quiet
	with board.board(root) as data:
		board.tick_step(data["prs"][0]["chat"], "m1", 2, True)
	(event,) = watch(root)
	assert event["pr_chat"]["key"] == "pr1" and event["messages"] == []
	assert event["checklists"] == [{"cid": "m1", "all_done": True, "steps": [{"n": 1, "text": "Do thing 1", "done": True}, {"n": 2, "text": "Do thing 2", "done": True}]}]
	assert watch(root) == []  # once


def test_message_carries_checklist_and_mode():
	root = new_board("mode")
	cli("pr", "--board", root, "--key", "pr1", "--steps", steps_file(3))
	fid = read_fid(root)
	open(os.path.join(root, ".watcher-pr-pr1"), "w").close()
	with server() as call:
		call(f"/api/f/{fid}/pr-step", {"key": "pr1", "cid": "m1", "n": 1, "done": True})
		row = call(f"/api/f/{fid}/pr-chat", {"key": "pr1", "text": "Step 2: I don't see that button", "mode": "discuss"})["message"]
		assert row["mode"] == "discuss"
		call(f"/api/f/{fid}/pr-chat", {"key": "pr1", "text": "and go", "mode": "anything else"})
	(event,) = watch(root)
	assert [m.get("mode") for m in event["messages"]] == ["discuss", None]
	assert [s["done"] for s in event["checklists"][0]["steps"]] == [True, False, False] and not event["checklists"][0]["all_done"]
	assert watch(root) == []


def test_chat_cut_keeps_open_and_total():
	root = new_board("cut")
	cli("pr", "--board", root, "--key", "pr1", "--title", "One")
	with board.board(root) as data:
		data["prs"][0]["chat"] = [{"cid": f"m{i}", "by": "user" if i % 2 else "factory", "text": f"t{i}", "at": board.now()} for i in range(1, 201)]
		data["prs"][0]["chat"][4]["open"] = True  # m5: old, and still waiting for the factory
	fid = read_fid(root)
	with server() as call:
		pr = call(f"/api/f/{fid}")["prs"][0]
		assert pr["chat_total"] == 200
		assert [m["cid"] for m in pr["chat"]] == ["m5"] + [f"m{i}" for i in range(161, 201)]
		earlier = call(f"/api/f/{fid}/pr-chat?key=pr1&before=m161&limit=100")["messages"]
		assert [m["cid"] for m in earlier] == [f"m{i}" for i in range(61, 161)]
		assert [m["cid"] for m in call(f"/api/f/{fid}/pr-chat?key=pr1&before=m3")["messages"]] == ["m1", "m2"]
		assert all("chat" not in p for f in call("/api/hub")["features"] for p in f.get("prs", []))  # the hub page shows no chat
	assert len(read(root)["prs"][0]["chat"]) == 200  # the board file keeps it all


def test_planned_against_actual_files():
	root = new_board("files")
	repo = os.path.join(TMP, "files")  # the board's project is the repo
	git = lambda *args: subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True, capture_output=True)

	def commit(files, msg):
		for f in files:
			os.makedirs(os.path.dirname(os.path.join(repo, f)) or repo, exist_ok=True)
			open(os.path.join(repo, f), "a").write(msg + "\n")
		git("add", "-A", "--", *files)
		git("commit", "-qm", msg)

	git("init", "-q", "-b", "develop")
	commit(["a.py", "kept.py"], "base")
	git("checkout", "-qb", "feat/x")
	commit(["a.py", "ui/b.vue", "surprise.json"], "work")
	git("checkout", "-q", "develop")
	commit(["later.py"], "the base moved on")  # not part of the PR's diff
	cli("pr", "--board", root, "--key", "pr1", "--branch", "feat/x", "--base", "develop", "--files", "a.py, ui/b.vue,never.py")
	pr = read(root)["prs"][0]
	assert pr["planned_files"] == ["a.py", "never.py", "ui/b.vue"]
	files = board.pr_files(root, pr)
	assert files == {"planned": ["a.py", "never.py", "ui/b.vue"], "actual": ["a.py", "surprise.json", "ui/b.vue"], "unplanned": ["surprise.json"], "missing": ["never.py"]}
	# cached: git doesn't run again within the window, and a moved branch shows once it has passed
	git("checkout", "-q", "feat/x")
	commit(["more.py"], "more")
	assert "more.py" not in board.pr_files(root, pr)["actual"]
	board.CHANGED[(repo, "feat/x", "develop")]["checked"] = 0
	assert "more.py" in board.pr_files(root, pr)["actual"]
	# no plan recorded: just the list; no branch: nothing
	assert board.pr_files(root, {**pr, "planned_files": []})["unplanned"] == []
	assert board.pr_files(root, {"key": "x"}) is None
	assert board.pr_view(root, pr)["files"]["missing"] == ["never.py"]


def fails(*argv):
	try:
		cli(*argv)
	except SystemExit as e:
		return str(e)
	raise AssertionError(f"{argv} should fail")


def test_rules():
	assert "saved r1" in cli("rule", "--add", " Never use em dashes. ")
	cli("rule", "--add", "Tickets use the tag component.", "--scope", "Helpdesk")
	cli("rule", "--add", "Deals only.", "--scope", "crm")
	assert "saved r1" in cli("rule", "--add", "Never use em dashes."), "the same text is saved once"
	assert [r["id"] for r in board.rules_for()] == ["r1", "r2", "r3"]
	listed = cli("rule", "--list", "--scope", "helpdesk")
	assert "r1 [all] Never use em dashes." in listed and "r2 [helpdesk]" in listed and "r3" not in listed
	assert "r3" in cli("rule", "--list", "--scope", "helpdesk,crm") and "r3" in cli("rule", "--list")
	assert board.change_rule("edit", "r2", text="Tickets use TagInput.")["scope"] == "helpdesk"
	cli("rule", "--remove", "r3")
	assert [r["text"] for r in board.rules_for()] == ["Never use em dashes.", "Tickets use TagInput."]
	board.change_rule("edit", "r1", off=True)  # the Rules page's switch: kept, not listed to a session
	assert "r1" not in cli("rule", "--list") and len(board.rules_for()) == 2
	assert board.change_rule("edit", "r1", text="No em dashes.")["off"] is True
	board.change_rule("edit", "r1", off=False)
	assert "r1 [all] No em dashes." in cli("rule", "--list")
	assert "no 'r9'" in fails("rule", "--remove", "r9")
	assert "scope" in fails("rule", "--add", "x", "--scope", "two words")
	cli("rule", "--seed")
	cli("rule", "--seed")
	texts = [r["text"] for r in board.rules_for()]
	assert len(texts) == 2 + len(board.SEED_RULES) and len(set(texts)) == len(texts), "seeding twice adds nothing"


def test_notes():
	b = os.path.join(TMP, "proj", ".factory", "demo")
	cli("init", "--board", b, "--feature", "Demo")
	assert cli("note", "--board", b, "--kind", "decision", "--text", "Go with option 2", "--ref", "pr2").strip() == "n1"
	assert cli("note", "--board", b, "--kind", "parked", "--text", "Bulk import, not now").strip() == "n2"
	listed = cli("note", "--board", b, "--list")
	assert "Decided: n1" in listed and "[pr2] Go with option 2" in listed and "Parked for later: n2" in listed
	assert "kind" in fails("note", "--board", b, "--text", "no kind") and "kind" in fails("note", "--board", b, "--kind", "maybe", "--text", "x")
	with board.board(b) as data:
		assert board.change_note(data, "edit", "n2", kind="decision")["text"] == "Bulk import, not now"  # the page moves one across
	cli("note", "--board", b, "--remove", "n1")
	with board.board(b, write=False) as data:
		assert [(n["id"], n["kind"], n["by"]) for n in data["notes"]] == [("n2", "decision", "factory")]


def test_components():
	bench = os.path.join(TMP, "bench")
	files = {
		"desk/src/components/EmptyState.vue": "<!-- A page with nothing | to list -->\n<template><div /></template>\n<script setup>\nconst props = defineProps({\n\ttitle: { type: String, default: 'a: b' },\n\t// old: String,\n\tactions: Array,\n});\n</script>\n",
		"desk/src/components/ticket/Row.vue": "<script setup lang=\"ts\">\nimport type { RowProps } from './types';\nwithDefaults(defineProps<RowProps>(), { dense: false });\n</script>\n",
		"desk/src/components/ticket/types.ts": "export interface RowProps {\n\tticket: { name: string; subject: string };\n\tdense?: boolean;\n}\n",
		"desk/src/components/Inline.vue": "<script setup lang=\"ts\">\ndefineProps<{ label: string; size?: 'sm' | 'md' }>();\n</script>\n",
		"desk/src/components/Old.vue": "<script>\nexport default { props: ['value', 'label'] };\n</script>\n",
		"frappe-ui/src/components/Button.vue": "<script setup>defineProps({ label: String })</script>",
		"desk/src/pages/Home.vue": "<template />",
	}
	for rel, text in files.items():
		path = os.path.join(bench, "apps", "demo", rel)
		os.makedirs(os.path.dirname(path), exist_ok=True)
		open(path, "w").write(text)
	out = os.path.join(bench, ".factory", "components", "demo.md")
	assert cli("components", "--bench", bench, "--app", "demo").startswith(out)
	text = open(out).read()
	assert "| `desk/src/components/EmptyState.vue` | A page with nothing / to list | title, actions |" in text
	assert "| `desk/src/components/ticket/Row.vue` |  | ticket, dense |" in text
	assert "| `desk/src/components/Inline.vue` |  | label, size |" in text and "| `desk/src/components/Old.vue` |  | value, label |" in text
	assert "Button.vue" not in text and "Home.vue" not in text, "only the app's own component folders"
	open(out, "w").write(text.replace("Row.vue` |  |", "Row.vue` | one ticket in a list |"))
	cli("components", "--bench", bench, "--app", "demo")
	assert "Row.vue` | one ticket in a list | ticket, dense |" in open(out).read(), "a refresh keeps the For column"
	assert "no app" in fails("components", "--bench", bench, "--app", "missing")


def load(root):
	with b.board(root, write=False) as data:
		return data


def test_needs():
	root = new_board("needs")
	cli = lambda *a: b.main([a[0], "--board", root, *a[1:]])
	assert b.needs("demo", load(root)) == []
	cli("card", "--id", "api", "--title", "The API")
	cli("card", "--id", "ui", "--title", "The UI")
	cli("tag", "--id", "api", "--agent", "build:api", "--tag", "blocked: no test site", "--column", "Blocked")
	cli("ask", "--text", "**Which** store?\nRedis or the database", "--no-wait")
	cli("ask", "--text", "Keep the old button?", "--card", "ui", "--no-wait")
	cli("pr", "--key", "main", "--title", "Add the API", "--number", "12", "--pass", "needs-you", "--text", "CI needs the HD_TEST_KEY secret")
	cli("pr", "--key", "docs", "--title", "Docs", "--state", "failed", "--text", "gh was blocked")
	cli("pr", "--key", "ok", "--title", "Fine", "--pass", "waiting")
	rows = b.needs("demo", load(root), permit="Bash command\n  rm -rf build")
	qid = load(root)["interview"][0]["qid"]
	assert rows == [
		{"kind": "permission", "text": "Bash command", "link": "/f/demo"},
		{"kind": "question", "text": "Which store?", "link": f"/f/demo?thread={qid}"},
		{"kind": "question", "text": "Keep the old button?", "link": "/f/demo?card=ui"},
		{"kind": "pr", "text": "#12 Add the API: CI needs the HD_TEST_KEY secret", "link": "/f/demo?pr=main"},
		{"kind": "pr", "text": "Docs: gh was blocked", "link": "/f/demo?pr=docs"},
		{"kind": "blocked", "text": "The API: blocked: no test site", "link": "/f/demo?card=api"},
	], rows
	# a blocked card with an open question shows once, as the question
	cli("move", "--id", "ui", "--column", "Blocked")
	assert [r["kind"] for r in b.needs("demo", load(root))].count("blocked") == 1
	cli("status", "--state", "paused", "--text", "Out of budget")
	assert b.needs("demo", load(root))[-1] == {"kind": "stopped", "text": "Out of budget", "link": "/f/demo"}
	# the hub row carries them
	row = next(r for r in b.hub_rows() if r["board"] == root)
	assert [n["kind"] for n in b.summary(row)["needs"]] == ["question", "question", "pr", "pr", "blocked", "stopped"]


def test_state_of():
	done, building = {"column": "Done"}, {"column": "Building"}
	assert b.state_of({"state": "done", "cards": [done]}) == "done"
	assert b.state_of({"state": "done", "cards": [done]}, busy=True) == "working"
	assert b.state_of({"state": "done", "cards": [done, building]}) == "working"
	assert b.state_of({"cards": [done]}, busy=True) == "working"  # an older board, done by its cards
	assert b.state_of({"state": "running", "cards": [done]}, busy=True) == "running"
	assert b.state_of({"state": "paused", "cards": [building]}) == "paused"
	assert b.state_of({"cards": []}) == "planning"


def test_loop_status():
	at = b.parse("2026-12-01T10:20:00+00:00")
	stamp = lambda mins: (at - timedelta(minutes=mins)).isoformat(timespec="seconds")
	log = [{"at": stamp(40), "state": "looping"}, {"at": stamp(3), "state": "looping", "pass": "waiting", "note": "CI running"}]
	assert b.loop_status({"state": "looping", "log": log}, at) == {"at": stamp(3), "pass": "waiting", "note": "CI running", "stalled": False}
	# no pass for 22 minutes: the loop is not running
	log[1]["at"] = stamp(22)
	assert b.loop_status({"state": "needs-you", "log": log}, at)["stalled"] is True
	# before the first pass it counts from when the PR opened
	assert b.loop_status({"state": "looping", "log": log[:1]}, at) == {"at": stamp(40), "pass": None, "note": None, "stalled": True}
	assert b.loop_status({"state": "satisfied", "log": log}, at) is None
	assert b.loop_status({"state": "looping"}, at) is None


def test_one_watcher_for_each_chat():
	import time
	root = new_board("onewatcher")
	out = io.StringIO()
	with contextlib.redirect_stdout(out):
		t = threading.Thread(target=board.main, args=(["watch", "--board", root, "--interval", "1"],), daemon=True)
		t.start()
		time.sleep(0.5)
		assert t.is_alive() and board.watcher_turn(root)
		with open(board.mark(root, None, "watchpid"), "w") as f:
			f.write("1")  # a newer watcher claimed the chat
		t.join(5)
	assert not t.is_alive() and "newer watcher" in out.getvalue(), out.getvalue()


def test_review():
	root = new_board("review")
	pr = lambda *a: b.main(["pr", "--board", root, "--key", "main", *a])
	pr("--pass", "waiting", "--text", "Guard: https://guard.example/desk/code-review/CR-1 (no P0/P1). Depends on frappe#1")
	pr("--pass", "fixed-and-pushed", "--text", "CI red, fixed the import")
	old = b.review_of(load(root)["prs"][0])
	assert (old["by"], old["url"], old["text"]) == ("Guard", "https://guard.example/desk/code-review/CR-1", "no P0/P1"), old
	assert b.review_of({"log": [{"at": "x", "note": "Greptile: 2 comments, both fixed"}]}) == {"by": "Greptile", "url": "", "text": "2 comments, both fixed", "at": "x"}
	assert b.review_of({"log": [{"at": "x", "note": "guard 0 findings | CI running"}]}) is None
	# the flags win over the notes, and add no step to the loop's timeline
	pr("--review-url", "https://guard.example/CR-2", "--review", "1 P1, fixed")
	p = load(root)["prs"][0]
	new = b.review_of(p)
	assert (new["by"], new["url"], new["text"]) == ("Guard", "https://guard.example/CR-2", "1 P1, fixed") and new["at"], new
	assert len(p["log"]) == 2 and p["state"] == "looping"
	assert b.review_of({"review": {"text": "Greptile: approved"}})["by"] == "Greptile"
	# --reviewer names who reviews and why: before any review, on a review, and "none" for CI only
	assert b.review_of({"reviewer": {"name": "CodeRabbit", "from": "found on this repository"}}) == {"by": "CodeRabbit", "from": "found on this repository"}
	pr("--reviewer", "Acme Review", "--reviewer-from", "from the helpdesk rule")
	named = b.review_of(load(root)["prs"][0])
	assert (named["by"], named["from"], named["text"]) == ("Acme Review", "from the helpdesk rule", "1 P1, fixed"), named
	pr("--reviewer", "none", "--reviewer-from", "you said so in the chat")
	assert b.review_of(load(root)["prs"][0]) == {"by": "", "from": "you said so in the chat"}


def test_session_context():
	path = os.path.join(TMP, "transcript.jsonl")
	usage = lambda n: {"input_tokens": 2, "cache_read_input_tokens": n, "cache_creation_input_tokens": 1000, "output_tokens": 500}
	rows = [
		{"type": "assistant", "message": {"usage": usage(50_000)}},
		{"type": "system", "subtype": "compact_boundary"},
		{"type": "user", "message": {"content": 'quoting "subtype":"compact_boundary" is not a compaction'}},
		{"type": "assistant", "message": {"usage": usage(193_000)}},
		{"type": "assistant", "isSidechain": True, "message": {"usage": usage(7)}},
		{"type": "assistant", "message": {"model": "<synthetic>", "usage": {"input_tokens": 0}}},
		{"type": "user", "message": {"content": "hi"}},
	]
	with open(path, "w") as f:
		f.write("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows) + '{"type":"assistant","mess')  # a line being written
	tail = ({"status": "idle"}, path, b.read_tail(path))
	assert b.session_context("unused", tail) == {"tokens": 194_002, "compactions": 1}
	# only what was added is read the next time
	with open(path, "a") as f:
		f.write('age":{}}\n' + json.dumps({"type": "system", "subtype": "compact_boundary"}, separators=(",", ":")) + "\n")
	assert b.compactions(path) == 2 and b._compactions[path][0] == os.path.getsize(path)
	assert b.session_context("unused", ({}, path, ["not json", "{}"])) is None
	# no session on the board: nothing, and no step either
	assert b.session_context(os.path.join(TMP, "nowhere"), ()) is None and b.session_step(os.path.join(TMP, "nowhere"), tail=()) is None
	# the step and the context share one read
	busy = ({"status": "busy"}, path, [json.dumps({"type": "assistant", "timestamp": "2026-12-01T10:00:00Z", "message": {"usage": usage(10), "content": [{"type": "tool_use", "name": "Bash", "input": {"description": "Run the tests"}}]}})])
	assert b.session_step("unused", tail=busy)["text"] == "Run the tests" and b.session_context("unused", busy)["tokens"] == 1012


def test_synced_state():
	draft, loop, merged = {"state": "draft"}, {"state": "looping"}, {"state": "merged"}
	assert board.synced_state(draft, ("open", "x")) == ("open", "x")
	assert board.synced_state({"state": "open"}, ("draft", "x")) == ("draft", "x")
	assert board.synced_state(draft, ("draft", "x")) is None
	assert board.synced_state({"state": "draft", "undraft": {"at": "t"}}, ("open", "x")) is None  # the session's to finish
	assert board.synced_state(loop, ("open", "x")) is None and board.synced_state(loop, ("draft", "x")) is None
	assert board.synced_state(loop, ("merged", "m")) == ("merged", "m")
	assert board.synced_state(merged, ("open", "x")) is None and board.synced_state(draft, None) is None


def test_session_error_and_retry():
	line = lambda **kw: json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": kw.pop("text", "ok")}]}, **kw})
	limit = line(text="Limit reached, resets 3pm", isApiErrorMessage=True, error="rate_limit")
	idle = {"status": "idle"}
	assert board.session_error((idle, "", [line(), limit, "not json"])) == {"text": "Limit reached, resets 3pm", "login": False}
	assert board.session_error((idle, "", [limit, line(isSidechain=True, isApiErrorMessage=True), line()])) is None  # it worked again
	assert board.session_error(({"status": "busy"}, "", [limit])) is None and board.session_error(None) is None
	assert board.session_error((idle, "", [line(isApiErrorMessage=True, error="authentication_failed")]))["login"]
	board.RETRIES.clear()
	due = lambda t, failed=True: board.retry_due("k", failed, t)
	assert [due(0), due(599), due(600), due(601), due(1800), due(1801)] == [False, False, True, False, True, False]
	assert not due(9999, failed=False) and "k" not in board.RETRIES


def test_mid_turn():
	chat = [{"by": "user", "at": "2026-12-04T12:01:43+05:30"}, {"by": "factory", "at": "2026-12-04T12:01:58+05:30"}]
	began = board.parse("2026-12-04T12:01:45+05:30").timestamp() * 1000
	assert board.mid_turn(chat, {"status": "busy", "statusUpdatedAt": began})
	assert not board.mid_turn(chat, {"status": "idle", "statusUpdatedAt": began})
	assert not board.mid_turn(chat, {"status": "busy", "statusUpdatedAt": began + 600000})  # a later turn: something else
	assert not board.mid_turn(chat[:1], {"status": "busy", "statusUpdatedAt": began}) and not board.mid_turn(chat, None)


def test_answered():
	chat = [{"by": "user", "open": True, "dispatched": True}, {"by": "factory"}, {"by": "user", "open": True, "dispatched": True}, {"by": "user", "open": True}]
	assert board.answered(chat) == [chat[0]]


def test_reply_options():
	root = new_board("options")
	cli("pr", "--board", root, "--key", "pr1", "--title", "One", "--say", "Start now", "--option", "Go", "--option", "Tags only")
	with board.board(root, write=False) as data:
		assert data["prs"][0]["chat"][-1]["options"] == ["Go", "Tags only"]


def test_wake():
	"""A session idle on unread messages is nudged after a minute, then twice more, and is "stuck" in between."""
	key, t = ("/b", "pr-x"), 1000.0
	b.WAKES.clear()
	assert not b.wake(key, t, True, t + 30)  # not a minute yet
	assert not b.wake(key, t, False, t + 90)  # it is working: no nudge, and not stuck
	assert b.wake(key, t, True, t + 90) and not b.WAKES[key][2]
	assert not b.wake(key, t, True, t + 120) and not b.WAKES[key][2]  # give the nudge time
	assert b.wake(key, t, True, t + 400) and b.WAKES[key][2]  # still unread: stuck, and a second nudge
	assert b.needs("demo", {"cards": [], "prs": [{"key": "x", "title": "T", "number": 7, "repo": "app"}]}, root="/b") == [
		{"kind": "stuck", "text": "App#7 stopped reading your messages, and a nudge did not wake it", "link": "/f/demo?pr=x"}]
	assert b.wake(key, t, True, t + 2000) and not b.wake(key, t, True, t + 9000)  # three nudges, no more
	assert not b.wake(key, None, True, t + 9001) and key not in b.WAKES  # read: forgotten
	chat = [{"by": "user", "at": "2026-01-01T10:00:00+00:00", "open": True, "dispatched": True}, {"by": "user", "at": "2026-01-01T10:05:00+00:00", "open": True}]
	data = {"cards": [], "prs": [{"key": "x", "chat": chat}]}
	assert b.unread_since(data, "pr-x") == b.parse("2026-01-01T10:05:00+00:00").timestamp() and b.unread_since(data) is None


if __name__ == "__main__":
	tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
	for name, fn in tests:
		fn()
		print("ok", name)
	print(f"{len(tests)} passed")


def test_bang_commands():
	"""A command for the user is a fenced block or a bare line that starts with "! "; other fences and lines are not."""
	text = "Do this:\n\n! cd /a && make\n\n```sh\nls\n```\n\n```\n! one\ntwo\n```\nNot this ! x"
	assert board.bang_commands(text) == ["cd /a && make", "one && two"]

	assert board.bang_commands("Run **one** of these in the terminal:\n1. First:\n`git push`\n2. Or:\n`git push -f`") == ["git push", "git push -f"]
	assert board.lacks_bang("Run the push in the terminal with `git push` please.") and not board.lacks_bang("Run this in the terminal:\n\n```\n! git push\n```")
	assert not board.lacks_bang("I ran it in the terminal. Done and pushed.")


def test_push_command():
	"""Only this board's own push of this pull request gets the Push button; any other command needs the terminal."""
	root = new_board("pushcmd")
	ok = f"cd ~/apps/x && python3 ~/.claude/skills/roastery/scripts/board.py push --board {root} --key x"
	assert board.push_command(ok, root, "x") == (os.path.expanduser("~/apps/x"), False)
	assert board.push_command(ok + " --force", root, "x") == (os.path.expanduser("~/apps/x"), True)
	assert board.push_command(ok, root, "y") is None  # another pull request
	assert board.push_command(ok.replace(root, "/tmp/other"), root, "x") is None  # another board
	assert board.push_command(ok + " && rm -rf ~", root, "x") is None
	assert board.push_command("git push origin main", root, "x") is None


def test_watcher_hears_a_question_nobody_waits_on():
	root = new_board("askwatch")
	cli("ask", "--board", root, "--text", "Keep it admin-only?", "--no-wait")
	cli("ask", "--board", root, "--text", "Which half?", "--no-wait")
	data = load(root)
	data["interview"][0].update(a="Yes", answered="2020-01-01T00:00:00+00:00", unheard=True)
	data["interview"][1]["thread"] = [{"by": "user", "text": "what is this asking?", "at": "2020-01-01T00:00:00+00:00", "open": True}]
	json.dump(data, open(os.path.join(root, "board.json"), "w"))
	out = json.loads(cli("watch", "--board", root, "--interval", "1"))
	assert out[0]["discuss"][0]["qid"] == "q2" and out[1]["answers"][0]["a"] == "Yes", out
	data = load(root)
	assert "unheard" not in data["interview"][0] and data["interview"][1]["thread"][0]["dispatched"]  # each is reported once
