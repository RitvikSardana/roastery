<template>
	<!-- Above a message box whose reader is not running: said before the user types, with the way to bring it back.
	     Sending also starts it (board.py: discuss, comment, pr-chat and master-chat) -->
	<div class="flex items-center gap-2 rounded-4 bg-surface-gray-2 px-3 py-2 text-sm text-ink-gray-7" role="status">
		<span class="lucide-power-off size-3.5 flex-none text-ink-gray-6" aria-hidden="true" />
		<span class="min-w-0 flex-1">No roastery session is running here. Sending a message starts it again.</span>
		<Button label="Resume" size="sm" variant="subtle" :loading="busy" @click="revive" />
	</div>
</template>

<script setup>
import { ref } from "vue";
import { Button, toast } from "frappe-ui";

import { post } from "../data.js";

const props = defineProps({ fid: { type: String, required: true }, body: { type: Object, default: () => ({}) } }); // body names a chat's own session
const emit = defineEmits(["changed"]);
const busy = ref(false);
async function revive() {
	busy.value = true;
	try {
		await post(props.fid, "revive", props.body);
		emit("changed");
	} catch (e) {
		toast.error(e.message);
	}
	busy.value = false;
}
</script>
