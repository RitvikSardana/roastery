<template>
	<!-- Full-screen image viewer, always dark like Slack's: details on top, arrows on the sides, zoom at the bottom.
	     ← → or swipe to move, + − 0 to zoom, Esc to close. -->
	<Teleport to="body">
		<Transition name="lightbox">
			<div
				v-if="item"
				ref="root"
				data-theme="dark"
				class="fixed inset-0 z-[60] flex flex-col bg-black/95 text-ink-gray-9 backdrop-blur-sm outline-none"
				role="dialog"
				aria-modal="true"
				:aria-label="item.caption"
				tabindex="-1"
				@keydown="onKey"
			>
				<header class="flex flex-none items-center gap-3 px-4 py-3">
					<div class="min-w-0 flex-1">
						<div class="truncate text-base font-medium">{{ item.caption }}</div>
						<div v-if="item.sub" class="truncate text-sm text-ink-gray-5">{{ item.sub }}</div>
					</div>
					<span v-if="many" class="flex-none rounded-full bg-surface-gray-2 px-2.5 py-0.5 text-sm tabular-nums text-ink-gray-6">
						{{ index + 1 }} / {{ items.length }}
					</span>
					<div class="flex flex-1 justify-end gap-1">
						<Button variant="ghost" icon="lucide-external-link" label="Open original" tooltip="Open original" @click="openOriginal" />
						<Button variant="ghost" icon="lucide-x" label="Close" tooltip="Close (Esc)" @click="index = null" />
					</div>
				</header>

				<div class="relative min-h-0 flex-1">
					<div ref="stage" class="flex size-full overflow-auto" @touchstart.passive="swipeFrom = $event.touches[0].clientX" @touchend="swipe">
						<div class="relative m-auto flex-none p-4">
							<div class="relative">
								<img
									:key="item.src"
									:src="item.src"
									:alt="item.caption"
									class="block max-w-none select-none rounded-3"
									:class="crosshair && 'cursor-crosshair'"
									:style="size"
									draggable="false"
									@load="natural = { w: $event.target.naturalWidth, h: $event.target.naturalHeight }"
									@click="pick"
								/>
								<slot name="overlay" />
							</div>
						</div>
					</div>
					<template v-if="many">
						<Button class="absolute left-4 top-1/2 -translate-y-1/2 rounded-full" size="lg" icon="lucide-chevron-left" label="Previous" tooltip="Previous (←)" @click="step(-1)" />
						<Button class="absolute right-4 top-1/2 -translate-y-1/2 rounded-full" size="lg" icon="lucide-chevron-right" label="Next" tooltip="Next (→)" @click="step(1)" />
					</template>
				</div>

				<footer class="flex flex-none flex-col items-center gap-3 px-4 pb-4 pt-2">
					<slot name="footer" />
					<div class="flex items-center gap-1 rounded-4 bg-surface-gray-2 p-1">
						<Button variant="ghost" icon="lucide-minus" label="Zoom out" tooltip="Zoom out (−)" :disabled="zoom <= ZOOMS[0]" @click="zoomBy(-1)" />
						<button type="button" class="w-14 rounded-3 py-1 text-center text-sm tabular-nums text-ink-gray-8 hover:bg-surface-gray-3" title="Fit to screen (0)" @click="zoom = 1">
							{{ Math.round(zoom * 100) }}%
						</button>
						<Button variant="ghost" icon="lucide-plus" label="Zoom in" tooltip="Zoom in (+)" :disabled="zoom >= ZOOMS.at(-1)" @click="zoomBy(1)" />
					</div>
				</footer>
			</div>
		</Transition>
	</Teleport>
</template>

<script setup>
import { computed, nextTick, ref, watch } from "vue";
import { useElementSize } from "@vueuse/core";
import { Button } from "frappe-ui";

const props = defineProps({
	items: { type: Array, required: true }, // [{ src, caption, sub?, file? }]
	crosshair: { type: Boolean, default: false },
});
const emit = defineEmits(["pick"]);
const index = defineModel("index", { type: Number, default: null });

const item = computed(() => (index.value == null ? null : props.items[index.value]));
const many = computed(() => props.items.length > 1);
const root = ref(null);
const stage = ref(null);
const natural = ref(null);
const swipeFrom = ref(null);

// 100% fits the image to the screen; zooming past it scrolls
const ZOOMS = [0.5, 0.75, 1, 1.5, 2, 3, 4];
const zoom = ref(1);
const { width: stageW, height: stageH } = useElementSize(stage);
const size = computed(() => {
	if (!natural.value) return { maxWidth: "calc(100vw - 8rem)", maxHeight: "calc(100vh - 12rem)" };
	const fit = Math.min(1, (stageW.value - (many.value ? 128 : 32)) / natural.value.w, (stageH.value - 32) / natural.value.h);
	return { width: `${Math.round(natural.value.w * fit * zoom.value)}px` };
});

watch(item, (now, before) => {
	if (now?.src !== before?.src) {
		natural.value = null;
		zoom.value = 1;
	}
	// focus the viewer while open, then hand focus back to the thumbnail that opened it
	if (now && !before) {
		opener = document.activeElement;
		nextTick(() => root.value?.focus());
	}
	if (!now && before) opener?.focus?.({ preventScroll: true });
});
let opener = null;

const step = (d) => many.value && (index.value = (index.value + d + props.items.length) % props.items.length);
const zoomBy = (d) => (zoom.value = ZOOMS[Math.min(ZOOMS.length - 1, Math.max(0, ZOOMS.indexOf(zoom.value) + d))]);
const openOriginal = () => window.open(item.value.src, "_blank", "noopener");

function swipe(e) {
	const dx = e.changedTouches[0].clientX - swipeFrom.value;
	if (zoom.value === 1 && Math.abs(dx) > 50) step(dx < 0 ? 1 : -1);
}
function pick(e) {
	const box = e.currentTarget.getBoundingClientRect();
	emit("pick", { x: (e.clientX - box.left) / box.width, y: (e.clientY - box.top) / box.height });
}
function onKey(e) {
	if (e.target.closest("textarea, input")) return;
	const act = { Escape: () => (index.value = null), ArrowLeft: () => step(-1), ArrowRight: () => step(1), "+": () => zoomBy(1), "=": () => zoomBy(1), "-": () => zoomBy(-1), 0: () => (zoom.value = 1) }[e.key];
	if (!act) return;
	e.preventDefault();
	e.stopPropagation();
	act();
}
</script>

<style scoped>
.lightbox-enter-active,
.lightbox-leave-active {
	transition: opacity 150ms ease;
}
.lightbox-enter-from,
.lightbox-leave-to {
	opacity: 0;
}
</style>
