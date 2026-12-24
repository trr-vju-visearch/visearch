<script lang="ts">
	import { Handle, Position, type Node, type NodeProps } from '@xyflow/svelte';
	import type { AstFlowNodeData } from '#lib/utils/ast-layout';
	import { localeState } from '#lib/i18n/index.svelte.js';
	import { cn } from '#lib/utils';

	let { data }: NodeProps<Node<AstFlowNodeData>> = $props();
	let t = $derived(localeState.t);

	let toneClasses = $derived.by(() => {
		switch (data.nodeType) {
			case 'AND':
				return 'border-foreground/30 bg-card';
			case 'OR':
				return 'border-sky-500/40 bg-card';
			case 'NOT':
			case 'DIFF_NOT':
				return 'border-destructive/50 bg-destructive/10';
			case 'PHRASE':
				return 'border-amber-500/45 bg-amber-500/10';
			default:
				return 'border-border bg-muted/40';
		}
	});

	let typeBadgeLabel = $derived(
		data.nodeType === 'DIFF_NOT' ? t.queryTree.excludeBadge : data.nodeType
	);
</script>

<div
	class={cn(
		'w-[210px] rounded-lg border px-3 py-2.5 text-left shadow-2xs transition-colors',
		toneClasses
	)}
>
	<Handle type="target" position={Position.Top} class="!bg-muted-foreground" />

	<div class="flex items-center justify-between gap-1.5">
		<span
			class={cn(
				'rounded px-1.5 py-0.5 font-mono text-[10px] font-medium',
				data.nodeType === 'NOT' || data.nodeType === 'DIFF_NOT'
					? 'bg-destructive/15 text-destructive'
					: 'bg-secondary text-secondary-foreground'
			)}
		>
			{typeBadgeLabel}
		</span>

		<div class="flex items-center gap-1">
			{#if data.executionOrder !== null}
				<span
					class="rounded bg-foreground px-1.5 py-0.5 font-mono text-[10px] font-medium text-background tabular-nums"
					title="Evaluation order sorted by ascending df"
				>
					#{data.executionOrder}
				</span>
			{/if}
			{#if data.df !== null}
				<span
					class="rounded border bg-background px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground tabular-nums"
				>
					df={data.df}
				</span>
			{/if}
		</div>
	</div>

	<div class="mt-1.5 truncate font-mono text-xs font-medium text-foreground" title={data.label}>
		{data.label}
	</div>

	{#if data.optimizationBadges.length > 0}
		<div class="mt-2 flex flex-wrap gap-1">
			{#each data.optimizationBadges as tag (tag)}
				<span
					class="rounded-xs border border-emerald-500/35 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700 dark:text-emerald-300"
				>
					{tag}
				</span>
			{/each}
		</div>
	{/if}

	<Handle type="source" position={Position.Bottom} class="!bg-muted-foreground" />
</div>
