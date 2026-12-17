<template>
	<Dialog v-model:open="open" title="Change bench" :actions="actions">
		<div class="flex flex-col gap-4">
			<p v-if="info" class="text-base text-ink-gray-7">This feature is on {{ tilde(info.bench || "?") }}. Its board moves to the bench you pick.</p>
			<div v-if="info?.blockers.length" class="flex flex-col gap-1.5 rounded-4 bg-surface-amber-1 px-3 py-2 text-sm text-ink-amber-8" role="alert">
				<span class="font-medium">It can't move yet. Its code would be left behind:</span>
				<ul class="list-disc pl-5">
					<li v-for="b in info.blockers" :key="b" class="break-words">{{ b }}</li>
				</ul>
				<span>Commit and push these, then open this again.</span>
			</div>
			<p v-if="loading" class="flex items-center gap-2 text-sm text-ink-gray-6" role="status"><LoadingIndicator class="size-3.5" />Sniffing out benches…</p>
			<p v-else-if="!rows.length" class="text-sm text-ink-gray-6">No other bench found under your home folder.</p>
			<div v-else class="flex max-h-80 flex-col gap-1.5 overflow-y-auto" role="radiogroup" aria-label="Bench">
				<button
					v-for="b in rows"
					:key="b.path"
					type="button"
					role="radio"
					:aria-checked="bench === b.path"
					class="flex flex-col gap-0.5 rounded-4 border px-3 py-2 text-left transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-outline-gray-4"
					:class="bench === b.path ? 'border-outline-gray-4 bg-surface-gray-2' : 'border-outline-gray-1 hover:bg-surface-gray-1'"
					@click="bench = b.path"
				>
					<span class="flex items-center gap-2">
						<span class="min-w-0 flex-1 truncate text-base text-ink-gray-9">{{ tilde(b.path) }}</span>
						<Badge v-if="b.path === best" label="Suggested" theme="green" class="flex-none" />
					</span>
					<span class="break-words text-sm text-ink-gray-5">{{ benchState(b, apps) }}</span>
				</button>
			</div>
			<p v-if="picked" class="text-sm text-ink-gray-5">
				{{ info?.live ? "The sessions of this feature stop, and one starts again on the new bench." : "No session is running, so only the board moves." }}
				<template v-if="info?.branches.length"> Its branches are fetched there from GitHub.</template>
				<template v-if="missing(picked, apps).length"> The roastery installs {{ missing(picked, apps).join(", ") }} there first.</template>
				The preview is built again on the new bench.
			</p>
			<ErrorMessage :message="error" />
		</div>
	</Dialog>
</template>

<script setup>
import { computed, ref, watch } from "vue";
import { Badge, Dialog, ErrorMessage, LoadingIndicator, toast } from "frappe-ui";

import { benchCost, benchState, missing, postJSON, tilde } from "../data.js";

const props = defineProps({ fid: { type: String, required: true } });
const emit = defineEmits(["done"]);
const open = defineModel("open", { type: Boolean, default: false });

const info = ref(null); // where the feature is now, its apps, and what stops a move (move_feature in board.py)
const benches = ref([]);
const bench = ref(null);
const loading = ref(false);
const moving = ref(false);
const error = ref("");

const apps = computed(() => info.value?.apps || []);
// the bench the feature can take without stepping on anything comes first, as in the New feature dialog. Suggested: it
// has the apps, clean, each on a base branch or on one whose work is done or stale, and no feature runs there
const rows = computed(() => benches.value.filter((b) => b.path !== info.value?.bench).sort((x, y) => benchCost(x, apps.value) - benchCost(y, apps.value)));
const best = computed(() => (apps.value.length && rows.value.length && benchCost(rows.value[0], apps.value) === 0 ? rows.value[0].path : null));
const picked = computed(() => rows.value.find((b) => b.path === bench.value));

watch(open, async (o) => {
	if (!o) return;
	error.value = "";
	bench.value = null;
	loading.value = true;
	try {
		const [i, b] = await Promise.all([postJSON("/api/move", { fid: props.fid, check: true }), fetch("/api/benches", { cache: "no-store" }).then((r) => r.json())]);
		info.value = i;
		benches.value = b.benches || [];
		bench.value = best.value;
	} catch (e) {
		error.value = e.message;
	}
	loading.value = false;
}, { immediate: true }); // the sidebar opens it with the page

async function move() {
	moving.value = true;
	error.value = "";
	try {
		await postJSON("/api/move", { fid: props.fid, bench: bench.value });
		open.value = false;
		toast.success(`Moved to ${tilde(bench.value)}`);
		emit("done");
	} catch (e) {
		error.value = e.message;
	}
	moving.value = false;
}
const actions = computed(() => [{ label: "Move", variant: "solid", loading: moving.value, disabled: !bench.value || !!info.value?.blockers.length, onClick: move }]);
</script>
