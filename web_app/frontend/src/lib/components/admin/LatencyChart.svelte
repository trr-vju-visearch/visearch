<script lang="ts">
	import type { LatencyBucket, ModeLatencySummary } from '#lib/types/api';
	import { localeState } from '#lib/i18n/index.svelte.js';
	import { Badge } from '#lib/components/ui/badge';

	interface Props {
		latencyByMode: ModeLatencySummary[];
		histogram: LatencyBucket[];
		overallP50: number;
		overallP95: number;
		totalQueries: number;
		thresholds: {
			boolean_median_ms: number;
			ranked_median_ms: number;
			ranked_p95_ms: number;
		};
	}

	let {
		latencyByMode,
		histogram,
		overallP50,
		overallP95,
		totalQueries,
		thresholds
	}: Props = $props();

	let t = $derived(localeState.t);

	const CHART_MAX_MS = $derived.by(() => {
		const maxObserved = Math.max(
			overallP95,
			...latencyByMode.map((m) => m.p95_ms),
			thresholds.ranked_p95_ms
		);
		return Math.max(220, Math.ceil(maxObserved * 1.15));
	});

	const maxBucketCount = $derived(Math.max(1, ...histogram.map((b) => b.count)));

	function pctX(ms: number): number {
		return Math.min(100, Math.max(0, (ms / CHART_MAX_MS) * 100));
	}

	function modeLabel(mode: string): string {
		if (mode === 'bm25') return 'BM25 (WAND)';
		if (mode === 'tfidf') return 'TF-IDF (WAND)';
		if (mode === 'boolean') return 'Boolean AST';
		return mode;
	}
</script>

<div class="grid gap-6 lg:grid-cols-[1.35fr_1fr]">
	<!-- p50 & p95 vs Reference Thresholds -->
	<div class="flex flex-col gap-4 rounded-lg border bg-card p-4">
		<div class="flex flex-wrap items-center justify-between gap-2">
			<div>
				<h4 class="text-sm font-medium">{t.chart.title}</h4>
				<p class="text-xs text-muted-foreground">
					{t.chart.subtitlePrefix}
					<span class="font-mono tabular-nums">{totalQueries}</span>
					{t.chart.subtitleSuffix}
				</p>
			</div>
			<div class="flex flex-wrap items-center gap-2 font-mono text-xs tabular-nums">
				<Badge variant="secondary">p50: {overallP50.toFixed(2)} ms</Badge>
				<Badge variant="outline">p95: {overallP95.toFixed(2)} ms</Badge>
			</div>
		</div>

		<div class="relative pt-6 pb-2">
			{#each [
				{
					ms: thresholds.boolean_median_ms,
					label: t.chart.guideBoolean,
					tone: 'border-emerald-500/60 text-emerald-700 dark:text-emerald-400'
				},
				{
					ms: thresholds.ranked_median_ms,
					label: t.chart.guideRanked,
					tone: 'border-amber-500/60 text-amber-700 dark:text-amber-400'
				},
				{
					ms: thresholds.ranked_p95_ms,
					label: t.chart.guideP95,
					tone: 'border-destructive/60 text-destructive'
				}
			] as guide (guide.label)}
				<div
					class="pointer-events-none absolute top-0 bottom-0 border-l border-dashed {guide.tone}"
					style:left="{pctX(guide.ms)}%"
				>
					<span
						class="block -translate-x-1/2 whitespace-nowrap bg-card px-1 font-mono text-[10px] tabular-nums"
					>
						{guide.label}
					</span>
				</div>
			{/each}

			<div class="flex flex-col gap-4 pt-3">
				{#each latencyByMode as row (row.mode)}
					<div class="flex flex-col gap-1.5">
						<div class="flex items-center justify-between text-xs">
							<span class="font-medium">{modeLabel(row.mode)}</span>
							<span class="font-mono text-muted-foreground tabular-nums">
								n={row.count} · p50 {row.p50_ms.toFixed(2)} ms · p95 {row.p95_ms.toFixed(2)} ms
							</span>
						</div>
						<div class="relative h-5 w-full overflow-hidden rounded bg-muted/60">
							<div
								class="absolute inset-y-0.5 left-0 rounded-xs bg-muted-foreground/30 transition-[opacity]"
								style:width="{Math.max(row.count > 0 ? 1 : 0, pctX(row.p95_ms))}%"
								title="p95: {row.p95_ms.toFixed(2)} ms"
							></div>
							<div
								class="absolute inset-y-1 left-0 rounded-xs bg-foreground transition-[opacity]"
								style:width="{Math.max(row.count > 0 ? 0.75 : 0, pctX(row.p50_ms))}%"
								title="p50: {row.p50_ms.toFixed(2)} ms"
							></div>
						</div>
					</div>
				{/each}
			</div>
		</div>

		<div class="flex flex-wrap items-center gap-4 border-t pt-3 text-xs text-muted-foreground">
			<span class="inline-flex items-center gap-1.5">
				<span class="inline-block size-2.5 rounded-xs bg-foreground"></span>
				{t.chart.legendP50}
			</span>
			<span class="inline-flex items-center gap-1.5">
				<span class="inline-block size-2.5 rounded-xs bg-muted-foreground/35"></span>
				{t.chart.legendP95}
			</span>
			<span class="font-mono text-[11px] tabular-nums">{t.chart.scaleLabel} 0 – {CHART_MAX_MS} ms</span>
		</div>
	</div>

	<!-- Latency Distribution Histogram -->
	<div class="flex flex-col justify-between gap-4 rounded-lg border bg-card p-4">
		<div>
			<h4 class="text-sm font-medium">{t.chart.histTitle}</h4>
			<p class="text-xs text-muted-foreground">{t.chart.histSubtitle}</p>
		</div>

		<div class="flex flex-col gap-2.5">
			{#each histogram as item (item.bucket)}
				<div class="grid grid-cols-[5.5rem_1fr_3rem] items-center gap-2 text-xs">
					<span class="font-mono text-muted-foreground tabular-nums">{item.bucket}</span>
					<div class="h-3.5 overflow-hidden rounded-xs bg-muted/60">
						<div
							class="h-full rounded-xs bg-foreground/80"
							style:width="{item.count > 0 ? Math.max(3, (item.count / maxBucketCount) * 100) : 0}%"
						></div>
					</div>
					<span class="text-right font-mono tabular-nums">{item.count}</span>
				</div>
			{/each}
		</div>

		<p class="border-t pt-3 text-xs text-muted-foreground">
			{t.chart.histFooterPrefix} <code class="font-mono">time.perf_counter()</code>
			{t.chart.histFooterMid} <code class="font-mono">query_logs</code>.
		</p>
	</div>
</div>
