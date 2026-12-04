<template>
	<!-- The user's own plan: the session reads it with the code, asks what's open or contradicts, then writes the final plan -->
	<form class="flex flex-col gap-2" @submit.prevent="share">
		<p class="text-sm text-ink-gray-6">
			Paste your plan or attach a Markdown file. The roastery reads it with the code, asks about anything it leaves open or that
			contradicts your answers, and shows you the final plan before it builds.
		</p>
		<Textarea
			v-model="text"
			:rows="10"
			placeholder="What to build, how, and what's out of scope"
			aria-label="Your plan"
			autofocus
			@keydown.meta.enter.prevent="share"
			@keydown.ctrl.enter.prevent="share"
		/>
		<div class="flex flex-wrap items-center justify-end gap-2">
			<input ref="fileEl" type="file" accept=".md,.markdown,.txt,text/markdown,text/plain" class="hidden" @change="attach" />
			<Button class="mr-auto" label="Attach a file" icon-left="lucide-paperclip" variant="ghost" @click="fileEl.click()" />
			<Button v-if="cancelLabel" :label="cancelLabel" variant="subtle" :disabled="sending" @click="emit('cancel')" />
			<Button type="submit" variant="solid" label="Share plan" :loading="sending" :disabled="!text.trim()" />
		</div>
	</form>
</template>

<script setup>
import { ref } from "vue";
import { Button, Textarea, toast } from "frappe-ui";

import { post } from "../data.js";

const props = defineProps({ fid: { type: String, required: true }, cancelLabel: { type: String, default: "" } });
const emit = defineEmits(["shared", "cancel"]);
const text = ref("");
const sending = ref(false);
const fileEl = ref(null);

async function attach(e) {
	const file = e.target.files?.[0];
	e.target.value = ""; // picking the same file again still fires change
	if (!file) return;
	if (file.size > 200_000) return toast.error("That file is too big for a plan (200 KB at most)");
	text.value = await file.text();
}

async function share() {
	if (!text.value.trim() || sending.value) return;
	sending.value = true;
	try {
		await post(props.fid, "plan", { text: text.value });
		text.value = "";
		emit("shared");
	} catch (e) {
		toast.error(e.message);
	} finally {
		sending.value = false;
	}
}
</script>
