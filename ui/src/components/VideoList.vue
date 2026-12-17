<template>
	<!-- The feature's videos, above the chat with the session that makes them: newest first -->
	<section class="mb-6 flex flex-col gap-4" aria-label="Feature videos">
		<div class="flex items-center gap-3">
			<p class="min-w-0 flex-1 text-sm text-ink-gray-6">
				{{ canVideo ? "Say what a video should show. The roastery plans the shots, you approve, it records." : "A video can be made once every card is Done." }}
			</p>
			<Button label="Generate video" icon-left="lucide-clapperboard" variant="solid" :disabled="!canVideo" @click="open = true" />
		</div>

		<article v-for="v in shown" :key="v.vid" class="flex flex-col gap-3 rounded-6 border border-outline-gray-2 p-4">
			<header class="flex flex-wrap items-center gap-x-3 gap-y-1">
				<p class="min-w-0 break-words text-base text-ink-gray-8">{{ v.prompt }}</p>
				<span v-if="v.state === 'recording'" class="flex items-center gap-1.5 text-sm text-ink-gray-6" role="status">
					<LoadingIndicator class="size-3.5 flex-none" />{{ v.step || "Recording" }}<template v-if="v.recording_at"> · {{ elapsed(v.recording_at) }} so far</template>
				</span>
				<Badge :label="STATE[v.state]?.label || v.state" :theme="STATE[v.state]?.theme" class="ml-auto flex-none" />
			</header>

			<p v-if="v.state === 'planning'" class="flex items-center gap-2 text-sm text-ink-gray-6" role="status">
				<LoadingIndicator class="size-3.5" />Planning the shots. The storyboard shows here for your go.
			</p>

			<template v-else-if="v.state === 'storyboard'">
				<div class="prose prose-v3 max-w-none break-words rounded-4 bg-surface-gray-1 px-4 py-3 text-base text-ink-gray-8 [&>:first-child]:mt-0 [&>:last-child]:mb-0" v-html="md(v.storyboard || '')" />
				<div class="flex flex-wrap items-center gap-3">
					<Button label="Record" icon-left="lucide-circle-dot" variant="solid" :loading="busy === v.vid" @click="act('video-record', v)" />
					<span class="text-sm text-ink-gray-5">To change a shot, write it below.</span>
				</div>
			</template>

			<p v-else-if="v.state === 'failed'" class="flex items-start gap-2 text-sm text-ink-gray-8" role="alert">
				<span class="lucide-triangle-alert mt-0.5 size-3.5 flex-none text-ink-amber-7" aria-hidden="true" />
				<span class="min-w-0 flex-1 break-words">{{ v.error || "The recording stopped. The messages below say why." }}</span>
				<Button label="Retry" icon-left="lucide-rotate-cw" size="sm" variant="subtle" class="flex-none" :loading="busy === v.vid" @click="act('video-record', v)" />
			</p>

			<!-- the approved shots stay one click away once recording starts -->
			<details v-if="v.storyboard && v.state !== 'storyboard'" class="group">
				<summary class="flex w-fit cursor-pointer list-none items-center gap-1.5 rounded-4 text-sm text-ink-gray-6 hover:text-ink-gray-8 [&::-webkit-details-marker]:hidden">
					<span class="lucide-chevron-right size-3.5 transition-transform group-open:rotate-90" aria-hidden="true" />Storyboard
				</summary>
				<div class="prose prose-v3 mt-2 max-w-none break-words rounded-4 bg-surface-gray-1 px-4 py-3 text-base text-ink-gray-8 [&>:first-child]:mt-0 [&>:last-child]:mb-0" v-html="md(v.storyboard)" />
			</details>

			<!-- an earlier version keeps playing while a new one records -->
			<video v-if="v.file" :key="v.file" :src="`/f/${fid}/${v.file}`" controls playsinline preload="metadata" class="w-full rounded-4 border border-outline-gray-1 bg-surface-gray-2" />

			<!-- this video's own chat: one session answers every video, and the board tells it which one a message is about -->
			<ol v-if="thread(v).length" class="flex flex-col gap-3" :aria-label="`Messages about video ${v.vid}`">
				<li v-if="thread(v).length > 2 && !all[v.vid]">
					<Button :label="`Show earlier messages (${thread(v).length - 2})`" size="sm" variant="ghost" @click="all[v.vid] = true" />
				</li>
				<li v-for="m in all[v.vid] ? thread(v) : thread(v).slice(-2)" :key="m.cid" :class="m.by === 'user' ? 'flex justify-end' : ''">
					<div
						class="prose prose-v3 max-w-none break-words text-base [&>:first-child]:mt-0 [&>:last-child]:mb-0"
						:class="m.by === 'user' ? 'max-w-[85%] rounded-6 rounded-br-2 bg-surface-gray-3 px-3.5 py-2 text-ink-gray-9' : 'text-ink-gray-8'"
						v-html="md(m.text)"
					/>
				</li>
			</ol>
			<p v-if="waits(v) && v.state !== 'planning' && v.state !== 'recording'" class="flex items-center gap-2 text-sm text-ink-gray-6" role="status">
				<LoadingIndicator class="size-3.5 flex-none" />
				<span class="min-w-0 flex-1">{{ session.permit ? "On hold: the roastery needs your OK to run a command. Answer it at the top of the board." : session.step?.text || "Order's in. The roastery picks it up next." }}</span>
			</p>
			<form class="flex items-stretch gap-2" @submit.prevent="send(v)">
				<Textarea v-model="draft[v.vid]" class="min-w-0 flex-1" :rows="1" :placeholder="v.file ? 'What to change in this video' : 'What to change in the plan'" :aria-label="`Message about video ${v.vid}`" @keydown.enter.exact.prevent="send(v)" />
				<Button type="submit" icon="lucide-arrow-up" variant="solid" label="Send" class="!h-auto !w-9 flex-none" :disabled="!draft[v.vid]?.trim()" :loading="busy === `say-${v.vid}`" />
			</form>

			<footer class="flex flex-wrap items-center gap-2">
				<span class="mr-auto text-xs text-ink-gray-5">{{ v.done ? `Made ${ago(v.done)}` : `Asked ${ago(v.at)}` }}<template v-if="v.version > 1"> · version {{ v.version }}</template></span>
				<Button v-if="v.file" label="Download" icon-left="lucide-download" size="sm" variant="subtle" :href="`/f/${fid}/${v.file}`" :download="`${fid}-${v.vid}.mp4`" />
				<Button
					:label="sure === v.vid ? 'Delete for good?' : 'Delete'"
					icon-left="lucide-trash-2"
					size="sm"
					:variant="sure === v.vid ? 'solid' : 'ghost'"
					:theme="sure === v.vid ? 'red' : 'gray'"
					:loading="busy === v.vid"
					@click="sure === v.vid ? act('video-delete', v) : (sure = v.vid)"
					@blur="sure = null"
				/>
			</footer>
		</article>

		<Dialog v-model:open="open" title="Generate a feature video" :actions="[{ label: 'Generate', variant: 'solid', loading: sending, disabled: !text.trim(), onClick: generate }]">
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
	</section>
