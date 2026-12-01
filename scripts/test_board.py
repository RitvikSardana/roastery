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


if __name__ == "__main__":
	tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
	for name, fn in tests:
		fn()
		print("ok", name)
	print(f"{len(tests)} passed")
