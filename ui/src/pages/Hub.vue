<template>
	<PageHeaderMobile v-if="isMobile" title="Factory">
		<template #prefix><Button icon="lucide-menu" aria-label="Open features" variant="ghost" @click="drawerOpen = true" /></template>
		<template #suffix>
			<div class="flex items-center gap-2">
				<Button :icon="themeInfo().icon" :aria-label="themeInfo().label" variant="ghost" @click="cycleTheme" />
				<Button icon="lucide-plus" aria-label="New feature" variant="solid" @click="creating = true" />
			</div>
		</template>
	</PageHeaderMobile>
	<PageHeader v-else>
		<PageHeaderTitle title="Features" />
		<div class="flex items-center gap-3">
			<TabButtons v-model="filter" :options="filters" />
			<Button label="New" icon-left="lucide-plus" variant="solid" @click="creating = true" />
		</div>
	</PageHeader>
	<NewFeatureDialog v-model:open="creating" />

	<div class="mx-auto flex w-full max-w-6xl flex-col gap-6 px-4 py-5 sm:px-6">
		<!-- Everything that waits for the user, from every feature; each row opens the place to deal with it -->
		<section v-if="inbox.length" class="flex flex-col gap-3" aria-labelledby="needs-heading">
			<h2 id="needs-heading" class="text-base font-semibold text-ink-gray-9">Needs you</h2>
			<ul class="divide-y divide-outline-gray-1 overflow-hidden rounded-5 border border-outline-gray-1 bg-surface-base">
				<li v-for="(n, i) in inbox" :key="n.f.fid + i">
					<router-link
						:to="n.link || `/f/${n.f.fid}`"
						class="flex items-start gap-3 px-4 py-2.5 transition-colors hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-outline-gray-3"
					>
						<span :class="[NEED_KIND[n.kind]?.icon || 'lucide-hand', 'mt-0.5 size-4 flex-none text-ink-amber-7']" :title="NEED_KIND[n.kind]?.label" aria-hidden="true" />
						<span class="flex min-w-0 flex-1 flex-col gap-x-3 gap-y-0.5 sm:flex-row sm:items-baseline">
							<!-- the feature's name only on its first row, so its rows read as one group -->
							<span class="truncate text-sm font-medium text-ink-gray-8 sm:w-48 sm:flex-none" :class="inbox[i - 1]?.f === n.f && 'max-sm:hidden sm:invisible'">{{ n.f.feature }}</span>
							<span class="min-w-0 text-base text-ink-gray-8 sm:truncate"><span class="sr-only">{{ NEED_KIND[n.kind]?.label }}: </span>{{ n.text }}</span>
						</span>
						<span class="lucide-chevron-right mt-0.5 size-4 flex-none text-ink-gray-4" aria-hidden="true" />
					</router-link>
				</li>
			</ul>
		</section>

		<div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
			<component
				:is="s.prs ? 'button' : 'div'"
				v-for="s in stats"
				:key="s.label"
				class="rounded-5 border border-outline-gray-1 bg-surface-base px-4 py-3 text-left"
				:class="s.prs && 'transition-colors hover:border-outline-gray-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3'"
				@click="s.prs && (drill = s.label)"
			>
				<div class="flex items-center gap-1.5 text-sm text-ink-gray-5">
					<span :class="[s.icon, 'size-3.5']" aria-hidden="true" />{{ s.label }}
				</div>
				<div class="mt-1 text-2xl font-semibold tabular-nums text-ink-gray-9">{{ s.value }}</div>
			</component>
		</div>

		<!-- A PR tile's list: a dialog on a laptop, a bottom sheet on a phone -->
		<component :is="isMobile ? BottomSheet : Dialog" :open="!!drillTile" :title="drillTile?.label" size="xl" @update:open="(o) => !o && (drill = null)">
			<ul v-if="drillTile?.prs.length" class="flex flex-col divide-y divide-outline-gray-1" :class="isMobile && 'px-4 pb-4'">
				<li v-for="p in drillTile.prs" :key="p.f.fid + p.key" class="flex flex-col gap-1 py-2.5">
					<div class="flex items-start justify-between gap-2">
						<a v-if="p.url" :href="p.url" target="_blank" rel="noreferrer noopener" class="min-w-0 text-base font-medium text-ink-gray-9 hover:underline">{{ prLabel(p) }}</a>
						<span v-else class="min-w-0 text-base font-medium text-ink-gray-7">{{ prLabel(p) }}</span>
						<Badge :label="PR_STATE[p.state]?.label || p.state" :theme="PR_STATE[p.state]?.theme" class="flex-none" />
					</div>
					<div class="flex min-w-0 items-center gap-1.5 text-sm text-ink-gray-5">
						<span class="flex-none">{{ prApp(p) }}</span>·
						<router-link :to="{ path: `/f/${p.f.fid}`, query: { pr: p.key } }" class="min-w-0 truncate text-ink-gray-7 hover:underline">{{ p.f.feature }}</router-link>
						<span class="ml-auto flex-none">{{ ago(p.at) }}</span>
					</div>
				</li>
			</ul>
			<p v-else class="py-6 text-center text-sm text-ink-gray-5">No pull requests here.</p>
		</component>

		<section v-if="allPrs.length" class="flex flex-col gap-3" aria-labelledby="prs-heading">
			<div class="flex flex-wrap items-center justify-between gap-2">
				<h2 id="prs-heading" class="text-base font-semibold text-ink-gray-9">Pull requests</h2>
				<div class="flex gap-2">
					<Select v-model="prStatus" :options="statusOptions" aria-label="PR status" class="w-36" align="end" />
					<Select v-model="prAppFilter" :options="appOptions" aria-label="App" class="w-36" align="end" />
				</div>
			</div>
			<ul class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
				<!-- The whole card opens the PR loop (a stretched link); the title goes to GitHub -->
				<li
					v-for="p in shownPrs"
					:key="p.f.fid + p.key"
					class="relative flex flex-col gap-2 rounded-5 border border-outline-gray-1 bg-surface-base p-4 transition-colors focus-within:ring-2 focus-within:ring-outline-gray-3 hover:border-outline-gray-3"
				>
					<div class="flex items-start justify-between gap-2">
						<a v-if="p.url" :href="p.url" target="_blank" rel="noreferrer noopener" class="relative z-10 line-clamp-2 min-w-0 text-base font-medium text-ink-gray-9 hover:underline focus-visible:outline-none">{{ prLabel(p) }}</a>
						<span v-else class="line-clamp-2 min-w-0 text-base font-medium text-ink-gray-7">{{ prLabel(p) }}</span>
						<Badge :label="PR_STATE[p.state]?.label || p.state" :theme="PR_STATE[p.state]?.theme" class="flex-none" />
					</div>
					<PrDots :pr="p" />
					<p v-if="p.note" class="line-clamp-2 text-sm text-ink-gray-5" :title="p.note">{{ p.note }}</p>
					<div class="mt-auto flex items-center justify-between gap-2 pt-1 text-sm text-ink-gray-5">
						<router-link :to="{ path: `/f/${p.f.fid}`, query: { pr: p.key } }" :aria-label="`${prLabel(p)}: show the PR loop`" class="min-w-0 truncate text-ink-gray-7 after:absolute after:inset-0 focus-visible:outline-none">{{ prApp(p) }} · {{ p.f.feature }}</router-link>
						<span class="flex-none">{{ ago(p.at) }}</span>
					</div>
				</li>
			</ul>
			<p v-if="!shownPrs.length" class="py-6 text-center text-sm text-ink-gray-5">No pull requests match these filters.</p>
		</section>

		<TabButtons v-if="isMobile" v-model="filter" :options="filters" fluid />

		<ErrorMessage v-if="hub.error.value && !hub.data.value" :message="hub.error.value" />
		<div v-else-if="!hub.data.value" class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
			<Skeleton v-for="n in 3" :key="n" class="h-44 rounded-5" />
		</div>
		<div v-else-if="!features.length" class="flex flex-col items-center gap-2 rounded-5 border border-dashed border-outline-gray-2 px-6 py-14 text-center">
			<span class="lucide-factory size-6 text-ink-gray-4" aria-hidden="true" />
			<div class="text-base font-medium text-ink-gray-8">No features yet</div>
			<p class="max-w-sm text-sm text-ink-gray-5">
				Run <code class="rounded-2 bg-surface-gray-2 px-1">/ritvik-factory</code> in any repo. Its board shows up here, from every project on this machine.
			</p>
		</div>
		<div v-else-if="!groups.length" class="py-10 text-center text-sm text-ink-gray-5">Nothing matches this filter.</div>

		<section v-for="g in groups" :key="g.project" class="flex flex-col gap-3">
			<div class="flex min-w-0 items-baseline gap-2">
				<h2 class="text-base font-semibold text-ink-gray-9">{{ g.name }}</h2>
				<span class="truncate text-sm text-ink-gray-5" :title="g.project">{{ g.project }}</span>
			</div>
			<div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
				<router-link
					v-for="f in g.features"
					:key="f.fid"
					:to="`/f/${f.fid}`"
					class="group flex flex-col overflow-hidden rounded-5 border border-outline-gray-1 bg-surface-base transition-colors hover:border-outline-gray-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
				>
					<img v-if="f.thumb" :src="f.thumb" alt="" class="aspect-[16/7] w-full border-b border-outline-gray-1 object-cover object-top" loading="lazy" />
					<div class="flex flex-1 flex-col gap-3 p-4">
						<div class="flex items-start justify-between gap-2">
							<div class="min-w-0">
								<div class="truncate text-base font-medium text-ink-gray-9">{{ f.feature }}</div>
								<div class="mt-0.5 truncate text-sm text-ink-gray-5">{{ f.status || stateText(f) }}</div>
							</div>
							<Badge :label="f.state" :theme="STATE_THEME[f.state]" class="flex-none capitalize" />
						</div>

						<div v-if="f.cards" class="flex flex-col gap-1.5">
							<Progress :value="pct(f)" size="sm" />
							<div class="flex items-center justify-between text-sm text-ink-gray-5">
								<span class="tabular-nums">{{ f.columns.Done || 0 }}/{{ f.cards }} done</span>
								<span class="flex gap-1">
									<Badge v-for="(n, col) in active(f)" :key="col" :label="`${col} ${n}`" size="sm" :theme="col === 'Blocked' ? 'red' : 'gray'" />
								</span>
							</div>
						</div>

						<ul v-if="f.working.length" class="flex flex-col gap-1">
							<li v-for="w in f.working.slice(0, 3)" :key="w.agent + w.card" class="flex items-center gap-2 text-sm text-ink-gray-7">
								<span class="size-1.5 flex-none rounded-full" :class="pace(w).stalled ? 'bg-surface-amber-5' : 'factory-pulse bg-surface-blue-6'" aria-hidden="true" />
								<span class="truncate">{{ who(w.agent, w.card) }} · {{ w.title }}</span>
								<span class="ml-auto flex-none tabular-nums" :class="pace(w).stalled ? 'text-ink-amber-7' : 'text-ink-gray-5'">{{ pace(w).stalled ? "stalled" : elapsed(w.since) }}</span>
							</li>
							<li v-if="f.working.length > 3" class="pl-3.5 text-sm text-ink-gray-5">+{{ f.working.length - 3 }} more agents</li>
						</ul>
						<div v-else-if="f.last_tag" class="flex min-w-0 items-center gap-2 text-sm">
							<span class="flex-none text-ink-gray-5">{{ who(f.last_tag.agent, f.last_tag.card) }}</span>
							<Badge :label="f.last_tag.tag" :theme="tone(f.last_tag.tag)" class="min-w-0 truncate" />
						</div>

						<div v-if="needsYou(f)" class="flex items-start gap-2 rounded-4 bg-surface-amber-1 px-2.5 py-2 text-sm text-ink-amber-8">
							<span class="lucide-hand mt-0.5 size-3.5 flex-none" aria-hidden="true" />
							<span class="min-w-0">Needs you: {{ reasons(f).join(" · ") }}</span>
						</div>

						<div class="mt-auto flex items-center justify-between pt-1 text-sm text-ink-gray-5">
							<Badge v-if="f.open_comments" :label="`${f.open_comments} waiting on agents`">
								<template #prefix><span class="lucide-message-square size-3" aria-hidden="true" /></template>
							</Badge>
							<span v-else />
							<span>{{ ago(f.updated) }}</span>
						</div>
					</div>
				</router-link>
			</div>
		</section>

		<section v-if="activity.length" class="flex flex-col gap-3" aria-labelledby="activity-heading">
			<h2 id="activity-heading" class="text-base font-semibold text-ink-gray-9">Recent activity</h2>
			<ul class="divide-y divide-outline-gray-1 rounded-5 border border-outline-gray-1 bg-surface-base">
				<!-- One row per comment thread: which card, your comment, the latest reply under it -->
				<li v-for="t in activity" :key="t.f.fid + t.card + t.cid">
					<router-link
						:to="{ path: `/f/${t.f.fid}`, query: { card: t.card } }"
						class="flex flex-col gap-2 px-4 py-3 transition-colors hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-outline-gray-3"
					>
						<span class="flex min-w-0 items-center gap-2 text-sm">
							<span class="lucide-message-square size-3.5 flex-none text-ink-gray-5" aria-hidden="true" />
							<span class="truncate font-medium text-ink-gray-8">{{ t.card_title }}</span>
							<span v-if="features.length > 1" class="hidden truncate text-ink-gray-5 sm:inline">{{ t.f.feature }}</span>
							<Badge size="sm" class="ml-auto flex-none" :theme="t.open ? (t.dispatched ? 'blue' : 'gray') : 'green'" :label="t.open ? (t.dispatched ? 'With agents' : 'Open') : 'Resolved'" />
							<span class="flex-none text-ink-gray-5">{{ ago(t.last_at) }}</span>
						</span>
						<span class="line-clamp-2 text-base text-ink-gray-8">
							<span class="font-medium">{{ author(t.by) }}{{ t.pin ? " pinned" : "" }}:</span> <span v-html="mdLine(t.text)" />
							<span v-if="t.images" class="whitespace-nowrap text-sm text-ink-gray-5">
								<span class="lucide-image mx-0.5 inline-block size-3.5 align-[-2px]" aria-hidden="true" />{{ t.images }}
							</span>
						</span>
						<span v-if="t.reply" class="flex flex-col gap-0.5 border-l-2 border-outline-gray-2 pl-3">
							<span class="text-sm text-ink-gray-5">
								<span class="font-medium text-ink-gray-7">{{ author(t.reply.by) }}</span> replied{{ t.replies > 1 ? ` · ${t.replies} replies` : "" }}
							</span>
							<span class="line-clamp-2 text-base text-ink-gray-6" v-html="mdLine(t.reply.text)" />
						</span>
					</router-link>
				</li>
			</ul>
		</section>
	</div>
