<template>
	<div>
		<div class="panel-backdrop fixed inset-0 z-40 bg-surface-alpha-gray-4" aria-hidden="true" @click="emit('close')" />
		<aside
			ref="panel"
			role="dialog"
			aria-modal="true"
			:aria-label="prLabel(pr)"
			tabindex="-1"
			class="panel-sheet fixed inset-y-0 right-0 z-50 flex w-full flex-col border-s border-outline-gray-2 bg-surface-elevation-1 shadow-2xl outline-none transition-[width] duration-200"
			:class="wide ? 'sm:w-[min(1000px,90vw)]' : 'sm:w-[520px]'"
			@keydown.esc="emit('close')"
		>
			<header class="panel-content flex flex-none flex-wrap items-start gap-x-3 gap-y-2 px-5 pb-4 pt-4">
				<div class="min-w-0 flex-1">
					<h2 class="text-lg font-semibold leading-snug text-ink-gray-9">{{ prLabel(pr) }}</h2>
				</div>
				<slot name="actions" />
				<Button v-if="pr.branch && (pr.state !== 'planned' || pr.number)" label="Preview this PR" icon-left="lucide-monitor-play" :href="`/preview/${fid}/${pr.key}`" variant="subtle" />
				<Button v-if="pr.url" label="GitHub" icon-right="lucide-arrow-up-right" :href="pr.url" variant="subtle" />
				<Button
					class="max-sm:hidden"
					:icon="wide ? 'lucide-minimize-2' : 'lucide-maximize-2'"
					variant="ghost"
					:label="wide ? 'Collapse' : 'Expand'"
					:tooltip="wide ? 'Collapse' : 'Expand'"
					@click="wide = !wide"
				/>
				<Button icon="lucide-x" variant="ghost" label="Close" @click="emit('close')" />
				<!-- under the title and buttons, full width: a long title no longer squeezes the status lines -->
				<div v-if="!bare" class="min-w-0 basis-full">
					<div class="flex flex-wrap items-center gap-2 text-sm text-ink-gray-5">
						<Badge v-if="!master" :label="PR_STATE[pr.state]?.label || pr.state" :theme="PR_STATE[pr.state]?.theme" />
						<span v-else>{{ subtitle || "The orchestrator session: it answers, decides and passes work to the PRs" }}</span>
						<span v-if="pr.branch" class="truncate font-mono text-xs">{{ pr.branch }} → {{ pr.base || "base" }}</span>
					</div>
					<!-- one quiet list: why it needs the user, the loop, the review. The badge above carries the colour -->
					<div v-if="(pr.state === 'needs-you' && pr.needs) || loopLine || pr.review" class="mt-3 flex flex-col gap-2">
					<p v-if="pr.state === 'needs-you' && pr.needs" class="flex items-start gap-2 text-sm text-ink-gray-8" role="alert">
						<span class="lucide-hand mt-0.5 size-3.5 flex-none text-ink-amber-7" aria-hidden="true" />
						<span class="min-w-0 break-words">{{ pr.needs }}</span>
					</p>
					<!-- the loop and the review at a glance: when it last ran, when it runs next, what the reviewer said -->
					<p v-if="loopLine" class="flex items-start gap-2 text-sm" :class="pr.loop.stalled ? 'text-ink-amber-7' : 'text-ink-gray-6'">
						<span class="mt-0.5 size-3.5 flex-none" :class="pr.loop.stalled ? 'lucide-triangle-alert' : 'lucide-refresh-cw'" aria-hidden="true" />
						<span class="line-clamp-2 min-w-0 break-words" :title="pr.loop.note">{{ loopLine }}</span>
					</p>
					<p v-if="pr.review" class="flex items-start gap-2 text-sm text-ink-gray-6">
						<span class="lucide-shield-check mt-0.5 size-3.5 flex-none" aria-hidden="true" />
						<span class="min-w-0 break-words">
							<template v-if="!pr.review.by">No reviewer, CI only</template>
							<template v-else-if="!pr.review.url && !pr.review.text">{{ pr.review.by }} reviews this pull request</template>
							<template v-else>
								{{ pr.review.by }}:
								<a v-if="pr.review.url" :href="pr.review.url" target="_blank" rel="noreferrer noopener" class="text-ink-gray-8 underline">{{ pr.review.text || "open the review" }}</a>
								<template v-else>{{ pr.review.text }}</template>
							</template>
							<span v-if="pr.review.at" class="text-ink-gray-5"> · {{ ago(pr.review.at) }}</span>
							<span v-if="pr.review.from" class="text-ink-gray-5"> · {{ pr.review.from }}</span>
						</span>
					</p>
					</div>
				</div>
			</header>
			<PrFiles v-if="pr.files" :files="pr.files" class="panel-content flex-none px-5 pb-1" />

			<Tabs v-if="!master" v-model="tab" class="panel-content flex-none px-5">
				<TabList>
					<TabTrigger value="activity" label="Activity" icon-left="lucide-activity" />
					<TabTrigger value="chat" label="Chat" icon-left="lucide-message-square" />
				</TabList>
			</Tabs>

			<div ref="scroller" class="panel-content min-h-0 flex-1 overflow-y-auto px-5 py-4" @scroll.passive="onScroll" @load.capture="follow">
				<template v-if="tab === 'activity'">
					<div v-if="live && !loopLine" class="mb-4 flex items-center gap-2 rounded-4 bg-surface-blue-1 px-3 py-2 text-sm text-ink-blue-8">
						<span class="factory-pulse size-2 flex-none rounded-full bg-surface-blue-6" aria-hidden="true" />
						<span>{{ liveText }}</span>
					</div>

					<h3 class="mb-3 text-sm font-medium text-ink-gray-5">PR loop</h3>
					<ol v-if="steps.length || live" class="flex flex-col">
						<li v-for="(s, i) in steps" :key="s.key" class="relative flex gap-3 pb-5">
							<span v-if="i < steps.length - 1 || live" class="absolute bottom-0 left-3 top-7 w-px -translate-x-1/2 bg-surface-gray-3" aria-hidden="true" />
							<span :class="[TONE_CLASS[s.tone], 'grid size-6 flex-none place-items-center rounded-full']">
								<span :class="[s.icon, 'size-3.5']" aria-hidden="true" />
							</span>
							<div class="min-w-0 flex-1 pt-0.5">
								<div class="flex items-baseline gap-2">
									<span class="text-base font-medium text-ink-gray-8">{{ s.label }}</span>
									<span v-if="s.n > 1" class="text-sm text-ink-gray-5">{{ s.n }} checks</span>
									<span class="ml-auto flex-none text-xs text-ink-gray-5" :title="s.at">{{ ago(s.at) }}</span>
								</div>
								<p v-if="s.note" class="mt-0.5 break-words text-sm text-ink-gray-6">{{ s.note }}</p>
							</div>
						</li>
						<li v-if="live" class="flex gap-3">
							<span class="grid size-6 flex-none place-items-center rounded-full border border-dashed border-outline-gray-3">
								<span class="factory-pulse size-2 rounded-full bg-surface-blue-6" aria-hidden="true" />
							</span>
							<span class="pt-0.5 text-base text-ink-gray-5">{{ pr.state === "looping" ? "Next pass" : "Opening the PR" }}</span>
						</li>
					</ol>
					<p v-else class="text-sm text-ink-gray-5">Starts when you mark the feature ready.</p>

					<template v-if="cards.length">
						<h3 class="mb-2 mt-6 text-sm font-medium text-ink-gray-5">Cards in this PR</h3>
						<ul class="flex flex-col gap-1">
							<li v-for="c in cards" :key="c.id">
								<button type="button" class="flex w-full items-center gap-2 rounded-3 px-2 py-1.5 text-left text-base text-ink-gray-8 hover:bg-surface-gray-2" @click="emit('open-card', c.id)">
									<span :class="[COLUMN_ICONS[c.column], 'size-4 flex-none text-ink-gray-5']" aria-hidden="true" />
									<span class="truncate">{{ c.title }}</span>
									<span class="ml-auto flex-none text-sm text-ink-gray-5">{{ c.column }}</span>
								</button>
							</li>
						</ul>
					</template>
				</template>

				<template v-else>
					<slot name="top" />
					<div v-if="!bare && hiddenCount" class="mb-5 flex justify-center">
						<Button :label="`Show earlier messages (${hiddenCount})`" icon-left="lucide-chevrons-up" size="sm" variant="subtle" :loading="loadingEarlier" @click="showEarlier" />
					</div>
					<ol v-if="!bare && pr.chat?.length" class="flex flex-col gap-5" aria-label="Chat about this PR">
						<template v-for="m in shownChat" :key="m.cid">
							<!-- yours: a bubble on the right; the roastery's: plain text on the left, so long replies read like a doc -->
							<li v-if="m.stop" class="flex items-center justify-center gap-2 text-sm text-ink-gray-5">
								<span class="lucide-square size-3" aria-hidden="true" />
								<span>You stopped it · {{ ago(m.at) }}</span>
							</li>
							<!-- a queued message shows last, dimmed, below the work on the one before it -->
							<li v-else-if="m.by === 'user'" class="flex flex-col items-end gap-1" :class="working && m.open && !m.dispatched && 'order-last opacity-60'">
								<div class="flex max-w-[min(85%,42rem)] flex-col gap-2 rounded-6 rounded-br-2 bg-surface-gray-3 px-3.5 py-2 text-ink-gray-9">
									<div v-if="m.text" class="prose prose-v3 max-w-none break-words text-base [&>:first-child]:mt-0 [&>:last-child]:mb-0" v-html="md(m.text)" />
									<div v-if="m.images?.length" class="flex flex-wrap gap-2">
										<button v-for="(img, i) in m.images" :key="img" type="button" class="rounded-3 focus-visible:ring-2 focus-visible:ring-outline-gray-3" @click="view(m, i)">
											<img :src="url(img)" alt="Attached image" class="h-24 rounded-3 border border-outline-gray-1 object-cover" loading="lazy" />
										</button>
									</div>
								</div>
								<span class="flex items-center gap-1.5 text-xs text-ink-gray-4" :title="m.at">
									<Badge v-if="m.via" label="From the orchestrator" size="sm" />
									<Badge v-if="m.mode === 'discuss'" label="Discuss only" size="sm" />
									{{ working && m.open && !m.dispatched ? "Queued · " : "" }}{{ ago(m.at) }}
								</span>
							</li>
							<li v-else class="flex gap-3">
								<span class="grid size-6 flex-none place-items-center rounded-full bg-surface-gray-2 text-ink-gray-6" aria-hidden="true"><span class="lucide-bot size-3.5" /></span>
								<div class="min-w-0 flex-1">
									<div class="flex items-baseline gap-2 text-sm">
										<span class="font-medium text-ink-gray-8">Roastery</span>
										<span class="text-xs text-ink-gray-4" :title="m.at">{{ ago(m.at) }}</span>
									</div>
									<div v-if="m.text" class="prose prose-v3 mt-1 max-w-none break-words text-base text-ink-gray-8 [&>:first-child]:mt-0 [&>:last-child]:mb-0" v-html="md(m.text)" />
									<ChatSteps v-if="m.steps?.length" class="mt-2" :steps="m.steps" @tick="(n, done) => tick(m, n, done)" @stuck="stuck" />
									<Button v-if="m.to" class="mt-2" label="Open that chat" icon-right="lucide-arrow-right" variant="subtle" size="sm" @click="emit('open-pr', m.to)" />
									<div v-if="m.options?.length && m === pr.chat.at(-1)" class="mt-3 flex flex-wrap gap-2">
										<Button v-for="o in m.options" :key="o" :label="o" variant="subtle" :loading="sending" @click="send(o)" />
									</div>
									<div v-if="runs(m).length" class="mt-2 flex flex-wrap gap-2">
										<template v-for="{ n, push: own } in runs(m)" :key="n">
											<Button
												v-if="own"
												label="Push"
												icon-left="lucide-upload"
												size="sm"
												variant="solid"
												:loading="pushing"
												title="Runs the checks CI runs, then pushes this pull request's branch"
												@click="push(m, n)"
											/>
											<Button
												v-else
												:label="m.ran?.includes(n) ? (runs(m).length > 1 ? `Command ${n + 1} was run` : 'Was run') : `${runs(m).length > 1 ? `Run command ${n + 1}` : 'Run'} in ${runUrl ? 'VM terminal' : 'terminal'}`"
												:icon-left="m.ran?.includes(n) ? 'lucide-check' : 'lucide-square-terminal'"
												:disabled="m.ran?.includes(n)"
												size="sm"
												variant="subtle"
												title="Opens a terminal with this command typed; Enter runs it"
												@click="run(m, n)"
											/>
										</template>
									</div>
								</div>
							</li>
						</template>
						<!-- what the session has done since the user's latest message, oldest first; the spinner below is the current step -->
						<li v-if="working && done.length" class="flex gap-3">
							<span class="w-6 flex-none" aria-hidden="true" />
							<ol class="flex min-w-0 flex-1 flex-col gap-1.5 text-sm text-ink-gray-5" aria-label="Steps so far">
								<li v-for="(s, i) in done" :key="i" class="flex items-start gap-2">
									<span class="lucide-check mt-0.5 size-3.5 flex-none text-ink-gray-4" aria-hidden="true" />
									<span class="min-w-0 flex-1 break-words">{{ s.text }}<span v-if="s.n > 1" class="text-ink-gray-4"> ×{{ s.n }}</span></span>
									<span class="flex-none text-xs tabular-nums text-ink-gray-4">{{ s.took }}</span>
								</li>
							</ol>
						</li>
						<!-- an open message: the roastery's reply is coming -->
						<li v-if="pending || working" class="flex items-center gap-3" role="status">
							<span class="grid size-6 flex-none place-items-center rounded-full bg-surface-gray-2" aria-hidden="true"><LoadingIndicator class="size-3.5" /></span>
							<span class="min-w-0 flex-1 text-base text-ink-gray-5">{{ status }}</span>
							<Button v-if="sess.stopped" label="Resume session" size="sm" variant="solid" :loading="reviving" @click="revive" />
							<Button v-else-if="working" label="Stop" icon-left="lucide-square" size="sm" variant="subtle" :loading="stopping" @click="stop" />
							<Button v-else-if="sess.idle" label="Nudge" icon-left="lucide-hand" size="sm" variant="subtle" :loading="nudging" @click="nudge" />
						</li>
					</ol>
					<div v-else-if="!bare" class="flex flex-col items-start gap-3 pt-2">
						<p class="text-base text-ink-gray-6">{{ master ? "Ask or decide anything about this feature. The orchestrator answers, or passes the work to the right PR." : "Ask about this PR, or tell the roastery what to change on it. It replies here." }}</p>
						<div v-if="!master" class="flex flex-wrap gap-2">
							<Button v-for="q in SUGGESTIONS" :key="q" :label="q" size="sm" variant="outline" @click="suggest(q)" />
						</div>
					</div>
				</template>
			</div>

			<SessionGone v-if="tab === 'chat' && gone && !bare" class="mx-5" :fid="fid" :body="pr.session ? { [kind]: pr.key } : {}" @changed="emit('changed')" />
			<form
				v-if="tab === 'chat' && !bare"
				class="panel-content relative flex-none px-5 pb-4 pt-2"
				@submit.prevent="send"
				@dragover.prevent="dragging = true"
				@dragleave.self="dragging = false"
				@drop.prevent="drop"
			>
				<!-- scrolled up past a screen's worth: a way back to the latest message -->
				<Transition enter-from-class="opacity-0 translate-y-1" leave-to-class="opacity-0 translate-y-1">
					<button
						v-if="away"
						type="button"
						class="absolute -top-11 left-1/2 grid size-8 -translate-x-1/2 place-items-center rounded-full border border-outline-gray-2 bg-surface-elevation-2 text-ink-gray-7 shadow-md transition duration-150 hover:bg-surface-gray-2 focus-visible:ring-2 focus-visible:ring-outline-gray-3"
						aria-label="Scroll to the latest message"
						title="Scroll to the latest message"
						@click="toBottom(true)"
					>
						<span class="lucide-arrow-down size-4" aria-hidden="true" />
					</button>
				</Transition>
				<div
					class="composer flex flex-col rounded-6 border bg-surface-base shadow-sm transition-colors focus-within:border-outline-gray-4"
					:class="dragging ? 'border-outline-gray-4 bg-surface-gray-1' : 'border-outline-gray-2'"
				>
					<div v-if="images.length" class="flex flex-wrap gap-2 px-3 pt-3">
						<div v-for="(img, i) in images" :key="i" class="relative">
							<button type="button" class="rounded-3 focus-visible:ring-2 focus-visible:ring-outline-gray-3" aria-label="View image" @click="viewDraft(i)">
								<img :src="img" alt="Attachment" class="size-14 rounded-3 border border-outline-gray-2 object-cover" />
							</button>
							<Button class="absolute -right-2 -top-2" size="sm" variant="outline" icon="lucide-x" label="Remove image" @click="images.splice(i, 1)" />
						</div>
					</div>
					<Textarea
						ref="input"
						v-model="text"
						variant="ghost"
						:rows="1"
						:placeholder="working ? 'Queue a message: it goes next' : pending ? 'Add to your message…' : master ? 'Message the orchestrator' : 'Message the roastery about this PR'"
						aria-label="Message about this PR"
						@keydown.enter="onEnter"
						@paste="paste"
					/>
					<div class="flex items-center gap-2 px-2 pb-2">
						<input ref="picker" type="file" accept="image/png,image/jpeg,image/gif,image/webp" multiple class="hidden" @change="pick" />
						<Button icon="lucide-paperclip" variant="ghost" label="Attach images" tooltip="Attach images, or paste or drop them" @click="picker.click()" />
						<span class="ml-auto text-xs text-ink-gray-4 max-sm:hidden">Enter to send, Shift+Enter for a new line</span>
						<Switch v-model="discuss" class="max-sm:ml-auto" size="sm" label="Discuss only" title="The roastery answers and proposes. It changes nothing until you say so." />
						<Button type="submit" variant="solid" icon="lucide-arrow-up" label="Send" :loading="sending" :disabled="!text.trim() && !images.length" />
					</div>
				</div>
			</form>
		</aside>

		<Lightbox v-model:index="viewIndex" :items="viewItems" />
	</div>
