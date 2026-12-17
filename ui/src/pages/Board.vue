<template>
	<PageHeaderMobile v-if="isMobile" :title="data?.feature || 'Board'">
		<template #prefix><PageHeaderBackButton fallback-route="/" /></template>
		<template #suffix>
			<div class="flex items-center gap-2">
				<Button v-if="data?.state === 'paused'" icon="lucide-play" aria-label="Resume" variant="solid" :loading="pausing" @click="pause(false)" />
				<Button v-else-if="canPause" icon="lucide-pause" aria-label="Pause" variant="ghost" :loading="pausing" @click="pause(true)" />
				<Button icon="lucide-chart-column" aria-label="Agent stats" variant="ghost" @click="statsOpen = true" />
				<Dropdown :options="docs" align="end">
					<Button icon="lucide-file-text" aria-label="Docs: plan and decisions" variant="ghost" />
				</Dropdown>
				<Button v-if="preview" icon="lucide-monitor-play" aria-label="Preview the whole feature" variant="ghost" @click="openUrl(preview)" />
				<Button v-if="videos.length || data?.can_video" icon="lucide-clapperboard" aria-label="Feature videos" variant="ghost" @click="openVideos" />
				<Button v-if="canReady" icon="lucide-git-pull-request-arrow" :aria-label="createLabel" variant="solid" @click="readyOpen = true" />
			</div>
		</template>
	</PageHeaderMobile>
	<PageHeader v-else>
		<!-- left: where you are and how it's going; right: what you can open or do -->
		<div class="flex min-w-0 flex-1 items-center gap-3">
			<Breadcrumbs :items="crumbs" class="min-w-0" data-no-scroll-top />
			<template v-if="data">
				<Badge :label="data.state || 'planning'" :theme="STATE_THEME[data.state || 'planning']" class="flex-none capitalize" />
				<span v-if="context" class="flex-none cursor-default whitespace-nowrap text-sm" :class="context.cls" :title="context.tip">{{ context.text }}</span>
				<Dropdown v-if="data.board" :options="folderMenu" align="start">
					<Button icon="lucide-folder" variant="ghost" size="sm" label="Folder and bench" :tooltip="data.board" class="flex-none" />
				</Dropdown>
				<span v-if="working.length" class="flex flex-none items-center gap-1.5 whitespace-nowrap text-sm text-ink-gray-6">
					<span class="factory-pulse size-1.5 rounded-full bg-surface-blue-6" aria-hidden="true" />{{ working.length }} running
				</span>
				<span v-if="data.compacting" class="flex flex-none items-center gap-1.5 whitespace-nowrap text-sm text-ink-gray-6" :title="COMPACTING_TIP" role="status">
					<span class="lucide-coffee size-3.5" aria-hidden="true" />{{ compacting }}
				</span>
			</template>
		</div>
		<div v-if="data" class="flex flex-none items-center gap-3">
			<Button v-if="data.state === 'paused'" icon="lucide-play" aria-label="Resume" variant="solid" size="sm" :loading="pausing" tooltip="Resume: the roastery carries on from where it paused" @click="pause(false)" />
			<Button v-else-if="canPause" icon="lucide-pause" aria-label="Pause" variant="subtle" size="sm" :loading="pausing" tooltip="Pause: the roastery stops the run, keeps what is done, and waits for Resume" @click="pause(true)" />
			<Button label="Stats" icon-left="lucide-chart-column" variant="subtle" size="sm" @click="statsOpen = true" />
			<Button v-if="preview" label="Preview" icon-left="lucide-monitor-play" variant="subtle" size="sm" title="One site with every change of this feature" @click="openUrl(preview)" />
			<Button v-if="videos.length || data.can_video" :label="videos.length ? 'Videos' : 'Generate video'" icon-left="lucide-clapperboard" variant="subtle" size="sm" @click="openVideos" />
			<Dropdown
				:button="{ label: parked ? `Docs · ${parked}` : 'Docs', iconLeft: 'lucide-file-text', iconRight: 'lucide-chevron-down', variant: 'subtle', size: 'sm' }"
				:options="[...docs, ...reviewLinks, ...(data.live ? [{ label: 'Show terminal', icon: 'lucide-square-terminal', onClick: () => showTerminal() }] : [])]"
				align="end"
			/>
			<Button v-if="canReady" :label="createLabel" icon-left="lucide-git-pull-request-arrow" variant="solid" @click="readyOpen = true" />
		</div>
	</PageHeader>

	<div class="flex h-full min-h-0 flex-col">
		<ErrorMessage v-if="poll.error.value && !data" :message="poll.error.value" class="m-6" />
		<div v-else-if="!data" class="flex gap-3 overflow-hidden p-4 sm:p-6">
			<Skeleton v-for="n in 4" :key="n" class="h-80 w-72 flex-none rounded-5" />
		</div>
		<template v-else>
			<!-- while planning there are no cards yet: then only the Now line -->
			<div v-if="data.cards.length || data.now || (isMobile && context)" class="flex flex-none flex-wrap items-center gap-3 px-4 pt-4 sm:px-6">
				<template v-if="data.cards.length">
					<div class="w-40 flex-none"><Progress :value="pct" size="md" /></div>
					<span class="flex-none text-sm tabular-nums text-ink-gray-5">{{ done }}/{{ data.cards.length }} done</span>
				</template>
				<!-- a phone's header has no room for it -->
				<span v-if="isMobile && context" class="flex-none text-sm" :class="context.cls" :title="context.tip">{{ context.text }}</span>
				<template v-if="isMobile">
				<Dropdown v-if="data.board" :options="folderMenu" align="start">
					<Button icon="lucide-folder" variant="ghost" size="sm" label="Folder and bench" :tooltip="data.board" class="flex-none" />
				</Dropdown>
				</template>
				<!-- what the session is doing right now (its latest command), while it's busy: else the board's last status -->
				<span v-if="data.now" class="flex min-w-0 flex-1 items-center gap-1.5 text-sm text-ink-gray-7 max-sm:basis-full" role="status" :title="data.now.text">
					<LoadingIndicator class="size-3 flex-none" aria-hidden="true" />
					<span class="truncate">Now: {{ data.now.text }}</span>
				</span>
				<span v-else-if="data.status" class="min-w-0 flex-1 truncate text-sm text-ink-gray-5" :title="data.status">{{ data.status }}</span>
				<div class="flex min-w-0 flex-wrap items-center gap-2 sm:ml-auto" aria-label="Chat and pull requests">
					<span v-if="data.ready && !prs.length && !prLinks.length" class="text-sm text-ink-gray-5">Ready: the roastery is splitting this into PRs</span>
					<!-- the chat with the master session: it answers, or passes the work to a PR's session -->
					<Button variant="subtle" size="sm" icon-left="lucide-messages-square" @click="openMaster">
						<span class="flex items-center gap-1.5">
							Chat
							<LoadingIndicator v-if="prWorking(master)" class="size-3" aria-label="The roastery is working on your message" />
							<span v-else-if="prUnread(master, 'master')" class="size-1.5 rounded-full bg-surface-blue-6" aria-label="The roastery replied" />
						</span>
					</Button>
					<Dropdown v-if="prs.length || prLinks.length" :options="prOptions" align="end">
						<Button variant="subtle" size="sm" icon-left="lucide-git-pull-request" icon-right="lucide-chevron-down">
							<span class="flex items-center gap-1.5">
								{{ prCountLabel }}
								<LoadingIndicator v-if="prs.some(prWorking)" class="size-3" aria-label="The roastery is working on your message" />
								<span v-else-if="prs.some(prUnread)" class="size-1.5 rounded-full bg-surface-blue-6" aria-label="The roastery replied" />
							</span>
						</Button>
					</Dropdown>
				</div>
			</div>

			<!-- A session that asks mid-run (`board.py ask`) waits on the answer, so the question sits above the board -->
			<!-- a long question scrolls inside the strip, so the board below stays in reach -->
			<!-- the session waits at something the board has no name for (trust this folder, a login, a dialog): its screen, and keys to answer -->
			<div v-if="data.screen && !permitOn" class="flex-none border-b border-outline-gray-2 px-4 py-4 sm:px-6" role="alert">
				<div class="mx-auto flex max-w-2xl flex-col gap-3">
					<div class="flex items-center gap-1.5 text-xs font-medium text-ink-amber-7">
						<span class="lucide-square-terminal size-3.5" aria-hidden="true" />
						{{ data.screen.trust ? "Claude Code asks whether you trust this project's folder" : "The roastery's terminal is waiting for an answer" }}
					</div>
					<pre class="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-4 bg-surface-gray-2 p-3 font-mono text-xs text-ink-gray-8">{{ data.screen.text }}</pre>
					<div class="flex flex-wrap gap-2">
						<Button v-if="data.screen.trust" label="Trust this folder" variant="solid" :loading="pressing === 'trust'" @click="press('trust')" />
						<template v-else>
							<Button v-for="k in SCREEN_KEYS" :key="k.key" :label="k.label" variant="subtle" :loading="pressing === k.key" @click="press(k.key)" />
						</template>
						<Button label="Show terminal" icon-left="lucide-square-terminal" variant="ghost" @click="showTerminal()" />
					</div>
				</div>
			</div>
			<!-- the session waits on a permission prompt in its terminal: everything stops until someone answers it -->
			<div v-if="permitOn" class="flex-none border-b border-outline-gray-2 px-4 py-4 sm:px-6" role="alert">
				<div class="mx-auto flex max-w-2xl flex-col gap-3">
					<div class="flex items-center gap-1.5 text-xs font-medium text-ink-amber-7">
						<span class="lucide-shield-question size-3.5" aria-hidden="true" />{{ permitOn.asks }} is waiting for your OK to run this
					</div>
					<pre class="max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-4 bg-surface-gray-2 p-3 font-mono text-sm text-ink-gray-8">{{ permitOn.permit }}</pre>
					<div class="flex gap-2">
						<Button label="Allow once" variant="solid" :loading="permitting === true" @click="permit(true)" />
						<Button label="Deny" variant="subtle" :loading="permitting === false" @click="permit(false)" />
						<Button label="Show terminal" icon-left="lucide-square-terminal" variant="ghost" @click="showTerminal(permitOn.body)" />
					</div>
				</div>
			</div>
			<!-- Claude Code could not reach the model (a usage limit, a lost connection, an expired login): the session waits -->
			<div v-if="errorOn" class="flex-none border-b border-outline-gray-2 px-4 py-3 sm:px-6" role="alert">
				<div class="mx-auto flex max-w-2xl flex-col gap-1">
					<div class="flex items-center gap-1.5 text-xs font-medium text-ink-amber-7">
						<span class="lucide-circle-pause size-3.5" aria-hidden="true" />{{ errorOn.name }} stopped
					</div>
					<p class="break-words text-sm text-ink-gray-8">{{ errorOn.error.text }}</p>
					<p class="text-sm text-ink-gray-5">{{ errorOn.error.login ? "Log in again in its terminal, then send it a message." : "The board tells it to carry on every few minutes by itself. Try again does it now." }}</p>
					<div class="mt-2 flex gap-2">
						<Button v-if="!errorOn.error.login" label="Try again" icon-left="lucide-rotate-cw" variant="solid" :loading="nudging" @click="nudge" />
						<Button label="Show terminal" icon-left="lucide-square-terminal" variant="ghost" @click="showTerminal(errorOn.body)" />
					</div>
				</div>
			</div>
			<!-- the session died (a reboot, a closed terminal) with work still waiting: one click brings it back -->
			<div v-if="stoppedOn" class="flex-none border-b border-outline-gray-2 px-4 py-4 sm:px-6" role="alert">
				<div class="mx-auto flex max-w-2xl flex-wrap items-center gap-x-4 gap-y-3 rounded-4 bg-surface-gray-2 px-4 py-3">
					<span class="lucide-power-off size-4 flex-none text-ink-gray-6" aria-hidden="true" />
					<div class="min-w-48 flex-1">
						<p class="text-base text-ink-gray-8">{{ stoppedOn.name }} has stopped.</p>
						<p class="mt-0.5 text-sm text-ink-gray-6">Resume it to carry on with what waits here.</p>
						<ErrorMessage :message="reviveError" class="mt-1" />
					</div>
					<Button label="Resume session" variant="solid" :loading="reviving" @click="revive" />
				</div>
			</div>
			<div v-if="data.cards.length && openAsk.length" class="max-h-[65vh] flex-none overflow-y-auto border-b border-outline-gray-2 px-4 sm:px-6" :class="askCollapsed ? 'py-2.5' : 'py-5'">
				<!-- amber marks it as waiting on the user; a tinted strip turned the options and answer box muddy in dark mode.
				     It folds to this one line; a new question opens it again -->
				<button
					type="button"
					class="mx-auto flex w-full max-w-2xl items-center gap-1.5 rounded-3 text-left text-xs font-medium text-ink-amber-7 focus-visible:ring-2 focus-visible:ring-outline-gray-3"
					:class="!askCollapsed && 'mb-4'"
					:aria-expanded="!askCollapsed"
					@click="collapsedAsk = askCollapsed ? null : openAsk[0].qid"
				>
					<span class="size-1.5 flex-none rounded-full bg-surface-amber-5" aria-hidden="true" />
					<span class="flex-none">Waiting on you</span>
					<span v-if="askCollapsed" class="min-w-0 truncate font-normal text-ink-gray-6">· {{ plainQuestion(openAsk[0]) }}</span>
					<span class="ml-auto size-4 flex-none text-ink-gray-5" :class="askCollapsed ? 'lucide-chevron-down' : 'lucide-chevron-up'" aria-hidden="true" />
					<span class="sr-only">{{ askCollapsed ? "Show the question" : "Hide the question" }}</span>
				</button>
				<!-- A card's question is answered in its thread; the strip only points there -->
				<button
					v-if="!askCollapsed && openAsk[0].card"
					type="button"
					class="mx-auto flex max-w-2xl items-center gap-2 text-left text-sm text-ink-amber-8 hover:underline"
					@click="openCard(openAsk[0].card)"
				>
					<span class="lucide-message-circle-question size-4 flex-none" aria-hidden="true" />
					The roastery is waiting on your answer in {{ data.cards.find((c) => c.id === openAsk[0].card)?.title || openAsk[0].card }}
				</button>
				<Interview v-else-if="!askCollapsed" :fid="fid" :interview="openAsk" :brief="false" class="mx-auto max-w-2xl" @answered="poll.reload" @thread="openThread" />
			</div>

			<div v-if="!data.cards.length" class="min-h-0 flex-1 overflow-y-auto">
				<div class="mx-auto flex max-w-2xl flex-col gap-6 px-4 py-8 sm:px-6">
					<Interview v-if="data.interview?.length" :fid="fid" :interview="data.interview" :started="data.no_show ? null : data.started" :live="data.live" :plan-shared="!!data.plan" @answered="poll.reload" @thread="openThread" />
					<div v-else class="flex flex-col items-center gap-2 rounded-5 border border-dashed border-outline-gray-2 px-6 py-14 text-center">
						<span class="lucide-kanban size-6 text-ink-gray-4" aria-hidden="true" />
						<div class="text-base font-medium text-ink-gray-8">No cards yet</div>
						<p class="text-sm text-ink-gray-5">The roastery adds a card per piece of work when it scopes the feature.</p>
					</div>
					<PlanDocs v-if="data.final_plan || data.plan" :final-plan="data.final_plan" :plan="data.plan" />
					<!-- under the plan: the session is reading it, until it asks something or writes the final plan -->
					<div v-if="readingPlan" class="flex items-center gap-2 text-sm text-ink-gray-5" role="status">
						<LoadingIndicator class="size-4" />
						Reading your plan with the code. It asks here about anything open or contradicting.
					</div>
					<!-- The hub opens a terminal with the session once the brief is in; this is the way round when it couldn't,
					     or when every answer is in and no session is left to read them -->
					<div v-if="data.state === 'planning' && data.project && orphaned && data.interview.length > 1 && !data.started?.error" class="flex flex-col items-center gap-3 text-center">
						<p class="text-sm text-ink-gray-6">No roastery session is on this board, so nothing is reading your answers.</p>
						<div v-if="!uploading" class="flex gap-2">
							<Button label="Continue planning" variant="solid" :loading="resuming" @click="resume" />
							<Button label="Upload a plan" icon-left="lucide-file-text" @click="uploading = true" />
						</div>
						<SharePlan v-else class="w-full text-left" :fid="fid" cancel-label="Cancel" @shared="afterUpload" @cancel="uploading = false" />
					</div>
					<div v-else-if="data.state === 'planning' && data.project && orphaned" class="flex flex-col items-center gap-2 text-center">
						<!-- a session that never reported: its terminal says why, and the board can't see into it -->
						<template v-if="data.no_show">
							<p class="max-w-lg text-sm text-ink-gray-8">The roaster has not reported in.</p>
							<p class="max-w-lg text-sm text-ink-gray-6">
								Look at its terminal. It may wait at a prompt (trust this folder, a login). If it says it doesn't know <code>/roastery:build</code>, enable the Roastery plugin with <code>/plugin</code> and restart Claude Code.
							</p>
							<Button v-if="data.started?.pane" label="Show terminal" icon-left="lucide-square-terminal" @click="showTerminal()" />
							<Button label="Start again" variant="solid" :loading="resuming" @click="resume" />
							<p class="text-sm text-ink-gray-6">Or start it yourself:</p>
						</template>
						<p v-else class="text-sm text-ink-gray-6">
							{{ data.started?.error ? `The terminal didn't open (${data.started.error}).` : "" }} Start the roastery yourself. It asks the rest of its questions here:
						</p>
						<div class="flex max-w-full items-center gap-2 rounded-4 bg-surface-gray-2 py-1 pl-3 pr-1">
							<code class="min-w-0 break-all py-1 text-left text-sm text-ink-gray-8">{{ startCmd }}</code>
							<Button icon="lucide-copy" aria-label="Copy command" variant="ghost" size="sm" @click="copyStart" />
						</div>
					</div>
				</div>
			</div>

			<!-- The board owns horizontal overflow, each column its own vertical overflow (frappe-ui's Deals recipe) -->
			<div v-else ref="boardEl" class="min-h-0 flex-1 overflow-x-auto overflow-y-hidden">
				<div class="flex h-full select-none gap-3 p-4 sm:px-6" role="list" aria-label="Board columns">
					<section
						v-for="(col, ci) in columns"
						:key="col"
						role="listitem"
						:aria-label="col"
						class="flex min-h-0 w-72 flex-none flex-col rounded-6 bg-surface-gray-1 dark:border dark:bg-transparent"
					>
						<header class="flex flex-none items-center gap-2 px-3 pt-3">
							<span :class="[COLUMN_ICONS[col], 'size-4 text-ink-gray-5']" aria-hidden="true" />
							<h3 class="text-sm font-medium text-ink-gray-8">{{ col }}</h3>
							<span class="text-sm tabular-nums text-ink-gray-5">{{ lists[col].length }}</span>
						</header>
						<!-- Cards carry the padding, not the column, so their shadows aren't clipped. The top 12px fades: at rest
						     it's only padding, and a scrolled card fades out under the heading instead of being cut -->
						<ScrollArea :ref="(r) => (columnRefs[ci] = r)" class="min-h-0 flex-1 [mask-image:linear-gradient(to_bottom,transparent,#000_12px)]">
							<TransitionGroup name="cards" tag="div" class="flex min-h-16 flex-col gap-2 px-2 pb-2 pt-3">
								<div
									v-for="c in lists[col]"
									:key="c.id"
									class="shrink-0"
									data-card
									:data-dragging="c.id === drag.id ? '' : null"
									@pointerdown="onCardPointerDown($event, col, c.id)"
									@dragstart.prevent
									@contextmenu="drag.active && $event.preventDefault()"
								>
									<!-- The dragged card leaves an empty slot in place; the ghost carries its face -->
									<div v-if="c.id === drag.id" class="rounded-6 border-2 border-dashed border-outline-gray-2 bg-surface-gray-2" :style="{ height: `${drag.height}px` }" />
									<button
										v-else
										type="button"
										class="w-full cursor-grab rounded-6 border bg-surface-elevation-1 p-3 text-left transition hover:shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
										:class="selected?.id === c.id ? 'border-outline-gray-4' : 'border-outline-gray-1'"
										@click="!drag.active && openCard(c.id)"
									>
										<BoardCard :card="c" :fid="fid" />
									</button>
								</div>
							</TransitionGroup>
						</ScrollArea>
					</section>
				</div>
			</div>
		</template>
	</div>

	<!-- The lifted card: a fixed ghost following the pointer; it ignores pointer events so hit-testing sees the board -->
	<Teleport to="body">
		<div
			v-if="dragged"
			class="pointer-events-none fixed left-0 top-0 z-50 will-change-transform"
			:class="drag.settling && 'transition-transform duration-150 ease-out'"
			:style="{ width: `${drag.width}px`, transform: `translate(${drag.x}px, ${drag.y}px)` }"
		>
			<div class="drag-ghost rounded-6 border border-outline-gray-1 bg-surface-elevation-1 p-3 transition-[transform,box-shadow] duration-150 ease-out" :class="!drag.settling && 'rotate-2 scale-[1.02] shadow-xl'">
				<BoardCard :card="dragged" :fid="fid" />
			</div>
		</div>
	</Teleport>

	<Teleport to="body">
		<Transition name="panel" :duration="{ enter: 560, leave: 340 }">
			<CardPanel v-if="selected" :card="selected" :asks="openAsk.filter((q) => q.card === selected.id)" :fid="fid" :columns="columns" :run="{ state: data.state, status: data.status }" :live="!!data.live" @close="closeCard" @changed="poll.reload" />
			<PrPanel v-else-if="selectedPr" :pr="selectedPr" :all-cards="data.cards" :fid="fid" :run-url="data.run_url || ''" :board-live="!!data.live" :step="data.step" :idle="data.idle" :compacting="data.compacting" :permit="!!data.permit" @close="closeCard" @open-card="openCard" @changed="poll.reload" />
			<PrPanel v-else-if="data && route.query.chat" master :pr="master" :all-cards="data.cards" :fid="fid" :board-live="!!data.live" :step="data.step" :turn="data.turn" :idle="data.idle" :compacting="data.compacting" :permit="!!data.permit" @close="closeCard" @open-pr="openPr" @changed="poll.reload" />
			<PrPanel
				v-else-if="data && route.query.video"
				master
				kind="video"
				:pr="videoChat"
				:all-cards="data.cards"
				:fid="fid"
				bare
				@close="closeCard"
				@changed="poll.reload"
			>
				<template #actions><Button label="New video" icon-left="lucide-plus" variant="solid" :disabled="!data.can_video" :tooltip="data.can_video ? '' : 'A video can be made once every card is Done'" @click="newVideo = true" /></template>
				<template #top><VideoList v-model:creating="newVideo" :fid="fid" :items="videos" :chat="videoChat.chat || []" :session="videoChat.session || {}" :can-video="!!data.can_video" :presets="data.video_presets || []" @changed="poll.reload" /></template>
			</PrPanel>
			<QuestionThread v-else-if="selectedThread" :question="selectedThread" :fid="fid" :live="data.live" :idle="data.idle" :compacting="data.compacting" @close="closeCard" @changed="poll.reload" />
		</Transition>
	</Teleport>
	<StatsDialog v-model:open="statsOpen" :fid="fid" :cards="data?.cards || []" />
	<DecisionsDialog v-model:open="notesOpen" :fid="fid" :notes="data?.notes" @changed="poll.reload" />
	<Dialog v-model:open="planOpen" size="3xl" title="Plan" :description="data?.final_plan ? 'The plan the cards come from' : 'Your plan, as you shared it'">
		<PlanDocs :final-plan="data?.final_plan" :plan="data?.plan" />
	</Dialog>
	<ChangeBenchDialog v-model:open="benchOpen" :fid="fid" @done="poll.reload" />
	<ReadyDialog v-if="data" v-model:open="readyOpen" :fid="fid" :prs="prs" :cards="data.cards" :own-app="ownApp" @done="poll.reload" />
</template>

<script setup>
import { computed, h, onBeforeUnmount, onUnmounted, reactive, ref, watch, watchEffect } from "vue";
import { useLocalStorage } from "@vueuse/core";
import { useRoute, useRouter } from "vue-router";
import {
	Badge,
	Breadcrumbs,
	Button,
	Dialog,
	Dropdown,
	ErrorMessage,
	LoadingIndicator,
	PageHeader,
	PageHeaderBackButton,
	PageHeaderMobile,
	Progress,
	ScrollArea,
	Skeleton,
	Tooltip,
	toast,
} from "frappe-ui";

import BoardCard from "../components/BoardCard.vue";
import CardPanel from "../components/CardPanel.vue";
import DecisionsDialog from "../components/DecisionsDialog.vue";
import Interview from "../components/Interview.vue";
import PlanDocs from "../components/PlanDocs.vue";
import SharePlan from "../components/SharePlan.vue";
import PrPanel from "../components/PrPanel.vue";
import QuestionThread from "../components/QuestionThread.vue";
import ChangeBenchDialog from "../components/ChangeBenchDialog.vue";
import ReadyDialog from "../components/ReadyDialog.vue";
import VideoList from "../components/VideoList.vue";
import StatsDialog from "../components/StatsDialog.vue";
import { COLUMN_ICONS, COMPACTING_TIP, PR_STATE, STATE_THEME, compactingLine, isMobile, pageTitle, post, prLabel, usePoll } from "../data.js";
import { useNudge } from "../nudge.js";
const compacting = compactingLine();

const props = defineProps({ fid: { type: String, required: true } });
const route = useRoute();
const router = useRouter();

const poll = usePoll(() => `/api/f/${props.fid}`);
const data = computed(() => poll.data.value);
// the browser tab names the feature, so several boards open side by side tell apart
watchEffect(() => (pageTitle.value = data.value?.feature ? `${data.value.feature} · Roastery` : "Roastery"));
onUnmounted(() => (pageTitle.value = "Roastery"));
// the folder the board's files are in: the icon's tooltip shows it, a click copies it
// the sidebar's Change bench opens it with ?bench=1
const benchOpen = computed({ get: () => !!route.query.bench, set: (on) => router.replace({ query: on ? { bench: 1 } : {} }) });
const folderMenu = computed(() => [
	{ label: "Copy folder path", icon: "lucide-copy", onClick: copyFolder },
	{ label: "Change bench…", icon: "lucide-folder-input", onClick: () => (benchOpen.value = true) },
]);
const copyFolder = () => navigator.clipboard.writeText(data.value.board).then(() => toast.success("Folder path copied"), () => toast.error("Could not copy the path"));
// how full the session's context is; no percentage, the limit differs by model
const context = computed(() => {
	const c = data.value?.context;
	if (!c?.tokens) return null;
	const times = c.compactions ? ` It has compacted ${c.compactions} time${c.compactions === 1 ? "" : "s"} so far.` : "";
	return {
		text: `${Math.round(c.tokens / 1000)}k context`,
		cls: c.tokens > 150000 ? "text-ink-amber-7" : "text-ink-gray-5",
		tip: `How much the roastery's session is holding in memory. It compacts (summarises) near the limit and can forget details.${times}`,
	};
});
const openAsk = computed(() => (data.value?.interview || []).filter((q) => q.a === undefined));
const collapsedAsk = ref(null); // the qid the user folded away; the next question shows open
const askCollapsed = computed(() => !!openAsk.value.length && collapsedAsk.value === openAsk.value[0].qid);
const plainQuestion = (q) => q.q.split("\n")[0].replace(/[*_`#>]/g, "").trim();
const columns = computed(() => data.value?.columns || Object.keys(COLUMN_ICONS));
const byColumn = computed(() =>
	Object.fromEntries(columns.value.map((col) => [col, (data.value?.cards || []).filter((c) => c.column === col)])),
);
const done = computed(() => byColumn.value.Done?.length || 0);
const pct = computed(() => Math.round((done.value / (data.value?.cards.length || 1)) * 100));
const working = computed(() => (data.value?.cards || []).flatMap((c) => c.working || []));
const crumbs = computed(() => [{ label: "Features", route: "/" }, { label: data.value?.feature || props.fid, route: route.path }]);

// Architecture: the published Artifact when there is one, else the local copy. UI matrix: always the local copy.
// GitHub PR links go in the "pull requests" dropdown instead, unless the board tracks that PR itself.
const isPr = (l) => /\/pull\/\d+/.test(l.url);
const LINK_ICONS = { Architecture: "lucide-network", "UI matrix": "lucide-layout-grid" };
const openUrl = (url) => window.open(url, "_blank", "noopener");
// One site with every app of the feature on its feature branch, built by the hub on the first click; a link a
// session recorded as Preview (`cli link --label Preview`) wins. A PR's own preview is in its menu
const preview = computed(() => (data.value?.links || []).find((l) => l.label === "Preview")?.url || (data.value?.cards?.length ? `/preview/${props.fid}` : null));
const reviewLinks = computed(() => {
	const links = (data.value?.links || []).filter((l) => !isPr(l) && l.label !== "Preview");
	const local = { "architecture.html": "Architecture", "ui-matrix.html": "UI matrix" };
	const out = links.map((l) => ({ ...l, icon: LINK_ICONS[l.label] || "lucide-link" }));
	for (const page of data.value?.pages || []) {
		const own = { label: local[page], url: `/f/${props.fid}/${page}`, icon: LINK_ICONS[local[page]] };
		const at = out.findIndex((l) => l.label === local[page]);
		// the local UI matrix takes pinned comments, the published one can't reach the board
		if (at < 0) out.push(own);
		else if (page === "ui-matrix.html") out[at] = own;
	}
	return out.map((l) => ({ ...l, onClick: () => openUrl(l.url) }));
});
const prs = computed(() => data.value?.prs || []);
const prCountLabel = computed(() => {
	const n = prs.value.length + prLinks.value.length;
	return `${n} pull request${n > 1 ? "s" : ""}`;
});
// Each tracked PR is a row with its state badge, grouped by the repo it's in; its actions open in a submenu
const ownApp = computed(() => data.value?.apps?.[0] || data.value?.app || data.value?.project?.split("/").pop() || "This app");
const prOptions = computed(() => {
	const groups = new Map();
	const list = prs.value;
	const ordered = [];
	const add = (p) => ordered.includes(p) || (ordered.push(p), list.filter((x) => x.on === p.key).forEach(add));
	list.filter((p) => !list.some((x) => x.key === p.on)).forEach(add);
	list.forEach(add); // a broken stack still lists every PR
	for (const [repo, url, option] of [...ordered.map((p) => [p.repo, p.url, prOption(p)]), ...prLinks.value.map((l) => [null, l.url, l])]) {
		const app = repo || url?.match(/github\.com\/[^/]+\/([^/]+)\/pull\//)?.[1] || ownApp.value;
		if (!groups.has(app)) groups.set(app, []);
		groups.get(app).push(option);
	}
	return [...groups].map(([group, options]) => ({ key: group, group, options }));
});
// A PR chat's state for its row: the user wrote last and the roastery is on it (or will be), or the roastery replied since
// the user last opened that chat. Seen times are per browser; a board's first visit counts everything before it as seen.
const prWorking = (p) => !!p.chat?.some((m) => m.open);
const prSeen = useLocalStorage("factory-pr-seen", {});
if (prSeen.value[props.fid] === undefined) prSeen.value = { ...prSeen.value, [props.fid]: new Date().toISOString() };
const prUnread = (p, id = p.key) => {
	const last = p.chat?.at(-1);
	if (!last || last.by !== "factory" || ["merged", "closed"].includes(p.state)) return false;  // a finished PR has nothing left to read up on
	const seen = [prSeen.value[props.fid], prSeen.value[`${props.fid}/${id}`]].filter(Boolean).sort().at(-1);
	return !seen || new Date(last.at) > new Date(seen);
};
// the board's own chat, with the master session
const master = computed(() => data.value?.master || { key: "master", title: "Chat with the orchestrator", chat: [] });
const openMaster = () => router.replace({ query: { chat: 1 } });
// the feature's videos, with the chat of the session that makes them
const videoChat = computed(() => data.value?.video || { key: "main", title: "Feature videos", chat: [], session: { live: true } });
const videos = computed(() => data.value?.video?.items || []);
const newVideo = ref(false);
const openVideos = () => router.replace({ query: { video: 1 } });
// how far up its stack a PR sits: 0 for one on the base branch
const stackDepth = (p, n = 0) => {
	const below = p.on && n < 10 && prs.value.find((x) => x.key === p.on);
	return below ? 1 + stackDepth(below, n + 1) : 0;
};
function prOption(p) {
	const depth = stackDepth(p);
	const state = p.undraft ? { label: "Marking ready", theme: "blue" } : PR_STATE[p.state] || { label: p.state };
	return {
		label: prLabel(p),
		icon: { merged: "lucide-git-merge", closed: "lucide-git-pull-request-closed" }[p.state] || "lucide-git-pull-request",
		slots: {
			label: () =>
				h("span", { class: "flex min-w-0 flex-col gap-0.5" }, [h("span", { class: "flex min-w-0 items-center gap-2" }, [
					depth > 0 &&
						h("span", {
							class: "lucide-corner-down-right size-3.5 flex-none text-ink-gray-5",
							style: { marginLeft: `${(depth - 1) * 0.75}rem` },
							title: `Stacked on ${prLabel(prs.value.find((x) => x.key === p.on))}`,
						}),
					// capped so a long title truncates on a phone and its badge stays in view
					h("span", { class: "max-w-[calc(100vw-9rem)] truncate sm:max-w-md" }, prLabel(p)),
					h(Badge, { label: state.label, theme: state.theme, size: "sm", class: "flex-none" }),
					prWorking(p)
						? h(LoadingIndicator, { class: "size-3 flex-none", title: p.chat.some((m) => m.open && m.dispatched) ? "Working on your message" : "Your message is waiting for the roastery" })
						: prUnread(p) && h("span", { class: "size-1.5 flex-none rounded-full bg-surface-blue-6", title: "The roastery replied" }),
				]),
					// why it needs the user, right where the badge is
					p.state === "needs-you" && p.needs && h("span", { class: "max-w-[calc(100vw-6rem)] whitespace-normal text-xs leading-snug text-ink-amber-7 sm:max-w-lg" }, p.needs),
				]),
		},
		submenu: [
			{ label: "Open chat", icon: "lucide-message-square", onClick: () => openPr(p.key) },
			p.url && { label: "Open on GitHub", icon: "lucide-external-link", onClick: () => openUrl(p.url) },
			p.branch && (p.state !== "planned" || p.number) && !["merged", "closed"].includes(p.state) && { label: "Preview this PR alone", icon: "lucide-monitor-play", onClick: () => openUrl(`/preview/${props.fid}/${p.key}`) },
			p.state === "draft" && !p.undraft && prBuilt(p) && { label: "Mark ready for review", icon: "lucide-check", onClick: () => markPrReady(p) },
		].filter(Boolean),
	};
}
const prLinks = computed(() =>
	(data.value?.links || [])
		.filter((l) => isPr(l) && !prs.value.some((p) => p.url === l.url))
		.map((l) => ({ label: l.label.replace(/^PR\s+/i, ""), url: l.url, icon: "lucide-git-pull-request", onClick: () => window.open(l.url, "_blank", "noopener") })),
);
// Once every card is Done, until each planned PR is created (or to retry one that failed)
const prsToCreate = computed(() => prs.value.filter((p) => ["planned", "failed"].includes(p.state)));
const canReady = computed(
	() => data.value?.cards.length && done.value === data.value.cards.length && !prLinks.value.length && (prs.value.length ? prsToCreate.value.length : !data.value.ready),
);
// planned PRs that are already open on GitHub (the feature adds to them) are updated, not created
const createLabel = computed(() => {
	const todo = prsToCreate.value;
	return `${todo.length && todo.every((p) => p.number || p.url) ? "Update" : "Create"} ${todo.length === 1 ? "PR" : "PRs"}`;
});
// a draft can go to review once the cards it ships are built
const prBuilt = (p) => (p.cards || []).every((id) => data.value.cards.find((c) => c.id === id)?.column === "Done");
const orphaned = computed(() => {
	const qs = data.value.interview || [];
	if (!qs.length || qs.some((q) => q.a === undefined)) return false;
	return qs.length === 1 ? !data.value.started || !!data.value.started.error || !!data.value.no_show : !data.value.live;
});
const startCmd = computed(() => {
	// as board.py's feature_ask: the name, its apps, and any it installs first
	const d = data.value;
	const apps = d.apps || (d.app ? [d.app] : []);
	const install = d.install?.length ? `; install ${d.install.join(", ")} on this bench first` : "";
	const ask = `${d.feature}${apps.length ? ` (app${apps.length > 1 ? "s" : ""}: ${apps.join(", ")}${install})` : ""}`.replace(/["\\$`]/g, "");
	return `cd "${data.value.project}" && claude "/roastery:build ${ask}"`;
});
async function copyStart() {
	try {
		await navigator.clipboard.writeText(startCmd.value);
		toast.success("Copied");
	} catch {
		toast.error("Couldn't copy; select the command instead");
	}
}
const readyOpen = ref(false);
// A session runs out of sight in tmux. On a Mac the hub opens a window on it; elsewhere the command to see it is copied.
async function showTerminal(body = {}) {
	try {
		const { attach } = await post(props.fid, "show", body);
		if (!attach) return toast.success("A terminal window opened on the session");
		navigator.clipboard?.writeText(attach).catch(() => {});
		toast.success(`Copied. In a terminal on the board's machine, run: ${attach}`);
	} catch (e) {
		toast.error(e.message);
	}
}
// keys typed into the session's terminal, under the screen the board shows (press in board.py)
const SCREEN_KEYS = [
	{ key: "1", label: "1" },
	{ key: "2", label: "2" },
	{ key: "up", label: "↑" },
	{ key: "down", label: "↓" },
	{ key: "enter", label: "Enter" },
	{ key: "esc", label: "Esc" },
];
const pressing = ref(null);
async function press(key) {
	pressing.value = key;
	try {
		await post(props.fid, "key", { key });
		poll.reload();
	} catch (e) {
		toast.error(e.message);
	}
	pressing.value = null;
}
const permitting = ref(null);
async function permit(allow) {
	permitting.value = allow;
	try {
		await post(props.fid, "permit", { allow, ...permitOn.value.body });
		poll.reload();
	} catch (e) {
		toast.error(e.message);
	}
	permitting.value = null;
}
// a session that stopped with work waiting; the notice goes away once the resumed one is live
// every session here: the board's, then each chat that has its own. The strips at the top show one at a time
const sessions = computed(() => [
	{ name: "The roastery's session on this board", asks: "The roastery", body: {}, permit: data.value.permit, stopped: data.value.stopped, error: data.value.error },
	...prs.value.filter((p) => p.session).map((p) => ({ name: `The session of ${prLabel(p)}`, asks: `The session of ${prLabel(p)}`, body: { pr: p.key }, ...p.session })),
	...(data.value.video?.session ? [{ name: "The video session", asks: "The video session", body: { video: 1 }, ...data.value.video.session }] : []),
]);
const permitOn = computed(() => sessions.value.find((s) => s.permit));
const errorOn = computed(() => sessions.value.find((s) => s.error));
const { nudging, nudge } = useNudge(() => props.fid, () => poll.reload(), () => errorOn.value?.body || {});
const stoppedOn = computed(() => sessions.value.find((s) => s.stopped));
const reviving = ref(false);
const reviveError = ref("");
async function revive() {
	reviving.value = true;
	reviveError.value = "";
	try {
		await post(props.fid, "revive", stoppedOn.value.body);
		poll.reload();
	} catch (e) {
		reviveError.value = e.message;
	}
	reviving.value = false;
}
const statsOpen = ref(false);
// Pause: the session stops the run and waits. Offered while something can run: a build, or a session on the board.
const canPause = computed(() => ["running", "working"].includes(data.value?.state) || (data.value?.live && data.value?.state !== "done"));
const pausing = ref(false);
async function pause(on) {
	pausing.value = true;
	try {
		await post(props.fid, on ? "pause" : "unpause", {});
		toast.success(on ? "Paused. The roastery stops the run and waits for Resume." : "Resumed");
		poll.reload();
	} catch (e) {
		toast.error(e.message);
	} finally {
		pausing.value = false;
	}
}
const notesOpen = ref(false);
const parked = computed(() => (data.value?.notes || []).filter((n) => n.kind === "parked").length);
const planOpen = ref(false);
// the Docs menu: what was written down for this feature
const docs = computed(() => [
	...(data.value?.final_plan || data.value?.plan ? [{ label: "Plan", icon: "lucide-scroll-text", onClick: () => (planOpen.value = true) }] : []),
	{ label: parked.value ? `Decisions · ${parked.value} parked` : "Decisions", icon: "lucide-list-checks", onClick: () => (notesOpen.value = true) },
]);
const readingPlan = computed(
	() => !!data.value?.plan && !data.value.final_plan && data.value.live && (data.value.interview || []).every((q) => q.a !== undefined),
);
// a planning board no session is on: start one to continue, or hand it a plan (which starts one too)
const uploading = ref(false);
const resuming = ref(false);
async function resume() {
	resuming.value = true;
	try {
		await post(props.fid, "resume", {});
		poll.reload();
	} catch (e) {
		toast.error(e.message);
	} finally {
		resuming.value = false;
	}
}
function afterUpload() {
	uploading.value = false;
	poll.reload();
}
async function markPrReady(p) {
	try {
		await post(props.fid, "pr-ready", { key: p.key });
		toast.success(`${prLabel(p)}: the roastery marks it ready and starts the PR loop`);
	} catch (e) {
		toast.error(e.message);
	}
	poll.reload();
}

