#!/usr/bin/env python3
"""A preview site per PR, opened logged in with one click on the board. Stdlib only.

  preview.py up    --bench ~/bench-dev --app helpdesk --branch feat/x --name <fid>-<pr key> [--with frappe=<checkout>]
  preview.py login --name N [--user Administrator] [--host ritvik-dev]   # prints a login URL
  preview.py down  --name N      # stop its processes
  preview.py drop  --name N      # stop, drop its database and worktree, forget it
  preview.py list

`up` builds or updates a preview: the branch's commit in a git worktree of the app (two of them: an update builds
in the one not serving, so the preview stays up until a few seconds' switch), the app's UI built there,
a copy of the bench's clean preview site (preview-base.localhost: the test site's apps, set up, no records;
made on first use) migrated with that code. Previews never copy the test site, so no test data shows in them, then a web server
and a worker on the preview's own port, shared to the tailnet only. The bench's Python env, redis, other apps
and node_modules are reused, so a preview costs a worktree and about 300 MB of memory while it runs. At most
MAX_RUNNING previews run; starting another stops the one used longest ago. No realtime (socketio) or scheduler.

`--with APP=PATH` (repeatable) runs another app from that checkout instead of the bench's copy, for a PR that needs
an unmerged branch of a second app. The preview keeps it for later runs, the board's button included, and rebuilds
when that checkout's commit changes; `--with APP=` drops it.
"""

import argparse
import fcntl
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
from datetime import datetime

HOME = os.path.expanduser("~/.roastery/previews")
MAX_RUNNING = 3
FIRST_PORT = 8100
SLOTS = ("apps", "apps-b")  # the two copies of the app's code, see up()
BASE_SITE = "preview-base.localhost"  # what previews copy: a clean site, never the test site


def now():
	return datetime.now().astimezone().isoformat(timespec="seconds")


def path(name, *parts):
	return os.path.join(HOME, name, *parts)


def load(name):
	try:
		return json.load(open(path(name, "state.json")))
	except (OSError, ValueError):
		return {}


def save(name, state):
	os.makedirs(path(name), exist_ok=True)
	tmp = path(name, "state.json.tmp")
	json.dump(state, open(tmp, "w"), indent=1)
	os.replace(tmp, path(name, "state.json"))


def names():
	return sorted(n for n in os.listdir(HOME) if os.path.isfile(path(n, "state.json"))) if os.path.isdir(HOME) else []


def step(name, state, text):
	state.update(status="building", step=text, at=now())
	state.pop("error", None)
	save(name, state)
	print(text, flush=True)


def run(cmd, cwd=None, env=None, log=None, input=None):
	r = subprocess.run(cmd, cwd=cwd, env=env, input=input, capture_output=True, text=True)
	if log:
		with open(log, "a") as f:
			f.write(f"$ {' '.join(cmd)}\n{r.stdout}{r.stderr}\n")
	if r.returncode:
		tail = (r.stderr.strip() or r.stdout.strip()).splitlines()[-15:]
		raise RuntimeError(f"`{' '.join(cmd[:6])}` failed:\n" + "\n".join(tail))
	return r.stdout


def alive(pid):
	try:
		os.kill(pid, 0)
		return True
	except (OSError, TypeError):
		return False


def answers(port):
	try:
		socket.create_connection(("127.0.0.1", port), timeout=2).close()
		return True
	except OSError:
		return False


def running(state):
	return bool(state.get("pids")) and all(alive(p) for p in state["pids"]) and answers(state.get("port", 0))


def frappe_env(state, slot=None):
	"""The bench's env, with the preview's copy of the app, and the `--with` checkouts, ahead of the bench's (its .pth is a plain path)."""
	paths = [*state.get("with", {}).values(), path(state["name"], slot or state.get("slot", SLOTS[0]), state["app"])]
	return dict(os.environ, PATH=f"{state['bench']}/env/bin:{os.environ['PATH']}", PYTHONPATH=":".join(paths))


def with_key(state):
	"""The `--with` checkouts at their current commits: a change rebuilds and migrates the preview."""
	return " ".join(f"{app}={p}@{run(['git', '-C', p, 'rev-parse', 'HEAD']).strip()}" for app, p in sorted(state.get("with", {}).items()))


