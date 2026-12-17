<template>
	<!-- The feature's videos, newest first: one open at a time, each with its storyboard, its progress and its own chat -->
	<section class="flex flex-col" aria-label="Feature videos">
		<p v-if="!shown.length" class="py-6 text-base text-ink-gray-6">
			{{ canVideo ? "No video yet. Say what one should show: the roastery plans the shots, you approve, it records." : "A video can be made once every card is Done." }}
		</p>

		<article v-for="v in shown" :key="v.vid" class="border-b border-outline-gray-1 last:border-b-0">
			<header class="flex items-center gap-2 py-3">
				<button type="button" class="flex min-w-0 flex-1 items-center gap-2 rounded-4 text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-outline-gray-4" :aria-expanded="open === v.vid" @click="open = open === v.vid ? null : v.vid">
					<span class="lucide-chevron-right size-4 flex-none text-ink-gray-5 transition-transform" :class="open === v.vid && 'rotate-90'" aria-hidden="true" />
					<span class="min-w-0 text-base font-medium text-ink-gray-9" :class="open === v.vid ? 'break-words' : 'truncate'">{{ v.prompt }}</span>
					<span v-if="v.seconds" class="flex-none text-sm tabular-nums text-ink-gray-5">{{ clock(v.seconds) }}</span>
				</button>
				<Badge :label="STATE[v.state]?.label || v.state" :theme="STATE[v.state]?.theme" class="flex-none" />
				<span class="flex-none text-sm text-ink-gray-5 max-sm:hidden">{{ ago(v.done || v.at) }}</span>
				<Button v-if="v.file" icon="lucide-download" variant="ghost" size="sm" label="Download" tooltip="Download" :href="`/f/${fid}/${v.file}`" :download="`${fid}-${v.vid}.mp4`" />
				<Dropdown :options="menu(v)" align="end">
					<Button icon="lucide-ellipsis" variant="ghost" size="sm" label="More" />
				</Dropdown>
			</header>

			<div v-if="open === v.vid" class="flex flex-col gap-5 pb-5">
				<!-- where the recording stands: the four stages, the time left the session reports, the time so far -->
				<div v-if="v.state === 'planning' || v.state === 'recording'" class="rounded-4 bg-surface-gray-2 px-3 py-2.5" role="status">
					<ol class="flex items-center gap-2">
						<li v-for="(s, i) in STAGES" :key="s.key" class="flex items-center gap-2" :class="i && 'flex-1'">
							<span v-if="i" class="h-0 min-w-3 flex-1 border-t border-outline-gray-3" aria-hidden="true" />
							<span class="flex flex-none items-center gap-1.5 text-sm" :class="i === at(v) ? 'font-medium text-ink-gray-9' : 'text-ink-gray-5'">
								<span v-if="i < at(v)" class="lucide-check size-3.5" aria-hidden="true" />
								<LoadingIndicator v-else-if="i === at(v)" class="size-3.5" />
								<span v-else class="lucide-circle size-3.5" aria-hidden="true" />
								{{ s.label }}
							</span>
						</li>
					</ol>
					<p class="mt-1.5 text-sm text-ink-gray-5">{{ progress(v) }}</p>
				</div>

				<div v-else-if="v.state === 'failed'" class="flex items-start gap-2 rounded-4 bg-surface-gray-1 px-3 py-2.5 text-sm text-ink-gray-8" role="alert">
					<span class="lucide-triangle-alert mt-0.5 size-3.5 flex-none text-ink-amber-7" aria-hidden="true" />
					<span class="min-w-0 flex-1 break-words">{{ v.error || "The recording stopped. The messages below say why." }}</span>
					<Button label="Retry" icon-left="lucide-rotate-cw" size="sm" variant="subtle" class="flex-none" :loading="busy === v.vid" @click="act('video-record', v)" />
				</div>

				<!-- an earlier version keeps playing while a new one records -->
				<video v-if="v.file" :key="v.file" :src="`/f/${fid}/${v.file}`" controls playsinline preload="metadata" class="w-full rounded-4 bg-surface-gray-2" />

				<section v-if="v.shots?.length || v.storyboard" :aria-label="`Storyboard of video ${v.vid}`">
					<button type="button" class="flex w-full items-center gap-2 rounded-4 py-1 text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-outline-gray-4" :aria-expanded="showBoard(v)" @click="fold[v.vid] = showBoard(v)">
						<span class="text-base font-medium text-ink-gray-9">Storyboard</span>
						<span v-if="v.shots?.length" class="flex-1 text-sm text-ink-gray-5">{{ v.shots.length }} shots · {{ total(v) }}s</span>
						<span v-else class="flex-1" />
						<span class="lucide-chevron-down size-4 flex-none text-ink-gray-5 transition-transform" :class="!showBoard(v) && '-rotate-90'" aria-hidden="true" />
					</button>
					<template v-if="showBoard(v)">
						<ol v-if="v.shots?.length" class="mt-2 flex flex-col gap-5">
							<li v-for="(s, i) in v.shots" :key="i" class="flex gap-3">
								<span class="w-4 flex-none pt-px text-sm tabular-nums text-ink-gray-5">{{ i + 1 }}</span>
								<div class="flex min-w-0 flex-1 flex-col gap-1.5">
									<p class="flex flex-wrap items-center gap-2 text-base font-medium text-ink-gray-9">{{ s.screen }}<Badge v-if="s.updated" label="Updated" theme="blue" /></p>
									<p v-if="s.text" class="break-words text-base text-ink-gray-6">{{ s.text }}</p>
									<p v-for="c in s.captions || []" :key="c" class="flex items-start gap-2 rounded-4 bg-surface-gray-2 px-3 py-1.5 text-base text-ink-gray-8" title="A caption shown in the video">
										<span class="lucide-captions mt-0.5 size-3.5 flex-none text-ink-gray-5" aria-hidden="true" /><span class="min-w-0 break-words">{{ c }}</span>
									</p>
								</div>
								<span v-if="s.seconds" class="w-6 flex-none pt-px text-right text-sm tabular-nums text-ink-gray-5">{{ s.seconds }}s</span>
							</li>
						</ol>
						<!-- a storyboard written before shots were kept one by one -->
						<div v-else class="prose prose-v3 mt-2 max-w-none break-words text-base text-ink-gray-8 [&>:first-child]:mt-0 [&>:last-child]:mb-0" v-html="md(v.storyboard)" />
					</template>
				</section>

				<details v-if="v.demo?.summary || v.demo?.text" class="group">
					<summary class="flex cursor-pointer list-none items-center gap-2 rounded-4 py-1 [&::-webkit-details-marker]:hidden">
						<span class="text-base font-medium text-ink-gray-9">Demo data</span>
						<span class="min-w-0 flex-1 truncate text-sm text-ink-gray-5">{{ v.demo.summary }}</span>
						<span class="lucide-chevron-right size-4 flex-none text-ink-gray-5 transition-transform group-open:rotate-90" aria-hidden="true" />
					</summary>
					<div v-if="v.demo.text" class="prose prose-v3 mt-2 max-w-none break-words text-base text-ink-gray-7 [&>:first-child]:mt-0 [&>:last-child]:mb-0" v-html="md(v.demo.text)" />
				</details>

				<div v-if="v.state === 'storyboard'" class="flex flex-wrap items-center gap-3">
					<Button label="Record" icon-left="lucide-circle-dot" variant="solid" :loading="busy === v.vid" @click="act('video-record', v)" />
					<span class="text-sm text-ink-gray-5">Or say below what to change.</span>
				</div>

				<!-- this video's own chat: one session answers every video, and the board tells it which one a message is about -->
				<div class="flex flex-col gap-3">
					<button v-if="thread(v).length > 2 && !all[v.vid]" type="button" class="w-fit rounded-4 text-sm text-ink-gray-5 hover:text-ink-gray-8" @click="all[v.vid] = true">{{ thread(v).length - 2 }} earlier messages</button>
					<ol v-if="thread(v).length" class="flex flex-col gap-3" :aria-label="`Messages about video ${v.vid}`">
						<li v-for="m in all[v.vid] ? thread(v) : thread(v).slice(-2)" :key="m.cid" :class="m.by === 'user' ? 'flex justify-end' : ''">
							<div
								class="prose prose-v3 max-w-none break-words text-base [&>:first-child]:mt-0 [&>:last-child]:mb-0"
								:class="m.by === 'user' ? 'max-w-[85%] rounded-6 rounded-br-2 bg-surface-gray-2 px-3 py-2 text-ink-gray-9' : 'text-ink-gray-8'"
								v-html="md(m.text)"
							/>
						</li>
					</ol>
					<p v-if="waits(v) && v.state !== 'planning' && v.state !== 'recording'" class="flex items-center gap-2 text-sm text-ink-gray-6" role="status">
						<LoadingIndicator class="size-3.5 flex-none" />
						<span class="min-w-0 flex-1">{{ session.permit ? "On hold: the roastery needs your OK to run a command. Answer it at the top of the board." : session.step?.text || "Order's in. The roastery picks it up next." }}</span>
					</p>
					<form class="flex items-stretch gap-2" @submit.prevent="send(v)">
						<Textarea v-model="draft[v.vid]" class="min-w-0 flex-1" :rows="1" :placeholder="v.file ? 'Change this video' : 'Change the plan'" :aria-label="`Message about video ${v.vid}`" @keydown.enter.exact.prevent="send(v)" />
						<Button type="submit" icon="lucide-arrow-up" variant="subtle" label="Send" class="!h-auto !w-9 flex-none" :disabled="!draft[v.vid]?.trim()" :loading="busy === `say-${v.vid}`" />
					</form>
				</div>
			</div>
		</article>

		<Dialog v-model:open="creating" title="New feature video" :actions="[{ label: 'Generate', variant: 'solid', loading: sending, disabled: !text.trim(), onClick: generate }]">
			<div class="flex flex-col gap-4">
				<Textarea v-model="text" :rows="4" label="What should this video show?" placeholder="For example: the setup first, then a customer writes in and the agent replies" />
				<div v-if="presets.length" class="flex flex-col gap-2">
					<span class="text-sm text-ink-gray-5">Or start from one of these</span>
					<div class="flex flex-wrap gap-2">
						<Button v-for="p in presets" :key="p" :label="p" size="sm" variant="outline" @click="add(p)" />
					</div>
				</div>
				<p class="text-sm text-ink-gray-5">You get the planned shots to approve before anything is recorded.</p>
			</div>
		</Dialog>
		<Dialog v-model:open="confirming" title="Delete this video?" :actions="[{ label: 'Delete', variant: 'solid', theme: 'red', loading: busy === doomed?.vid, onClick: () => act('video-delete', doomed).then(() => (confirming = false)) }]">
			<p class="text-base text-ink-gray-7">"{{ doomed?.prompt }}" goes for good, with its storyboard, its messages{{ doomed?.file ? " and the recorded file" : "" }}.</p>
		</Dialog>
	</section>
