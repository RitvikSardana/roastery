// Live data from `board.py serve`. Not a Frappe site, so plain fetch polling instead of frappe-ui's useCall.
import { onBeforeUnmount, ref, watch } from "vue";
import { breakpointsTailwind, useBreakpoints } from "@vueuse/core";
import DOMPurify from "dompurify";
import { marked } from "marked";

const POLL_MS = 2000;

export const isMobile = useBreakpoints(breakpointsTailwind).smaller("sm");
// Mobile: the header menu button opens the sidebar items in a BottomSheet.
export const drawerOpen = ref(false);

// Theme: system follows the OS; frappe-ui's tokens switch on [data-theme="dark"]. Remembered per browser.
const THEMES = {
	system: { label: "System theme", icon: "lucide-monitor" },
	light: { label: "Light theme", icon: "lucide-sun" },
	dark: { label: "Dark theme", icon: "lucide-moon" },
};
const osDark = matchMedia("(prefers-color-scheme: dark)");
let saved = null;
try {
	saved = localStorage.getItem("factory-theme");
} catch {}
export const theme = ref(Object.hasOwn(THEMES, saved ?? "") ? saved : "system");
export const themeInfo = () => THEMES[theme.value];
export const cycleTheme = () => {
	const names = Object.keys(THEMES);
	theme.value = names[(names.indexOf(theme.value) + 1) % names.length];
};
const applyTheme = () =>
	(document.documentElement.dataset.theme = theme.value === "system" ? (osDark.matches ? "dark" : "light") : theme.value);
osDark.addEventListener("change", applyTheme);
watch(
	theme,
	(t) => {
		applyTheme();
		try {
			localStorage.setItem("factory-theme", t);
		} catch {}
	},
	{ immediate: true },
);