const selected = computed(() => data.value?.cards.find((c) => c.id === route.query.card));
const openCard = (id) => router.replace({ query: { card: id } });
const closeCard = () => router.replace({ query: {} });
const selectedPr = computed(() => prs.value.find((p) => p.key === route.query.pr));
const openPr = (key) => router.replace({ query: { pr: key } });
// an open chat reads every reply as it lands
watch(
	() => (selectedPr.value ? [selectedPr.value.key, selectedPr.value.chat?.at(-1)?.at] : route.query.chat && ["master", master.value.chat?.at(-1)?.at]),
	(v) => v && (prSeen.value = { ...prSeen.value, [`${props.fid}/${v[0]}`]: new Date(Math.max(Date.now(), new Date(v[1] || 0))).toISOString() }), // the VM clock can run ahead
	{ immediate: true },
);
const selectedThread = computed(() => data.value?.interview?.find((q) => q.qid === route.query.thread));
const openThread = (qid) => router.replace({ query: { thread: qid } });

/* Drag and drop, ported from frappe-ui's Deals recipe. A mouse lifts a card after 4px of movement; a touch
   lifts after holding still for 250ms (drifting earlier stays a scroll). The dragged card never leaves its
   list: it shows as an empty slot that live-reorders under the pointer (FLIP) while a ghost follows the
   pointer. Mid-drag the lists are frozen as card ids, so a poll doesn't reshuffle the board under you. */
