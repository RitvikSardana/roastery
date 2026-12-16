#!/usr/bin/env python3
"""Tools for feature videos. Stdlib only.

  video.py setup   # once per machine: the demo-video skill, and a Python env with Pillow, Playwright and ffmpeg

`setup` prints {"python", "bin", "skill"}: run the capture and the compositor with that python and with `bin` first
on PATH (ffmpeg is there when the machine has none of its own). It is safe to run again: it only adds what is missing.
"""

import json
import os
import shutil
import subprocess
import sys

HOME = os.path.expanduser("~/.roastery/video")
ENV = os.path.join(HOME, "env")
SKILL_URL = "https://github.com/surajshetty3416/demo-video-skill"


def run(*cmd):
	r = subprocess.run(cmd, capture_output=True, text=True)
	if r.returncode:
		sys.exit(f"{' '.join(cmd[:4])} failed:\n{(r.stderr or r.stdout).strip()[-1500:]}")
	return r.stdout


def setup():
	os.makedirs(HOME, exist_ok=True)
	# the user's own copy of the skill wins; else ours, cloned once
	skill = next((p for p in (os.path.expanduser("~/.claude/skills/demo-video"), os.path.join(HOME, "demo-video")) if os.path.isfile(os.path.join(p, "compositor.py"))), None)
	if not skill:
		skill = os.path.join(HOME, "demo-video")
		run("git", "clone", "--depth", "1", SKILL_URL, skill)
	py = os.path.join(ENV, "bin", "python")
	if not os.path.isfile(py):
		run(sys.executable, "-m", "venv", ENV)
	if subprocess.run([py, "-c", "import PIL, playwright"], capture_output=True).returncode:
		run(py, "-m", "pip", "-q", "install", "pillow", "playwright")
		run(py, "-m", "playwright", "install", "chromium")
	ffmpeg = os.path.join(ENV, "bin", "ffmpeg")
	if not shutil.which("ffmpeg") and not os.path.exists(ffmpeg):  # no system ffmpeg: a static build from PyPI, no sudo
		run(py, "-m", "pip", "-q", "install", "imageio-ffmpeg")
		os.symlink(run(py, "-c", "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())").strip(), ffmpeg)
	print(json.dumps({"python": py, "bin": os.path.join(ENV, "bin"), "skill": skill}))


if __name__ == "__main__":
	if sys.argv[1:] != ["setup"]:
		sys.exit(__doc__)
	setup()
