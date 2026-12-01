"""Checks for board.py: `python3 scripts/test_board.py`. Plain asserts on a throwaway hub and board."""

import json
import os
import sys
import tempfile
from datetime import timedelta

TMP = tempfile.mkdtemp(prefix="factory-test-")
os.environ["FACTORY_HUB"] = os.path.join(TMP, "hub.json")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board as b  # noqa: E402


def new_board(name):
	root = os.path.join(TMP, name, ".factory", "demo")
	b.main(["init", "--board", root, "--feature", name, "--project", os.path.join(TMP, name)])
	return root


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


if __name__ == "__main__":
	for name, fn in list(globals().items()):
		if name.startswith("test_"):
			fn()
			print("ok", name)
