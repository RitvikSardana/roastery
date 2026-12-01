import vue from "@vitejs/plugin-vue";
import frappeui from "frappe-ui/vite";
import { defineConfig } from "vite";

const API = process.env.FACTORY_API || "http://127.0.0.1:8766"; // another serve, e.g. a scratch hub for testing

// Built once into dist/, which `board.py serve` hosts. `yarn dev` (port 8768) proxies data to a running serve.
export default defineConfig({
	plugins: [frappeui({ frappeProxy: false, jinjaBootData: false, buildConfig: false }), vue()],
	build: { outDir: "dist", emptyOutDir: true, chunkSizeWarningLimit: 2000 },
	server: {
		port: 8768,
		host: "127.0.0.1",
		proxy: {
			// serve only accepts same-origin POSTs, so present the proxied request as its own
			"/api": { target: API, changeOrigin: true, headers: { origin: API } },
			// same files board.py serves under /f/<fid>/: screenshots and the two review pages
			"^/f/[^/]+/(shots/|architecture\\.html|ui-matrix\\.html)": API,
		},
	},
	optimizeDeps: { exclude: ["frappe-ui"] },
});
