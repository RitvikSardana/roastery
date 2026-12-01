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
					<div v-for="f in active" :key="f.fid" class="group relative">
						<SidebarItem
							:label="f.feature"
							:icon="['running', 'working'].includes(f.state) ? 'lucide-loader' : f.state === 'done' ? 'lucide-circle-check' : 'lucide-kanban'"
							:route="`/f/${f.fid}`"
							:active="route.path === `/f/${f.fid}`"
						>
							<template #suffix>
								<Badge v-if="!f.archived && f.needs?.length" :label="f.needs.length" theme="amber" class="ml-2 mr-2 max-sm:mr-0 sm:group-focus-within:hidden sm:group-hover:hidden" :aria-label="`${f.needs.length} waiting for you`" />
								<Badge v-else-if="!f.archived && f.open_comments" :label="f.open_comments" class="ml-2 mr-2 max-sm:mr-0 sm:group-focus-within:hidden sm:group-hover:hidden" :aria-label="`${f.open_comments} comments waiting on agents`" />
								<span v-else-if="!f.archived && f.working?.length" class="factory-pulse ml-2 mr-2.5 max-sm:mr-0 sm:group-focus-within:hidden sm:group-hover:hidden size-2 rounded-full bg-surface-blue-6" :aria-label="`${f.working.length} agents working`" />
								<!-- room for the menu button only while it shows, so the name is cut before it -->
								<span class="w-7 flex-none sm:hidden sm:group-focus-within:block sm:group-hover:block" aria-hidden="true" />
							</template>
						</SidebarItem>
						<!-- always visible on touch, on hover or focus with a mouse -->
						<Dropdown :options="[{ label: f.archived ? 'Unarchive' : 'Archive', icon: f.archived ? 'lucide-archive-restore' : 'lucide-archive', onClick: () => archive(f) }]" align="end">
							<Button icon="lucide-ellipsis" variant="ghost" size="sm" :aria-label="`More for ${f.feature}`" class="!absolute right-1 top-1/2 -translate-y-1/2 sm:opacity-0 sm:group-focus-within:opacity-100 sm:group-hover:opacity-100 sm:aria-expanded:opacity-100" />
						</Dropdown>
					</div>
					<div v-if="!active.length" class="px-2 py-1 text-sm text-ink-gray-5">No features yet</div>
				</SidebarSection>
				<SidebarSection v-if="archived.length" label="Archived" collapsible v-model:collapsed="archivedClosed">
					<div v-for="f in archived" :key="f.fid" class="group relative">
						<SidebarItem
							:label="f.feature"
							:icon="['running', 'working'].includes(f.state) ? 'lucide-loader' : f.state === 'done' ? 'lucide-circle-check' : 'lucide-kanban'"
							:route="`/f/${f.fid}`"
							:active="route.path === `/f/${f.fid}`"
						>
							<template #suffix>
								<Badge v-if="!f.archived && f.needs?.length" :label="f.needs.length" theme="amber" class="ml-2 mr-2 max-sm:mr-0 sm:group-focus-within:hidden sm:group-hover:hidden" :aria-label="`${f.needs.length} waiting for you`" />
								<Badge v-else-if="!f.archived && f.open_comments" :label="f.open_comments" class="ml-2 mr-2 max-sm:mr-0 sm:group-focus-within:hidden sm:group-hover:hidden" :aria-label="`${f.open_comments} comments waiting on agents`" />
								<span v-else-if="!f.archived && f.working?.length" class="factory-pulse ml-2 mr-2.5 max-sm:mr-0 sm:group-focus-within:hidden sm:group-hover:hidden size-2 rounded-full bg-surface-blue-6" :aria-label="`${f.working.length} agents working`" />
								<!-- room for the menu button only while it shows, so the name is cut before it -->
								<span class="w-7 flex-none sm:hidden sm:group-focus-within:block sm:group-hover:block" aria-hidden="true" />
							</template>
						</SidebarItem>
						<!-- always visible on touch, on hover or focus with a mouse -->
						<Dropdown :options="[{ label: f.archived ? 'Unarchive' : 'Archive', icon: f.archived ? 'lucide-archive-restore' : 'lucide-archive', onClick: () => archive(f) }]" align="end">
							<Button icon="lucide-ellipsis" variant="ghost" size="sm" :aria-label="`More for ${f.feature}`" class="!absolute right-1 top-1/2 -translate-y-1/2 sm:opacity-0 sm:group-focus-within:opacity-100 sm:group-hover:opacity-100 sm:aria-expanded:opacity-100" />
						</Dropdown>
					</div>
				</SidebarSection>
			</div>
			<SidebarItem :label="themeInfo().label" :icon="themeInfo().icon" @click="cycleTheme" />
			<SidebarCollapseToggle v-if="!drawer" />
		</div>
	</component>
</template>

<script setup>
import { computed, inject, ref } from "vue";
import { useRoute } from "vue-router";
import { Badge, Button, Dropdown, Sidebar, SidebarCollapseToggle, SidebarHeader, SidebarItem, SidebarSection } from "frappe-ui";

import { cycleTheme, postJSON, themeInfo } from "../data.js";

defineProps({ drawer: Boolean });
const route = useRoute();
const hub = inject("hub");
const features = computed(() => hub.data.value?.features || []);
const active = computed(() => features.value.filter((f) => !f.archived));
const archived = computed(() => features.value.filter((f) => f.archived));
const archivedClosed = ref(true);
const archive = (f) => postJSON("/api/archive", { fid: f.fid, on: !f.archived }).then(hub.reload);
const waiting = computed(() => active.value.reduce((n, f) => n + (f.needs?.length || 0), 0));
const subtitle = computed(() => {
	const working = active.value.reduce((n, f) => n + (f.working?.length || 0), 0);
	return working ? `${working} agent${working === 1 ? "" : "s"} working` : `${active.value.length} feature${active.value.length === 1 ? "" : "s"}`;
});
</script>
