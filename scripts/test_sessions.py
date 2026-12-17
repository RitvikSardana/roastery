#!/usr/bin/env python3
"""Checks for board.py that need no Claude session and no real tmux: `python3 scripts/test_board.py`.
tmux and the terminal are faked (see Tmux), the hub and HOME are temp folders."""

import contextlib
import io
import json
import os
import shutil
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
		self.pgrep = ""  # what `pgrep -af board.py` lists

	def __call__(self, cmd, **kw):
		self.calls.append(cmd)
		out = ""
		if cmd[0] == "tmux" and "new-session" in cmd:
			self.panes.add("%99")
			out = "%99 9\n"
		elif cmd[0] == "tmux" and "#{start_time}" in cmd:
			out = f"{self.since}\n"
		elif cmd[0] == "tmux" and "#{pane_id}" in cmd and "-t" in cmd:
			pane = cmd[cmd.index("-t") + 1]
			out = pane + "\n" if pane in self.panes else ""
		elif cmd[0] == "tmux" and "#{pane_pid}" in cmd:
			out = "4242\n"  # see claude_status
		elif cmd[0] == "pgrep":
			out = self.pgrep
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


def claude_status(status):
	"""The status file Claude Code keeps for the process in a pane (the fake tmux says every pane runs pid 4242)."""
	os.makedirs(os.path.join(TMP, ".claude", "sessions"), exist_ok=True)
	with open(os.path.join(TMP, ".claude", "sessions", "4242.json"), "w") as f:
		json.dump({"status": status, "sessionId": SID}, f)


def say(root, key, text, kind="prs"):
	"""A message from the user in a chat, as the board's page posts it."""
	with board.board(root) as data:
		chat = next(x for x in data[kind] if x["key"] == key).setdefault("chat", [])
		chat.append({"cid": f"m{len(chat) + 1}", "by": "user", "text": text, "at": board.now(), "open": True})


def chat(root, key, kind="prs"):
	with board.board(root, write=False) as data:
		return next(x for x in data[kind] if x["key"] == key).get("chat", [])


def two_prs(name):
	"""A board with a card and two PRs."""
	root = new_board(name)
	cli("card", "--board", root, "--id", "a", "--title", "A")
	cli("pr", "--board", root, "--key", "pr1", "--title", "One")
	cli("pr", "--board", root, "--key", "pr2", "--title", "Two")
	return root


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
	own = f"--plugin-dir {board.PLUGIN} "  # the session loads the plugin this hub runs from
	assert board.session_script("/a b", "it's /roastery:build X") == f"#!/bin/zsh -il\ncd '/a b' && exec claude {own}'it'\"'\"'s /roastery:build X'\n"
	assert board.session_script("/p", "go on", SID) == f"#!/bin/zsh -il\ncd /p && exec claude {own}--resume {SID} 'go on'\n"


def test_no_show():
	"""A session the hub started that never reports is a no-show after three minutes; a status line or a watcher is a sign."""
	root = new_board("noshow")
	ago = lambda s: board.datetime.fromtimestamp(board.time.time() - s).astimezone().isoformat(timespec="seconds")
	assert not board.no_show(root, {})  # never started
	assert not board.no_show(root, {"started": {"at": ago(60)}})  # give it time
	assert not board.no_show(root, {"started": {"at": ago(600), "error": "no terminal"}})  # that has its own notice
	assert board.no_show(root, {"started": {"at": ago(600)}, "status_at": ago(900)})
	assert not board.no_show(root, {"started": {"at": ago(600)}, "status_at": ago(500)})  # it set a status line
	board.mark_watching(root, "%1", "")
	assert not board.no_show(root, {"started": {"at": ago(600)}})  # it asked or watches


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
		assert script.startswith(f"#!/bin/zsh -il\ncd {TMP} && exec claude --plugin-dir {board.PLUGIN} --resume {SID} 'This session had stopped"), script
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
	assert "--resume" not in script and "/roastery:build The session on the board at" in script and "RESUME.md" in script, script
	with board.board(root, write=False) as data:
		assert "dispatched" not in data["cards"][0]["comments"][0]  # the new session's watcher reports it again


# ---- step 2: a PR chat with its own session


def test_own_session():
	assert board.watch_cmd("/b") == "board.py watch --board /b" and board.watch_cmd("/b", "pr-x") == "board.py watch --board /b --pr x"