</template>

<script setup>
import { computed, ref, watch } from "vue";
import { Badge, Button, Dialog, Dropdown, LoadingIndicator, Textarea, toast } from "frappe-ui";

import { ago, elapsed, md, now, post, toDate } from "../data.js";

const props = defineProps({
	fid: { type: String, required: true },
	items: { type: Array, default: () => [] },
	canVideo: { type: Boolean, default: false }, // every card is Done and the feature has UI (can_video in board.py)
	presets: { type: Array, default: () => [] }, // prompt buttons made from the feature's screens (video_presets)
	chat: { type: Array, default: () => [] }, // every message with the video session; `video` says which video's thread it is in
	session: { type: Object, default: () => ({}) }, // that session's state (session_state in board.py)
});
const emit = defineEmits(["changed"]);
const creating = defineModel("creating", { type: Boolean, default: false }); // the panel header's New video opens the dialog

const STATE = {
	planning: { label: "Planning", theme: "gray" },
	storyboard: { label: "Needs your go", theme: "orange" },
	recording: { label: "Recording", theme: "blue" },
	ready: { label: "Ready", theme: "green" },
	failed: { label: "Stopped", theme: "red" },
};
const STAGES = [
	{ key: "plan", label: "Plan" },
	{ key: "preview", label: "Preview site" },
	{ key: "record", label: "Record" },
	{ key: "render", label: "Render" },
];
const shown = computed(() => [...props.items].reverse());
// one video open at a time: the one that needs the user or is being made, else the newest
const open = ref(null);
watch(
	() => shown.value.map((v) => v.vid).join(),
	() => {
		if (!shown.value.some((v) => v.vid === open.value)) open.value = (shown.value.find((v) => v.state !== "ready") || shown.value[0])?.vid ?? null;
	},
	{ immediate: true },
);

