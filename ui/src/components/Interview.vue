<template>
	<!-- The roastery's planning questions, one at a time: the session asks with `board.py ask` and waits for the answer here -->
	<ol class="flex flex-col gap-6" aria-label="Planning questions">
		<li v-for="q in shown" :key="q.qid" class="flex flex-col gap-3">
			<div class="flex items-start gap-2">
				<RoasteryMark class="mt-0.5 size-4 flex-none text-ink-gray-5" />
				<div class="flex min-w-0 flex-col gap-2">
					<div class="flex flex-wrap items-center gap-2">
						<div class="prose prose-v3 max-w-none text-base font-medium text-ink-gray-9 [&_p]:my-0" v-html="md(q.question)" />
						<!-- the user's answers and their plan disagree here: they pick, and it never defaults -->
						<Badge v-if="q.conflict && q.open" label="Conflict" theme="amber" size="sm" />
					</div>
					<!-- Background only for the open question: answered ones keep just the question -->
					<div v-if="q.context && q.open" class="prose prose-v3 max-w-none text-sm text-ink-gray-6 [&_p]:my-1.5 [&>:first-child]:mt-0" v-html="md(q.context)" />
				</div>
			</div>

			<!-- The brief: describe it and be asked, or hand over a plan you already have -->
			<div v-if="isBrief(q) && !mode" class="grid gap-2 sm:grid-cols-2" role="group" aria-label="How do you want to start?">
				<button v-for="c in STARTS" :key="c.mode" type="button" :class="OPTION" class="flex-col !gap-1 py-3" @click="mode = c.mode">
					<span class="flex items-center gap-2 text-base font-medium text-ink-gray-9">
						<span :class="c.icon" class="size-4 flex-none text-ink-gray-6" aria-hidden="true" />{{ c.label }}
					</span>
					<span class="text-sm text-ink-gray-6">{{ c.hint }}</span>
				</button>
			</div>
			<SharePlan v-else-if="isBrief(q) && mode === 'plan'" class="ml-6" :fid="fid" cancel-label="Back" @shared="emit('answered')" @cancel="mode = null" />

			<div v-if="q.options.length && q.open" class="ml-6 flex flex-col gap-2" role="group" :aria-label="`Options for: ${q.question}`">
				<button
					v-for="(o, i) in q.options"
					:key="i"
					type="button"
					:class="[OPTION, i === q.pick && 'border-outline-gray-4']"
					:disabled="sending"
					@click="answer(q, `${LETTERS[i]}. ${o}`)"
				>
					<span class="flex size-5 flex-none items-center justify-center rounded-full bg-surface-gray-2 text-xs font-medium text-ink-gray-7">{{ LETTERS[i] }}</span>
					<span class="min-w-0 flex-1" v-html="md(o)" />
					<Badge v-if="i === q.pick" label="Recommended" theme="green" size="sm" class="flex-none" />
				</button>
				<button v-if="q.plan && !uploading" type="button" :class="OPTION" :disabled="sending" @click="uploading = true">
					<span class="flex size-5 flex-none items-center justify-center rounded-full bg-surface-gray-2 text-xs font-medium text-ink-gray-7">{{ LETTERS[q.options.length] }}</span>
					<span class="min-w-0 flex-1">Upload a plan</span>
				</button>
			</div>
			<SharePlan v-if="q.plan && q.open && uploading" class="ml-6" :fid="fid" cancel-label="Cancel" @shared="uploaded" @cancel="uploading = false" />

			<div v-if="q.recommend && q.open" class="ml-6 rounded-4 bg-surface-gray-2 px-3 py-2 text-sm text-ink-gray-7">
				<span class="font-medium text-ink-gray-8">{{ q.options.length ? "Why" : "Recommended" }}:</span>
				<span class="ml-1 [&_p]:inline" v-html="md(q.options.length ? q.recommend.replace(/^[A-Z][.):]?\s+/, '') : q.recommend)" />
			</div>

			<!-- The question's thread opens beside the board; the question stays open while it's talked through -->
			<button
				v-if="!isBrief(q) && (q.open || q.thread?.length)"
				type="button"
				class="ml-6 flex w-fit items-center gap-1.5 rounded-3 px-1.5 py-1 text-sm text-ink-gray-6 transition-colors hover:bg-surface-gray-2 hover:text-ink-gray-8 focus-visible:ring-2 focus-visible:ring-outline-gray-3"
				@click="emit('thread', q.qid)"
			>
				<span class="lucide-message-circle size-4" aria-hidden="true" />
				<template v-if="q.thread?.length">
					<span class="font-medium">{{ q.thread.length }} {{ q.thread.length === 1 ? "message" : "messages" }}</span>
					<span class="text-ink-gray-4">{{ q.open && q.thread.at(-1).by === "user" ? (live ? "· waiting for the roastery" : "· session stopped") : `· last ${ago(q.thread.at(-1).at)}` }}</span>
				</template>
				<template v-else>Discuss this</template>
			</button>

			<div v-if="!q.open" class="ml-6 self-end whitespace-pre-wrap rounded-4 bg-surface-blue-1 px-3 py-2 text-sm text-ink-gray-9">{{ q.a }}</div>
			<div v-if="!q.open && q.images?.length" class="ml-6 flex flex-wrap justify-end gap-2">
				<a v-for="img in q.images" :key="img" :href="`/f/${fid}/${img}`" target="_blank" class="rounded-3 focus-visible:ring-2 focus-visible:ring-outline-gray-3">
					<img :src="`/f/${fid}/${img}`" alt="Attached by you" class="size-14 rounded-3 border border-outline-gray-2 object-cover" />
				</a>
			</div>
			<div v-if="q.defaulted" class="self-end text-xs text-ink-gray-5">No answer in time, so the roastery took its recommendation</div>
			<form
				v-if="q.open && q.first && (!isBrief(q) || mode === 'brief') && !(q.plan && uploading)"
				class="ml-6 flex flex-col gap-2"
				@submit.prevent="answer(q, text)"
				@dragover.prevent
				@drop.prevent="addFiles($event.dataTransfer.files)"
			>
				<div v-if="images.length" class="flex flex-wrap gap-2">
					<div v-for="(img, i) in images" :key="i" class="relative">
						<img :src="img" alt="Attachment" class="size-14 rounded-3 border border-outline-gray-2 object-cover" />
						<button
							type="button"
							class="absolute -right-1.5 -top-1.5 flex size-4 items-center justify-center rounded-full bg-surface-gray-7 text-ink-white focus-visible:ring-2 focus-visible:ring-outline-gray-3"
							aria-label="Remove image"
							@click="images.splice(i, 1)"
						>
							<span class="lucide-x size-3" aria-hidden="true" />
						</button>
					</div>
				</div>
				<Textarea
					v-model="text"
					:rows="brief && q.qid === 'q1' ? 5 : 2"
					:placeholder="brief && q.qid === 'q1' ? 'Who is it for, what should they be able to do, and what is out of scope?' : q.options.length ? 'Or write your own answer' : 'Your answer'"
					:aria-label="`Answer: ${q.question}`"
					autofocus
					@paste="paste"
					@keydown.meta.enter.prevent="answer(q, text)"
					@keydown.ctrl.enter.prevent="answer(q, text)"
				/>
				<div class="flex flex-wrap items-center justify-end gap-2">
					<input ref="picker" type="file" accept="image/png,image/jpeg,image/gif,image/webp" multiple class="hidden" @change="pick" />
					<Button icon="lucide-paperclip" variant="ghost" label="Attach images" tooltip="Attach images, or paste or drop them" @click="picker[0].click()" />
					<Button v-if="isBrief(q)" label="Back" variant="ghost" :disabled="sending" @click="mode = null" />
					<span v-if="brief && q.qid === 'q1'" class="mr-auto text-sm text-ink-gray-5">Answering starts the roastery in a new terminal window.</span>
					<Button v-if="q.recommend && !q.options.length" label="Use recommended" :disabled="sending" @click="answer(q, q.recommend)" />
					<Button type="submit" variant="solid" label="Answer" :loading="sending" :disabled="!text.trim()" />
				</div>
			</form>
		</li>

		<!-- Everything answered and the session is on it: say so, or the page looks stuck -->
		<li v-if="thinking && !planShared" class="flex items-center gap-2 text-sm text-ink-gray-5" role="status">
			<LoadingIndicator class="size-4" />
			{{ interview.length > 1 ? "Cupping your answer and grinding out the next question…" : started?.window ? "Firing up the roaster in a new terminal window… With tmux installed (brew install tmux) it runs in the background instead." : "Firing up the roaster…" }}
		</li>
	</ol>
