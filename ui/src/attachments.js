import { ref } from "vue";
import { toast } from "frappe-ui";

const MAX_IMAGES = 6;
const MAX_BYTES = 8_000_000;

// Images pasted, dropped or picked into a composer, as data URLs the server's decode_images takes
export function useAttachments() {
	const images = ref([]);
	function addFiles(files) {
		for (const file of files) {
			if (!/^image\/(png|jpeg|gif|webp)$/.test(file.type)) continue;
			if (file.size > MAX_BYTES) {
				toast.error(`${file.name} is over 8 MB`);
				continue;
			}
			if (images.value.length >= MAX_IMAGES) {
				toast.error(`Up to ${MAX_IMAGES} images per message`);
				return;
			}
			const reader = new FileReader();
			reader.onload = () => images.value.length < MAX_IMAGES && images.value.push(reader.result);
			reader.readAsDataURL(file);
		}
	}
	function pick(e) {
		addFiles(e.target.files);
		e.target.value = "";
	}
	function paste(e) {
		const files = [...(e.clipboardData?.files || [])];
		if (files.length) {
			e.preventDefault();
			addFiles(files);
		}
	}
	return { images, addFiles, pick, paste };
}
