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


def watch(root):
	"""One pass of the watcher: its events, or [] when nothing waits (it would sleep)."""

	class Quiet(Exception):
		pass

	def stop(_):
		raise Quiet

	sleep, board.time.sleep = board.time.sleep, stop
	try:
		return json.loads(cli("watch", "--board", root))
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
	open(os.path.join(root, ".watcher"), "w").close()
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


if __name__ == "__main__":
	tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
	for name, fn in tests:
		fn()
		print("ok", name)
	print(f"{len(tests)} passed")
