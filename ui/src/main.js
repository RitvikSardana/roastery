import { createApp } from "vue";
import { createRouter, createWebHistory } from "vue-router";
import { FrappeUI } from "frappe-ui";

import App from "./App.vue";
import "./index.css";

const router = createRouter({
	history: createWebHistory(),
	routes: [
		{ path: "/", name: "Hub", component: () => import("./pages/Hub.vue") },
		{ path: "/rules", name: "Rules", component: () => import("./pages/Rules.vue") },
		{ path: "/f/:fid", name: "Board", component: () => import("./pages/Board.vue"), props: true, meta: { scroll: false } },
		{ path: "/:rest(.*)", redirect: "/" },
	],
});

createApp(App).use(router).use(FrappeUI).mount("#app");
