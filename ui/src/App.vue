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
import { watch } from "vue";
import { useRoute } from "vue-router";
import { BottomSheet, DesktopShell, FrappeUIProvider, MobileShell } from "frappe-ui";

import AppSidebar from "./components/AppSidebar.vue";
import { drawerOpen, isMobile } from "./data.js";

const route = useRoute();
watch(() => route.fullPath, () => (drawerOpen.value = false));
</script>