</template>

<script setup>
import { computed, inject, ref } from "vue";
import { Badge, BottomSheet, Button, Dialog, ErrorMessage, PageHeader, PageHeaderMobile, PageHeaderTitle, Progress, Select, Skeleton, TabButtons } from "frappe-ui";

import NewFeatureDialog from "../components/NewFeatureDialog.vue";
import PrDots from "../components/PrDots.vue";
import { NEED_KIND, PR_STATE, STATE_THEME, ago, author, cycleTheme, drawerOpen, elapsed, isMobile, mdLine, pace, prLabel, themeInfo, tone, who } from "../data.js";

const hub = inject("hub"); // App.vue polls the hub once for this page, the sidebar and the tab title
const features = computed(() => (hub.data.value?.features || []).filter((f) => !f.archived));
const inbox = computed(() => features.value.flatMap((f) => (f.needs || []).map((n) => ({ ...n, f }))));

const filter = ref("all");
const filters = [
	{ label: "All", value: "all" },
	{ label: "Running", value: "running" },
	{ label: "Needs you", value: "attention" },
	{ label: "Done", value: "done" },
];
// What waits on the user, not on agents (open comments are with the agents, so they don't count)
// the same rows as the "Needs you" list above, counted by kind: "2 questions · 1 pull request"
const reasons = (f) =>
	Object.entries(NEED_KIND)
		.map(([kind, k]) => [(f.needs || []).filter((n) => n.kind === kind).length, k.label.toLowerCase()])
		.filter(([n]) => n)
		.map(([n, label]) => (label === "stopped" ? label : `${n} ${label}${n === 1 ? "" : "s"}`));
