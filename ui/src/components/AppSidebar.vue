<template>
	<!-- drawer: the same items inside the mobile BottomSheet, which brings its own title -->
	<component :is="drawer ? 'div' : Sidebar" aria-label="Factory" :class="drawer ? '' : 'border-e border-outline-gray-1'">
		<div class="flex flex-col p-2" :class="{ 'h-full': !drawer }">
			<SidebarHeader v-if="!drawer" title="Factory" :subtitle="subtitle">
				<template #prefix>
					<span class="grid size-full place-items-center rounded-4 bg-surface-gray-9 text-ink-base">
						<span class="lucide-factory size-4" aria-hidden="true" />
					</span>
				</template>
			</SidebarHeader>

			<div class="mt-3 flex flex-none flex-col gap-0.5">
				<SidebarItem label="All features" icon="lucide-layout-grid" route="/" :active="route.path === '/'">
					<template v-if="waiting" #suffix>
						<Badge :label="waiting" theme="amber" class="ml-2 mr-2" :aria-label="`${waiting} waiting for you`" />
					</template>
				</SidebarItem>
				<SidebarItem label="Rules" icon="lucide-book-check" route="/rules" :active="route.path === '/rules'" />
			</div>

			<div class="mt-2 flex min-h-0 flex-1 flex-col overflow-y-auto [&>*]:shrink-0">
				<SidebarSection label="Features" collapsible>
					<SidebarItem
						v-for="f in features"
						:key="f.fid"
						:label="f.feature"
						:icon="['running', 'working'].includes(f.state) ? 'lucide-loader' : f.state === 'done' ? 'lucide-circle-check' : 'lucide-kanban'"
						:route="`/f/${f.fid}`"
						:active="route.path === `/f/${f.fid}`"
					>
						<template #suffix>
							<Badge v-if="f.needs?.length" :label="f.needs.length" theme="amber" class="ml-2 mr-2" :aria-label="`${f.needs.length} waiting for you`" />
							<Badge v-else-if="f.open_comments" :label="f.open_comments" class="ml-2 mr-2" :aria-label="`${f.open_comments} comments waiting on agents`" />
							<span v-else-if="f.working?.length" class="factory-pulse ml-2 mr-2.5 size-2 rounded-full bg-surface-blue-6" :aria-label="`${f.working.length} agents working`" />
						</template>
					</SidebarItem>
					<div v-if="!features.length" class="px-2 py-1 text-sm text-ink-gray-5">No features yet</div>
				</SidebarSection>
			</div>
			<SidebarItem :label="themeInfo().label" :icon="themeInfo().icon" @click="cycleTheme" />
			<SidebarCollapseToggle v-if="!drawer" />
		</div>
	</component>
</template>

<script setup>
import { computed, inject } from "vue";
import { useRoute } from "vue-router";
import { Badge, Sidebar, SidebarCollapseToggle, SidebarHeader, SidebarItem, SidebarSection } from "frappe-ui";

import { cycleTheme, themeInfo } from "../data.js";

defineProps({ drawer: Boolean });
const route = useRoute();
const hub = inject("hub");
const features = computed(() => hub.data.value?.features || []);
const waiting = computed(() => features.value.reduce((n, f) => n + (f.needs?.length || 0), 0));
const subtitle = computed(() => {
	const working = features.value.reduce((n, f) => n + (f.working?.length || 0), 0);
	return working ? `${working} agent${working === 1 ? "" : "s"} working` : `${features.value.length} feature${features.value.length === 1 ? "" : "s"}`;
});
</script>
