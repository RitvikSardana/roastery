<template>
	<!-- The final plan the cards come from, and the plan the user shared -->
	<div class="flex flex-col gap-3">
		<details v-for="d in docs" :key="d.label" class="rounded-5 border border-outline-gray-2 px-4 py-3" :open="d.open">
			<summary class="cursor-pointer text-base font-medium text-ink-gray-9">
				{{ d.label }} <span class="text-sm font-normal text-ink-gray-5" :title="d.at">· {{ ago(d.at) }}</span>
			</summary>
			<div class="prose prose-v3 mt-3 max-w-none break-words text-sm text-ink-gray-8 [&>:first-child]:mt-0" v-html="md(d.text)" />
		</details>
	</div>
</template>

<script setup>
import { computed } from "vue";

import { ago, md } from "../data.js";

const props = defineProps({ finalPlan: { type: Object, default: null }, plan: { type: Object, default: null } });
const docs = computed(() => [
	props.finalPlan && { label: "Final plan", ...props.finalPlan, open: true },
	props.plan && { label: "Your plan, as shared", ...props.plan, open: !props.finalPlan },
].filter(Boolean));
</script>
