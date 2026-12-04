<template>
	<Dialog v-model:open="open" size="4xl" title="Agent stats" :description="subtitle || 'Workflow agents on this board'">
		<ErrorMessage v-if="poll.error.value && !s" :message="poll.error.value" />
		<div v-else-if="!s" class="grid grid-cols-2 gap-3 sm:grid-cols-4">
			<Skeleton v-for="n in 4" :key="n" class="h-20 rounded-4" />
		</div>
		<p v-else-if="!s.agents.length" class="py-8 text-center text-base text-ink-gray-5">No workflow runs found for this board yet.</p>
		<div v-else class="flex flex-col gap-6">
			<div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
				<div v-for="k in kpis" :key="k.label" class="rounded-4 border border-outline-gray-1 px-3 py-2.5">
					<div class="flex items-center gap-1.5 text-sm text-ink-gray-5"><span :class="[k.icon, 'size-3.5']" aria-hidden="true" />{{ k.label }}</div>
					<div class="mt-1 text-2xl font-semibold tabular-nums text-ink-gray-9">{{ k.value }}</div>
					<div class="mt-0.5 text-xs text-ink-gray-5">{{ k.sub }}</div>
				</div>
			</div>

			<section v-for="t in tables" :key="t.title">
				<h3 class="mb-2 text-sm font-medium text-ink-gray-5">{{ t.title }}</h3>
				<div class="overflow-x-auto rounded-4 border border-outline-gray-1">
					<table class="w-full min-w-[560px] text-sm">
						<thead>
							<tr class="border-b border-outline-gray-1 text-left text-xs text-ink-gray-5">
								<th v-for="(c, i) in t.cols" :key="c" class="px-3 py-2 font-normal" :class="i && 'text-right'">{{ c }}</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="r in t.rows" :key="r.key" class="border-b border-outline-gray-1 last:border-0">
								<td class="px-3 py-2 text-ink-gray-8">
									<div class="flex items-center gap-2">
										<span v-if="r.live" class="factory-pulse size-1.5 flex-none rounded-full bg-surface-blue-6" aria-label="running" />
										<span class="truncate">{{ r.name }}</span>
									</div>
									<div v-if="r.share != null" class="mt-1 h-1 rounded-full bg-surface-gray-2">
										<div class="h-1 rounded-full bg-surface-gray-6" :style="{ width: `${Math.max(r.share * 100, 1)}%` }" />
									</div>
								</td>
								<td v-for="(v, i) in r.cells" :key="i" class="whitespace-nowrap px-3 py-2 text-right tabular-nums" :class="v?.warn ? 'font-medium text-ink-red-6' : 'text-ink-gray-7'" :title="v?.title">{{ v?.text ?? v }}</td>
							</tr>
						</tbody>
					</table>
				</div>
			</section>

			<p class="text-xs text-ink-gray-5">
				From Claude Code's records of each workflow run on this board. Tokens are the agents' own: fresh input plus output, with cache reads
				listed apart since they cost about a tenth as much. Peak context is the most one model turn carried, as a share of the ~270K at which
				an agent auto-compacts; over 30% is red. The roastery session that launches the runs isn't counted.
			</p>
		</div>
	</Dialog>
</template>

<script setup>
import { computed } from "vue";
import { Dialog, ErrorMessage, Skeleton } from "frappe-ui";

import { toDate, usePoll } from "../data.js";

const props = defineProps({
	fid: { type: String, required: true },
	cards: { type: Array, required: true },
});
const open = defineModel("open", { type: Boolean, default: false });
const poll = usePoll(() => open.value && `/api/f/${props.fid}/stats`);
const s = computed(() => poll.data.value);