const needsYou = (f) => f.needs?.length > 0;
// Comment threads across every feature, newest activity first
const activity = computed(() =>
	features.value
		.flatMap((f) => (f.threads || []).map((t) => ({ ...t, f })))
		.sort((a, b) => b.last_at.localeCompare(a.last_at))
		.slice(0, 6),
);
// Every feature's PRs, newest activity first
const creating = ref(false);
const allPrs = computed(() =>
	features.value.flatMap((f) => (f.prs || []).map((p) => ({ ...p, f }))).sort((a, b) => (b.at || "").localeCompare(a.at || "")),
);
// Which app a PR is on: its GitHub repo, else the feature's project folder
const prApp = (p) => p.url?.match(/github\.com\/[^/]+\/([^/]+)/)?.[1] || p.f.project.split("/").filter(Boolean).pop();
const BUCKETS = { open: "Open", draft: "Draft", merged: "Merged", closed: "Closed", planned: "Not opened yet" };
const prBucket = (p) =>
	["merged", "closed", "draft"].includes(p.state) ? p.state : ["planned", "requested", "opening"].includes(p.state) ? "planned" : "open";
const prStatus = ref("all");
const prAppFilter = ref("all");
const statusOptions = [{ label: "All statuses", value: "all" }, ...Object.entries(BUCKETS).map(([value, label]) => ({ label, value }))];
const appOptions = computed(() => [{ label: "All apps", value: "all" }, ...[...new Set(allPrs.value.map(prApp))].sort().map((a) => ({ label: a, value: a }))]);
const shownPrs = computed(() =>
	allPrs.value.filter((p) => (prStatus.value === "all" || prBucket(p) === prStatus.value) && (prAppFilter.value === "all" || prApp(p) === prAppFilter.value)),
);
const drill = ref(null); // the label of the PR tile whose list is open

