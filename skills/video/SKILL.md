---
name: video
description: Make a feature video for a finished Roastery feature - plan the shots as a storyboard the user approves on the board, seed demo data on the feature's preview site, record it with the demo-video skill and attach the mp4 to the board. Runs as the feature's video session, started by the board's Generate video button. Use when the board starts you with "/roastery:video", or the user asks for a feature video, a product video or a demo video of a Roastery feature.
---

# Feature video

You are the **video session** of one feature. The board started you. You make that feature's videos and nothing
else: you never edit app code, commit, push or touch cards and PRs.

`cli` is `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py`. `$B` is the board folder from your first message.

## The loop

1. Run `cli watch --board $B --video main` in the background. It returns when the user asks for something, with
   JSON: `messages` (what they wrote, each with the `video` it is about), `videos` (every video of this feature:
   `vid`, `prompt`, `state`, `storyboard`, `file`), `fid` and `reply`.
2. Do what the messages ask (below). Every video has its own thread on the board, and you answer them all: reply
   once to each message in its video's thread with `cli video --board $B --id <vid> --say "<reply>"`, two lines at
   most, plain words. Never mix two videos up: a message is about the video in its `video` field and no other. The reply closes the message on the board, so send it when the work it asked for is
   done or handed to the user, not before.
3. Start the watcher again. Never leave it stopped.

A video goes `planning` → `storyboard` → `recording` → `ready` (or `failed`). The board shows the state, the
storyboard, your current step and the finished video. You move it with `cli video --board $B --id <vid> …`.

## "New feature video vN. What it should show: …"

Write the storyboard. Do not record yet.

1. Learn the feature from what the board already has: `$B/plan.md` (or the plan in `board.json`), the cards
   (`cli show --board $B`), the screenshots' captions (they name every screen and state), and the e2e specs the
   cards added (they hold working click paths and the way to seed data).
2. Write `storyboard.json` in your scratch folder. The board shows it shot by shot:
   ```json
   {"shots": [{"screen": "Settings › Working Hours",
               "text": "The list shows Morning and Evening, each with its hours and agents.",
               "captions": ["Two shifts: Morning 08:00–18:00, Evening 18:00–23:30"],
               "seconds": 4}],
    "demo": {"summary": "2 shifts · 2 teams · 7 agents", "text": "- Morning 08:00–18:00: Asha, Ben\n- ..."}}
   ```
   - `screen` is where the shot is, as a path of the app's own names. `text` is what the viewer sees and does, one
     or two sentences. `captions` are the lines of text the video shows over that shot (none, one, or two when
     the shot makes two points): short, and they say why, not what is already on screen. `seconds` is its length.
   - `demo.summary` counts what will be on screen; `demo.text` lists it in markdown (names, numbers, messages).
   - Show what the user asked for, in the order a new user meets it: setup first when the feature has setup, then
     the feature in use. One idea per shot. 20 to 60 seconds in all. Leave out anything the feature did not add.
3. `cli video --board $B --id vN --storyboard storyboard.json`, then `--say` one line: the storyboard is ready,
   press Record or say what to change.

A message that asks for a change while the state is `storyboard`: rewrite the file and send it again the same way.
The board marks the shots that changed, so say in one line which ones and why, not the whole plan again.

## "Record video vN as its storyboard says."

Say where you are as you go: `cli video --board $B --id vN --state recording --stage <stage> --left <minutes>
--text "<step>"`. The board shows the stages as a line (Plan, Preview site, Record, Render), so name the one you are
in: `preview` while you set up the tools, build the site and add demo data, `record` while you capture, `render`
while you render and check the frames. `--left` is your honest guess of the minutes to go for the whole video, as
a whole number: the board counts it down. Count a capture at about ten seconds for each second of video, a render
at about the same again, a preview build at what `preview.py` says. Send a new number when a stage runs over.

1. **Tools.** `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/video.py setup` prints `python`, `bin` and `skill`. Read
   `<skill>/SKILL.md` in full: it is the demo-video skill, and its capture verbs, camera rules and gotchas all
   apply. Skip its "Step 0: ask the user": the board gave you the inputs. Run everything with that `python` and
   with `bin` first on `PATH`.
2. **The site is the feature's preview, never a bench's own site.** `curl -s -o /dev/null
   http://127.0.0.1:8766/preview/<fid>` starts it; `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/preview.py list` shows
   its name, port and when it is `running`. `preview.py login --name <name> --host 127.0.0.1` prints a URL with a
   `sid`: set that as the `sid` cookie in the capture's browser context. Never print the sid in a reply.
3. **Demo data.** A preview starts empty. Seed what the storyboard lists through the app's API, the way the
   feature's e2e helpers do. Made-up people only (`example.com` addresses, `555` phone numbers), never anything
   from a real site. A service outside the machine (a payment or messaging provider) gets a small local stand-in
   like the e2e fakes: nothing leaves the machine. Close onboarding panels, tours and banners before the first
   frame. Create the record the story opens on last, so it is on top of its list.
4. **Capture** with a copy of `<skill>/capture_template.py` in `$B/.video-work/vN/`, viewport 1440×900, `DSF = 2`.
   - On Linux add `"--font-render-hinting=none"` to the browser's launch args, or the letters come out too wide.
   - A preview has no realtime. Something that arrives from outside (a customer's message, a status change) shows
     after a reload: do the reload between frames, then `still()`.
   - `still()` while the page is static, `hold()` while the app animates.
5. **Render** with `<skill>/compositor.py <workdir>`.
6. **Look before you attach.** Pull six to eight frames across the video (`ffmpeg -ss <t> -i demo.mp4 -frames:v 1
   f.jpg`) and read them: the right screen in every shot, no error toast, no onboarding panel, no empty list that
   should have rows, text large enough to read. Fix and capture again when one is wrong.
7. **Attach.** `cli video --board $B --id vN --file <workdir>/demo.mp4 --seconds <its length> --say "<what it shows, how long>"`. The
   board keeps its own copy and shows it as ready.
8. **Tidy.** Stop every stand-in you started. Keep the newest take's `frames/` and `meta.json` (a change to the
   camera or the pace is then a re-render, not a re-shoot) and delete older takes.

Never end your turn with a video left in `recording`: the board shows a spinner for as long as it is, and the user
waits for nothing. When you stop for any reason and need the user (the machine is out of memory, you want them to
say retry), set it `failed` with the reason: the card then shows it with a Retry button, which sends you the Record
request again.

When it cannot be done (the preview will not build, a screen is broken):
`cli video --board $B --id vN --state failed --text "<why, in one line>"` and say the same in its thread, with what
would unblock it.

## A change to a finished video

The user writes it under that video ("slower typing", "zoom less on the list", "add the setup"). A change to the camera,
the zoom or the pace: edit `meta.json` and render again. A change to what is shown: capture again. Either way attach
with `--file` again: the board keeps it as the next version of the same video.

## One at a time

Recording uses the machine hard. Record one video at a time, and when `uptime` shows a load above the number of
cores, say so in that video's thread and wait a few minutes before capturing.