// the stage a video is at: the one its session reports, else read from its step text (a session on older instructions)
function at(v) {
	if (v.state === "planning") return 0;
	const i = STAGES.findIndex((s) => s.key === v.stage);
	if (i > 0) return i;
	const step = (v.step || "").toLowerCase();
	return /render|check/.test(step) ? 3 : /captur|record/.test(step) ? 2 : 1;
}
function progress(v) {
	if (v.state === "planning") return "Planning the shots. The storyboard shows here for your go.";
	// the session's guess counts down between its reports
	const left = v.left && v.left_at ? Math.round(v.left - (now.value - toDate(v.left_at)) / 60000) : null;
	const parts = [left === null ? v.step : left > 0 ? `About ${left} min left` : "Almost done", v.recording_at && `${elapsed(v.recording_at)} so far`];
	return parts.filter(Boolean).join(" · ") || "Recording";
}
const total = (v) => v.shots.reduce((n, s) => n + (Number(s.seconds) || 0), 0);
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
// the storyboard is open while it waits for a go or is being recorded, folded once the video is there
const fold = ref({});
const showBoard = (v) => !(fold.value[v.vid] ?? v.state === "ready");

const copyBoard = (v) => {
	const text = v.shots?.length ? v.shots.map((s, i) => `${i + 1}. ${s.screen}${s.seconds ? ` (${s.seconds}s)` : ""}\n   ${s.text || ""}${(s.captions || []).map((c) => `\n   Caption: ${c}`).join("")}`).join("\n") : v.storyboard || "";
	navigator.clipboard.writeText(text).then(() => toast.success("Storyboard copied"), () => toast.error("Could not copy it"));
};
const confirming = ref(false);
const doomed = ref(null);
const menu = (v) => [
	...(v.shots?.length || v.storyboard ? [{ label: "Copy storyboard", icon: "lucide-copy", onClick: () => copyBoard(v) }] : []),
	{ label: "Delete video", icon: "lucide-trash-2", onClick: () => ((doomed.value = v), (confirming.value = true)) },
];