const matches = (f) =>
	filter.value === "all" || (filter.value === "attention" ? needsYou(f) : f.state === filter.value || (filter.value === "running" && f.state === "working"));

const groups = computed(() => {
	const byProject = {};
	for (const f of features.value.filter(matches)) (byProject[f.project] ||= []).push(f);
	return Object.entries(byProject)
		.map(([project, list]) => ({
			project,
			name: project.split("/").filter(Boolean).pop() || project,
			features: list.sort((a, b) => (b.updated || "").localeCompare(a.updated || "")),
		}))
		.sort((a, b) => (b.features[0].updated || "").localeCompare(a.features[0].updated || ""));
});

const stats = computed(() => {
	const f = features.value;
	return [
		{ label: "Features", icon: "lucide-kanban", value: f.length },
		{ label: "Running", icon: "lucide-loader", value: f.filter((x) => ["running", "working"].includes(x.state)).length },
		{ label: "Agents working", icon: "lucide-bot", value: f.reduce((n, x) => n + x.working.length, 0) },
		{ label: "Needs you", icon: "lucide-hand", value: inbox.value.length },
		...[
			{ label: "Total PRs", icon: "lucide-git-pull-request", prs: allPrs.value.filter((p) => prBucket(p) !== "planned") },
			{ label: "Merged PRs", icon: "lucide-git-merge", prs: allPrs.value.filter((p) => prBucket(p) === "merged") },
			{ label: "Open PRs", icon: "lucide-git-pull-request-arrow", prs: allPrs.value.filter((p) => prBucket(p) === "open") },
			{ label: "Draft PRs", icon: "lucide-git-pull-request-draft", prs: allPrs.value.filter((p) => prBucket(p) === "draft") },
		].map((t) => ({ ...t, value: t.prs.length })),
	];
});

const drillTile = computed(() => stats.value.find((s) => s.prs && s.label === drill.value));

const pct = (f) => Math.round(((f.columns.Done || 0) / f.cards) * 100);
const active = (f) =>
	Object.fromEntries(Object.entries(f.columns).filter(([col, n]) => n && col !== "Done" && col !== "Backlog"));
const stateText = (f) => (f.state === "missing" ? "Board folder is gone" : `${f.cards} cards`);
</script>