def link_modules(theirs, mine, bench, overrides):
	"""Link node_modules to the bench's; a package linked into an app that `--with` replaces points into the replacement."""
	swaps = {os.path.join(bench, "apps", app): p for app, p in overrides.items()}

	def target(entry):
		real = os.path.realpath(entry)
		for base, p in swaps.items():
			if real == base or real.startswith(base + os.sep):
				return p + real[len(base) :]

	def swapped(d):
		return any(target(os.path.join(d, e)) for e in os.listdir(d) if os.path.islink(os.path.join(d, e)))

	if not swaps or not swapped(theirs) and not any(swapped(os.path.join(theirs, s)) for s in os.listdir(theirs) if s.startswith("@")):
		os.symlink(theirs, mine)
		return
	os.makedirs(mine)
	open(os.path.join(mine, ".preview-links"), "w").close()
	for e in os.listdir(theirs):
		src = os.path.join(theirs, e)
		if e.startswith("@") and os.path.isdir(src) and not os.path.islink(src) and swapped(src):
			os.makedirs(os.path.join(mine, e))
			for inner in os.listdir(src):
				os.symlink(target(os.path.join(src, inner)) or os.path.join(src, inner), os.path.join(mine, e, inner))
		else:
			os.symlink((os.path.islink(src) and target(src)) or src, os.path.join(mine, e))


def frappe(state, *args, slot=None, log=True):
	cmd = [f"{state['bench']}/env/bin/python", "-m", "frappe.utils.bench_helper", "frappe", "--site", state["site"], *args]
	return run(cmd, cwd=path(state["name"], "sites"), env=frappe_env(state, slot), log=path(state["name"], "up.log") if log else None)


def free_port():
	# a stopped preview gives its port back, so the numbers stay inside the few ports a tunnel forwards;
	# a running one answers on its port, and one that is still being built holds its port here
	taken = {s.get("port") for s in map(load, names()) if s.get("status") == "building" and alive(s.get("upid"))}
	port = FIRST_PORT
	while port in taken or answers(port):
		port += 1
	return port


def db_admin(tool="mysql"):
	"""`mysql` (or mysqldump) as a database admin with no password, however this machine allows it: as the user
	itself (Homebrew's MariaDB on a Mac), as root with an empty password (Homebrew's MySQL), or with sudo (Linux)."""
	for pre, args in ([], []), ([], ["-uroot"]), (["sudo", "-n"], []):
		if subprocess.run([*pre, "mysql", *args, "-Ne", "select count(*) from mysql.user"], capture_output=True).returncode == 0:
			return [*pre, tool, *args]
	raise RuntimeError("a preview needs its own database, and this machine has no database admin without a password: `mysql`, `mysql -uroot` and `sudo -n mysql` all fail. Let one of them work, then try again")


def sql(statement):
	run([*db_admin(), "-e", statement])


