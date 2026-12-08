<template>
	<PageHeaderMobile v-if="isMobile" title="Rules">
		<template #prefix><Button icon="lucide-menu" aria-label="Open menu" variant="ghost" @click="drawerOpen = true" /></template>
	</PageHeaderMobile>
	<PageHeader v-else><PageHeaderTitle title="Rules" /></PageHeader>

	<div class="mx-auto flex w-full max-w-3xl flex-col gap-6 px-4 py-5 sm:px-6">
		<p class="text-base text-ink-gray-6">The roastery reads these before it plans, builds, reviews and opens pull requests. It skips a rule that is switched off.</p>

		<form class="flex flex-col gap-2 rounded-5 border border-outline-gray-2 p-3" @submit.prevent="add">
			<Textarea v-model="text" :rows="2" aria-label="New rule" placeholder="Write a rule, for example: A heading never ends with a question mark." />
			<div class="flex items-center justify-between gap-2">
				<Select v-model="scope" :options="scopes" aria-label="Applies to" class="w-44" align="start" />
				<Button label="Add rule" icon-left="lucide-plus" variant="solid" type="submit" :disabled="!text.trim()" />
			</div>
		</form>
		<p class="flex flex-wrap items-center gap-2 text-sm text-ink-gray-5">
			A rule can also choose who reviews pull requests:
			<Button :label="REVIEW_RULE" size="sm" @click="text = REVIEW_RULE" />
		</p>
		<ErrorMessage v-if="poll.error.value && !rules" :message="poll.error.value" />
		<Skeleton v-else-if="!rules" class="h-24 rounded-5" />
		<p v-else-if="!rules.length" class="py-6 text-center text-base text-ink-gray-5">
			No rules yet. Add one here, or tell the roastery "add a rule" in a chat.
		</p>
		<section v-for="[name, list] in groups" v-else :key="name" class="flex flex-col gap-2">
			<h2 class="text-sm font-medium text-ink-gray-5">{{ scopeLabel(name) }}</h2>
			<ul class="flex flex-col divide-y divide-outline-gray-1 rounded-5 border border-outline-gray-2">
				<li v-for="r in list" :key="r.id" class="px-3 py-2.5">
					<form v-if="editing === r.id" class="flex flex-col gap-2" @submit.prevent="save(r)">
						<Textarea v-model="draft" :rows="3" aria-label="Rule" autofocus @keydown.esc="editing = null" />
						<div class="flex items-center justify-between gap-2">
							<Select v-model="draftScope" :options="scopes" aria-label="Applies to" class="w-44" align="start" />
							<div class="flex gap-2">
								<Button label="Cancel" @click="editing = null" />
								<Button label="Save" variant="solid" type="submit" :disabled="!draft.trim()" />
							</div>
						</div>
					</form>
					<div v-else class="flex items-start gap-1" :class="r.off && '[&>button]:opacity-50'">
						<button type="button" class="min-w-0 flex-1 rounded-2 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3" :aria-label="`Edit rule: ${r.text}`" @click="edit(r)">
							<span class="block break-words text-base text-ink-gray-8 [&_code]:rounded-1 [&_code]:bg-surface-gray-2 [&_code]:px-1 [&_code]:text-sm" v-html="mdLine(r.text)" />
							<span class="mt-0.5 block text-xs text-ink-gray-5">{{ r.by === "factory" ? "Saved by the roastery" : "Added by you" }} · {{ ago(r.at) }}</span>
						</button>
						<Switch class="ml-3 mr-1 mt-1.5 flex-none" size="sm" :model-value="!r.off" :aria-label="`Rule is ${r.off ? 'off' : 'on'}: ${r.text}`" @update:model-value="(on) => send({ action: 'edit', id: r.id, off: !on })" />
						<Button icon="lucide-pencil" aria-label="Edit" variant="ghost" size="sm" @click="edit(r)" />
						<Button icon="lucide-trash-2" aria-label="Remove" variant="ghost" size="sm" @click="removing = r" />
					</div>
				</li>
			</ul>
		</section>
	</div>

	<Dialog :open="!!removing" title="Remove this rule" :message="removing?.text" icon="lucide-trash-2" theme="red" :actions="removeActions" @update:open="(o) => !o && (removing = null)" />
</template>

<script setup>
import { computed, ref } from "vue";
import { Button, Dialog, ErrorMessage, PageHeader, PageHeaderMobile, PageHeaderTitle, Select, Skeleton, Switch, Textarea, toast } from "frappe-ui";

import { ago, drawerOpen, isMobile, mdLine, postJSON, usePoll } from "../data.js";

// polled like the boards: a rule the roastery saves from a chat shows up here by itself
const poll = usePoll(() => "/api/rules");
const rules = computed(() => poll.data.value?.rules);
const groups = computed(() => {
	const g = new Map([["all", []]]);
	for (const r of rules.value || []) g.set(r.scope, [...(g.get(r.scope) || []), r]);
	return [...g].filter(([, list]) => list.length);
});
const scopeLabel = (s) => (s === "all" ? "All apps" : s);

const apps = ref([]);
fetch("/api/benches", { cache: "no-store" })
	.then((r) => r.json())
	.then((d) => (apps.value = (d.benches || []).flatMap((b) => b.apps)))
	.catch(() => {});
// the apps the hub knows, plus any scope a rule already has
const scopes = computed(() => ["all", ...[...new Set([...apps.value, ...(rules.value || []).map((r) => r.scope)])].filter((s) => s !== "all").sort()].map((s) => ({ label: scopeLabel(s), value: s })));

const text = ref("");
// an example that works on any machine with Claude Code; a click puts it in the box to edit
const REVIEW_RULE = "Review pull requests with the /code-review skill before each push.";
const scope = ref("all");
const editing = ref(null);
const draft = ref("");
const draftScope = ref("all");
const removing = ref(null);

async function send(body) {
	try {
		await postJSON("/api/rules", body);
		poll.reload();
		return true;
	} catch (e) {
		toast.error(e.message);
		return false;
	}
}
async function add() {
	if (text.value.trim() && (await send({ action: "add", text: text.value, scope: scope.value }))) text.value = "";
}
function edit(r) {
	editing.value = r.id;
	draft.value = r.text;
	draftScope.value = r.scope;
}
async function save(r) {
	if (await send({ action: "edit", id: r.id, text: draft.value, scope: draftScope.value })) editing.value = null;
}
const removeActions = computed(() => [
	{
		label: "Remove",
		variant: "solid",
		theme: "red",
		onClick: async ({ close }) => {
			if (await send({ action: "remove", id: removing.value.id })) close();
		},
	},
]);
</script>