def test_watchers_split_the_chats():
	root = two_prs("split")
	say(root, "pr1", "for the PR's own session")
	say(root, "pr2", "for the board's session")
	cli("comment", "--board", root, "--id", "a", "--text", "a card comment")
	# the board's watcher: the comment, never a PR's chat
	found = json.loads(cli("watch", "--board", root))
	assert not [e for e in found if "pr_chat" in e], found
	assert [e["id"] for e in found if "comments" in e] == ["a"], found
	assert "dispatched" not in chat(root, "pr1")[0]
	assert open(os.path.join(root, ".watcher")).read() is not None and not os.path.exists(os.path.join(root, ".watcher-pr-pr1"))
	# pr1's own watcher: its chat only, and its own marker
	say(root, "pr2", "another one for the board")
	cli("comment", "--board", root, "--id", "a", "--text", "another comment")
	found = json.loads(cli("watch", "--board", root, "--pr", "pr1"))
	assert len(found) == 1 and found[0]["pr_chat"]["key"] == "pr1" and found[0]["messages"][0]["text"] == "for the PR's own session", found
	assert os.path.exists(os.path.join(root, ".watcher-pr-pr1"))
	assert chat(root, "pr1")[0]["dispatched"] and "dispatched" not in chat(root, "pr2")[1]
	# its "mark ready" reaches it too
	with board.board(root) as data:
		data["prs"][0].update(state="draft", undraft={"at": board.now()})
	found = json.loads(cli("watch", "--board", root, "--pr", "pr1"))
	assert [p["key"] for p in found[0]["mark_ready"]] == ["pr1"], found
	for bad in (["watch", "--all", "--pr", "pr1"], ["watch", "--board", root, "--pr", "nope"]):
		try:
			cli(*bad)
			raise AssertionError(bad)
		except SystemExit:
			pass


def test_ask_leaves_own_session_chats():
	root = two_prs("ask")
	say(root, "pr1", "not for the board's session")
	try:
		cli("ask", "--board", root, "--text", "Blue or green?", "--timeout", "0")
		raise AssertionError("ask returned without an answer")
	except SystemExit as e:
		assert "no answer yet" in str(e)
	assert "dispatched" not in chat(root, "pr1")[0]


def test_tell_reaches_the_board_session_once():
	root = two_prs("tell")
	cli("pr", "--board", root, "--key", "pr1", "--tell", "The API is now get_tags(app)")
	out = json.loads(cli("watch", "--board", root))
	assert out[0]["pr_update"]["key"] == "pr1" and out[0]["updates"] == ["The API is now get_tags(app)"], out
	with board.board(root, write=False) as data:
		assert not any(s.get("tell") and not s.get("dispatched") for s in data["prs"][0]["log"])


def test_run_opens_a_terminal_with_the_command():
	root = two_prs("run")
	fid = fid_of(root)
	cli("pr", "--board", root, "--key", "pr1", "--say", "Do this:\n\n! true")
	with server() as base, tmux():
		mac = sys.platform == "darwin"  # a Mac shows the prompt; elsewhere the press itself runs the command
		assert post(base, fid, "run", {"key": "pr1", "cid": "m1", "n": 0}) == (200, {"attach": "tmux attach -t 9"} if mac else {"running": True})
		assert mac or post(base, fid, "run", {"key": "pr1", "cid": "m1", "n": 0})[0] == 409  # one press per command
		assert ("ROASTERY_RUN_GO=1" in open(os.path.join(root, "run-pr1.sh")).read()) != mac
		assert open(os.path.join(root, "run-pr1.sh")).read().endswith(f"board.py run --fid {fid} --key pr1 --cid m1 --n 0\n")
		assert post(base, fid, "run", {"key": "pr1; rm -rf ~", "cid": "m1", "n": 0})[0] == 400