const LIFT_DELAY = 250; // ms a touch must hold still before it becomes a drag
const DRIFT_TOLERANCE = 8; // px a held touch may drift before it counts as a scroll
const MOUSE_THRESHOLD = 4; // px a mouse must move before the drag starts
const EDGE = 48; // px-wide edge zones that auto-scroll
const SETTLE_MS = 150; // ms the ghost glides onto its slot on release

const boardEl = ref(null);
const columnRefs = []; // per-column ScrollArea, by column index
const pointer = { x: 0, y: 0 };
let pending = null; // a pointerdown that may still become a drag
let rafId = 0;
let settleTimer = 0;
const drag = reactive({ active: false, settling: false, id: null, from: null, layout: null, overCol: 0, width: 0, height: 0, offsetX: 0, offsetY: 0, x: 0, y: 0 });

const cardsById = computed(() => Object.fromEntries((data.value?.cards || []).map((c) => [c.id, c])));
const lists = computed(() =>
	drag.layout ? Object.fromEntries(columns.value.map((col) => [col, drag.layout[col].map((id) => cardsById.value[id]).filter(Boolean)])) : byColumn.value,
);
const dragged = computed(() => drag.active && cardsById.value[drag.id]);

function locate() {
	for (const col of columns.value) {
		const index = drag.layout[col].indexOf(drag.id);
		if (index !== -1) return { col, index };
	}
	return null;
}

