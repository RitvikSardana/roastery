import { ref } from "vue";
import { toast } from "frappe-ui";

import { post } from "./data.js";

// Nudge: the session on the board ended its turn with nothing waiting there; this types a reminder into its pane
export function useNudge(fid, done, body = () => ({})) {
	const nudging = ref(false);
	async function nudge() {
		nudging.value = true;
		try {
			await post(fid(), "nudge", body());
			toast.success("Nudged the roaster");
			done();
		} catch (e) {
			toast.error(e.message);
		}
		nudging.value = false;
	}
	return { nudging, nudge };
}
