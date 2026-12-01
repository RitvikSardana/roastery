import frappeUIPreset from "frappe-ui/tailwind";

/** @type {import('tailwindcss').Config} */
export default {
	presets: [frappeUIPreset],
	content: ["./index.html", "./src/**/*.{vue,js}", "./node_modules/frappe-ui/src/components/**/*.{vue,js,ts}", "./node_modules/frappe-ui/src/utils/**/*.ts"],
};
