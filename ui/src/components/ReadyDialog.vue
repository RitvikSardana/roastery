<template>
	<Dialog v-model:open="open" :title="`${verb} ${todo.length === 1 ? 'PR' : 'PRs'}?`" :actions="actions">
		<div class="flex flex-col gap-4">
			<p class="text-base text-ink-gray-7">
				The roastery session commits, pushes and {{ verb === "Update" ? "updates" : "opens" }} {{ todo.length === 1 ? "this PR" : todo.length ? "these PRs" : "the PRs" }}.
				Checked ones open ready for review and go into the PR loop (CI, plus the review bot). Unchecked ones open as drafts; mark one ready later from the pull requests menu.
			</p>
			<div v-if="todo.length" class="flex flex-col gap-3">
				<!-- grouped by the app each PR is in, as in the pull requests menu -->
				<div v-for="[app, list] in groups" :key="app" class="flex flex-col gap-1.5">
					<div class="px-1 text-sm font-medium text-ink-gray-5">{{ app }}</div>
					<div class="flex flex-col gap-1 rounded-4 border border-outline-gray-1 p-1">
						<Checkbox v-for="p in list" :key="p.key" v-model="review[p.key]" padded :label="p.title" :description="describe(p)" />
					</div>
				</div>
			</div>
			<div v-else class="flex flex-col gap-2">
				<p class="text-sm text-ink-gray-5">No PR split is planned yet, so the roastery decides it.</p>
				<Checkbox v-model="all" padded label="Open them ready for review" description="Unchecked, they open as drafts and the PR loop waits for you." />
			</div>
			<p v-if="left" class="flex items-start gap-2 rounded-4 bg-surface-amber-1 px-3 py-2 text-sm text-ink-amber-8">
				<span class="lucide-triangle-alert mt-0.5 size-4 flex-none" aria-hidden="true" />
				{{ left }} of {{ cards.length }} cards aren't Done yet.
			</p>
		</div>
	</Dialog>
</template>

<script setup>
import { computed, ref, watch } from "vue";
import { Checkbox, Dialog, toast } from "frappe-ui";

import { post } from "../data.js";

const props = defineProps({
	fid: { type: String, required: true },
	prs: { type: Array, required: true },
	cards: { type: Array, required: true },
	ownApp: { type: String, default: "This app" }, // the app a PR with no repo of its own is in
});
const emit = defineEmits(["done"]);
const open = defineModel("open", { type: Boolean, default: false });

const todo = computed(() => props.prs.filter((p) => ["planned", "failed"].includes(p.state)));
const verb = computed(() => (todo.value.length && todo.value.every((p) => p.number || p.url) ? "Update" : "Create"));
const groups = computed(() => {
	const g = new Map();
	for (const p of todo.value) g.set(p.repo || props.ownApp, [...(g.get(p.repo || props.ownApp) || []), p]);
	return [...g];
});
const left = computed(() => props.cards.filter((c) => c.column !== "Done").length);
const review = ref({});
const all = ref(true);
watch(open, (o) => {
	if (!o) return;
	review.value = Object.fromEntries(todo.value.map((p) => [p.key, true]));
	all.value = true;
});

function describe(p) {
	const n = p.cards?.length || 0;
	return [p.branch && `${p.branch} → ${p.base || "base"}`, n && `${n} card${n === 1 ? "" : "s"}`, p.state === "failed" && "retry"].filter(Boolean).join(" · ");
}

const actions = computed(() => {
	const drafts = todo.value.filter((p) => !review.value[p.key]).length;
	const ready = todo.value.length - drafts;
	const create = `${verb.value} ${todo.value.length === 1 ? "PR" : "PRs"}`;
	const label = !drafts ? create : !ready ? "Create as drafts" : `${create} (${drafts} as draft${drafts === 1 ? "" : "s"})`;
	return [
		{
			label,
			variant: "solid",
			onClick: async ({ close }) => {
				try {
					await post(props.fid, "ready", { review: review.value, default: all.value });
					emit("done");
					close();
				} catch (e) {
					toast.error(e.message);
				}
			},
		},
	];
});
</script>
