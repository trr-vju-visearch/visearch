<script lang="ts">
	import { onMount } from 'svelte';
	import { Background, Controls, SvelteFlow, type NodeTypes } from '@xyflow/svelte';
	import '@xyflow/svelte/dist/style.css';
	import type { ASTNode } from '#lib/types/api';
	import { buildAstFlowGraph } from '#lib/utils/ast-layout';
	import { localeState } from '#lib/i18n/index.svelte.js';
	import { themeState } from '#lib/theme/theme.svelte.js';
	import AstNodeCard from './AstNodeCard.svelte';
	import * as ToggleGroup from '#lib/components/ui/toggle-group';
	import * as Empty from '#lib/components/ui/empty';
	import { Badge } from '#lib/components/ui/badge';
	import GitBranchIcon from '@lucide/svelte/icons/git-branch';

	interface Props {
		astRaw: ASTNode | null;
		astOptimized: ASTNode | null;
		defaultView?: 'split' | 'before' | 'after';
		heightClass?: string;
	}

	let {
		astRaw,
		astOptimized,
		defaultView = 'split',
		heightClass = 'h-[360px] sm:h-[420px]'
	}: Props = $props();

	let userViewMode = $state<'split' | 'before' | 'after' | null>(null);
	let isCompactViewport = $state(false);

	onMount(() => {
		const mql = window.matchMedia('(max-width: 767px)');
		isCompactViewport = mql.matches;
		const onChange = (e: MediaQueryListEvent) => {
			isCompactViewport = e.matches;
		};
		mql.addEventListener('change', onChange);
		return () => mql.removeEventListener('change', onChange);
	});

	let viewMode = $derived(
		userViewMode ?? (isCompactViewport && defaultView === 'split' ? 'after' : defaultView)
	);
	let t = $derived(localeState.t);
	let flowColorMode = $derived<'dark' | 'light'>(themeState.isDark ? 'dark' : 'light');

	const nodeTypes: NodeTypes = {
		astNode: AstNodeCard as unknown as NodeTypes[string]
	};

	let rawGraph = $derived(buildAstFlowGraph(astRaw, 'raw'));
	let optGraph = $derived(buildAstFlowGraph(astOptimized, 'opt'));

	let hasOptimizationDiff = $derived(
		Boolean(astRaw && astOptimized && JSON.stringify(astRaw) !== JSON.stringify(astOptimized))
	);
</script>

