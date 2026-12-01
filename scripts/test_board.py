#!/usr/bin/env python3
"""Checks for board.py that need no Claude session and no real tmux: `python3 scripts/test_board.py`.
tmux and the terminal are faked (see Tmux), the hub and HOME are temp folders."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import types
import urllib.error
import urllib.request

TMP = tempfile.mkdtemp(prefix="factory-test-")
os.environ["FACTORY_HUB"] = os.path.join(TMP, "hub.json")
os.environ["HOME"] = TMP  # ~/.claude/sessions and ~/.claude/projects are read from here
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board  # noqa: E402

REAL_RUN = subprocess.run
SID = "0a1b2c3d-1111-2222-3333-444455556666"


class Tmux:
	"""Stands in for subprocess.run inside board.py: a tmux server that started at `since` with the panes in
	`panes`. Every command is kept in `calls`; a new session gets pane %99."""

	def __init__(self, panes=(), since=0):
		self.panes, self.since, self.calls = set(panes), since, []

	def __call__(self, cmd, **kw):
		self.calls.append(cmd)
		out = ""
		if cmd[0] == "tmux" and "new-session" in cmd:
			self.panes.add("%99")
			out = "%99\n"
		elif cmd[0] == "tmux" and "#{start_time}" in cmd:
			out = f"{self.since}\n"
		elif cmd[0] == "tmux" and "#{pane_id}" in cmd and "-t" in cmd:
			pane = cmd[cmd.index("-t") + 1]
			out = pane + "\n" if pane in self.panes else ""
		return types.SimpleNamespace(stdout=out, stderr="", returncode=0)


@contextlib.contextmanager
def tmux(**kw):
	fake = Tmux(**kw)
	board.subprocess.run = fake
	try:
		yield fake
	finally:
		board.subprocess.run = REAL_RUN


def cli(*args):
	out = io.StringIO()
	with contextlib.redirect_stdout(out):
		board.main([str(a) for a in args])
	return out.getvalue()


def new_board(name):
	root = os.path.join(TMP, name, ".factory", "demo")
	cli("init", "--board", root, "--feature", "Demo", "--project", os.path.join(TMP, name))
	return root


def edit(root):
	return board.board(root)


def save_session(root, who=None, sid=SID):
	"""As a watcher would: the session id on the board, and Claude's transcript of it."""
	os.makedirs(os.path.join(TMP, ".claude", "projects", "p"), exist_ok=True)
	open(os.path.join(TMP, ".claude", "projects", "p", f"{sid}.jsonl"), "w").close()
	with open(board.mark(root, who, "session"), "w") as f:
		f.write(f"{sid}\n{TMP}")


@contextlib.contextmanager
def server():
	httpd = board.ThreadingHTTPServer(("127.0.0.1", 0), board.Handler)
	threading.Thread(target=httpd.serve_forever, daemon=True).start()
	try:
		yield f"http://127.0.0.1:{httpd.server_address[1]}"
	finally:
		httpd.shutdown()