function onCardPointerDown(event, col, id) {
	if (drag.active || pending) return;
	if (event.pointerType === "mouse" && event.button !== 0) return;
	pointer.x = event.clientX;
	pointer.y = event.clientY;
	const mouse = event.pointerType === "mouse";
	pending = { col, id, el: event.currentTarget, startX: event.clientX, startY: event.clientY, mouse, timer: mouse ? 0 : setTimeout(lift, LIFT_DELAY) };
	window.addEventListener("pointermove", onPointerMove);
	window.addEventListener("pointerup", onPointerUp);
	window.addEventListener("pointercancel", onPointerCancel);
}

function lift() {
	const { col, id, el, timer } = pending;
	clearTimeout(timer);
	pending = null;
	const rect = el.getBoundingClientRect();
	drag.layout = Object.fromEntries(columns.value.map((c) => [c, byColumn.value[c].map((card) => card.id)]));
	drag.id = id;
	drag.from = locate();
	drag.overCol = columns.value.indexOf(col);
	Object.assign(drag, { width: rect.width, height: rect.height, offsetX: pointer.x - rect.left, offsetY: pointer.y - rect.top, x: rect.left, y: rect.top, active: true });
	// the gesture is ours now: only a non-passive touchmove stops the browser from scrolling (which would cancel the drag)
	window.addEventListener("touchmove", preventScroll, { passive: false });
	navigator.vibrate?.(10);
	rafId = requestAnimationFrame(tick);
}

