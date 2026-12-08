#!/usr/bin/env python3
"""Check a Frappe bench before (and while) factory agents work on it. Stdlib only.

  preflight.py --bench ~/bench-dev --app helpdesk --site tests --site e2e.localhost \\
               --url http://e2e.localhost:8085/helpdesk --url http://e2e.localhost:8005/helpdesk/my-tickets [--fix] [--migrate]
  preflight.py --bench ~/bench-dev --url ... --watch 60 [--fix]   # bench watchdog: exits (printing what broke) when the bench goes down

Prints one line per check and a last PREFLIGHT line. Checks marked e2e only block e2e: the workflow can start
beside them while they're fixed. --fix starts this bench when it's down (or restarts its own processes when the
web server doesn't answer). --migrate migrates every --site in parallel, each under its own lock. Exit 1 on FAIL.
"""

import argparse
import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

results = []
quiet = False  # the watchdog prints only what broke


def report(status, name, detail="", e2e=False):
	results.append((status, name, e2e))
	if not quiet or status in ("FAIL", "fix"):
		print(f"{status:<5} {name}{' (e2e)' if e2e else ''}: {detail}", flush=True)


def http(url, timeout=10):
	try:
		with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "factory-preflight"}), timeout=timeout) as r:
			return r.status
	except urllib.error.HTTPError as e:
		return e.code
	except (OSError, ValueError):
		return None


def port_open(port, host="127.0.0.1"):
	try:
		socket.create_connection((host, port), timeout=2).close()
		return True
	except OSError:
		return False


def bench_pids(bench, pattern):
	"""PIDs matching pattern whose working directory is inside this bench (other benches run on the same machine)."""
	out = []
	for pid in subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True).stdout.split():
		try:
			cwd = os.readlink(f"/proc/{pid}/cwd")
		except OSError:  # no /proc (macOS): ask lsof
			cwd = subprocess.run(["lsof", "-a", "-p", pid, "-d", "cwd", "-Fn"], capture_output=True, text=True).stdout.rpartition("\nn")[2].strip()
		if cwd == bench or cwd.startswith(bench + os.sep):
			out.append(int(pid))
	return out


def web_up(bench, config):
	code = http(f"http://127.0.0.1:{config.get('webserver_port', 8000)}/api/method/ping")  # 404 is fine: no site named 127.0.0.1
	return code is not None and code < 500