// Every link in rendered markdown (chats, comments, specs) opens in a new tab: the board stays where it was
DOMPurify.addHook("afterSanitizeAttributes", (node) => {
	if (node.tagName === "A" && node.hasAttribute("href")) {
		node.setAttribute("target", "_blank");
		node.setAttribute("rel", "noopener noreferrer");
	}
});
/** Card specs and comments are agent-written markdown; sanitized before v-html. */
// cached by text: a chat re-renders on every keystroke and poll, and parsing hundreds of messages each time made
// typing lag (about 360ms a key on a phone)
const mdCache = new Map();
export const md = (text) => {
	let html = mdCache.get(text);
	if (html === undefined) {
		html = DOMPurify.sanitize(marked.parse(text || "", { breaks: true }));
		if (mdCache.size > 5000) mdCache.clear();
		mdCache.set(text, html);
	}
	return html;
};
/** One-line previews (card face, hub threads): inline formatting only, block markers dropped, no links (they sit inside links). */
export const mdLine = (text) =>
	DOMPurify.sanitize(marked.parseInline((text || "").replace(/^\s*(#{1,6}|[-*+>]|\d+\.)\s+/gm, "").replace(/```\w*/g, "").replace(/\s*\n\s*/g, " ")), { FORBID_TAGS: ["a"] });

export const now = ref(Date.now());
setInterval(() => (now.value = Date.now()), 15000);


/** Poll `url()` while the component lives; `data` only changes when the response does. */
export function usePoll(url) {
	const data = ref(null);
	const error = ref("");
	let last = "";
	let timer = null;
	let stopped = false;
	async function tick() {
		const target = url();
		if (!target) return;
		try {
			const res = await fetch(target, { cache: "no-store" });
			const text = await res.text();
			if (!res.ok) throw new Error((() => { try { return JSON.parse(text).error; } catch { return ""; } })() || res.statusText);
			error.value = "";
			if (text !== last) {
				last = text;
				data.value = JSON.parse(text);
			}
		} catch (e) {
			error.value = e.message || "Can't reach the roastery server.";
		}
		if (!stopped) timer = setTimeout(tick, POLL_MS);
	}
	watch(url, () => {
		clearTimeout(timer);
		last = "";
		data.value = null;
		tick();
	}, { immediate: true });
	onBeforeUnmount(() => {
		stopped = true;
		clearTimeout(timer);
	});
	function reload() {
		clearTimeout(timer);
		last = ""; // re-render even if unchanged, e.g. to undo an optimistic edit that failed
		tick();
	}
	return { data, error, reload };
}

// a session compacting its context goes quiet for a minute or two; one of these says so, picked once per view
export const COMPACTING_TIP = "The roastery's session is compacting its context. It goes quiet for a minute or two, then carries on.";
export const compactingLine = () =>
	["Compacting: emptying the grounds bin…", "Compacting: sweeping up the chaff…", "Compacting: tamping down its memory…", "Compacting: a quick descale…"][
		Math.floor(Math.random() * 4)
	];
export const tilde = (path) => path.replace(/^\/(Users|home)\/[^/]+/, "~");
const BASE = /^(develop|main|master|version-\d+)$/;
// an app's checkout a feature can take: on a base branch, or on a branch whose work is done or that nobody has touched for two weeks
const free = (g) => BASE.test(g.branch) || g.done || g.days > 14;
export const missing = (b, apps) => apps.filter((a) => !b.apps.includes(a));
// how much a feature of these apps would step on in a bench: 0 fits best, 4 and up has a feature running
export const benchCost = (b, apps) =>
	(b.running.length ? 4 : 0) + missing(b, apps).length * 3 + apps.reduce((n, a) => n + (b.git[a]?.dirty ? 2 : 0) + (b.git[a] && !b.git[a].branch ? 3 : b.git[a] && !free(b.git[a]) ? 1 : 0), 0); // a branch git could not read is not offered
export function benchState(b, apps) {
	if (!apps.length) return b.apps.filter((a) => a !== "frappe").join(", ");
	const each = apps.map((a) => {
		const g = b.git[a];
		if (!g) return `installs ${a}`;
		if (!g.branch) return `${a}: could not read its branch`;
		const why = BASE.test(g.branch) ? "" : g.done ? " (its work is done)" : g.days > 14 ? ` (untouched for ${g.days} days)` : " (in use)";
		return `${apps.length > 1 ? `${a} ` : ""}on ${g.branch || "?"}${why}${g.dirty ? ", uncommitted changes" : ""}`;
	});
	return [...each, b.running.length && `running: ${b.running.join(", ")}`].filter(Boolean).join(" · ");
}
export const post = (fid, action, body) => postJSON(`/api/f/${fid}/${action}`, body);
export async function postJSON(url, body) {
	const res = await fetch(url, {
		method: "POST",
		headers: { "Content-Type": "application/json" },
		body: JSON.stringify(body),
	});
	const out = await res.json().catch(() => ({}));
	if (!res.ok) throw new Error(out.error || res.statusText);
	return out;
}

export const COLUMN_ICONS = {
	Backlog: "lucide-inbox",
	Building: "lucide-hammer",
	Review: "lucide-eye",
	Feedback: "lucide-message-square",
	Fixing: "lucide-wrench",
	Testing: "lucide-flask-conical",
	Done: "lucide-circle-check",
	Blocked: "lucide-octagon-alert",
};

export const STATE_THEME = { planning: "gray", running: "blue", working: "blue", paused: "amber", done: "green", failed: "red", missing: "red" };
// What waits for the user (a hub row's `needs`), by kind
export const NEED_KIND = {
	question: { label: "Question", icon: "lucide-message-circle-question" },
	permission: { label: "Permission", icon: "lucide-shield-question" },
	pr: { label: "Pull request", icon: "lucide-git-pull-request" },
	blocked: { label: "Blocked card", icon: "lucide-octagon-alert" },
	stopped: { label: "Stopped", icon: "lucide-circle-pause" },
	stuck: { label: "Stuck chat", icon: "lucide-message-circle-warning" },
};
// The browser tab's title: the page's own, after how many things wait for the user (App.vue writes it)
export const pageTitle = ref("Roastery");
// A feature's PRs: planned on the board, opened by the roastery after "Create PRs", then the PR loop (CI, plus Greptile or Guard)
export const PR_STATE = {
	planned: { label: "Planned", theme: "gray" },
	requested: { label: "Requested", theme: "gray" },
	opening: { label: "Opening", theme: "blue" },
	draft: { label: "Draft", theme: "gray" },
	open: { label: "Open", theme: "green" },
	looping: { label: "PR loop", theme: "blue" },
	satisfied: { label: "CI green, review done", theme: "green" },
	"needs-you": { label: "Needs you", theme: "amber" },
	merged: { label: "Merged", theme: "violet" },
	closed: { label: "Closed", theme: "gray" },
	failed: { label: "Failed", theme: "red" },
};
export const prLabel = (p) => (p.number ? `#${p.number} ${p.title}` : p.title);

// One step of a PR's log: a state change, or a pr-loop pass (board.py pr --pass)
const STEPS = {
	planned: { label: "Planned", icon: "lucide-circle-dashed", tone: "gray" },
	requested: { label: "Marked ready", icon: "lucide-flag", tone: "gray" },
	opening: { label: "Opening", icon: "lucide-git-branch", tone: "blue" },
	draft: { label: "Opened as draft", icon: "lucide-git-pull-request-draft", tone: "gray" },
	open: { label: "Marked ready", icon: "lucide-git-pull-request", tone: "green" },
	"marked-ready": { label: "You marked it ready", icon: "lucide-check", tone: "blue" },
	looping: { label: "Opened", icon: "lucide-git-pull-request-arrow", tone: "blue" },
	waiting: { label: "Waiting on CI or review", icon: "lucide-hourglass", tone: "gray" },
	"fixed-and-pushed": { label: "Fixed and pushed", icon: "lucide-wrench", tone: "blue" },
	satisfied: { label: "CI green, review done", icon: "lucide-check", tone: "green" },
	"needs-you": { label: "Needs you", icon: "lucide-hand", tone: "amber" },
	merged: { label: "Merged", icon: "lucide-git-merge", tone: "violet" },
	closed: { label: "Closed", icon: "lucide-git-pull-request-closed", tone: "gray" },
	failed: { label: "Failed", icon: "lucide-x", tone: "red" },
};
export const TONE_CLASS = {
	gray: "bg-surface-gray-2 text-ink-gray-6",
	blue: "bg-surface-blue-2 text-ink-blue-7",
	green: "bg-surface-green-2 text-ink-green-7",
	amber: "bg-surface-amber-2 text-ink-amber-7",
	red: "bg-surface-red-2 text-ink-red-7",
	violet: "bg-surface-violet-2 text-ink-violet-7",
};
export const prLive = (p) => ["requested", "opening", "looping"].includes(p.state) || !!p.undraft;
/** A PR's log as display steps; fix passes are numbered as rounds. */
export function prSteps(p) {
	let round = 0;
	return (p.log || []).map((s, i) => {
		const step = STEPS[s.pass || s.event || s.state] || { label: s.state, icon: "lucide-circle", tone: "gray" };
		const label = s.pass === "fixed-and-pushed" ? `Round ${++round}: fixed` : step.label;
		return { ...step, ...s, label, key: i };
	});
}

/** Badge theme for an agent's result tag. */
export function tone(text) {
	if (/\b(0|no) issues\b/i.test(text)) return "green";
	if (/\b(fail|failed|error|blocked|broken|high)\b/i.test(text)) return "red";
	if (/\b(issue|issues|flaky|medium|todo|skipped|partial)\b/i.test(text)) return "amber";
	if (/\b(green|pass|passed|done|fixed|built|ok|clean|resolved)\b/i.test(text)) return "green";
	return "gray";
}

// Who wrote a comment, in words: "fix:inbound:r1" -> "Fixer"
const AUTHORS = { user: "You", orchestrator: "Roastery", fast: "Fast lane", build: "Builder", feedback: "Fixer", fix: "Fixer", review: "Reviewer", integrate: "Integrator", architect: "Architect", critic: "Critic" };
export const author = (by) => AUTHORS[by.split(":")[0]] || by;

/** "review:ui:bell:r1" on card "bell" -> "review ui r1" */
export const who = (agent, cardId) =>
	agent === "orchestrator" ? "Roastery" : agent.split(":").filter((p) => p !== cardId).join(" ").replace(/^fast\b/, "fast lane");

// Board stamps carry their UTC offset; older ones are the hub's local time without one, and the hub runs on the VM in UTC
export const toDate = (iso) => new Date(/T.*(Z|[+-]\d\d:?\d\d)$/.test(iso) ? iso : `${iso}Z`);

export function ago(iso, current = now.value) {
	if (!iso) return "";
	const s = Math.max(0, (current - toDate(iso)) / 1000);
	if (s < 60) return "just now";
	if (s < 3600) return `${Math.floor(s / 60)}m ago`;
	if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
	return toDate(iso).toLocaleDateString();
}

export function elapsed(iso, current = now.value) {
	const m = Math.max(0, Math.floor((current - toDate(iso)) / 60000));
	return m < 60 ? `${m}m` : `${Math.floor(m / 60)}h ${m % 60}m`;
}

// A working agent's timer, "12m · ~3m left" counting down from what its kind usually takes, or stalled once its transcript has been still for 15 minutes
// (one tool call is capped at 10): a session that died never clears "working", so the timer alone would keep counting.
export function pace(w, current = now.value) {
	if (w.last && current - toDate(w.last) >= 15 * 60000) return { stalled: true, text: `no activity for ${elapsed(w.last, current)}, probably stopped` };
	const left = w.usual ? Math.round((w.usual * 1000 - (current - toDate(w.since))) / 60000) : null;
	const eta = left === null ? "" : left >= 1 ? `~${left}m left` : "taking longer than usual";
	return { stalled: false, eta, text: elapsed(w.since, current) + (eta ? ` · ${eta}` : "") };
}
