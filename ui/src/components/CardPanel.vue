<template>
	<div>
		<div class="panel-backdrop fixed inset-0 z-40 bg-surface-alpha-gray-4" aria-hidden="true" @click="emit('close')" />
		<aside
			ref="panel"
			role="dialog"
			aria-modal="true"
			:aria-label="card.title"
			tabindex="-1"
			class="panel-sheet fixed inset-y-0 right-0 z-50 flex w-full flex-col border-s border-outline-gray-2 bg-surface-elevation-1 shadow-2xl outline-none sm:w-[600px]"
			@keydown.esc="emit('close')"
		>
			<header class="panel-content flex flex-none items-start gap-3 border-b border-outline-gray-1 px-5 py-4">
				<div class="min-w-0 flex-1">
					<h2 class="text-lg font-semibold leading-7 text-ink-gray-9">{{ card.title }}</h2>
					<div class="mt-1.5 flex flex-wrap items-center gap-2 text-sm text-ink-gray-5">
						<span>{{ card.id }}</span>
						<span v-if="card.level === 'light'" title="Nothing else depends on this card, so it gets the short code review and light-theme shots. A high issue makes it full.">Light</span>
						<span v-if="card.working?.length" class="flex items-center gap-1.5 text-ink-gray-7">
							<span class="factory-pulse size-1.5 rounded-full bg-surface-blue-6" aria-hidden="true" />
							{{ card.working.map((w) => who(w.agent, card.id)).join(", ") }} working
						</span>
					</div>
				</div>
				<div class="flex h-7 flex-none items-center gap-3">
					<Badge :label="card.column" size="lg" />
					<Button icon="lucide-x" variant="ghost" label="Close" @click="emit('close')" />
				</div>
			</header>

			<div class="relative flex min-h-0 flex-1 flex-col">
			<div ref="scroller" class="panel-content min-h-0 flex-1 overflow-y-auto">
				<div ref="scrollBody">
				<section class="border-b border-outline-gray-1 px-5 py-4">
					<h3 class="mb-2 text-sm font-medium text-ink-gray-5">Description</h3>
					<div v-if="card.spec" class="prose prose-v3 max-w-none text-base [&_p]:my-2 [&_ul]:my-1.5 [&>:first-child]:mt-0" v-html="md(card.spec)" />
					<p v-else class="text-sm text-ink-gray-5">No description.</p>
				</section>

				<section v-if="card.shots?.length" class="border-b border-outline-gray-1 px-5 py-4">
					<h3 class="mb-2 text-sm font-medium text-ink-gray-5">Screenshots</h3>
					<div class="grid grid-cols-2 gap-3">
						<button
							v-for="(s, i) in shownShots"
							:key="s.file"
							type="button"
							class="group flex flex-col gap-1 text-left focus-visible:outline-none"
							:class="s.stale && 'opacity-60'"
							@click="view(shotItems, i)"
						>
							<img :src="url(s.file)" :alt="s.caption || 'Screenshot'" class="aspect-video w-full rounded-3 border border-outline-gray-1 object-cover object-top transition-colors group-hover:border-outline-gray-3 group-focus-visible:ring-2 group-focus-visible:ring-outline-gray-3" loading="lazy" />
							<span class="flex items-center gap-2 truncate text-xs text-ink-gray-5">
								<span class="truncate">{{ s.caption || who(s.by, card.id) }} · {{ ago(s.at) }}</span>
								<Badge v-if="s.stale" label="Older" size="sm" class="flex-none" />
								<span v-if="pinCount(s.file)" class="flex items-center gap-0.5"><span class="lucide-map-pin size-3" aria-hidden="true" />{{ pinCount(s.file) }}</span>
							</span>
						</button>
					</div>
					<Button
						v-if="staleCount && staleCount < shots.length"
						class="mt-2"
						variant="ghost"
						size="sm"
						:label="allShots ? 'Hide older screenshots' : `Show ${staleCount} older screenshot${staleCount === 1 ? '' : 's'}, from before the last change`"
						@click="allShots = !allShots"
					/>
				</section>

				<section class="px-5 py-4">
					<h3 class="mb-3 text-sm font-medium text-ink-gray-5">Activity</h3>
					<!-- lines up with the text of the rows below (past their 24px icon and 12px gap) -->
					<p v-if="!timeline.length" class="mb-4 pl-9 text-sm text-ink-gray-5">No activity yet.</p>
					<ol class="flex flex-col gap-4">
						<li v-for="item in timeline" :key="item.key" class="flex gap-3">
							<span
								class="grid size-6 flex-none place-items-center rounded-full"
								:class="item.comment ? 'mt-1.5 bg-surface-gray-3 text-ink-gray-7' : 'bg-surface-gray-2 text-ink-gray-5'"
								aria-hidden="true"
							>
								<span :class="[item.comment ? (item.by === 'user' ? 'lucide-user' : 'lucide-message-square') : 'lucide-bot', 'size-3.5']" />
							</span>
							<div class="min-w-0 flex-1">
								<template v-if="!item.comment">
									<div class="flex min-h-6 flex-wrap items-center gap-2 text-sm" :class="item.old && 'opacity-60'">
										<span class="font-medium text-ink-gray-8">{{ who(item.agent, card.id) }}</span>
										<Badge :label="item.tag" :theme="tone(item.tag)" class="max-w-full" />
										<span class="text-ink-gray-5">{{ ago(item.at) }}</span>
									</div>
								</template>
								<div v-else class="rounded-4 border border-outline-gray-1 bg-surface-base">
									<div class="flex items-center gap-2 border-b border-outline-gray-1 px-3 py-2 text-sm">
										<span class="font-medium text-ink-gray-8">{{ item.by === "user" ? (item.relayed ? "You, in the terminal" : "You") : who(item.by, card.id) }}</span>
										<span class="text-ink-gray-5">{{ ago(item.at) }}</span>
										<span v-if="item.mode" class="text-ink-gray-5">· {{ MODE_LABEL[item.mode] }}</span>
										<span v-if="item.pin" class="flex items-center gap-1 text-ink-gray-5"><span class="lucide-map-pin size-3" aria-hidden="true" />on a screenshot</span>
										<Badge
											class="ml-auto"
											size="sm"
											:theme="item.open ? 'amber' : 'green'"
											:label="item.open ? (item.dispatched ? 'With agents' : 'Open') : 'Resolved'"
										/>
									</div>
									<div class="flex flex-col gap-2 px-3 py-2.5">
										<div v-if="item.text" class="prose prose-v3 max-w-none text-base" v-html="md(item.text)" />
										<div v-if="item.images?.length" class="flex flex-wrap gap-2">
											<button
												v-for="(img, i) in item.images"
												:key="img"
												type="button"
												@click="view(item.images.map((f) => ({ src: url(f), caption: item.by === 'user' ? 'Attached by you' : `Attached by ${who(item.by, card.id)}` })), i)"
											>
												<img :src="url(img)" alt="Attached image" class="h-24 rounded-3 border border-outline-gray-1 object-cover" loading="lazy" />
											</button>
										</div>
									</div>
									<div v-for="r in item.replies" :key="r.cid" class="flex gap-2 border-t border-outline-gray-1 bg-surface-gray-1 px-3 py-2.5">
										<span class="lucide-corner-down-right mt-0.5 size-3.5 flex-none text-ink-gray-4" aria-hidden="true" />
										<div class="min-w-0">
											<div class="text-sm"><span class="font-medium text-ink-gray-8">{{ who(r.by, card.id) }}</span> <span class="text-ink-gray-5">{{ ago(r.at) }}</span></div>
											<div class="prose prose-v3 mt-0.5 max-w-none text-base" v-html="md(r.text)" />
										</div>
									</div>
								</div>
							</div>
						</li>
						<!-- The session's question about this card: it waits on the answer -->
						<li v-if="asks.length" class="rounded-6 border border-outline-gray-2 p-3">
							<Interview :fid="fid" :interview="asks" :brief="false" @answered="emit('changed')" />
						</li>
						<!-- Where the card stands right now -->
						<!-- What the working agent has done so far, from its transcript: the latest few, the rest on request -->
						<li v-if="doneSteps.length" class="ml-9 flex flex-col gap-1 border-l border-outline-gray-2 pl-3 text-sm">
							<button
								v-if="doneSteps.length > STEPS_SHOWN"
								type="button"
								class="self-start rounded-3 text-ink-gray-5 hover:text-ink-gray-7 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
								@click="allSteps = !allSteps"
							>
								{{ allSteps ? "Show fewer steps" : `Show ${doneSteps.length - STEPS_SHOWN} earlier step${doneSteps.length - STEPS_SHOWN === 1 ? "" : "s"}` }}
							</button>
							<ol class="flex flex-col gap-1" :aria-label="`${doneSteps.length} steps done`">
								<li v-for="(st, i) in shownSteps" :key="i" class="flex items-baseline gap-2">
									<span class="lucide-check size-3 flex-none translate-y-0.5 text-ink-gray-4" aria-hidden="true" />
									<span class="min-w-0 flex-1 text-ink-gray-6">{{ st.text }}</span>
									<span class="flex-none tabular-nums text-ink-gray-4">{{ clock(st.at) }}</span>
								</li>
							</ol>
						</li>
						<li class="flex gap-3">
							<span
								class="grid size-6 flex-none place-items-center rounded-full"
								:class="current.live ? 'bg-surface-blue-2 text-ink-blue-7' : 'bg-surface-gray-2 text-ink-gray-5'"
								aria-hidden="true"
							>
								<span :class="[current.icon, 'size-3.5']" />
							</span>
							<div class="flex min-h-6 min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-sm" aria-live="polite">
								<span v-if="current.live" class="factory-pulse size-1.5 flex-none rounded-full bg-surface-blue-6" aria-hidden="true" />
								<span class="font-medium text-ink-gray-8">Now</span>
								<span class="text-ink-gray-7">{{ current.text }}</span>
								<span v-if="current.detail" :class="current.stalled ? 'text-ink-amber-7' : 'text-ink-gray-5'">· {{ current.detail }}</span>
								<div v-if="current.unasked && !askedWhy" class="w-full pb-1 pt-1.5"><Button label="Ask what it needs" icon-left="lucide-message-circle-question" size="sm" variant="subtle" :loading="asking" @click="askWhy" /></div>
							</div>
						</li>
					</ol>
				</section>
				</div>
			</div>
			<Transition
				enter-active-class="transition duration-150"
				leave-active-class="transition duration-150"
				enter-from-class="translate-y-1 opacity-0"
				leave-to-class="translate-y-1 opacity-0"
			>
				<Button
					v-if="!arrivedState.bottom"
					class="absolute bottom-3 left-1/2 -translate-x-1/2 rounded-full shadow-md"
					variant="outline"
					icon-left="lucide-arrow-down"
					label="Latest"
					@click="toBottom"
				/>
			</Transition>
			</div>

			<SessionGone v-if="!live" class="mx-5 mb-3" :fid="fid" @changed="emit('changed')" />
			<form
				class="flex flex-none flex-col gap-2 border-t border-outline-gray-1 px-5 py-4"
				:class="dragging && 'bg-surface-gray-1'"
				@submit.prevent="send"
				@dragover.prevent="dragging = true"
				@dragleave.self="dragging = false"
				@drop.prevent="dropFiles"
			>
				<Textarea
					ref="input"
					v-model="text"
					:rows="3"
					placeholder="Leave a comment. Paste or drop images too. The agents pick it up, fix it and reply here."
					aria-label="Comment"
					@keydown.meta.enter.prevent="send"
					@keydown.ctrl.enter.prevent="send"
					@paste="paste"
				/>
				<div v-if="images.length" class="flex flex-wrap gap-2">
					<div v-for="(img, i) in images" :key="i" class="relative">
						<button type="button" class="rounded-3 focus-visible:ring-2 focus-visible:ring-outline-gray-3" aria-label="View image" @click="view(images.map((src) => ({ src, caption: 'Not sent yet' })), i)">
							<img :src="img" alt="Attachment" class="size-16 rounded-3 border border-outline-gray-2 object-cover" />
						</button>
						<Button class="absolute -right-2 -top-2" size="sm" variant="outline" icon="lucide-x" label="Remove image" @click="images.splice(i, 1)" />
					</div>
				</div>
				<div class="flex flex-wrap items-center gap-2">
					<input ref="picker" type="file" accept="image/png,image/jpeg,image/gif,image/webp" multiple class="hidden" @change="pick" />
					<Button icon="lucide-image-plus" variant="ghost" label="Attach images" tooltip="Attach images" @click="picker.click()" />
					<Select v-model="mode" :options="modeOptions" class="w-44" aria-label="What the roastery does with it" />
					<template v-if="mode !== 'discuss'">
						<span class="text-sm text-ink-gray-5">then</span>
						<Select v-model="then" :options="thenOptions" class="w-32" aria-label="Then move card to" />
					</template>
					<span class="ml-auto hidden text-xs text-ink-gray-4 sm:inline">⌘↵</span>
					<Button type="submit" variant="solid" label="Comment" :loading="sending" :disabled="!text.trim() && !images.length" />
				</div>
			</form>
		</aside>

		<Lightbox v-model:index="viewIndex" :items="viewItems" :crosshair="!!shown?.file" @pick="placePin">
			<template #overlay>
				<Tooltip v-for="p in pins" :key="p.cid" :text="p.text || 'Image comment'">
					<span
						class="absolute grid size-6 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full border-2 border-surface-base text-xs font-semibold shadow"
						:class="p.open ? 'bg-surface-red-6 text-ink-base' : 'bg-surface-green-6 text-ink-base'"
						:style="{ left: `${p.pin.x * 100}%`, top: `${p.pin.y * 100}%` }"
					>{{ p.n }}</span>
				</Tooltip>
				<span
					v-if="draft"
					class="pointer-events-none absolute size-8 -translate-x-1/2 -translate-y-1/2 rounded-full border-[3px] border-outline-red-6 shadow"
					:style="{ left: `${draft.x * 100}%`, top: `${draft.y * 100}%` }"
					aria-hidden="true"
				/>
			</template>
			<template #footer>
				<form v-if="draft" class="flex w-full max-w-xl flex-col gap-2 rounded-5 bg-surface-gray-1 p-3" @submit.prevent="sendPin">
					<Textarea
						v-model="pinText"
						:rows="2"
						placeholder="What's wrong at this spot?"
						aria-label="Comment on this spot"
						autofocus
						@keydown.meta.enter.prevent="sendPin"
						@keydown.ctrl.enter.prevent="sendPin"
						@keydown.esc.stop="draft = null"
					/>
					<div class="flex flex-wrap items-center gap-2">
						<span class="text-sm text-ink-gray-5">Then move to</span>
						<Select v-model="then" :options="thenOptions" class="w-32" aria-label="Then move card to" />
						<Button class="ml-auto" label="Cancel" variant="ghost" @click="draft = null" />
						<Button type="submit" variant="solid" label="Comment" :loading="sending" :disabled="!pinText.trim()" />
					</div>
				</form>
				<p v-else-if="shown?.file" class="text-sm text-ink-gray-5">Click the spot that looks wrong to comment on it. The agents get this screenshot with the spot circled.</p>
			</template>
		</Lightbox>
	</div>