function onPointerMove(event) {
	pointer.x = event.clientX;
	pointer.y = event.clientY;
	if (!pending) return;
	const drift = Math.hypot(event.clientX - pending.startX, event.clientY - pending.startY);
	if (pending.mouse) drift > MOUSE_THRESHOLD && lift();
	else if (drift > DRIFT_TOLERANCE) cancelPending(); // the finger is scrolling, not holding
}

// Every frame, not just on pointermove: a pointer held still at an edge keeps auto-scrolling the slots under it
function tick() {
	drag.x = pointer.x - drag.offsetX;
	drag.y = pointer.y - drag.offsetY;
	autoscroll();
	updateDropSlot();
	rafId = requestAnimationFrame(tick);
}

// Move the slot to where the pointer is, inside the card's own column only (the roastery's work sets the column,
// see the move handler in board.py). Counting only the OTHER cards makes it a no-op when nothing changed
// and stops it flip-flopping between two neighbours.
function updateDropSlot() {
	columns.value.forEach((col, ci) => {
		const el = columnRefs[ci]?.viewportElement;
		if (!el) return;
		const rect = el.getBoundingClientRect();
		if (col !== drag.from.col || pointer.x < rect.left || pointer.x > rect.right) return;
		drag.overCol = ci;
		let index = 0;
		for (const card of el.querySelectorAll("[data-card]:not([data-dragging])")) {
			const r = card.getBoundingClientRect();
			if (pointer.y > r.top + r.height / 2) index++;
		}
		const cur = locate();
		if (cur.col === col && cur.index === index) return;
		drag.layout[cur.col].splice(cur.index, 1);
		drag.layout[col].splice(index, 0, drag.id);
	});
}

