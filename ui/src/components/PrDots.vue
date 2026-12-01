<template>
	<!-- The PR's latest step in words ("Waiting on CI or review · 2m ago"); the panel has the whole timeline -->
	<span v-if="last" class="flex min-w-0 shrink-[3] items-center gap-1.5 text-sm text-ink-gray-5">
		<span v-if="prLive(pr)" class="factory-pulse size-2 flex-none rounded-full bg-surface-blue-6" aria-hidden="true" />
		<!-- the state badge beside it already says "CI green, review done": then only the time -->
		<span class="truncate" :title="last.note">{{ text }}</span>
	</span>
</template>

<script setup>
import { computed } from "vue";
import { PR_STATE, ago, elapsed, prLive, prSteps } from "../data.js";

const props = defineProps({ pr: { type: Object, required: true } });
const last = computed(() => prSteps(props.pr).at(-1));
// A waiting pass says on what, from the loop's note ("guard 0 findings | CI running | e4221c4"), and for how long
const text = computed(() => {
	const s = last.value;
	if (s.pass === "waiting") {
		const on = (s.note || "").split("|").map((x) => x.trim()).filter((x) => /\b(ci|review|guard|greptile|checks?)\b/i.test(x)).at(-1);
		return `${on || "Waiting on CI or review"} · ${elapsed(s.since || s.at)}`;
	}
	return s.label === PR_STATE[props.pr.state]?.label ? ago(s.at) : `${s.label} · ${ago(s.at)}`;
});
</script>