</template>

<script setup>
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { useLocalStorage, useMutationObserver } from "@vueuse/core";
import { Badge, Button, LoadingIndicator, Switch, TabList, TabTrigger, Tabs, Textarea, toast } from "frappe-ui";

import ChatSteps from "./ChatSteps.vue";
import Lightbox from "./Lightbox.vue";
import PrFiles from "./PrFiles.vue";
import SessionGone from "./SessionGone.vue";
import { useChatHistory } from "../chat.js";
import { useNudge } from "../nudge.js";
import { useAttachments } from "../attachments.js";
import { COLUMN_ICONS, PR_STATE, TONE_CLASS, ago, compactingLine, elapsed, md, now, post, prLabel, prLive, prSteps, toDate } from "../data.js";

const props = defineProps({
	pr: { type: Object, required: true },
	allCards: { type: Array, required: true },
	fid: { type: String, required: true },
	runUrl: { type: String, default: "" },
	step: { type: Object, default: null }, // the session's current tool call, from session_step in board.py
	idle: { type: Boolean, default: false }, // the session is up but nothing waits on the board: Nudge wakes it
	compacting: { type: Boolean, default: false }, // the session is compacting its context, quiet for a minute or two
	boardLive: { type: Boolean, default: true }, // the board's session is running
	permit: { type: Boolean, default: false }, // the session waits on a permission prompt, answered at the top of the board
	turn: { type: Boolean, default: false }, // the session replied here and is still in that turn (mid_turn in board.py)
	master: { type: Boolean, default: false }, // `pr` is a master: a chat with its own session and no PR, so no Activity tab
	kind: { type: String, default: "" }, // the routes' prefix when it is neither a PR's chat nor the board's: "video"
	subtitle: { type: String, default: "" },
	bare: { type: Boolean, default: false }, // only the panel and its `top` slot: what is in it brings its own chats
});
const emit = defineEmits(["close", "open-card", "open-pr", "changed"]);
// the session that answers this chat: the PR's own when it has one (pr.session, from session_state in board.py), else the board's
const sess = computed(() => props.pr.session || { step: props.step, turn: props.turn, idle: props.idle, compacting: props.compacting, permit: props.permit });
// the reader of this chat is not running: its own session when it has one, else the board's
const gone = computed(() => (props.pr.session ? props.pr.session.live === false : !props.boardLive));
const kind = props.kind || (props.master ? "master" : "pr"); // the routes are pr-chat and master-chat, pr-stop and master-stop
const { nudging, nudge } = useNudge(() => props.fid, () => emit("changed"), () => (props.pr.session ? { [kind]: props.pr.key } : {}));