function autoscroll() {
	const speed = (overshoot) => Math.ceil((Math.min(overshoot, EDGE) / EDGE) * 14);
	const b = boardEl.value;
	if (b) {
		const r = b.getBoundingClientRect();
		if (pointer.x < r.left + EDGE) b.scrollLeft -= speed(r.left + EDGE - pointer.x);
		else if (pointer.x > r.right - EDGE) b.scrollLeft += speed(pointer.x - (r.right - EDGE));
	}
	const col = columnRefs[drag.overCol]?.viewportElement;
	if (col) {
		const r = col.getBoundingClientRect();
		if (pointer.y < r.top + EDGE) col.scrollTop -= speed(r.top + EDGE - pointer.y);
		else if (pointer.y > r.bottom - EDGE) col.scrollTop += speed(pointer.y - (r.bottom - EDGE));
	}
}

// Save the move, then land the ghost on its slot before revealing the card there
function onPointerUp() {
	if (pending) return cancelPending();
	if (!drag.active || drag.settling) return;
	cancelAnimationFrame(rafId);
	removeGestureListeners();
	save();
	const slot = document.querySelector("[data-dragging]");
	if (!slot) return endDrag();
	const rect = slot.getBoundingClientRect();
	Object.assign(drag, { settling: true, x: rect.left, y: rect.top });
	settleTimer = setTimeout(endDrag, SETTLE_MS);
}

