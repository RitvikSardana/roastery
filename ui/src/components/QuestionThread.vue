<template>
	<!-- One planning question's thread, beside the board: the user talks it through with the roastery, and the question
	     stays open until they answer it on the board -->
	<div>
		<div class="panel-backdrop fixed inset-0 z-40 bg-surface-alpha-gray-4" aria-hidden="true" @click="emit('close')" />
		<aside
			ref="panel"
			role="dialog"
			aria-modal="true"
			aria-label="Thread"
			tabindex="-1"
			class="panel-sheet fixed inset-y-0 right-0 z-50 flex w-full flex-col border-s border-outline-gray-2 bg-surface-elevation-1 shadow-2xl outline-none sm:w-[520px]"
			@keydown.esc="emit('close')"
		>
			<header class="panel-content flex flex-none items-center gap-3 border-b border-outline-gray-1 px-5 py-3">
				<h2 class="flex-1 text-lg font-semibold text-ink-gray-9">Thread</h2>
				<Button icon="lucide-x" variant="ghost" label="Close" tooltip="Close" @click="emit('close')" />
			</header>

			<div ref="scroller" class="panel-content flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-5 py-4">
				<div class="flex items-start gap-2 border-b border-outline-gray-1 pb-4">
					<RoasteryMark class="mt-0.5 size-4 flex-none text-ink-gray-5" />
					<div class="flex min-w-0 flex-col gap-2">
						<div class="prose prose-v3 max-w-none text-base font-medium text-ink-gray-9 [&_p]:my-0" v-html="md(question.q)" />
						<ol v-if="question.options?.length" class="flex flex-col gap-1 text-sm text-ink-gray-7">
							<li v-for="(o, i) in question.options" :key="i" class="flex gap-2">
								<span class="flex-none font-medium text-ink-gray-8">{{ LETTERS[i] }}.</span>
								<span class="min-w-0 [&_p]:inline" v-html="md(o)" />
							</li>
						</ol>
						<div v-if="question.recommend" class="text-sm text-ink-gray-6">
							<span class="font-medium text-ink-gray-7">Recommended:</span> <span class="[&_p]:inline" v-html="md(question.recommend)" />
						</div>
					</div>
				</div>

				<p v-if="!thread.length" class="text-sm text-ink-gray-5">
					Ask anything about this question. The roastery replies here, and the question stays open until you answer it.
				</p>
				<ol class="flex flex-col gap-4" aria-label="Messages">
					<li v-for="(m, i) in thread" :key="i" class="flex flex-col gap-0.5">
						<div class="flex items-baseline gap-2 text-sm">
							<span class="font-medium text-ink-gray-9">{{ m.by === "user" ? "You" : "Roastery" }}</span>
							<span class="text-xs text-ink-gray-4" :title="m.at">{{ ago(m.at) }}</span>
						</div>
						<div v-if="m.text" class="prose prose-v3 max-w-none break-words text-sm text-ink-gray-8 [&>:first-child]:mt-0 [&>:last-child]:mb-0" v-html="md(m.text)" />
						<div v-if="m.images?.length" class="mt-1 flex flex-wrap gap-2">
							<button v-for="(img, n) in m.images" :key="img" type="button" class="rounded-3 focus-visible:ring-2 focus-visible:ring-outline-gray-3" @click="view(m.images.map((f) => ({ src: url(f), caption: 'Attached by you', sub: ago(m.at) })), n)">
								<img :src="url(img)" alt="Attached image" class="h-24 rounded-3 border border-outline-gray-1 object-cover" loading="lazy" />
							</button>
						</div>
						<div v-if="m.updated" class="mt-2 text-xs text-ink-gray-5">Updated the question: {{ m.updated.join(", ") }}</div>
					</li>
				</ol>
				<div v-if="open && thread.at(-1)?.by === 'user' && live && idle" class="flex items-center gap-2 text-sm text-ink-gray-5" role="status">
					<span class="lucide-coffee size-3.5 flex-none" aria-hidden="true" />
					<span class="flex-1">Not delivered yet: the roaster stopped before reading this. The board wakes it within a minute or two.</span>
					<Button label="Nudge" icon-left="lucide-hand" size="sm" variant="subtle" :loading="nudging" @click="nudge" />
				</div>
				<div v-else-if="open && thread.at(-1)?.by === 'user' && live" class="flex items-center gap-2 text-sm text-ink-gray-5" role="status">
					<LoadingIndicator class="size-3.5" /> {{ compacting ? `${compactLine} Back in a minute or two.` : replying }}
				</div>
				<div v-if="!open" class="rounded-4 bg-surface-blue-1 px-3 py-2 text-sm text-ink-gray-9">
					<span class="font-medium">You answered:</span> <span class="whitespace-pre-wrap">{{ question.a }}</span>
				</div>
			</div>

			<SessionGone v-if="open && !live" class="mx-5" :fid="fid" @changed="emit('changed')" />
			<form v-if="open" class="panel-content flex-none px-5 pb-4 pt-2" @submit.prevent="send" @dragover.prevent @drop.prevent="addFiles($event.dataTransfer.files)">
				<div class="flex flex-col rounded-6 border bg-surface-base shadow-sm transition-colors focus-within:border-outline-gray-4">
					<div v-if="images.length" class="flex flex-wrap gap-2 px-3 pt-3">
						<div v-for="(img, i) in images" :key="i" class="relative">
							<button type="button" class="rounded-3 focus-visible:ring-2 focus-visible:ring-outline-gray-3" aria-label="View image" @click="view(images.map((src) => ({ src, caption: 'Not sent yet' })), i)">
								<img :src="img" alt="Attachment" class="size-14 rounded-3 border border-outline-gray-2 object-cover" />
							</button>
							<Button class="absolute -right-2 -top-2" size="sm" variant="outline" icon="lucide-x" label="Remove image" @click="images.splice(i, 1)" />
						</div>
					</div>
					<Textarea
						v-model="text"
						variant="ghost"
						:rows="2"
						placeholder="Discuss this question"
						aria-label="Message about this question"
						@keydown.enter.exact.prevent="send"
						@paste="paste"
					/>
					<div class="flex items-center gap-2 px-2 pb-2">
						<input ref="picker" type="file" accept="image/png,image/jpeg,image/gif,image/webp" multiple class="hidden" @change="pick" />
						<Button icon="lucide-paperclip" variant="ghost" label="Attach images" tooltip="Attach images, or paste or drop them" @click="picker.click()" />
						<span class="text-xs text-ink-gray-4 max-sm:hidden">Enter to send, Shift+Enter for a new line. Answer on the board.</span>
						<Button class="ml-auto" type="submit" variant="solid" icon="lucide-arrow-up" label="Send" :loading="sending" :disabled="!text.trim() && !images.length" />
					</div>
				</div>
			</form>
			<Lightbox v-model:index="viewIndex" :items="viewItems" />
		</aside>
	</div>