def ensure_base(bench, test_site, app, log):
	"""Make the bench's clean preview site once: the test site's apps, the setup wizard done, no records."""
	sites = os.path.join(bench, "sites")
	lock = open(os.path.join(HOME, ".base.lock"), "w")
	fcntl.flock(lock, fcntl.LOCK_EX)  # two previews building at once make it once
	if os.path.isfile(os.path.join(sites, BASE_SITE, "site_config.json")):
		return
	python = f"{bench}/env/bin/python"
	apps = ["frappe"]
	if os.path.isfile(os.path.join(sites, test_site, "site_config.json")):
		apps = run([python, "-c", f"import frappe; frappe.init({test_site!r}, sites_path='.'); frappe.connect(); print(' '.join(frappe.get_installed_apps()))"], cwd=sites).strip().splitlines()[-1].split()
	else:
		# no such test site on this bench: the preview's app and the apps it requires
		hooks = open(os.path.join(bench, "apps", app, app, "hooks.py")).read()
		required = re.search(r"^required_apps\s*=\s*\[(.*?)\]", hooks, re.M | re.S)
		apps += [r.rsplit("/", 1)[-1] for r in re.findall(r"[\"']([^\"']+)[\"']", required[1] if required else "")] + [app]
		apps = list(dict.fromkeys(apps))
	# new-site needs a DB root login; the bench's root uses the unix socket, so lend it one for this call
	root, pw = "pv_root_" + secrets.token_hex(3), secrets.token_urlsafe(18)
	sql(f"CREATE USER '{root}'@'localhost' IDENTIFIED BY '{pw}'; GRANT ALL PRIVILEGES ON *.* TO '{root}'@'localhost' WITH GRANT OPTION;")
	try:
		installs = [x for app in apps if app != "frappe" for x in ("--install-app", app)]
		run([python, "-m", "frappe.utils.bench_helper", "frappe", "new-site", BASE_SITE, "--db-root-username", root, "--db-root-password", pw, "--admin-password", secrets.token_urlsafe(12), *installs], cwd=sites, log=log)
	finally:
		sql(f"DROP USER IF EXISTS '{root}'@'localhost';")
	wizard = json.dumps({"args": {"language": "English", "country": "India", "timezone": "Asia/Kolkata", "currency": "INR"}})
	run([python, "-m", "frappe.utils.bench_helper", "frappe", "--site", BASE_SITE, "execute", "frappe.desk.page.setup_wizard.setup_wizard.setup_complete", "--kwargs", wizard], cwd=sites, log=log)


def stop(name):
	state = load(name)
	for pid in state.get("pids", []):
		try:
			os.killpg(pid, signal.SIGTERM)
		except OSError:
			pass
	if state.get("pids"):
		state["pids"] = []
		if state.get("status") == "running":
			state["status"] = "stopped"
		save(name, state)


def make_room(keep):
	"""Stop the least recently used previews so at most MAX_RUNNING run, counting the one starting now."""
	up = sorted((load(n) for n in names() if n != keep and running(load(n))), key=lambda s: s.get("used", ""))
	for s in up[: max(0, len(up) - MAX_RUNNING + 1)]:
		stop(s["name"])