const panel = ref(null);
const steps = computed(() => prSteps(props.pr));
const live = computed(() => prLive(props.pr));
const cards = computed(() => props.allCards.filter((c) => props.pr.cards?.includes(c.id)));
const liveText = computed(() => {
	const last = steps.value.at(-1);
	if (props.pr.state !== "looping") return "The roastery is opening this PR";
	const rounds = steps.value.filter((s) => s.pass === "fixed-and-pushed").length;
	return `Loop running${rounds ? `, ${rounds} round${rounds === 1 ? "" : "s"} of fixes so far` : ""}. Last pass ${ago(last?.at)}; CI and the review bot re-run on each push.`;
});

// pr.loop is board.py's loop_status: the last pass, and whether the loop has gone quiet. It runs every 5 minutes.
const loopLine = computed(() => {
	const l = props.pr.loop;
	if (!l) return "";
	if (l.stalled) return `The PR loop has not run for ${elapsed(l.at)}`;
	const left = Math.ceil((toDate(l.at).getTime() + 5 * 60000 - now.value) / 60000);
	const next = left > 0 ? `next in about ${left}m` : "next pass is due";
	if (!l.pass) return `No pass yet · ${next}`;
	// what a needs-you pass found is in the amber line above already
	const found = l.pass === "needs-you" ? "" : `: ${l.note || steps.value.findLast((s) => s.pass)?.label}`;
	return `Last pass ${ago(l.at)}${found} · ${next}`;
});