def test_feature_video_from_request_to_file():
	root = two_prs("video")
	fid = fid_of(root)
	shot, clip, story = (os.path.join(root, n) for n in ("s.png", "clip.mp4", "story.md"))
	for path, raw in ((shot, b"\x89PNG\r\n\x1a\n"), (clip, b"0123456789"), (story, b"1. Settings, empty\n2. Add an account")):
		with open(path, "wb") as f:
			f.write(raw)
	with server() as base, tmux():
		assert post(base, fid, "video-new", {"text": "the setup"})[0] == 409  # its card is not Done yet
		cli("shot", "--board", root, "--id", "a", "--agent", "build:a", "--file", shot, "--caption", "WhatsApp settings / empty / desktop / light")
		cli("move", "--board", root, "--id", "a", "--column", "Done")
		state = json.load(urllib.request.urlopen(f"{base}/api/f/{fid}"))
		assert state["can_video"] and "Show WhatsApp settings" in state["video_presets"]
		assert post(base, fid, "video-new", {"text": "the setup"}) == (200, {"vid": "v1"})
		video = lambda: json.load(urllib.request.urlopen(f"{base}/api/f/{fid}"))["video"]  # the API waits for the write the reply raced
		assert video()["items"][0]["state"] == "planning" and video()["chat"][0]["open"] and video()["started"]  # its session started
		assert post(base, fid, "video-record", {"vid": "v1"})[0] == 409  # nothing to record before the storyboard
		cli("video", "--board", root, "--id", "v1", "--storyboard", story)
		assert video()["items"][0]["state"] == "storyboard"
		assert post(base, fid, "video-record", {"vid": "v1"})[0] == 200 and video()["items"][0]["state"] == "recording"
		cli("video", "--board", root, "--id", "v1", "--file", clip, "--say", "Done")
		item = video()["items"][0]
		assert item["state"] == "ready" and item["file"] == "videos/v1-1.mp4" and video()["chat"][-1]["by"] == "factory"
		assert video()["chat"][-1]["video"] == "v1"  # the reply lands in that video's thread
		assert post(base, fid, "video-chat", {"text": "slower typing", "vid": "v9"})[0] == 400
		assert post(base, fid, "video-chat", {"text": "slower typing", "vid": "v1"})[0] == 200 and video()["chat"][-1]["video"] == "v1"
		part = urllib.request.urlopen(urllib.request.Request(f"{base}/f/{fid}/{item['file']}", headers={"Range": "bytes=2-5"}))
		assert part.status == 206 and part.read() == b"2345" and part.headers["Content-Range"] == "bytes 2-5/10"
		assert post(base, fid, "video-delete", {"vid": "v1"})[0] == 200
		assert not video()["items"] and not os.path.exists(os.path.join(root, "videos", "v1-1.mp4"))


def test_pause_and_resume_from_the_board():
	root = two_prs("pause")
	fid = fid_of(root)
	with server() as base, tmux():
		assert post(base, fid, "unpause", {})[0] == 409  # not paused
		assert post(base, fid, "pause", {}) == (200, {"state": "paused"})
		assert post(base, fid, "pause", {})[0] == 409
		assert json.load(urllib.request.urlopen(f"{base}/api/f/{fid}"))["state"] == "paused"
		assert post(base, fid, "unpause", {}) == (200, {"state": "running"})  # no session was on it: one starts
		assert json.load(urllib.request.urlopen(f"{base}/api/f/{fid}"))["state"] == "running"


def test_pr_chat_starts_and_resumes_its_own_session():
	root = two_prs("prchat")
	fid = fid_of(root)
	script = os.path.join(root, "start-pr-pr1.sh")
	with server() as base, tmux() as fake:
		board.SESSION_STATES.clear()
		assert get(base, fid)["prs"][0]["session"] == {"live": False, "stopped": False}
		assert post(base, fid, "pr-chat", {"key": "pr1", "text": "Rebase it"})[0] == 200
		text = open(script).read()
		assert f"exec claude --plugin-dir {board.PLUGIN} '/roastery:build You are the session for one pull request, pr1 (One), on the board at" in text and f"board.py watch --board {root} --pr pr1" in text and "--resume" not in text, text
		with board.board(root, write=False) as data:
			assert data["prs"][0]["started"]["pane"] == "%99" and "chat_session" not in data and "started" not in data
		assert post(base, fid, "pr-chat", {"key": "pr1", "text": "And retitle it"})[0] == 200
		assert sum("new-session" in c for c in fake.calls) == 1  # the second message waits for the same session
		board.SESSION_STATES.clear()
		assert get(base, fid)["prs"][0]["session"]["live"] is True
		# Nudge, Allow and Stop reach the PR's pane, not the board's (which has none here)
		claude_status("idle")
		assert post(base, fid, "nudge", {})[0] == 409
		assert post(base, fid, "nudge", {"pr": "pr1"})[0] == 200
		assert ["tmux", "send-keys", "-t", "%99", "Enter"] in fake.calls
		with board.board(root) as data:
			data["prs"][0]["chat"][0]["dispatched"] = True
		assert post(base, fid, "pr-stop", {"key": "pr1"})[0] == 200
		assert ["tmux", "send-keys", "-t", "%99", "Escape"] in fake.calls
		# the pane dies (a reboot): the chat's session is stopped, and the next message carries the old conversation on
		fake.panes.clear()
		with board.board(root) as data:
			data["prs"][0]["started"]["at"] = "2020-01-01T00:00:00+00:00"
		say(root, "pr1", "still there?")
		save_session(root, "pr-pr1")
		board.SESSION_STATES.clear()
		assert get(base, fid)["prs"][0]["session"] == {"live": False, "stopped": True}
		assert get(base, fid)["stopped"] is False  # the board's own session never was
		assert post(base, fid, "revive", {"pr": "pr1"})[0] == 200
		text = open(script).read()
		assert f"exec claude --plugin-dir {board.PLUGIN} --resume {SID} 'This session had stopped" in text and "--pr pr1" in text, text
		assert post(base, fid, "revive", {"pr": "pr1"})[0] == 409
		assert post(base, fid, "revive", {"pr": "nope"})[0] == 400


