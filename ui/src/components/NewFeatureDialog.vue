<template>
	<Dialog v-model:open="open" title="New feature" description="Makes its board. A roastery session started on that bench builds it." :actions="actions">
		<form class="flex flex-col gap-4" @submit.prevent="create">
			<TextInput v-model="feature" label="Feature name" placeholder="e.g. WhatsApp channel for tickets" required autofocus />
			<MultiSelect
				v-model="apps"
				label="Apps"
				placeholder="Optional: the roastery asks if you leave it"
				align="start"
				:options="appOptions"
				:empty-text="loading ? 'Sniffing out benches…' : 'No beans here: no benches found under your home folder'"
			/>
			<Select
				v-model="bench"
				label="Bench path"
				placeholder="Select a bench"
				align="start"
				:options="benchOptions"
				:description="note"
				:empty-text="loading ? 'Sniffing out benches…' : 'No beans here: no benches found under your home folder'"
				required
			/>
			<ErrorMessage :message="error" />
		</form>
	</Dialog>
</template>

<script setup>
import { computed, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { Dialog, ErrorMessage, MultiSelect, Select, TextInput } from "frappe-ui";

import { postJSON } from "../data.js";

const open = defineModel("open", { type: Boolean, default: false });
const router = useRouter();
const feature = ref("");
const bench = ref(null);
const apps = ref([]);
// kept across opens and fetched with the hub page, so the dialog lists benches at once and refreshes them behind
const benches = ref([]);
const loading = ref(false);
const error = ref("");

const tilde = (path) => path.replace(/^\/Users\/[^/]+/, "~");
const BASE = /^(develop|main|master|version-\d+)$/;
const appOptions = computed(() => [...new Set(benches.value.flatMap((b) => b.apps))].sort().map((a) => ({ label: a, value: a })));

// Every bench is listed; an app it doesn't have gets installed there. For the picked apps, the bench a new feature can
// start on without stepping on anything comes first: no feature running there, the apps already in it with no
// uncommitted changes, and on a base branch (a feature branch is someone's work in progress)
const missing = (b) => apps.value.filter((a) => !b.apps.includes(a));
const cost = (b) =>
	(b.running.length ? 4 : 0) +
	missing(b).length * 3 +
	apps.value.reduce((n, a) => n + (b.git[a]?.dirty ? 2 : 0) + (b.git[a] && !BASE.test(b.git[a].branch) ? 1 : 0), 0);
const fits = computed(() => (apps.value.length ? [...benches.value].sort((x, y) => cost(x) - cost(y)) : benches.value));
const best = computed(() => (apps.value.length && fits.value.length && cost(fits.value[0]) < 4 ? fits.value[0].path : null));

function state(b) {
	if (!apps.value.length) return b.apps.filter((a) => a !== "frappe").join(", ");
	const each = apps.value.map((a) => {
		const g = b.git[a];
		return g ? `${apps.value.length > 1 ? `${a} ` : ""}on ${g.branch || "?"}${g.dirty ? " (uncommitted changes)" : ""}` : `installs ${a}`;
	});
	return [...each, b.running.length && `running: ${b.running.join(", ")}`].filter(Boolean).join(" · ");
}
const benchOptions = computed(() =>
	fits.value.map((b) => ({ label: tilde(b.path) + (b.path === best.value ? " (Recommended)" : ""), value: b.path, description: state(b) })),
);
const note = computed(() => {
	const b = benches.value.find((x) => x.path === bench.value);
	if (!b) return apps.value.length && !best.value && fits.value.length ? "Every bench has a feature running on it." : "";
	const where = `The board goes in ${tilde(b.path)}/.factory/.`;
	const install = missing(b).length ? ` The roastery installs ${missing(b).join(", ")} on it first.` : "";
	return `${where}${install}`;
});
// picking apps suggests the bench that suits them best
watch(
	() => apps.value.join(),
	() => {
		if (best.value) bench.value = best.value;
	},
);

async function load() {
	loading.value = !benches.value.length;
	try {
		const res = await fetch("/api/benches", { cache: "no-store" });
		benches.value = (await res.json()).benches || [];
		if (!benches.value.some((b) => b.path === bench.value)) bench.value = null; // keep the last pick between opens
	} catch {
		if (!benches.value.length) error.value = "Can't reach the roastery server.";
	}
	loading.value = false;
}
load();
watch(open, (o) => {
	if (!o) return;
	feature.value = "";
	apps.value = [];
	error.value = "";
	load();
});

async function create() {
	error.value = "";
	if (!feature.value.trim() || !bench.value) {
		error.value = "Name the feature and pick a bench.";
		return;
	}
	try {
		const { fid } = await postJSON("/api/new", { feature: feature.value.trim(), bench: bench.value, apps: apps.value });
		open.value = false;
		router.push(`/f/${fid}`);
	} catch (e) {
		error.value = e.message;
	}
}
const actions = computed(() => [{ label: "Create", variant: "solid", onClick: create }]);
</script>
