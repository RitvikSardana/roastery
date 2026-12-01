<template>
	<!-- A card's face on the board; also drawn by the drag ghost -->
	<div class="flex flex-col gap-2">
		<img v-if="card.shots?.length" :src="`/f/${fid}/${card.shots.at(-1).file}`" alt="" class="aspect-video w-full rounded-3 border border-outline-gray-1 object-cover object-top" loading="lazy" draggable="false" />
		<div>
			<div class="text-base font-medium leading-snug text-ink-gray-9">{{ card.title }}</div>
			<div class="mt-0.5 text-xs text-ink-gray-5">{{ card.id }}<template v-if="card.level === 'light'"> · Light</template></div>
		</div>
		<p v-if="card.spec" class="line-clamp-2 text-sm text-ink-gray-6" v-html="mdLine(card.spec)" />
		<div v-if="tags.length" class="flex flex-wrap gap-1">
			<Badge v-for="t in tags.slice(-2)" :key="`${t.agent}:${t.at}`" :theme="tone(t.tag)" :label="t.tag" size="sm" class="max-w-full truncate" :title="`${who(t.agent, card.id)}: ${t.tag}`" />
			<Badge v-if="tags.length > 2" :label="`+${tags.length - 2}`" size="sm" />
		</div>
		<div v-if="card.working?.length || card.comments?.length || card.shots?.length" class="flex items-center gap-3 text-xs text-ink-gray-5">
			<span v-if="card.working?.length" class="flex min-w-0 items-center gap-1.5 text-ink-gray-7">
				<span class="size-1.5 flex-none rounded-full" :class="stalled ? 'bg-surface-amber-5' : 'factory-pulse bg-surface-blue-6'" aria-hidden="true" />
				<span class="flex-none">{{ who(card.working[0].agent, card.id) }}</span>
				<span v-if="stalled" class="flex-none text-ink-amber-7">stalled</span>
				<span v-else-if="card.working[0].step" class="truncate text-ink-gray-5" :title="card.working[0].step">· {{ card.working[0].step }}</span>
			</span>
			<span class="ml-auto flex items-center gap-3">
				<span v-if="card.comments?.length" class="flex items-center gap-1" :class="open && 'text-ink-amber-7'" :aria-label="`${card.comments.length} comments`">
					<span class="lucide-message-square size-3.5" aria-hidden="true" />{{ card.comments.length }}
				</span>
				<span v-if="card.shots?.length" class="flex items-center gap-1" :aria-label="`${card.shots.length} screenshots`">
					<span class="lucide-image size-3.5" aria-hidden="true" />{{ card.shots.length }}
				</span>
			</span>
		</div>
	</div>
</template>

<script setup>
import { computed } from "vue";
import { Badge } from "frappe-ui";
import { mdLine, pace, tone, who } from "../data.js";

const props = defineProps({ card: { type: Object, required: true }, fid: { type: String, required: true } });
const open = computed(() => (props.card.comments || []).some((m) => m.open));
const tags = computed(() => (props.card.tags || []).filter((t) => !t.old)); // an earlier run's tags are history, in the panel
const stalled = computed(() => props.card.working?.length && pace(props.card.working[0]).stalled);
</script>