// Activity or Chat, and wide or not, as the user last left them
const tab = props.master ? ref("chat") : useLocalStorage("factory-pr-tab", "activity");
const wide = useLocalStorage("factory-pr-wide", false);
const scroller = ref(null);
// more than about a screen above the bottom shows the scroll-down button
const away = ref(false);
// at the bottom (within a line or two): only then do new messages pull the chat down
const atBottom = ref(true);
// Each `! command` in a factory reply (something the session can't run itself) gets a button under the reply: a
// terminal opens with the command typed (board.py run), and the result comes back to this chat. A command is a
// fenced block that starts with "! ", or a line outside a fence that does: the same count as board.py bang_commands.
// A reply that says "run … in the terminal" with no "! " at all: every fenced block and every line that is one `code` span counts.
const bangs = (text) => {
	const strict = [...text.matchAll(/```[^\n]*\n([\s\S]*?)```|^(! [^\n]+)$/gm)].map(([, block, line]) => (block ?? line).trim()).filter((c) => c.startsWith("! "));
	if (strict.length || !/\b(run|paste|type)\b[^.\n]*\bterminal\b/i.test(text)) return strict;
	return [...text.matchAll(/```[^\n]*\n([\s\S]*?)```|^\s*`([^`\n]+)`\s*$/gm)].map(([, block, line]) => (block ?? line).trim());
};
const runs = (m) =>
	props.master ? [] : bangs(m.text || "")
		// this pull request's own push runs on the hub at a press (board.py push_command); the rest need a terminal
		.map((c, n) => ({ n, push: c.match(/^! cd \S+ && python3 \S*board\.py push --board \S+ --key (\S+)( --force)?$/)?.[1] === props.pr.key }));
const pushing = ref(false);
async function push(m, n) {
	pushing.value = true;
	try {
		await post(props.fid, "push", { key: props.pr.key, cid: m.cid, n });
		toast.success("Pushed");
	} catch (e) {
		toast.error(e.message);
	} finally {
		pushing.value = false;
		emit("changed");
	}
}
// The hub opens the terminal on its own machine. With a run link set (ROASTERY_TERMINAL_URL), a helper app on the
// user's laptop does it, for a hub on another machine.
async function run(m, n) {
	const q = { key: props.pr.key, cid: m.cid, n };
	if (props.runUrl) return (window.location.href = `${props.runUrl}?${new URLSearchParams({ fid: props.fid, ...q })}`);
	try {
		const { attach, running } = await post(props.fid, "run", q);
		if (running) {
			m.ran = [...(m.ran || []), n];  // at once; the next poll brings the same from the board
			return toast.success("Running on the board's machine. The result comes back to this chat.");
		}
		if (!attach) return toast.success("A terminal opened with the command typed");
		navigator.clipboard?.writeText(attach).catch(() => {});
		toast.success(`The command waits in tmux. To see it, run: ${attach}`);
	} catch (e) {
		toast.error(e.message);
	}
}
// a long chat arrives as its latest messages only: hundreds of them made opening and polling slow on a phone
const { all: shownChat, hidden: hiddenCount, loading: loadingEarlier, earlier, put } = useChatHistory(
	() => props.pr.chat,
	() => props.pr.chat_total,
	async (before) => {
		const res = await fetch(`/api/f/${props.fid}/pr-chat?${new URLSearchParams({ key: props.pr.key, before, limit: 100 })}`, { cache: "no-store" });
		if (!res.ok) throw new Error("Couldn't load earlier messages.");
		return (await res.json()).messages;
	},
	() => `${props.fid}/${props.pr.key}`,
);
// older messages go on top; keep what the user was reading where it was
async function showEarlier() {
	const el = scroller.value;
	const before = el.scrollHeight - el.scrollTop;
	try {
		await earlier();
	} catch (e) {
		toast.error(e.message);
	}
	nextTick(() => (el.scrollTop = el.scrollHeight - before));
}
// a tick on a checklist is saved at once; the roastery hears of it when all are done or with the next message
async function tick(m, n, done) {
	try {
		put((await post(props.fid, "pr-step", { key: props.pr.key, cid: m.cid, n, done })).message);
	} catch (e) {
		toast.error(e.message);
	}
	emit("changed");
}
// the chat reads bottom up: open it at the latest message, and follow new ones
// a bare panel is a page, not a chat: it opens at its top and stays where the user scrolled
const toBottom = (smooth) => !props.bare && scroller.value?.scrollTo({ top: scroller.value.scrollHeight, behavior: smooth ? "smooth" : "auto" });
// a string, not an array: the board polls a fresh pr object, and a fresh array would count as a change every poll
watch(
	() => `${tab.value}|${props.pr.key}`,
	() => tab.value === "chat" && nextTick(() => toBottom()),
	{ immediate: true },
);
// anything new at the bottom (a message, a step, the status line, an image loading) pulls the chat down while the user
// is reading the bottom; scrolled up, it stays put
const follow = () => tab.value === "chat" && atBottom.value && toBottom();
useMutationObserver(scroller, follow, { childList: true, subtree: true, characterData: true });
const onScroll = () => {
	const el = scroller.value;
	const gap = el.scrollHeight - el.scrollTop - el.clientHeight;
	atBottom.value = gap < 80;
	away.value = tab.value === "chat" && gap > el.clientHeight * 0.75;
};
watch(tab, () => {
	away.value = false;
	atBottom.value = true;
});

// The PR's chat: the board's watcher hands each message to the roastery session, which replies with `board.py pr --say`
// an unsent message stays per board and PR, so leaving the chat never loses it
const drafts = useLocalStorage("factory-pr-drafts", {});
const draftKey = computed(() => `${props.fid}/${props.master ? "master-" : ""}${props.pr.key}`);
const text = computed({
	get: () => drafts.value[draftKey.value] ?? "",
	set: (value) => {
		if (value) drafts.value[draftKey.value] = value;
		else delete drafts.value[draftKey.value];
	},
});
const sending = ref(false);
const picker = ref(null);
const input = ref(null);
const dragging = ref(false);
const { images, addFiles, pick, paste } = useAttachments();
const SUGGESTIONS = ["What's left on this PR?", "Why is CI failing?", "Rebase it on the base branch", "Tighten the description"];
function suggest(q) {
	text.value = q;
	nextTick(() => input.value?.focus());
}
// "Stuck here" on a checklist step: the next message (and its screenshot) names the step
const stuck = (n) => suggest(`Step ${n}: ${text.value.replace(/^Step \d+: /, "")}`);
// "Discuss only", remembered per PR: the roastery answers and proposes, and changes nothing
const discussing = useLocalStorage("factory-pr-discuss", {});
const discuss = computed({
	get: () => !!discussing.value[draftKey.value],
	set: (on) => {
		if (on) discussing.value[draftKey.value] = true;
		else delete discussing.value[draftKey.value];
	},
});
function drop(e) {
	dragging.value = false;
	addFiles(e.dataTransfer?.files || []);
}
// chat keys: Enter sends, Shift+Enter breaks the line, and Enter while an IME is composing stays the IME's
function onEnter(e) {
	if (e.shiftKey || e.isComposing) return;
	e.preventDefault();
	send();
}
const pending = computed(() => props.pr.chat?.findLast((m) => m.open));
// the session takes open messages one at a time: one it has picked up means it's working, the rest wait behind it
// a quick "I'm on it" reply closes the message while the work goes on: `turn` keeps the status line up until it ends
const working = computed(() => !!sess.value.turn || props.pr.chat?.some((m) => m.open && m.dispatched));
const queued = computed(() => props.pr.chat?.filter((m) => m.open && !m.dispatched).length || 0);
// finished steps (all but the current one), repeats folded into ×n, each with how long it took
const done = computed(() => {
	const all = sess.value.step?.steps || [];
	const out = [];
	all.slice(0, -1).forEach((s, i) => {
		const secs = Math.max(0, Math.round((new Date(all[i + 1].at) - new Date(s.at)) / 1000));
		const last = out.at(-1);
		if (last?.text === s.text) {
			last.n++;
			last.secs += secs;
		} else out.push({ text: s.text, n: 1, secs });
	});
	return out.map((s) => ({ ...s, took: s.secs < 60 ? `${s.secs}s` : `${Math.floor(s.secs / 60)}m ${s.secs % 60}s` }));
});
// one per panel, so it doesn't flip on every poll
const roasting = ["Beans in the drum…", "Roasting it…", "Medium roast in progress…", "Listening for first crack…"][Math.floor(Math.random() * 4)];
const compactLine = compactingLine();
const status = computed(() =>
	sess.value.stopped
		? "The session of this chat has stopped."
		: working.value && sess.value.permit
		? "On hold: the roastery needs your OK to run a command. Answer it at the top of the board."
		: working.value && sess.value.compacting
		? `${compactLine} Back in a minute or two.`
		: working.value
		? `${sess.value.step?.text ? `${sess.value.step.text} · ${elapsed(sess.value.step.at)}.` : roasting}${queued.value ? ` Your next order${queued.value > 1 ? "s are" : " is"} up after this batch.` : ""}`
		: sess.value.idle
			? "Not delivered yet: the roaster stopped before reading this. The board wakes it within a minute or two."
			: "Order's in. Waiting for the roaster to pick it up…",
);
// Resume: the session of this chat died mid-message
const reviving = ref(false);
const act = (busy, action, body, done) => async () => {
	busy.value = true;
	try {
		await post(props.fid, action, body());
		done && toast.success(done);
		emit("changed");
	} catch (e) {
		toast.error(e.message);
	}
	busy.value = false;
};
const revive = act(reviving, "revive", () => ({ [kind]: props.pr.key }));
const stopping = ref(false);
async function stop() {
	stopping.value = true;
	try {
		await post(props.fid, `${kind}-stop`, { key: props.pr.key });
		emit("changed");
	} catch (e) {
		toast.error(e.message);
	} finally {
		stopping.value = false;
	}
}
const url = (file) => `/f/${props.fid}/${file}`;
// `choice`: a reply button of the roastery's last message. It is a decision, so it never goes as discuss-only
async function send(choice) {
	const picked = typeof choice === "string";
	if ((!picked && !text.value.trim() && !images.value.length) || sending.value) return;
	sending.value = true;
	atBottom.value = true; // what you send shows, wherever you were in the chat
	toBottom(true);
	try {
		await post(props.fid, `${kind}-chat`, picked ? { key: props.pr.key, text: choice } : { key: props.pr.key, text: text.value, images: images.value, mode: discuss.value ? "discuss" : undefined });
		if (!picked) {
			text.value = "";
			images.value = [];
		}
		emit("changed");
	} catch (e) {
		toast.error(e.message);
	} finally {
		sending.value = false;
	}
}

const viewItems = ref([]);
const viewIndex = ref(null);
function viewDraft(i) {
	viewItems.value = images.value.map((src) => ({ src, caption: "Not sent yet" }));
	viewIndex.value = i;
}
function view(m, i) {
	viewItems.value = m.images.map((f) => ({ src: url(f), caption: m.by === "user" ? "Attached by you" : "Attached by the roastery", sub: ago(m.at) }));
	viewIndex.value = i;
}

onMounted(() => panel.value?.focus({ preventScroll: true }));
watch(() => props.pr.key, () => nextTick(() => panel.value?.focus({ preventScroll: true })));
</script>

<style scoped>
/* the composer grows with what you type, up to a third of the screen */
.composer :deep(textarea) {
	field-sizing: content;
	min-height: 2.75rem;
	max-height: 33vh;
	resize: none;
}
/* the ghost variant leaves the placeholder at the browser's dark default */
.composer :deep(textarea::placeholder) {
	@apply text-ink-gray-4;
}
</style>