async function save() {
	const to = locate();
	if (!to || (to.col === drag.from.col && to.index === drag.from.index)) return;
	// optimistic, by the server's rule: the card goes before the next card of its new column
	const cards = data.value.cards;
	const card = cardsById.value[drag.id];
	const next = cardsById.value[drag.layout[to.col][to.index + 1]];
	cards.splice(cards.indexOf(card), 1);
	cards.splice(next ? cards.indexOf(next) : cards.length, 0, card);
	card.column = to.col;
	try {
		await post(props.fid, "move", { id: card.id, column: to.col, index: to.index });
	} catch (e) {
		toast.error(e.message);
	}
	poll.reload();
}

const onPointerCancel = () => (pending ? cancelPending() : endDrag()); // the frozen lists are dropped, so nothing moved

function cancelPending() {
	clearTimeout(pending?.timer);
	pending = null;
	removeGestureListeners();
}

function endDrag() {
	cancelAnimationFrame(rafId);
	clearTimeout(settleTimer);
	removeGestureListeners();
	Object.assign(drag, { active: false, settling: false, id: null, from: null, layout: null });
}

function removeGestureListeners() {
	window.removeEventListener("pointermove", onPointerMove);
	window.removeEventListener("pointerup", onPointerUp);
	window.removeEventListener("pointercancel", onPointerCancel);
	window.removeEventListener("touchmove", preventScroll);
}
const preventScroll = (event) => event.preventDefault();

onBeforeUnmount(() => {
	clearTimeout(pending?.timer);
	endDrag();
});
</script>

<style scoped>
/* The only in-list motion is FLIP: the slot and the cards around it slide as the dragged card is reordered */
.cards-move {
	transition: transform 0.2s ease;
}
.drag-ghost {
	animation: drag-lift 0.15s ease-out;
}
@keyframes drag-lift {
	from {
		transform: none;
		box-shadow: none;
	}
}
</style>
