<script lang="ts">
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
		heightClass = 'h-[420px]'
	}: Props = $props();

	let userViewMode = $state<'split' | 'before' | 'after' | null>(null);
	let viewMode = $derived(userViewMode ?? defaultView);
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
	<div class="flex flex-wrap items-center justify-between gap-3">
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
		>
			<ToggleGroup.Item value="split">{t.queryTree.sideBySide}</ToggleGroup.Item>
			<ToggleGroup.Item value="before">{t.queryTree.beforeTab}</ToggleGroup.Item>
			<ToggleGroup.Item value="after">{t.queryTree.afterTab}</ToggleGroup.Item>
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
			<div class="flex flex-col overflow-hidden rounded-lg border bg-card">
				<div class="flex items-center justify-between border-b bg-muted/30 px-3 py-2">
					<span class="text-xs font-medium">{t.queryTree.beforeHeader}</span>
					<span class="font-mono text-[11px] text-muted-foreground tabular-nums">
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
							nodesDraggable={true}
							nodesConnectable={false}
							elementsSelectable={true}
							minZoom={0.25}
							maxZoom={1.75}
						>
							<Background />
							<Controls showLock={false} />
						</SvelteFlow>
					{/key}
				</div>
			</div>

			<div class="flex flex-col overflow-hidden rounded-lg border bg-card">
				<div class="flex items-center justify-between border-b bg-muted/30 px-3 py-2">
					<span class="text-xs font-medium">{t.queryTree.afterHeader}</span>
					<span class="font-mono text-[11px] text-muted-foreground tabular-nums">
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
							nodesDraggable={true}
							nodesConnectable={false}
							elementsSelectable={true}
							minZoom={0.25}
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
		<div class="flex flex-col overflow-hidden rounded-lg border bg-card">
			<div class="flex items-center justify-between border-b bg-muted/30 px-3 py-2">
				<span class="text-xs font-medium">
					{viewMode === 'before' ? t.queryTree.beforeHeader : t.queryTree.afterHeader}
				</span>
				<span class="font-mono text-[11px] text-muted-foreground tabular-nums">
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
						nodesDraggable={true}
						nodesConnectable={false}
						elementsSelectable={true}
						minZoom={0.25}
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