const text = ref("");
const sending = ref(false);
// a preset adds a line, so presets and your own words combine
const add = (p) => (text.value = text.value.trim() ? `${text.value.trim()}\n${p}` : p);
async function generate() {
	sending.value = true;
	try {
		await post(props.fid, "video-new", { text: text.value });
		creating.value = false;
		text.value = "";
		open.value = null; // the new one opens
		emit("changed");
	} catch (e) {
		toast.error(e.message);
	} finally {
		sending.value = false;
	}
}

// what the board asked by itself (Generate, Record) is on the card already, so the thread shows only what was written
const thread = (v) => props.chat.filter((m) => m.video === v.vid && !m.auto && !m.stop);
const waits = (v) => props.chat.some((m) => m.video === v.vid && m.open);
const all = ref({});
const draft = ref({});
async function send(v) {
	const say = draft.value[v.vid]?.trim();
	if (!say) return;
	busy.value = `say-${v.vid}`;
	try {
		await post(props.fid, "video-chat", { vid: v.vid, text: say });
		draft.value[v.vid] = "";
		emit("changed");
	} catch (e) {
		toast.error(e.message);
	} finally {
		busy.value = null;
	}
}

const busy = ref(null);
async function act(action, v) {
	busy.value = v.vid;
	try {
		await post(props.fid, action, { vid: v.vid });
		emit("changed");
	} catch (e) {
		toast.error(e.message);
	} finally {
		busy.value = null;
	}
}
</script>
