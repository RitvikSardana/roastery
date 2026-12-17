<template>
	<!-- drawer: the same items inside the mobile BottomSheet, which brings its own title -->
	<component :is="drawer ? 'div' : Sidebar" aria-label="Roastery" :class="drawer ? '' : 'border-e border-outline-gray-1'">
		<div class="flex flex-col p-2" :class="{ 'h-full': !drawer }">
			<SidebarHeader v-if="!drawer" title="Roastery" :subtitle="subtitle">
				<template #prefix>
					<span class="grid size-full place-items-center rounded-4 bg-surface-gray-9 text-ink-base">
						<RoasteryMark class="size-5" />
					</span>
				</template>
			</SidebarHeader>

			<div class="mt-3 flex flex-none flex-col gap-0.5">
				<SidebarItem label="All features" icon="lucide-layout-grid" route="/" :active="route.path === '/'">
					<template v-if="waiting" #suffix>
						<Badge :label="waiting" class="ml-2 mr-2" :aria-label="`${waiting} waiting for you`" />
					</template>
				</SidebarItem>
				<SidebarItem label="Rules" icon="lucide-book-check" route="/rules" :active="route.path === '/rules'" />
			</div>

			<div class="mt-2 flex min-h-0 flex-1 flex-col overflow-y-auto [&>*]:shrink-0">
				<template v-for="sec in sections" :key="sec.label">
					<SidebarSection v-if="sec.rows.length || sec.label === 'Features'" :label="sec.label" collapsible v-model:collapsed="closed[sec.label]">
						<div v-for="f in sec.rows" :key="f.fid" class="group relative">
							<SidebarItem
								:label="f.feature"
								:icon="['running', 'working'].includes(f.state) ? 'lucide-loader' : f.state === 'done' ? 'lucide-circle-check' : 'lucide-kanban'"
								:route="`/f/${f.fid}`"
								:active="route.path === `/f/${f.fid}`"
							>
								<template #suffix>
									<!-- a number: that many things wait on the user. A blue dot: the roastery has work in progress here -->
									<Badge v-if="!f.archived && f.needs?.length" :label="f.needs.length" class="ml-2 mr-2 max-sm:mr-0 sm:group-focus-within:hidden sm:group-hover:hidden" :aria-label="`${f.needs.length} waiting for you`" />
									<span v-else-if="!f.archived && (f.working?.length || (f.open_comments && !['done', 'paused'].includes(f.state)))" class="factory-pulse ml-2 mr-2.5 max-sm:mr-0 sm:group-focus-within:hidden sm:group-hover:hidden size-2 rounded-full bg-surface-blue-6" aria-label="The roastery is working here" />
									<!-- room for the menu button only while it shows, so the name is cut before it -->
									<span class="w-7 flex-none sm:hidden sm:group-focus-within:block sm:group-hover:block" aria-hidden="true" />
								</template>
							</SidebarItem>
							<!-- always visible on touch, on hover or focus with a mouse -->
							<Dropdown :options="menu(f)" align="end">
								<Button icon="lucide-ellipsis" variant="ghost" size="sm" :aria-label="`More for ${f.feature}`" class="!absolute right-1 top-1/2 -translate-y-1/2 sm:opacity-0 sm:group-focus-within:opacity-100 sm:group-hover:opacity-100 sm:aria-expanded:opacity-100" />
							</Dropdown>
						</div>
						<div v-if="!sec.rows.length" class="px-2 py-1 text-sm text-ink-gray-5">No features yet</div>
					</SidebarSection>
				</template>
			</div>
			<SidebarItem :label="themeInfo().label" :icon="themeInfo().icon" @click="cycleTheme" />
			<SidebarCollapseToggle v-if="!drawer" />
		</div>
	</component>
</template>

<script setup>
import { computed, inject, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import RoasteryMark from "./RoasteryMark.vue";
import { Badge, Button, Dropdown, Sidebar, SidebarCollapseToggle, SidebarHeader, SidebarItem, SidebarSection } from "frappe-ui";

import { cycleTheme, postJSON, themeInfo } from "../data.js";

defineProps({ drawer: Boolean });
const route = useRoute();
const hub = inject("hub");
const features = computed(() => hub.data.value?.features || []);
const active = computed(() => features.value.filter((f) => !f.archived));
// archived wins over completed: an archived feature shows only under Archived
const sections = computed(() => [
	{ label: "Features", rows: active.value.filter((f) => !f.completed) },
	{ label: "Completed", rows: active.value.filter((f) => f.completed) },
	{ label: "Archived", rows: features.value.filter((f) => f.archived) },
]);
const closed = ref({ Archived: true });
const flag = (f, what, on) => postJSON(`/api/${what}`, { fid: f.fid, on }).then(hub.reload);
const router = useRouter();
const menu = (f) => [
	...(f.archived ? [] : [{ label: f.completed ? "Mark as not completed" : "Mark as completed", icon: f.completed ? "lucide-undo-2" : "lucide-check", onClick: () => flag(f, "complete", !f.completed) }]),
	{ label: "Change bench…", icon: "lucide-folder-input", onClick: () => router.push({ path: `/f/${f.fid}`, query: { bench: 1 } }) },
	{ label: f.archived ? "Unarchive" : "Archive", icon: f.archived ? "lucide-archive-restore" : "lucide-archive", onClick: () => flag(f, "archive", !f.archived) },
];
const waiting = computed(() => active.value.reduce((n, f) => n + (f.needs?.length || 0), 0));
const subtitle = computed(() => {
	const working = active.value.reduce((n, f) => n + (f.working?.length || 0), 0);
	return working ? `${working} agent${working === 1 ? "" : "s"} working` : `${active.value.length} feature${active.value.length === 1 ? "" : "s"}`;
});
</script>