</template>

<script setup>
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { useResizeObserver, useScroll } from "@vueuse/core";
import { Badge, Button, Select, Textarea, Tooltip, toast } from "frappe-ui";

import Interview from "./Interview.vue";
import Lightbox from "./Lightbox.vue";
import SessionGone from "./SessionGone.vue";
import { useAttachments } from "../attachments.js";
import { COLUMN_ICONS, ago, author, elapsed, md, pace, post, toDate, tone, who } from "../data.js";

const props = defineProps({
	card: { type: Object, required: true },
	fid: { type: String, required: true },
	columns: { type: Array, required: true },
	run: { type: Object, default: null }, // the board's { state, status }
	asks: { type: Array, default: () => [] }, // open `board.py ask` questions about this card
	live: { type: Boolean, default: true }, // the board's session, which reads a comment, is running
});
const emit = defineEmits(["close", "changed"]);

const panel = ref(null);
const picker = ref(null);
const text = ref("");
const { images, addFiles, pick, paste } = useAttachments();
const then = ref("Feedback");
// What the roastery does with a comment: pick the lane itself (a small change takes one agent), the whole review line, or only talk
const mode = ref("auto");
const MODE_LABEL = { full: "Full review", discuss: "Discussion" };
const modeOptions = [
	{ label: "Change it", value: "auto" },
	{ label: "Change, full review", value: "full" },
	{ label: "Just discuss", value: "discuss" },
];
const sending = ref(false);
const dragging = ref(false);