def test_idle_tells_the_watchers_apart():
	root = two_prs("idle")
	board.mark_watching(root, "%5", "")
	board.mark_watching(root, "%6", "", "pr-pr1")
	claude_status("idle")
	with tmux(panes={"%5", "%6"}) as fake:
		assert board.session_idle(root) and board.session_idle(root, "pr-pr1")
		fake.pgrep = f"77 python3 /s/board.py watch --board {root} --pr pr1\n"
		assert board.session_idle(root) and not board.session_idle(root, "pr-pr1")
		fake.pgrep = f"77 python3 /s/board.py watch --board {root} --pr pr10\n78 python3 /s/board.py watch --board {root}\n"
		assert not board.session_idle(root) and board.session_idle(root, "pr-pr1")


# ---- step 3: the master chat


def test_master_chat():
	root = two_prs("master")
	fid = fid_of(root)
	with server() as base, tmux() as fake:
		board.SESSION_STATES.clear()
		# a message in the board's chat starts the board's session, never a PR's
		assert post(base, fid, "master-chat", {"text": "Rename the field in both PRs"})[0] == 200
		with board.board(root, write=False) as data:
			assert data["started"]["pane"] == "%99" and data["master"]["chat"][0]["open"] and "started" not in data["prs"][0]
		# the board's watcher hands it over as the master's chat
		(event,) = json.loads(cli("watch", "--board", root))
		assert event["master_chat"] is True and event["messages"][0]["text"] == "Rename the field in both PRs" and "chat --board" in event["reply"], event
		# the master passes it on: an open message in that PR's chat, and that PR's session starts
		fake.panes.clear()
		cli("chat", "--board", root, "--pr", "pr1", "--order", "Rename the field to app")
		with board.board(root, write=False) as data:
			sent = data["prs"][0]["chat"][-1]
			assert sent["via"] == "master" and sent["open"] and sent["by"] == "user" and data["prs"][0]["started"]["pane"] == "%99"
			assert data["master"]["chat"][-1]["to"] == "pr1" and data["master"]["chat"][0].get("open")
		(event,) = json.loads(cli("watch", "--board", root, "--pr", "pr1"))
		assert event["messages"][0]["text"] == "Rename the field to app"
		# --say closes what was handed over
		cli("chat", "--board", root, "--say", "Passed on.", "--option", "Go")
		with board.board(root, write=False) as data:
			assert "open" not in data["master"]["chat"][0] and data["master"]["chat"][-1]["options"] == ["Go"]
		try:
			cli("chat", "--board", root, "--pr", "nope", "--order", "x")
			raise AssertionError("passed work to a PR that isn't there")
		except SystemExit:
			pass


if __name__ == "__main__":
	tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
	for name, fn in tests:
		fn()
		print(f"ok  {name}")
	print(f"{len(tests)} passed")
	shutil.rmtree(TMP, ignore_errors=True)


def test_open_terminal_without_tmux(monkeypatch):
	"""No tmux: a Linux board says to install it instead of failing on a missing program."""
	monkeypatch.setattr(board.shutil, "which", lambda name: None)
	monkeypatch.setattr(board.sys, "platform", "linux")
	assert "tmux is not installed" in board.open_terminal("/tmp/x.sh")["error"]


