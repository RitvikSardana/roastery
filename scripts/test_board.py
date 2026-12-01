#!/usr/bin/env python3
"""Checks for board.py: `python3 scripts/test_board.py`. Plain asserts, a temp dir, its own hub."""

import contextlib
import io
import os
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="factory-test-")
os.environ["FACTORY_HUB"] = os.path.join(TMP, "hub.json")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board  # noqa: E402


def cli(*argv):
	out = io.StringIO()
	with contextlib.redirect_stdout(out):
		board.main(list(argv))
	return out.getvalue()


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
	for name, fn in list(globals().items()):
		if name.startswith("test_"):
			fn()
			print("ok", name)
