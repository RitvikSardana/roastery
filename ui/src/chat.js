import { computed, ref, watch } from "vue";

// The board's poll carries only a chat's latest messages (plus older ones still open). This keeps every message seen
// or fetched for one chat, in order, and fetches earlier ones on request. Works for any chat list with m<n> ids.
//   chat(): the polled list; total(): how many the chat has; load(before): the messages just before that cid;
//   key(): changes when another chat is shown
export function useChatHistory(chat, total, load, key) {
	const seen = ref(new Map());
	const loading = ref(false);
	const num = (m) => +m.cid.slice(1);
	watch(key, () => (seen.value = new Map()));
	watch(chat, (list) => list?.forEach((m) => seen.value.set(m.cid, m)), { immediate: true });
	const all = computed(() => {
		const polled = chat() || [];
		const cids = new Set(polled.map((m) => m.cid));
		// only the poll says what is still open: a message that left it is settled
		const old = [...seen.value.values()].filter((m) => !cids.has(m.cid)).map(({ open, ...m }) => m);
		return [...old, ...polled].sort((a, b) => num(a) - num(b));
	});
	const hidden = computed(() => Math.max(0, (total() ?? 0) - all.value.length));
	async function earlier() {
		// fetch before the oldest message that has no gap after it: an old open message may sit above a gap
		const list = all.value;
		let i = list.length - 1;
		while (i > 0 && num(list[i - 1]) === num(list[i]) - 1) i--;
		loading.value = true;
		try {
			for (const m of await load(list[i]?.cid)) seen.value.set(m.cid, m);
		} finally {
			loading.value = false;
		}
	}
	// a message changed here (a ticked step) that the poll may no longer carry
	const put = (m) => seen.value.set(m.cid, m);
	return { all, hidden, loading, earlier, put };
}
