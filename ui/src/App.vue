<template>
	<FrappeUIProvider>
		<MobileShell v-if="isMobile">
			<router-view />
			<BottomSheet v-model:open="drawerOpen" title="Factory"><AppSidebar drawer /></BottomSheet>
		</MobileShell>
		<DesktopShell v-else :scroll="route.meta.scroll !== false">
			<template #sidebar><AppSidebar /></template>
			<router-view />
		</DesktopShell>
	</FrappeUIProvider>
</template>

<script setup>
import { provide, watch, watchEffect } from "vue";
import { useRoute } from "vue-router";
import { BottomSheet, DesktopShell, FrappeUIProvider, MobileShell } from "frappe-ui";

import AppSidebar from "./components/AppSidebar.vue";
import { drawerOpen, isMobile, pageTitle, usePoll } from "./data.js";

const route = useRoute();
watch(() => route.fullPath, () => (drawerOpen.value = false));

const hub = usePoll(() => "/api/hub");
provide("hub", hub);
// a pinned tab shows how many things wait for you: "(3) Factory"
watchEffect(() => {
	const n = (hub.data.value?.features || []).reduce((sum, f) => sum + (f.needs?.length || 0), 0);
	document.title = (n ? `(${n}) ` : "") + pageTitle.value;
});
</script>