def post(base, fid, action, body):
	req = urllib.request.Request(f"{base}/api/f/{fid}/{action}", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
	try:
		with urllib.request.urlopen(req, timeout=10) as r:
			return r.status, json.load(r)
	except urllib.error.HTTPError as e:
		return e.code, json.load(e)


def get(base, fid):
	with urllib.request.urlopen(f"{base}/api/f/{fid}", timeout=10) as r:
		return json.load(r)


def fid_of(root):
	with board.board(root, write=False) as data:
		return data.get("fid") or next(r["fid"] for r in board.hub_rows() if r["board"] == os.path.abspath(root))


# ---- step 1: a stopped session, and resuming it


def test_session_script():
	assert board.session_script("/a b", "it's /ritvik-factory X") == "#!/bin/zsh -il\ncd '/a b' && exec claude 'it'\"'\"'s /ritvik-factory X'\n"
	assert board.session_script("/p", "go on", SID) == f"#!/bin/zsh -il\ncd /p && exec claude --resume {SID} 'go on'\n"


def test_markers():
	root = new_board("markers")
	assert board.mark(root) == os.path.join(root, ".watcher")
	assert board.mark(root, None, "session") == os.path.join(root, ".session")
	assert board.mark(root, "pr-a/b c") == os.path.join(root, ".watcher-pr-a-b-c")  # a key never leaves the board's folder
	board.mark_watching(root, "%5", f"{SID}\n/x")
	assert open(os.path.join(root, ".watcher")).read() == "%5" and open(os.path.join(root, ".session")).read() == f"{SID}\n/x"
	board.mark_watching(root, "%6", "")  # no session id found: the last one stays
	assert open(os.path.join(root, ".session")).read() == f"{SID}\n/x"
	assert board.saved_session(root) == (None, None)  # Claude has no such conversation
	save_session(root)
	assert board.saved_session(root) == (SID, TMP)


def test_pane_of_ignores_panes_from_before_a_reboot():
	root = new_board("panes")
	board.mark_watching(root, "%5", "")
	with tmux(panes={"%5"}, since=0):
		assert board.pane_of(root) == "%5"
	with tmux(panes={"%5"}, since=time.time() + 60):  # the tmux server started after the marker: %5 is someone else's
		try:
			board.pane_of(root)
			raise AssertionError("a pane from before the reboot was used")
		except OSError:
			pass
		with board.board(root, write=False) as data:
			assert not board.live(root, data)
	with tmux(panes=set()):  # the pane closed: not live, though the watcher ran a moment ago
		with board.board(root, write=False) as data:
			assert not board.live(root, data)
	board.mark_watching(root, "", "")  # a session outside tmux: its watcher's time is all there is
	with tmux():
		with board.board(root, write=False) as data:
			assert board.live(root, data)


def test_stopped():
	root = new_board("stopped")
	cli("card", "--board", root, "--id", "a", "--title", "A")
	with board.board(root, write=False) as data:
		assert board.waiting(data)  # a card that isn't Done
		assert not board.stopped(root, data, alive=False)  # no session was ever here
		assert not board.stopped(root, {**data, "started": {"at": board.now()}}, alive=True)
		assert board.stopped(root, {**data, "started": {"at": board.now()}}, alive=False)
	save_session(root)
	cli("move", "--board", root, "--id", "a", "--column", "Done")
	with board.board(root, write=False) as data:
		assert not board.stopped(root, data, alive=False)  # finished and quiet
	cli("pr", "--board", root, "--key", "pr1", "--title", "One", "--state", "looping")
	with board.board(root, write=False) as data:
		assert board.stopped(root, data, alive=False)
	cli("pr", "--board", root, "--key", "pr1", "--state", "merged")
	with board.board(root, write=False) as data:
		assert not board.stopped(root, data, alive=False)
	with edit(root) as data:
		data["prs"][0]["chat"] = [{"cid": "m1", "by": "user", "text": "hi", "at": board.now(), "open": True}]
	with board.board(root, write=False) as data:
		assert board.stopped(root, data, alive=False)


def test_revive_resumes_the_saved_session():
	root = new_board("revive")
	cli("card", "--board", root, "--id", "a", "--title", "A")
	fid = fid_of(root)
	save_session(root)
	with server() as base, tmux() as fake:
		assert get(base, fid)["stopped"] is True
		status, out = post(base, fid, "revive", {})
		assert status == 200 and out["started"]["pane"] == "%99", out
		script = open(os.path.join(root, "start.sh")).read()
		assert script.startswith(f"#!/bin/zsh -il\ncd {TMP} && exec claude --resume {SID} 'This session was stopped"), script
		assert f"board.py watch --board {root}" in script
		assert any("new-session" in c for c in fake.calls)
		payload = get(base, fid)
		assert payload["live"] is True and payload["stopped"] is False
		status, out = post(base, fid, "revive", {})  # one is running now
		assert status == 409, out


def test_revive_without_a_session_id_starts_fresh():
	root = new_board("fresh")
	cli("card", "--board", root, "--id", "a", "--title", "A")
	cli("comment", "--board", root, "--id", "a", "--text", "Make it blue")
	with edit(root) as data:
		data["started"] = {"at": "2020-01-01T00:00:00+00:00", "pane": "%1"}
		data["cards"][0]["comments"][0]["dispatched"] = True  # the dead session had it
	fid = fid_of(root)
	with server() as base, tmux():
		assert get(base, fid)["stopped"] is True
		status, out = post(base, fid, "revive", {})
		assert status == 200, out
	script = open(os.path.join(root, "start.sh")).read()
	assert "--resume" not in script and "/ritvik-factory The session on the board at" in script and "RESUME.md" in script, script
	with board.board(root, write=False) as data:
		assert "dispatched" not in data["cards"][0]["comments"][0]  # the new session's watcher reports it again


if __name__ == "__main__":
	tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
	for name, fn in tests:
		fn()
		print(f"ok  {name}")
	print(f"{len(tests)} passed")
