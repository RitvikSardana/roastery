<template>
	<!-- a checklist in a chat message: steps the user does himself, ticked as he goes -->
	<div class="overflow-hidden rounded-4 border border-outline-gray-2 bg-surface-base">
		<p class="border-b border-outline-gray-1 px-3 py-2 text-sm font-medium text-ink-gray-7" aria-live="polite">{{ count }} of {{ steps.length }} done</p>
		<ol class="flex flex-col divide-y divide-outline-gray-1">
			<li v-for="s in steps" :key="s.n" class="flex items-start gap-2.5 px-3 py-2.5">
				<Checkbox class="mt-0.5 flex-none" :model-value="isDone(s)" :aria-label="`Step ${s.n} done`" @update:model-value="(v) => tick(s, v)" />
				<div class="min-w-0 flex-1">
					<p class="break-words text-base" :class="isDone(s) ? 'text-ink-gray-5' : 'text-ink-gray-8'">
						<span class="tabular-nums text-ink-gray-5">{{ s.n }}.</span> {{ s.text }}
					</p>
					<p v-if="s.expect" class="mt-0.5 break-words text-sm text-ink-gray-5">{{ s.expect }}</p>
					<div v-if="s.url || !isDone(s)" class="mt-1.5 flex flex-wrap gap-2">
						<Button v-if="s.url" label="Open" icon-right="lucide-arrow-up-right" size="sm" variant="subtle" :href="s.url" />
						<Button v-if="!isDone(s)" label="Stuck here" size="sm" variant="ghost" @click="emit('stuck', s.n)" />
					</div>
				</div>
			</li>
		</ol>
	</div>
</template>

<script setup>
import { computed, ref, watch } from "vue";
import { Button, Checkbox } from "frappe-ui";

const props = defineProps({ steps: { type: Array, required: true } });
const emit = defineEmits(["tick", "stuck"]);

// a tick shows at once; the saved steps replace it when they come back
const local = ref({});
watch(() => props.steps, () => (local.value = {}));
const isDone = (s) => local.value[s.n] ?? s.done;
const count = computed(() => props.steps.filter(isDone).length);
function tick(s, done) {
	local.value[s.n] = !!done;
	emit("tick", s.n, !!done);
}
</script>