<div class="flex flex-col gap-3">
	<div class="flex flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between sm:gap-3">
		<div class="flex flex-wrap items-center gap-2">
			<span class="text-xs font-medium text-muted-foreground">{t.queryTree.comparisonView}</span>
			{#if hasOptimizationDiff}
				<Badge variant="secondary">{t.queryTree.rewrittenBadge}</Badge>
			{:else if astRaw}
				<Badge variant="outline">{t.queryTree.alreadyOptimalBadge}</Badge>
			{/if}
		</div>

		<ToggleGroup.Root
			type="single"
			value={viewMode}
			onValueChange={(v) => {
				if (v === 'before' || v === 'after' || v === 'split') {
					userViewMode = v;
				}
			}}
			variant="outline"
			size="sm"
			class="grid h-auto w-full grid-cols-3 sm:inline-flex sm:h-8 sm:w-auto"
		>
			<ToggleGroup.Item
				value="split"
				class="h-auto min-h-8 px-2 py-1.5 text-center text-xs leading-tight whitespace-normal sm:px-2.5 sm:py-1 sm:whitespace-nowrap"
			>
				{t.queryTree.sideBySide}
			</ToggleGroup.Item>
			<ToggleGroup.Item
				value="before"
				class="h-auto min-h-8 px-2 py-1.5 text-center text-xs leading-tight whitespace-normal sm:px-2.5 sm:py-1 sm:whitespace-nowrap"
			>
				{t.queryTree.beforeTab}
			</ToggleGroup.Item>
			<ToggleGroup.Item
				value="after"
				class="h-auto min-h-8 px-2 py-1.5 text-center text-xs leading-tight whitespace-normal sm:px-2.5 sm:py-1 sm:whitespace-nowrap"
			>
				{t.queryTree.afterTab}
			</ToggleGroup.Item>
		</ToggleGroup.Root>
	</div>

	{#if !astRaw && !astOptimized}
		<Empty.Root class="border">
			<Empty.Header>
				<Empty.Media variant="icon">
					<GitBranchIcon />
				</Empty.Media>
				<Empty.Title>{t.queryTree.emptyTreeTitle}</Empty.Title>
				<Empty.Description>
					{t.queryTree.emptyTreeDescPrefix}
					<code class="font-mono">NOT (thuế OR "ngân sách")</code>{t.queryTree.emptyTreeDescSuffix}
				</Empty.Description>
			</Empty.Header>
		</Empty.Root>
	{:else if viewMode === 'split'}
		<div class="grid gap-4 lg:grid-cols-2">
			<div class="flex min-w-0 flex-col overflow-hidden rounded-lg border bg-card">
				<div class="flex flex-wrap items-center justify-between gap-1.5 border-b bg-muted/30 px-3 py-2">
					<span class="min-w-0 text-xs font-medium break-words">{t.queryTree.beforeHeader}</span>
					<span class="shrink-0 font-mono text-[11px] text-muted-foreground tabular-nums">
						{rawGraph.nodes.length} {t.queryTree.nodesUnit}
					</span>
				</div>
				<div class={heightClass}>
					{#key JSON.stringify(astRaw)}
						<SvelteFlow
							id="flow-raw-split"
							nodes={rawGraph.nodes}
							edges={rawGraph.edges}
							{nodeTypes}
							forceColorMode={flowColorMode}
							fitView
							fitViewOptions={{ padding: 0.18 }}
							nodesDraggable={true}
							nodesConnectable={false}
							elementsSelectable={true}
							minZoom={0.15}
							maxZoom={1.75}
						>
							<Background />
							<Controls showLock={false} />
						</SvelteFlow>
					{/key}
				</div>
			</div>

			<div class="flex min-w-0 flex-col overflow-hidden rounded-lg border bg-card">
				<div class="flex flex-wrap items-center justify-between gap-1.5 border-b bg-muted/30 px-3 py-2">
					<span class="min-w-0 text-xs font-medium break-words">{t.queryTree.afterHeader}</span>
					<span class="shrink-0 font-mono text-[11px] text-muted-foreground tabular-nums">
						{optGraph.nodes.length} {t.queryTree.nodesUnit}
					</span>
				</div>
				<div class={heightClass}>
					{#key JSON.stringify(astOptimized)}
						<SvelteFlow
							id="flow-opt-split"
							nodes={optGraph.nodes}
							edges={optGraph.edges}
							{nodeTypes}
							forceColorMode={flowColorMode}
							fitView
							fitViewOptions={{ padding: 0.18 }}
							nodesDraggable={true}
							nodesConnectable={false}
							elementsSelectable={true}
							minZoom={0.15}
							maxZoom={1.75}
						>
							<Background />
							<Controls showLock={false} />
						</SvelteFlow>
					{/key}
				</div>
			</div>
		</div>
	{:else}
		{@const activeGraph = viewMode === 'before' ? rawGraph : optGraph}
		{@const activeAst = viewMode === 'before' ? astRaw : astOptimized}
		<div class="flex min-w-0 flex-col overflow-hidden rounded-lg border bg-card">
			<div class="flex flex-wrap items-center justify-between gap-1.5 border-b bg-muted/30 px-3 py-2">
				<span class="min-w-0 text-xs font-medium break-words">
					{viewMode === 'before' ? t.queryTree.beforeHeader : t.queryTree.afterHeader}
				</span>
				<span class="shrink-0 font-mono text-[11px] text-muted-foreground tabular-nums">
					{activeGraph.nodes.length} {t.queryTree.nodesUnit}
				</span>
			</div>
			<div class={heightClass}>
				{#key `${viewMode}-${JSON.stringify(activeAst)}`}
					<SvelteFlow
						id="flow-single"
						nodes={activeGraph.nodes}
						edges={activeGraph.edges}
						{nodeTypes}
						forceColorMode={flowColorMode}
						fitView
						fitViewOptions={{ padding: 0.18 }}
						nodesDraggable={true}
						nodesConnectable={false}
						elementsSelectable={true}
						minZoom={0.15}
						maxZoom={1.75}
					>
						<Background />
						<Controls showLock={false} />
					</SvelteFlow>
				{/key}
			</div>
		</div>
	{/if}
</div>