def start_bench(bench, config):
	"""Stop this bench's own processes (cwd-checked) and run `bench start` detached, then wait for the web server."""
	for pid in bench_pids(bench, "honcho start|bench start"):
		try:
			os.kill(pid, 15)
		except OSError:
			pass
	time.sleep(3)
	log = open(os.path.join(bench, "logs", "factory-bench-start.log"), "a")
	subprocess.Popen(["bench", "start"], cwd=bench, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
	for _ in range(60):
		if web_up(bench, config):
			return True
		time.sleep(2)
	return False


def check_stack(a, bench, config, fix):
	port = config.get("webserver_port", 8000)
	if not web_up(bench, config) and fix:
		report("fix", "bench", "web server down; restarting this bench (bench start, log: logs/factory-bench-start.log)")
		start_bench(bench, config)
	if web_up(bench, config):
		report("ok", "web server", f":{port} answers")
	else:
		report("FAIL", "web server", f":{port} doesn't answer; run `bench start` in {bench}" + ("" if fix else ", or pass --fix"))
	for key in ("redis_cache", "redis_queue"):
		m = re.search(r":(\d+)", config.get(key, ""))
		if m:
			ok = port_open(int(m.group(1)))
			report("ok" if ok else "FAIL", key, f":{m.group(1)} {'answers' if ok else 'is down'}")
	workers = bench_pids(bench, "bench worker|frappe.utils.bench_helper frappe worker|rq worker")
	report("ok" if workers else "FAIL", "background workers", f"{len(workers)} running" if workers else "none running: enqueued jobs (emails, SLA) never run")
	for url in a.url:
		code = http(url, timeout=20)
		report("ok" if code and code < 500 else "FAIL", "url", f"{url} -> {code or 'no answer'}", e2e=True)


def run_checks(a, bench, config):
	check_stack(a, bench, config, a.fix)

	# branches: each app on what its CI pairs with it (a Frappe app's workflows name the frappe branch they check out)
	for app in [a.app] if a.app else []:
		repo = os.path.join(bench, "apps", app)
		branch = subprocess.run(["git", "-C", repo, "branch", "--show-current"], capture_output=True, text=True).stdout.strip()
		frappe = subprocess.run(["git", "-C", os.path.join(bench, "apps", "frappe"), "branch", "--show-current"], capture_output=True, text=True).stdout.strip()
		ci = set()
		for wf in glob.glob(os.path.join(repo, ".github", "workflows", "*.y*ml")):
			text = open(wf).read()
			for m in re.finditer(r"frappe/frappe\b[^\n]*\n(?:[^\n]*\n){0,3}?\s*ref:\s*['\"]?([\w./-]+)", text):
				ci.add(m.group(1))
			ci.update(re.findall(r"bench init[^\n]*--frappe-branch[ =]['\"]?([\w./-]+)", text))
		ci = {b for b in ci if "$" not in b}
		status = "ok" if not ci or frappe in ci else "warn"
		report(status, "branches", f"{app} on {branch}, frappe on {frappe}" + (f"; {app}'s CI uses frappe {', '.join(sorted(ci))}" if ci else ""))

	# disk: Playwright traces and videos fill it, and a full disk fails every agent at once
	free = shutil.disk_usage(bench).free / 1e9
	report("ok" if free > 10 else "warn" if free > 3 else "FAIL", "disk", f"{free:.0f} GB free")

	# Playwright's browser launches (its system libraries are installed)
	if a.app:
		repo = os.path.join(bench, "apps", a.app)
		r = subprocess.run(["node", "-e", "require('playwright').chromium.launch().then((b) => b.close())"], cwd=repo, capture_output=True, text=True, timeout=60)
		report("ok" if r.returncode == 0 else "FAIL", "playwright", "chromium launches" if r.returncode == 0 else (r.stderr.strip().splitlines() or ["failed"])[-1][:200] + "; run `npx playwright install --with-deps chromium`", e2e=True)
		cfg = next(iter(glob.glob(os.path.join(repo, "playwright.config.*"))), None)
		if cfg:
			m = re.search(r"trace:\s*['\"]([\w-]+)", open(cfg).read())
			if m and m.group(1) != "off":
				report("warn", "playwright traces", f"trace: {m.group(1)} in {os.path.basename(cfg)}; pass --trace off in the tests.e2e command so runs don't fill the disk", e2e=True)

	# skills the agents load: a broken symlink makes every Skill call fail, and agents carry on without it
	for name in a.skill:
		# "plugin:skill" is a plugin's skill (an installed plugin, or one cloned into ~/.claude/skills); else a personal skill
		plugin, _, skill = name.rpartition(":")
		found = any(glob.glob(os.path.expanduser(p)) for p in ([f"~/.claude/plugins/cache/*/{plugin}/*/skills/{skill}/SKILL.md", f"~/.claude/skills/{plugin}/skills/{skill}/SKILL.md"] if plugin else [f"~/.claude/skills/{name}/SKILL.md"]))
		report("ok" if found else "FAIL", "skill", f"{name} " + ("found" if found else f"missing; install the `{plugin}` plugin (the roastery-frappe preset brings the Frappe ones)" if plugin else f"missing (~/.claude/skills/{name}); copy it onto this machine"))

	# PR previews copy a site's database with sudo mysql
	ways = (["mysql"], ["mysql", "-uroot"], ["sudo", "-n", "mysql"])  # as preview.py db_admin
	ok = next((" ".join(w) for w in ways if subprocess.run([*w, "-Ne", "select count(*) from mysql.user"], capture_output=True).returncode == 0), None)
	report("ok" if ok else "warn", "db for previews", f"`{ok}` works" if ok else "`mysql`, `mysql -uroot` and `sudo -n mysql` all need a password: PR previews can't copy the test site")

	# GitHub rules: Mark as ready and the PR chat open and edit PRs, which auto mode only allows by rule
	try:
		allow = json.load(open(os.path.expanduser("~/.claude/settings.json"))).get("permissions", {}).get("allow", [])
	except (OSError, ValueError):
		allow = []
	missing = [r for r in ("Bash(gh pr create:*)", "Bash(gh pr ready:*)", "Bash(gh pr edit:*)") if r not in allow]
	report("warn" if missing else "ok", "gh allow rules", f"missing in ~/.claude/settings.json: {', '.join(missing)}" if missing else "present")

	if a.migrate and a.site:
		lockdir = os.path.join(bench, ".factory")
		os.makedirs(lockdir, exist_ok=True)

		def migrate(site):
			r = subprocess.run(["flock", os.path.join(lockdir, f"migrate-{site}.lock"), "bench", "--site", site, "migrate"], cwd=bench, capture_output=True, text=True)
			return site, r.returncode, (r.stdout + r.stderr).strip().splitlines()[-1:] or [""]

		with ThreadPoolExecutor(len(a.site)) as pool:
			for site, code, tail in pool.map(migrate, a.site):
				report("ok" if code == 0 else "FAIL", "migrate", f"{site}: {'done' if code == 0 else tail[0][:200]}")


def main():
	p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	p.add_argument("--bench", required=True)
	p.add_argument("--app")
	p.add_argument("--site", action="append", default=[])
	p.add_argument("--url", action="append", default=[], help="desk and portal base URLs the e2e specs use")
	p.add_argument("--skill", action="append", default=None, help="skills the agents load (default: the Frappe skills of the roastery-frappe preset, and Roastery's simplicity-review)")
	p.add_argument("--fix", action="store_true")
	p.add_argument("--migrate", action="store_true")
	p.add_argument("--watch", type=int, metavar="SECS")
	a = p.parse_args()
	a.skill = a.skill if a.skill is not None else ["frappe-skills:frappe-app-dev", "frappe-ui:frappe-ui", "frappe-skills:frappe-code-review", "roastery:simplicity-review"]
	bench = os.path.realpath(os.path.expanduser(a.bench))
	config = json.load(open(os.path.join(bench, "sites", "common_site_config.json")))

	if a.watch:
		global quiet
		quiet = True
		# the orchestrator runs this in the background; it returns (and so wakes the session) only when something broke
		while True:
			results.clear()
			check_stack(a, bench, config, fix=False)
			if any(s == "FAIL" for s, _, _ in results):
				if a.fix:
					results.clear()
					check_stack(a, bench, config, fix=True)
				broke = [n for s, n, _ in results if s == "FAIL"]
				print(f"WATCHDOG: {'still down: ' + ', '.join(broke) if broke else 'the bench went down and was restarted'}")
				sys.exit(1 if broke else 0)
			time.sleep(a.watch)

	run_checks(a, bench, config)
	fail = [n for s, n, e2e in results if s == "FAIL" and not e2e]
	fail_e2e = [n for s, n, e2e in results if s == "FAIL" and e2e]
	if fail:
		print(f"PREFLIGHT FAIL: {', '.join(fail)}" + (f"; e2e: {', '.join(fail_e2e)}" if fail_e2e else ""))
	elif fail_e2e:
		print(f"PREFLIGHT OK except e2e ({', '.join(fail_e2e)}): start the workflow and fix these while builders build")
	else:
		print("PREFLIGHT OK")
	sys.exit(1 if fail or fail_e2e else 0)


if __name__ == "__main__":
	main()