</template>

<script setup>
import { useNudge } from "../nudge.js";
import RoasteryMark from "./RoasteryMark.vue";
import { compactingLine } from "../data.js";
const compactLine = compactingLine();
// one per thread, so it doesn't flip on every poll
const replying = ["Roasting a reply…", "Grinding out an answer…", "Pulling a fresh shot of reply…", "Letting the reply bloom…"][Math.floor(Math.random() * 4)];
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { Button, LoadingIndicator, Textarea, toast } from "frappe-ui";

import Lightbox from "./Lightbox.vue";
import SessionGone from "./SessionGone.vue";
import { useAttachments } from "../attachments.js";
import { ago, md, post } from "../data.js";

const props = defineProps({
	question: { type: Object, required: true }, // an interview entry from board.json
	fid: { type: String, required: true },
	live: { type: Boolean, default: true },
	idle: { type: Boolean, default: false }, // the session is up but nothing waits on the board: Nudge wakes it
	compacting: { type: Boolean, default: false }, // the session is compacting its context, quiet for a minute or two
});
const emit = defineEmits(["close", "changed"]);
const { nudging, nudge } = useNudge(() => props.fid, () => emit("changed"));
const LETTERS = "ABCDEFGHIJ";
const panel = ref(null);
const scroller = ref(null);
const text = ref("");
const sending = ref(false);
const picker = ref(null);
const { images, addFiles, pick, paste } = useAttachments();
const url = (file) => `/f/${props.fid}/${file}`;
const viewItems = ref([]);
const viewIndex = ref(null);
function view(items, i) {
	viewItems.value = items;
	viewIndex.value = i;
}
const thread = computed(() => props.question.thread || []);
const open = computed(() => props.question.a === undefined);

const toBottom = () => nextTick(() => scroller.value && (scroller.value.scrollTop = scroller.value.scrollHeight));
watch(() => thread.value.length, toBottom);
onMounted(() => {
	toBottom();
	nextTick(() => (panel.value?.querySelector("textarea") || panel.value)?.focus({ preventScroll: true }));
});

async function send() {
	if ((!text.value.trim() && !images.value.length) || sending.value) return;
	sending.value = true;
	try {
		await post(props.fid, "discuss", { qid: props.question.qid, text: text.value, images: images.value });
		text.value = "";
		images.value = [];
		emit("changed");
	} catch (e) {
		toast.error(e.message);
	} finally {
		sending.value = false;
	}
}
</script>