const num = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}K` : String(n));
const dur = (secs) => {
	const m = Math.round(secs / 60);
	return m < 60 ? `${m}m` : `${Math.floor(m / 60)}h ${m % 60}m`;
};
const sum = (rows, k) => rows.reduce((n, r) => n + (r[k] || 0), 0);
const tokens = (a) => a.input + a.output;
// Agents auto-compact at about this much context; the roastery keeps each one under 30% of it
const WINDOW = 270_000;
const ctx = (peak) => (peak ? { text: `${Math.round((peak / WINDOW) * 100)}%`, warn: peak > WINDOW * 0.3, title: `${num(peak)} tokens at the peak` } : "");
const peakOf = (rows) => Math.max(0, ...rows.map((a) => a.peak || 0));

// "review:code:inbound:r1" -> role "review code", card "inbound", round 1
const cardIds = computed(() => new Set(props.cards.map((c) => c.id)));
const agents = computed(() =>
	(s.value?.agents || []).map((a) => {
		const parts = a.label.split(":");
		const round = parts.find((p) => /^r\d+$/.test(p));
		return {
			...a,
			card: parts.find((p) => cardIds.value.has(p)),
			round: round ? Number(round.slice(1)) : null,
			role: parts.filter((p) => !cardIds.value.has(p) && p !== round).join(" ") || a.label,
		};
	}),
);
const running = computed(() => agents.value.filter((a) => a.state === "running"));
const runSecs = (r) => (r.status === "running" && r.started ? (Date.now() - toDate(r.started)) / 1000 : r.secs);

const subtitle = computed(() => {
	if (!s.value?.runs.length) return "";
	const live = s.value.runs.filter((r) => r.status === "running").length;
	return `${s.value.runs.length} workflow run${s.value.runs.length === 1 ? "" : "s"}${live ? `, ${live} running now` : ""}`;
});

const kpis = computed(() => {
	const a = agents.value;
	const work = sum(a, "secs");
	const wall = (s.value?.runs || []).reduce((n, r) => n + runSecs(r), 0);
	const cached = sum(a, "cached");
	const fresh = sum(a, "input");
	return [
		{ label: "Agents spawned", icon: "lucide-bot", value: a.length, sub: running.value.length ? `${running.value.length} running now` : `across ${s.value.runs.length} runs` },
		{ label: "Tokens", icon: "lucide-coins", value: num(fresh + sum(a, "output")), sub: `${num(sum(a, "output"))} output · ${num(cached)} cache reads` },
		{ label: "Tool calls", icon: "lucide-terminal", value: num(sum(a, "tools")), sub: `${num(sum(a, "turns"))} model turns` },
		{ label: "Agent time", icon: "lucide-timer", value: dur(work), sub: wall ? `${dur(wall)} wall clock, ${(work / wall).toFixed(1)}× parallel` : "" },
	];
});

function group(by, name) {
	const total = sum(agents.value, "input") + sum(agents.value, "output") || 1;
	const groups = {};
	for (const a of agents.value) (groups[by(a)] ||= []).push(a);
	return Object.entries(groups)
		.map(([key, rows]) => ({ key, rows, name: name(key, rows), live: rows.some((a) => a.state === "running"), tokens: rows.reduce((n, a) => n + tokens(a), 0), share: rows.reduce((n, a) => n + tokens(a), 0) / total }))
		.sort((x, y) => y.tokens - x.tokens);
}

// Reviewer tags read "3 issues (1 high)" or "no issues": total them per round to see the loop converge
const issuesByCard = computed(() => {
	const out = {};
	for (const c of props.cards)
		for (const t of (c.tags || []).filter((t) => !t.old)) {
			const round = t.agent.match(/^review:.*:r(\d+)$/)?.[1];
			if (!round) continue;
			const n = /\b(no|0) issues\b/i.test(t.tag) ? 0 : Number(t.tag.match(/(\d+)\s+issues?/i)?.[1]);
			if (Number.isFinite(n)) ((out[c.id] ||= {})[round] = (out[c.id]?.[round] || 0) + n);
		}
	return out;
});

const tables = computed(() => {
	const title = (id) => props.cards.find((c) => c.id === id)?.title || id;
	return [
		{
			title: "By role",
			cols: ["Role", "Agents", "Tokens", "Tool calls", "Avg time", "Peak context"],
			rows: group((a) => a.role, (k) => k).map((g) => ({ ...g, cells: [g.rows.length, num(g.tokens), num(sum(g.rows, "tools")), dur(sum(g.rows, "secs") / g.rows.length), ctx(peakOf(g.rows))] })),
		},
		{
			title: "By card",
			cols: ["Card", "Agents", "Rounds", "Issues by round", "Tokens"],
			rows: group((a) => a.card || "(whole feature)", (k) => (k === "(whole feature)" ? "Whole feature: architect, integrate, critic" : title(k))).map((g) => ({
				...g,
				cells: [
					g.rows.length,
					Math.max(0, ...g.rows.map((a) => a.round || 0)) || "",
					Object.entries(issuesByCard.value[g.key] || {}).sort().map(([, n]) => n).join(" → "),
					num(g.tokens),
				],
			})),
		},
		{
			title: "Runs",
			cols: ["Run", "Status", "Agents", "Tokens", "Duration"],
			rows: (s.value?.runs || []).map((r) => {
				const rows = agents.value.filter((a) => a.run === r.id);
				return { key: r.id, name: `${r.id} · ${toDate(r.started).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}`, live: r.status === "running", cells: [r.status, r.agents, num(rows.reduce((n, a) => n + tokens(a), 0)), dur(runSecs(r))] };
			}),
		},
		{
			title: "Heaviest agents",
			cols: ["Agent", "Tokens", "Cache reads", "Tool calls", "Time", "Peak context"],
			rows: [...agents.value].sort((x, y) => tokens(y) - tokens(x)).slice(0, 8).map((a) => ({ key: a.id, name: a.label, live: a.state === "running", cells: [num(tokens(a)), num(a.cached), a.tools, dur(a.secs), ctx(a.peak)] })),
		},
	];
});
</script>
