<template>
	<!-- what the PR changed against what its plan said it would: amber when files outside the plan changed -->
	<details class="group text-sm">
		<summary
			class="flex cursor-pointer list-none items-center gap-1.5 rounded-3 py-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3 [&::-webkit-details-marker]:hidden"
			:class="files.unplanned.length ? 'text-ink-amber-7' : 'text-ink-gray-5'"
		>
			<span class="lucide-chevron-right size-3.5 flex-none transition-transform group-open:rotate-90" aria-hidden="true" />
			<span>{{ line }}</span>
		</summary>
		<div class="mt-1 flex max-h-56 flex-col gap-3 overflow-y-auto rounded-4 bg-surface-gray-1 px-3 py-2.5">
			<section v-for="g in groups" :key="g.label">
				<h4 class="mb-1 font-medium" :class="g.amber ? 'text-ink-amber-7' : 'text-ink-gray-6'">{{ g.label }} ({{ g.files.length }})</h4>
				<ul class="flex flex-col gap-0.5 font-mono text-xs text-ink-gray-7">
					<li v-for="f in g.files" :key="f" class="break-all">{{ f }}</li>
				</ul>
			</section>
		</div>
	</details>
</template>

<script setup>
import { computed } from "vue";

const props = defineProps({ files: { type: Object, required: true } });
const n = (list, one) => `${list.length} ${one}${list.length === 1 ? "" : "s"}`;
const line = computed(() => {
	const f = props.files;
	return `${n(f.actual, "file")} changed${f.unplanned.length ? ` · ${f.unplanned.length} not in the plan` : ""}`;
});
const groups = computed(() => {
	const f = props.files;
	if (!f.planned.length) return [{ label: "Changed", files: f.actual }];
	return [
		{ label: "Not in the plan", files: f.unplanned, amber: true },
		{ label: "In the plan, not changed", files: f.missing },
		{ label: "In the plan", files: f.actual.filter((x) => f.planned.includes(x)) },
	].filter((g) => g.files.length);
});
</script>