def up(a):
	name = a.name
	os.makedirs(path(name), exist_ok=True)
	lock = open(path(name, ".lock"), "w")
	try:
		fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # held until this process exits
	except OSError:
		sys.exit(f"{name} is already being updated")
	state = load(name)
	bench = os.path.realpath(os.path.expanduser(a.bench))
	repo = os.path.join(bench, "apps", a.app)
	state.update(upid=os.getpid(), name=name, bench=bench, app=a.app, branch=a.branch, site=state.get("site") or f"{name}.localhost", source=state.get("source") or a.source)
	if a.with_ is not None:  # an empty `--with app=` drops that app's replacement
		pairs = [w.split("=", 1) for w in a.with_]
		state["with"] = {k: os.path.realpath(os.path.expanduser(v)) for k, v in pairs if v} | {k: v for k, v in state.get("with", {}).items() if k not in dict(pairs)}
		for app, p in state["with"].items():
			if not os.path.isdir(os.path.join(p, app)):
				sys.exit(f"--with {app}={p}: no {app} package there")
			for d in ("", "ui", "desk"):  # a worktree has no node_modules; borrow the bench's
				theirs, mine = os.path.join(bench, "apps", app, d, "node_modules"), os.path.join(p, d, "node_modules")
				if os.path.isdir(theirs) and os.path.isdir(os.path.join(p, d)) and not os.path.lexists(mine):
					os.symlink(theirs, mine)
	overrides = state.get("with", {})
	slots = state.setdefault("slots", {})
	if "apps" not in slots and state.get("sha"):  # a preview from before there were two copies
		slots["apps"] = {"sha": state["sha"], "built": state.get("built")}
	log = path(name, "up.log")
	os.makedirs(path(name, "logs"), exist_ok=True)
	open(log, "w").close()
	try:
		step(name, state, f"Finding {a.branch}")
		sha = subprocess.run(["git", "-C", repo, "rev-parse", "--verify", "-q", f"refs/heads/{a.branch}^{{commit}}"], capture_output=True, text=True).stdout.strip()
		if not sha:
			run(["git", "-C", repo, "fetch", "origin", a.branch], log=log)
			sha = run(["git", "-C", repo, "rev-parse", "FETCH_HEAD"]).strip()
		serving = running(state)
		wkey = with_key(state)
		if serving and state.get("sha") == sha and state.get("live_with", "") == wkey:
			state.update(status="running", step="", used=now())
			save(name, state)
			return

		# two copies of the code: a new commit goes into the one not serving, so the preview stays up while it builds
		live = state.get("slot", SLOTS[0])
		target = next(s for s in SLOTS if s != live) if serving else live
		slot = slots.setdefault(target, {})
		wt = path(name, target, a.app)
		if not os.path.isdir(wt):
			step(name, state, "Checking out the branch")
			run(["git", "-C", repo, "worktree", "add", "--detach", "--force", wt, sha], log=log)
		elif slot.get("sha") != sha:
			step(name, state, f"Checking out {sha[:9]}")
			run(["git", "-C", wt, "checkout", "--force", "--detach", sha], log=log)
		slot["sha"] = sha
		# the other apps beside it, so relative links like desk's @framework/ui (../../frappe/ui) resolve
		for app in open(os.path.join(bench, "sites", "apps.txt")).read().split():
			link, to = path(name, target, app), overrides.get(app) or os.path.join(bench, "apps", app)
			if app != a.app and os.path.islink(link) and os.readlink(link) != to:
				os.unlink(link)
			if app != a.app and not os.path.lexists(link):
				os.symlink(to, link)

		# its own sites folder (the UI build reads its config): the bench's config on its own port and queue names
		sites = path(name, "sites")
		os.makedirs(os.path.join(sites, "assets"), exist_ok=True)
		shutil.copy(os.path.join(bench, "sites", "apps.txt"), sites)
		config = json.load(open(os.path.join(bench, "sites", "common_site_config.json")))
		if not state.get("port") or not serving and answers(state["port"]):   # another preview took it while this one was stopped
			state["port"] = free_port()
		for k in ("live_reload", "file_watcher_port"):
			config.pop(k, None)
		config.update(webserver_port=state["port"], bench_id=f"preview-{name}", default_site=state["site"], background_workers=1)
		json.dump(config, open(os.path.join(sites, "common_site_config.json"), "w"), indent=1)
		bench_assets = os.path.join(bench, "sites", "assets")
		for entry in os.listdir(bench_assets):
			link = os.path.join(sites, "assets", entry)
			if a.app == "frappe" and entry in ("assets.json", "assets-rtl.json"):
				# frappe's build rewrites these: the preview keeps its own copies, never the bench's
				if os.path.islink(link):
					os.unlink(link)
				if not os.path.exists(link):
					shutil.copy(os.path.join(bench_assets, entry), link)
			elif entry != a.app and not os.path.lexists(link):
				os.symlink(os.path.join(bench_assets, entry), link)

		# the app's UI: reuse the bench's node_modules while the lockfiles match
		built = slot.get("built")
		if not built or slot.get("with", "") != wkey or run(["git", "-C", wt, "diff", "--name-only", built, sha, "--", "desk", "package.json", "yarn.lock"]).strip() or not os.path.isdir(os.path.join(wt, a.app, "public", "dist" if a.app == "frappe" else "desk")):
			for d in ("", "desk"):
				mine, theirs = os.path.join(wt, d, "node_modules"), os.path.join(repo, d, "node_modules")
				ours = os.path.isfile(os.path.join(mine, ".preview-links"))
				if not os.path.isdir(theirs) or os.path.lexists(mine) and not os.path.islink(mine) and not ours:
					continue
				same = all(open(os.path.join(wt, d, f), "rb").read() == open(os.path.join(repo, d, f), "rb").read() for f in ("package.json", "yarn.lock") if os.path.isfile(os.path.join(wt, d, f)))
				if ours:
					shutil.rmtree(mine)
				elif os.path.islink(mine):
					os.unlink(mine)
				if same:
					link_modules(theirs, mine, bench, overrides)
			if any(not os.path.isdir(os.path.join(wt, d, "node_modules")) for d in ("", "desk") if os.path.isfile(os.path.join(wt, d, "package.json"))):
				step(name, state, "Installing UI packages (the PR changed them)")
				run(["yarn", "install", "--frozen-lockfile"], cwd=wt, log=log)
				if os.path.isdir(os.path.join(wt, "desk")):
					run(["yarn", "install", "--frozen-lockfile"], cwd=os.path.join(wt, "desk"), log=log)
			step(name, state, "Building the UI (about a minute)")
			if a.app == "frappe":
				# frappe's build writes to sites/assets/frappe/dist and, without --apps, builds every app through
				# the links into the bench's assets. So it builds frappe only, into this slot's public folder; an
				# update's Desk has no frappe assets until the build ends.
				link = os.path.join(sites, "assets", "frappe")
				if os.path.islink(link):
					os.unlink(link)
				elif os.path.isdir(link):
					shutil.rmtree(link)
				os.symlink(os.path.join(wt, "frappe", "public"), link)
				public_modules = os.path.join(wt, "frappe", "public", "node_modules")  # bench setup makes this link; a worktree has none
				if not os.path.lexists(public_modules):
					os.symlink(os.path.join(wt, "node_modules"), public_modules)
				run(["yarn", "build", "--apps", "frappe"], cwd=wt, log=log)
			else:
				run(["yarn", "build"], cwd=wt, log=log)
			slot["built"] = sha
			slot["with"] = wkey

		site = os.path.join(sites, state["site"])
		if not os.path.isfile(os.path.join(site, "site_config.json")):
			if state["source"] == BASE_SITE:
				step(name, state, "Making the bench's clean preview site (first time only, a few minutes)")
				ensure_base(bench, a.test_site, a.app, log)
			step(name, state, f"Copying {state['source']}")
			src = json.load(open(os.path.join(bench, "sites", state["source"], "site_config.json")))
			db = "pv_" + re.sub(r"[^a-z0-9]", "_", name)[:40] + "_" + secrets.token_hex(3)
			pw = secrets.token_urlsafe(18)
			sql(f"CREATE DATABASE `{db}`; CREATE USER '{db}'@'localhost' IDENTIFIED BY '{pw}'; GRANT ALL PRIVILEGES ON `{db}`.* TO '{db}'@'localhost'; FLUSH PRIVILEGES;")
			state["db"] = db
			save(name, state)
			dump = subprocess.Popen([*db_admin("mysqldump"), "--single-transaction", "--routines", src["db_name"]], stdout=subprocess.PIPE)
			r = subprocess.run([*db_admin(), db], stdin=dump.stdout, capture_output=True, text=True)
			dump.stdout.close()
			if dump.wait() or r.returncode:
				raise RuntimeError(f"copying {state['source']} failed: {r.stderr.strip()[-500:]}")
			for d in ("public/files", "private/files", "private/backups", "logs", "locks"):
				os.makedirs(os.path.join(site, d), exist_ok=True)
			json.dump(src | {"db_name": db, "db_user": db, "db_password": pw}, open(os.path.join(site, "site_config.json"), "w"), indent=1)
			state["migrated"] = None

		# migrate while the old copy still serves (patches add to the schema; the old code copes for a minute)
		if state.get("migrated") != f"{sha} {wkey}".strip():
			step(name, state, "Migrating the site")
			frappe(state, "migrate", slot=target)
			state["migrated"] = f"{sha} {wkey}".strip()

		# the switch: the app's assets and processes move to the new copy; down for a few seconds
		step(name, state, "Starting")
		link = os.path.join(sites, "assets", a.app)
		if os.path.lexists(link):
			os.unlink(link)
		os.symlink(os.path.join(wt, a.app, "public"), link)
		stop(name)
		make_room(name)
		state.update(slot=target, pids=[])
		pids = []
		python = f"{bench}/env/bin/python"
		for proc, args in (("web", ["--site", state["site"], "serve", "--port", str(state["port"]), "--noreload"]), ("worker", ["worker"])):
			out = open(path(name, "logs", f"{proc}.log"), "a")
			pids.append(subprocess.Popen([python, "-m", "frappe.utils.bench_helper", "frappe", *args], cwd=sites, env=frappe_env(state), stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True).pid)
		state["pids"] = pids
		save(name, state)
		for _ in range(60):
			if answers(state["port"]):
				break
			if not all(alive(p) for p in pids):
				raise RuntimeError("the web server exited:\n" + "\n".join(open(path(name, "logs", "web.log")).read().splitlines()[-15:]))
			time.sleep(1)
		else:
			raise RuntimeError(f"the web server didn't answer on :{state['port']}")
		# the tailnet (Mac, phone) reaches it at the VM's name; nothing else does
		if shutil.which("tailscale"):
			subprocess.run(["tailscale", "serve", "--bg", "--http", str(state["port"]), f"http://127.0.0.1:{state['port']}"], capture_output=True)
		state.update(status="running", step="", sha=sha, live_with=wkey, used=now(), at=now())
		save(name, state)
		print(f"PREVIEW UP {name} :{state['port']} {sha[:9]}")
	except Exception as e:
		state.update(status="failed", error=str(e), at=now())
		save(name, state)
		print(f"PREVIEW FAILED: {e}", file=sys.stderr)
		sys.exit(1)