</template>

<script setup>
import { computed, ref } from "vue";
import { Badge, Button, LoadingIndicator, Textarea, toast } from "frappe-ui";

import { useAttachments } from "../attachments.js";
import { ago, md, post } from "../data.js";
import RoasteryMark from "./RoasteryMark.vue";
import SharePlan from "./SharePlan.vue";

const props = defineProps({ fid: { type: String, required: true }, interview: { type: Array, required: true }, started: { type: Object, default: null }, live: { type: Boolean, default: true }, brief: { type: Boolean, default: true }, planShared: { type: Boolean, default: false } });
const emit = defineEmits(["answered", "thread"]);
const text = ref("");
const sending = ref(false);
const picker = ref(null); // inside the v-for, so an array of one
const { images, addFiles, pick, paste } = useAttachments();
const LETTERS = "ABCDEFGHIJ";
const OPTION =
	"flex items-start gap-3 rounded-6 border border-outline-gray-2 bg-surface-elevation-1 px-3 py-2.5 text-left text-sm text-ink-gray-8 transition-colors hover:border-outline-gray-3 hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3 disabled:opacity-60";
const STARTS = [
	{ mode: "brief", label: "Start planning", icon: "lucide-messages-square", hint: "Describe it. The roastery asks what it needs, and you can add a plan at the end." },
	{ mode: "plan", label: "Add a plan", icon: "lucide-file-text", hint: "Paste or attach the plan you have. The roastery asks only what it leaves open." },
];
const mode = ref(null); // the brief: "brief" (describe it) or "plan" (share one)
const uploading = ref(false); // the plan question: the upload form is open
const isBrief = (q) => props.brief && q.qid === "q1" && q.open;
function uploaded() {
	uploading.value = false;
	emit("answered");
}
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