const pinCount = (file) => (props.card.comments || []).filter((c) => c.pin?.file === file).length;
const url = (file) => `/f/${props.fid}/${file}`;
const columnOptions = computed(() => props.columns.map((c) => ({ label: c, value: c })));
const thenOptions = computed(() => [{ label: "Don't move", value: "" }, ...columnOptions.value]);

// Tags and comment threads, oldest first: the card's story the way a GitHub issue reads
const timeline = computed(() => {
	const comments = props.card.comments || [];
	const threads = comments
		.filter((c) => !c.reply_to)
		.map((c) => ({ ...c, comment: true, key: c.cid, replies: comments.filter((r) => r.reply_to === c.cid) }));
	const tags = (props.card.tags || []).map((t) => ({ ...t, key: `t:${t.agent}:${t.at}` }));
	return [...tags, ...threads].sort((a, b) => a.at.localeCompare(b.at));
});

// The timeline's last step: who is on the card now, or what it's waiting for in its column
const WAITING = {
	Backlog: "Waiting to be built",
	Building: "Waiting for a builder",
	Review: "Waiting for the reviewers",
	Feedback: "Your comment is waiting for an agent",
	Fixing: "Waiting for a fixer",
	Testing: "In the full test run",
	Done: "Done, tests green",
	Blocked: "Blocked, needs you",
};
const current = computed(() => {
	const { card, run } = props;
	const live = ["running", "working"].includes(run?.state);
	if (card.working?.length) {
		const w = card.working.reduce((a, b) => (b.since < a.since ? b : a));
		const p = pace(w);
		// the step it's on, from its transcript ("feedback: Run related backend tests · 13m"), not a guess at time left
		// the steps above are this agent's; reviewers in parallel with it are named after the time
		const name = who(w.agent, card.id);
		const others = card.working.filter((x) => x !== w).map((x) => who(x.agent, card.id));
		const text = w.step && !p.stalled ? `${name}: ${w.step}` : `${name} working`;
		const detail = p.stalled ? p.text : elapsed(w.since) + (others.length ? ` · with ${others.join(", ")}` : "");
		return { live: !p.stalled, stalled: p.stalled, icon: "lucide-bot", text, detail };
	}
	if (props.asks.length) return { live: false, icon: "lucide-message-circle-question", text: "Waiting for your answer above", detail: "" };
	// the watcher hands a comment to the session (dispatched) before any agent tags the card
	const taken = card.column === "Feedback" && (card.comments || []).some((c) => c.open && !c.reply_to && c.by === "user" && c.dispatched);
	if (taken) return { live: true, icon: "lucide-bot", text: "The roastery has your comment", detail: "" };
	// blocked with no question to the user: say so, and offer to ask (the session should have asked already)
	if (card.column === "Blocked")
		return { live: false, icon: COLUMN_ICONS.Blocked || "lucide-circle", text: "Blocked. The roastery hasn't asked you anything about it yet", detail: lastTag.value, unasked: true };
	const active = live && ["Building", "Review", "Fixing", "Testing"].includes(card.column);
	return {
		live: active,
		icon: COLUMN_ICONS[card.column] || "lucide-circle",
		text: WAITING[card.column] || card.column,
		detail: card.column === "Testing" && live && !/test/i.test(run.status) ? run.status : card.column === "Blocked" ? lastTag.value : "",
	};
});
// The working agent's steps before the one it's on now (that one is the "Now" line)
const STEPS_SHOWN = 5;
const allSteps = ref(false);
const doneSteps = computed(() => {
	const ws = props.card.working || [];
	return ws.length ? (ws.reduce((a, b) => (b.since < a.since ? b : a)).steps || []).slice(0, -1) : [];
});
const shownSteps = computed(() => (allSteps.value ? doneSteps.value : doneSteps.value.slice(-STEPS_SHOWN)));
const clock = (iso) => (iso ? toDate(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "");
const lastTag = computed(() => (props.card.tags || []).reduce((a, t) => (!a || t.at > a.at ? t : a), null)?.tag);

// "Latest" shows while there's activity below the fold, and jumps down to it
// The panel opens at the latest activity and stays there as it grows; scrolling up lets go until you're back down
const scroller = ref(null);
let pinned = true;
const { arrivedState, measure } = useScroll(scroller, { offset: { bottom: 24 }, onScroll: () => (pinned = arrivedState.bottom) });
const toBottom = (smooth = true) => scroller.value?.scrollTo({ top: scroller.value.scrollHeight, behavior: smooth ? "smooth" : "auto" });
const scrollBody = ref(null);
useResizeObserver(scrollBody, () => {
	measure(); // lazy screenshots and new comments grow the content without a scroll event
	if (pinned) toBottom(false);
});

onMounted(() => {
	panel.value?.focus({ preventScroll: true });
	nextTick(() => toBottom(false));
});
watch(() => props.card.id, () => {
	text.value = "";
	images.value = [];
	pinned = true;
	allSteps.value = false;
	allShots.value = false;
	nextTick(() => {
		toBottom(false);
		panel.value?.focus({ preventScroll: true });
	});
});

function dropFiles(e) {
	dragging.value = false;
	addFiles(e.dataTransfer?.files || []);
}

async function send() {
	if ((!text.value.trim() && !images.value.length) || sending.value) return;
	sending.value = true;
	try {
		const discuss = mode.value === "discuss";
		await post(props.fid, "comment", { id: props.card.id, text: text.value, images: images.value, mode: mode.value, column: (!discuss && then.value) || undefined });
		text.value = "";
		images.value = [];
		emit("changed");
	} catch (e) {
		toast.error(e.message);
	} finally {
		sending.value = false;
	}
}

// Pinned comments: the user points at a spot on a screenshot
const draft = ref(null);
const pinText = ref("");
const pins = computed(() =>
	(props.card.comments || [])
		.filter((c) => c.pin && c.pin.file === shown.value?.file)
		.map((c, i) => ({ ...c, n: i + 1 })),
);

// The viewer is a carousel over the card's screenshots, or over one comment's images
const viewItems = ref([]);
const viewIndex = ref(null);
// A shot is older when a coder finished a change after it was taken (that coder's own shots of it aren't)
const CODERS = /^(build|feedback|fix|fast):/;
const allShots = ref(false);
const shots = computed(() => {
	const coders = (props.card.tags || []).filter((t) => CODERS.test(t.agent));
	return (props.card.shots || [])
		.map((s) => ({ ...s, stale: coders.some((t) => t.at > s.at && t.agent !== s.by) }))
		.sort((a, b) => a.stale - b.stale);
});
const staleCount = computed(() => shots.value.filter((s) => s.stale).length);
// all of them when every shot is older: better an older shot than none
const shownShots = computed(() => (allShots.value || staleCount.value === shots.value.length ? shots.value : shots.value.filter((s) => !s.stale)));
const shotItems = computed(() =>
	shownShots.value.map((s) => ({ src: url(s.file), caption: s.caption || who(s.by, props.card.id), sub: `${author(s.by)} · ${ago(s.at)}${s.stale ? " · older" : ""}`, file: s.file })),
);
const shown = computed(() => (viewIndex.value == null ? null : viewItems.value[viewIndex.value]));
function view(items, i) {
	viewItems.value = items;
	viewIndex.value = i;
}
watch(viewIndex, () => (draft.value = null));
function placePin(spot) {
	if (shown.value?.file) draft.value = spot;
}
/** The screenshot with the pinned spot circled, so agents see exactly what the user pointed at. */
async function annotated(src, { x, y }) {
	const img = new Image();
	img.src = src;
	await img.decode();
	const canvas = Object.assign(document.createElement("canvas"), { width: img.naturalWidth, height: img.naturalHeight });
	const ctx = canvas.getContext("2d");
	ctx.drawImage(img, 0, 0);
	const r = Math.max(18, Math.min(canvas.width, canvas.height) * 0.03);
	ctx.lineWidth = r / 4;
	ctx.strokeStyle = "rgba(255,255,255,0.9)";
	ctx.beginPath();
	ctx.arc(x * canvas.width, y * canvas.height, r + ctx.lineWidth, 0, Math.PI * 2);
	ctx.stroke();
	ctx.strokeStyle = "#e5383b";
	ctx.beginPath();
	ctx.arc(x * canvas.width, y * canvas.height, r, 0, Math.PI * 2);
	ctx.stroke();
	const png = canvas.toDataURL("image/png");
	return png.length < 10_000_000 ? png : canvas.toDataURL("image/jpeg", 0.85); // keep huge full-page shots under the 8 MB limit
}
// a blocked card nobody asked the user about: ask the roastery, as a discuss comment, to put it as a question
const askedWhy = computed(() => (props.card.comments || []).some((c) => c.open && !c.reply_to && c.by === "user"));
const asking = ref(false);
async function askWhy() {
	asking.value = true;
	try {
		await post(props.fid, "comment", {
			id: props.card.id,
			text: "This card is blocked. What do you need from me? Ask me on the board as a question: what stopped it and why, in steps, then the options and your pick.",
			mode: "discuss",
		});
		emit("changed");
	} catch (e) {
		toast.error(e.message);
	}
	asking.value = false;
}
async function sendPin() {
	if (!draft.value || !pinText.value.trim() || sending.value) return;
	sending.value = true;
	try {
		const image = await annotated(shown.value.src, draft.value);
		await post(props.fid, "comment", {
			id: props.card.id,
			text: pinText.value,
			images: [image],
			pin: { file: shown.value.file, ...draft.value },
			column: then.value || undefined,
		});
		pinText.value = "";
		draft.value = null;
		emit("changed");
	} catch (e) {
		toast.error(e.message);
	} finally {
		sending.value = false;
	}
}

</script>