def login(a):
	state = load(a.name)
	if not running(state):
		sys.exit(f"{a.name} isn't running; run preview.py up first")
	sid = frappe(state, "browse", "--user", a.user, "--sid", log=False).strip().splitlines()[-1].strip()
	state["used"] = now()
	save(a.name, state)
	print(f"http://{a.host}:{state['port']}{a.path or ('/desk' if state['app'] == 'frappe' else '/' + state['app'])}?sid={sid}")


def drop(a):
	state = load(a.name)
	stop(a.name)
	if state.get("port") and shutil.which("tailscale"):
		subprocess.run(["tailscale", "serve", "--http", str(state["port"]), "off"], capture_output=True)
	if state.get("db"):
		sql(f"DROP DATABASE IF EXISTS `{state['db']}`; DROP USER IF EXISTS '{state['db']}'@'localhost';")
	for slot in SLOTS if state.get("bench") else ():
		subprocess.run(["git", "-C", os.path.join(state["bench"], "apps", state["app"]), "worktree", "remove", "--force", path(a.name, slot, state["app"])], capture_output=True)
	shutil.rmtree(path(a.name), ignore_errors=True)
	print(f"dropped {a.name}")


def main():
	p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	sub = p.add_subparsers(dest="cmd", required=True)
	u = sub.add_parser("up")
	u.add_argument("--bench", required=True)
	u.add_argument("--app", required=True)
	u.add_argument("--branch", required=True)
	u.add_argument("--name", required=True)
	u.add_argument("--from", dest="source", default=BASE_SITE, help="the site to copy (default: the bench's clean preview site, made on first use)")
	u.add_argument("--with", dest="with_", action="append", metavar="APP=PATH", help="run APP from this checkout instead of the bench's, for Python and the UI build (kept for later runs; APP= drops it)")
	u.add_argument("--test-site", default="e2e.localhost", help="the clean preview site gets this site's apps, never its data")
	lg = sub.add_parser("login")
	lg.add_argument("--name", required=True)
	lg.add_argument("--user", default="Administrator")
	lg.add_argument("--host", default=socket.gethostname())
	lg.add_argument("--path", help="default /<app>")
	for cmd in ("down", "drop"):
		sub.add_parser(cmd).add_argument("--name", required=True)
	sub.add_parser("list")
	a = p.parse_args()
	if getattr(a, "name", None) and not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", a.name):
		sys.exit("--name: lowercase letters, digits and hyphens")
	if a.cmd == "up":
		up(a)
	elif a.cmd == "login":
		login(a)
	elif a.cmd == "down":
		stop(a.name)
	elif a.cmd == "drop":
		drop(a)
	else:
		for n in names():
			s = load(n)
			print(f"{n:<50} {'running' if running(s) else s.get('status', '?'):<9} :{s.get('port', '-')} {s.get('branch', '')} {s.get('sha', '')[:9]} {s.get('step') or s.get('error', '')[:80]}")


if __name__ == "__main__":
	main()