</template>

<script setup>
import { computed, ref } from "vue";
import { Badge, Button, Dialog, LoadingIndicator, Textarea, toast } from "frappe-ui";

import { ago, elapsed, md, post } from "../data.js";

const props = defineProps({
	fid: { type: String, required: true },
	items: { type: Array, default: () => [] },
	canVideo: { type: Boolean, default: false }, // every card is Done and the feature has UI (can_video in board.py)
	presets: { type: Array, default: () => [] }, // prompt buttons made from the feature's screens (video_presets)
	chat: { type: Array, default: () => [] }, // every message with the video session; `video` says which video's thread it is in
	session: { type: Object, default: () => ({}) }, // that session's state (session_state in board.py)
});
const emit = defineEmits(["changed"]);

const STATE = {
	planning: { label: "Planning", theme: "gray" },
	storyboard: { label: "Needs your go", theme: "orange" },
	recording: { label: "Recording", theme: "blue" },
	ready: { label: "Ready", theme: "green" },
	failed: { label: "Stopped", theme: "red" },
};
const shown = computed(() => [...props.items].reverse());

const open = ref(false);
const text = ref("");
const sending = ref(false);
// a preset adds a line, so presets and your own words combine
const add = (p) => (text.value = text.value.trim() ? `${text.value.trim()}\n${p}` : p);
async function generate() {
	sending.value = true;
	try {
		await post(props.fid, "video-new", { text: text.value });
		open.value = false;
		text.value = "";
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
	const text = draft.value[v.vid]?.trim();
	if (!text) return;
	busy.value = `say-${v.vid}`;
	try {
		await post(props.fid, "video-chat", { vid: v.vid, text });
		draft.value[v.vid] = "";
		emit("changed");
	} catch (e) {
		toast.error(e.message);
	} finally {
		busy.value = null;
	}
}

const busy = ref(null);
const sure = ref(null); // the video whose Delete was pressed once
async function act(action, v) {
	busy.value = v.vid;
	try {
		await post(props.fid, action, { vid: v.vid });
		emit("changed");
	} catch (e) {
		toast.error(e.message);
	} finally {
		busy.value = null;
		sure.value = null;
	}
}
</script>