def test_press_trust(monkeypatch):
	"""Trust this folder moves the cursor from wherever it is to Yes, then confirms; no screen, no key."""
	sent = []
	monkeypatch.setattr(board, "pane_of", lambda root, who=None: "%9")
	monkeypatch.setattr(board.subprocess, "run", lambda cmd, **kw: sent.append(cmd[-1]))
	monkeypatch.setattr(board.time, "sleep", lambda s: None)
	monkeypatch.setattr(board, "session_screen", lambda root, data: {"text": " ❯ No, exit\n   Yes, I trust this folder", "trust": True})
	assert board.press("/b", {}, "trust") is None and sent == ["Down", "Enter"]
	sent.clear()
	monkeypatch.setattr(board, "session_screen", lambda root, data: {"text": "   No, exit\n ❯ Yes, I trust this folder", "trust": True})
	assert board.press("/b", {}, "trust") is None and sent == ["Enter"]
	assert board.press("/b", {}, "rm -rf") == "unknown key"
	monkeypatch.setattr(board, "session_screen", lambda root, data: None)
	assert board.press("/b", {}, "enter") and sent == ["Enter"]  # refused: nothing more was typed


def test_move_to_another_bench(monkeypatch=None):
	import subprocess, tempfile
	home = tempfile.mkdtemp()
	for name in ("one", "two"):
		for d in ("sites", "apps/shop"):
			os.makedirs(os.path.join(home, name, d))
		open(os.path.join(home, name, "sites", "common_site_config.json"), "w").write("{}")
	git = lambda *a: subprocess.run(["git", "-C", os.path.join(home, "one", "apps", "shop"), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], capture_output=True, check=True)
	git("init", "-q", "-b", "feat/x"); git("commit", "-q", "--allow-empty", "-m", "x")
	old_scan, old_hub = os.environ.get("FACTORY_SCAN"), board.HUB
	os.environ["FACTORY_SCAN"], board.HUB = home, os.path.join(home, "hub.json")
	try:
		one, two = os.path.join(home, "one"), os.path.join(home, "two")
		fid = board.new_feature("Move me", one, ["shop"])
		assert board.move_feature(fid, check=True) == {"bench": one, "apps": ["shop"], "blockers": [], "branches": [], "live": False}  # planning: free to move
		root = next(r["board"] for r in board.hub_rows() if r["fid"] == fid)
		with board.board(root) as data:
			data["cards"] = [{"id": "c1", "title": "t", "column": "Building"}]
		try:  # built on a branch that is on no remote: the code would be left behind
			board.move_feature(fid, two)
			raise AssertionError("moved with unpushed commits")
		except LookupError as e:
			assert "not pushed" in str(e), e
		with board.board(root) as data:
			data["cards"] = []
		new = board.move_feature(fid, two)["board"]
		assert new == os.path.join(two, ".factory", fid) and not os.path.exists(root) and board.bench_of(new) == two
		assert next(r for r in board.hub_rows() if r["fid"] == fid)["project"] == two
	finally:
		board.HUB = old_hub
		os.environ.pop("FACTORY_SCAN") if old_scan is None else os.environ.update(FACTORY_SCAN=old_scan)


def test_storyboard_as_shots():
	import tempfile
	root = new_board("shots") if "new_board" in globals() else None
	d = tempfile.mkdtemp()
	shot = lambda text: {"screen": "Settings > Hours", "text": text, "captions": ["Two shifts"], "seconds": 4}
	path = os.path.join(d, "s.json")
	json.dump({"shots": [shot("a"), shot("b")], "demo": {"summary": "2 shifts"}}, open(path, "w"))
	first = board.storyboard_of(path)
	assert len(first["shots"]) == 2 and "updated" not in first["shots"][0] and first["demo"]["summary"] == "2 shifts" and "Caption: Two shifts" in first["storyboard"]
	json.dump({"shots": [shot("a"), shot("changed"), shot("new")]}, open(path, "w"))
	assert [s.get("updated", False) for s in board.storyboard_of(path, first["shots"])["shots"]] == [False, True, True]
	open(os.path.join(d, "s.md"), "w").write("1. old style")
	assert board.storyboard_of(os.path.join(d, "s.md")) == {"storyboard": "1. old style", "shots": None, "demo": None}
