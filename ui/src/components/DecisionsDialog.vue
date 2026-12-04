<template>
	<!-- What the user decided on this feature and what they parked: the roastery reads both after a compaction -->
	<Dialog v-model:open="open" size="2xl" title="Decisions">
		<div class="flex flex-col gap-6">
			<p class="text-base text-ink-gray-6">What you decided on this feature, and what waits for later. The roastery reads both before it answers.</p>
			<section v-for="k in KINDS" :key="k.kind" class="flex flex-col gap-2">
				<h3 class="text-sm font-medium text-ink-gray-5">{{ k.title }}</h3>
				<ul v-if="lists[k.kind].length" class="flex flex-col divide-y divide-outline-gray-1 rounded-4 border border-outline-gray-2">
					<li v-for="n in lists[k.kind]" :key="n.id" class="flex items-start gap-1 px-3 py-2">
						<div class="min-w-0 flex-1">
							<div class="break-words text-base text-ink-gray-8" v-html="mdLine(n.text)" />
							<div class="mt-0.5 text-xs text-ink-gray-5">{{ n.by === "user" ? "You" : "Roastery" }} · {{ ago(n.at) }}<template v-if="n.ref"> · {{ n.ref }}</template></div>
						</div>
						<Button :icon="k.moveIcon" :aria-label="k.move" :title="k.move" variant="ghost" size="sm" @click="send({ action: 'edit', id: n.id, kind: k.other })" />
						<Button icon="lucide-x" aria-label="Remove" title="Remove" variant="ghost" size="sm" @click="send({ action: 'remove', id: n.id })" />
					</li>
				</ul>
				<p v-else class="text-sm text-ink-gray-5">{{ k.empty }}</p>
				<form class="flex items-center gap-2" @submit.prevent="add(k.kind)">
					<TextInput v-model="draft[k.kind]" :placeholder="k.placeholder" :aria-label="k.placeholder" class="min-w-0 flex-1" />
					<Button label="Add" type="submit" :disabled="!draft[k.kind].trim()" />
				</form>
			</section>
		</div>
	</Dialog>
</template>

<script setup>
import { computed, reactive } from "vue";
import { Button, Dialog, TextInput, toast } from "frappe-ui";

import { ago, mdLine, post } from "../data.js";

const KINDS = [
	{ kind: "decision", other: "parked", title: "Decided", empty: "Nothing decided yet.", placeholder: "Add a decision", move: "Park for later", moveIcon: "lucide-clock" },
	{ kind: "parked", other: "decision", title: "Parked for later", empty: "Nothing parked.", placeholder: "Add something for later", move: "Mark as decided", moveIcon: "lucide-check" },
];
const props = defineProps({ fid: { type: String, required: true }, notes: { type: Array, default: () => [] } });
const emit = defineEmits(["changed"]);
const open = defineModel("open", { type: Boolean, default: false });
const lists = computed(() => Object.fromEntries(KINDS.map((k) => [k.kind, props.notes.filter((n) => n.kind === k.kind)])));
const draft = reactive({ decision: "", parked: "" });

async function send(body) {
	try {
		await post(props.fid, "note", body);
		emit("changed");
		return true;
	} catch (e) {
		toast.error(e.message);
		return false;
	}
}
async function add(kind) {
	if (draft[kind].trim() && (await send({ action: "add", kind, text: draft[kind] }))) draft[kind] = "";
}
</script>