// Sessions started before `ask --context/--option` send one string: "background. Q2 — question? more. Options: (A) … (B) …".
// Split that into the same parts so it reads like a new one.
function parts(q) {
	if (q.options?.length || q.context) return { question: q.q, context: q.context || "", options: q.options || [] };
	const at = q.q.indexOf("(A)");
	const head = (at < 0 ? q.q : q.q.slice(0, at)).replace(/\s*Options:\s*$/, "").trim();
	const options = at < 0 ? [] : q.q.slice(at).split(/\s*\([A-J]\)\s*/).filter(Boolean).map(cap);
	const [pre, rest] = /Q\d+\s*[—–-]\s*/.test(head) ? head.split(/Q\d+\s*[—–-]\s*/) : ["", head];
	const end = rest.indexOf("?") + 1 || rest.length;
	const context = [pre, rest.slice(end)].map((s) => s.trim()).filter(Boolean).join("\n\n");
	return { question: cap(rest.slice(0, end)), context, options: options.length > 1 ? options : [] };
}

// Answered questions, then the first open one: never several answer boxes at once. Conflicts between the user's
// answers and their plan are the exception: they show together, so they're settled in one sitting (choices only,
// the answer box stays on the first)
const shown = computed(() => {
	const open = props.interview.findIndex((q) => q.a === undefined);
	let end = open + 1;
	while (open >= 0 && props.interview[open].conflict && props.interview[end]?.conflict && props.interview[end].a === undefined) end++;
	return (open < 0 ? props.interview : props.interview.slice(0, end)).map((q, i) => {
		const p = parts(q);
		const letter = q.recommend?.match(/^([A-J])(?:[.):\s]|$)/)?.[1];
		return { ...q, ...p, open: q.a === undefined, first: i === open, pick: letter && p.options.length ? LETTERS.indexOf(letter) : -1 };
	});
});
// q1 alone answered: the hub opened the session's terminal, unless that failed (then the page shows the command).
// Later answers: only while a session is on the board to read them (else the page shows the command)
const thinking = computed(
	() => props.interview.every((q) => q.a !== undefined) && (props.interview.length > 1 ? props.live : props.started && !props.started.error),
);

async function answer(q, value) {
	if (!value.trim() || sending.value) return;
	sending.value = true;
	try {
		await post(props.fid, "answer", { qid: q.qid, text: value, images: value === text.value ? images.value : [] });
		text.value = "";
		images.value = [];
		emit("answered");
	} catch (e) {
		toast.error(e.message);
	} finally {
		sending.value = false;
	}
}
</script>
