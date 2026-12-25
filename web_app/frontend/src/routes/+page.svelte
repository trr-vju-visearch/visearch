<script lang="ts">
	import type { SearchMode, SearchResponse } from '#lib/types/api';
	import { localeState } from '#lib/i18n/index.svelte.js';
	import { sanitizeSnippetHtml } from '#lib/utils/sanitize';
	import QueryTreeVisualizer from '#lib/components/query-tree/QueryTreeVisualizer.svelte';
	import { Button } from '#lib/components/ui/button';
	import { Badge } from '#lib/components/ui/badge';
	import * as Card from '#lib/components/ui/card';
	import * as Alert from '#lib/components/ui/alert';
	import * as Empty from '#lib/components/ui/empty';
	import * as InputGroup from '#lib/components/ui/input-group';
	import * as ToggleGroup from '#lib/components/ui/toggle-group';
	import * as Collapsible from '#lib/components/ui/collapsible';
	import { Switch } from '#lib/components/ui/switch';
	import { Label } from '#lib/components/ui/label';
	import { Spinner } from '#lib/components/ui/spinner';
	import { Separator } from '#lib/components/ui/separator';
	import SearchIcon from '@lucide/svelte/icons/search';
	import GitBranchIcon from '@lucide/svelte/icons/git-branch';
	import ChevronDownIcon from '@lucide/svelte/icons/chevron-down';
	import ExternalLinkIcon from '@lucide/svelte/icons/external-link';
	import CircleAlertIcon from '@lucide/svelte/icons/circle-alert';
	import SparklesIcon from '@lucide/svelte/icons/wand-sparkles';
	import FileTextIcon from '@lucide/svelte/icons/file-text';

	const EXAMPLE_QUERIES = [
		{ label: 'luật doanh nghiệp nhà nước', mode: 'bm25' as SearchMode },
		{ label: '"ngân sách nhà nước" AND thuế', mode: 'boolean' as SearchMode },
		{ label: 'NOT (thuế OR "ngân sách")', mode: 'boolean' as SearchMode },
		{ label: 'luat doanh nghiep', mode: 'tfidf' as SearchMode, noAccent: true }
	];

	let query = $state('');
	let mode = $state<SearchMode>('bm25');
	let fuzzy = $state(true);
	let accentInsensitive = $state(false);
	let topK = $state(10);
	let showTreePanel = $state(false);

	let loading = $state(false);
	let hasSearched = $state(false);
	let networkError = $state<string | null>(null);
	let response = $state.raw<SearchResponse | null>(null);

	let t = $derived(localeState.t);

	let queryTreeHref = $derived.by(() => {
		const params = new URLSearchParams();
		if (query.trim()) params.set('q', query.trim());
		params.set('mode', mode);
		params.set('fuzzy', fuzzy ? '1' : '0');
		params.set('no_accent', accentInsensitive ? '1' : '0');
		return `/query-tree?${params.toString()}`;
	});

	let spellEntries = $derived(response ? Object.entries(response.spell_corrections ?? {}) : []);

	async function executeSearch(e?: SubmitEvent): Promise<void> {
		e?.preventDefault();
		const trimmed = query.trim();
		if (!trimmed) {
			networkError = t.search.emptyQueryError;
			return;
		}

		loading = true;
		networkError = null;
		hasSearched = true;

		try {
			const res = await fetch('/api/search', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({
					query: trimmed,
					mode,
					top_k: topK,
					fuzzy,
					fuzzy_max_dist: 2,
					accent_insensitive: accentInsensitive
				})
			});

			const data = (await res.json()) as SearchResponse & { detail?: string };
			if (data && (data.status === 'ok' || data.status === 'error')) {
				response = data;
			} else {
				response = null;
				networkError = data?.detail ?? `Unexpected API error (HTTP ${res.status}).`;
			}
		} catch (err) {
			response = null;
			networkError = err instanceof Error ? err.message : 'Failed to reach search service.';
		} finally {
			loading = false;
		}
	}

	function applyExample(example: { label: string; mode: SearchMode; noAccent?: boolean }): void {
		query = example.label;
		mode = example.mode;
		if (example.noAccent !== undefined) {
			accentInsensitive = example.noAccent;
		}
		void executeSearch();
	}
</script>

<svelte:head>
	<title>{t.search.pageTitle}</title>
</svelte:head>

<div class="mx-auto flex w-full max-w-5xl flex-col gap-5 px-3.5 py-5 sm:gap-6 sm:px-6 sm:py-8">
	<!-- Header -->
	<div class="flex flex-col gap-1.5">
		<h1 class="text-xl font-semibold tracking-tight sm:text-2xl">{t.search.heading}</h1>
		<p class="text-sm text-muted-foreground">
			{t.search.subtitlePrefix}<code class="font-mono">AND</code>,
			<code class="font-mono">OR</code>, <code class="font-mono">NOT</code>{t.search.subtitleMid}<code
				class="font-mono">"..."</code
			>{t.search.subtitleSuffix}
		</p>
	</div>

	<!-- Search Controls Card -->
	<Card.Root>
		<Card.Content class="flex flex-col gap-4 pt-6">
			<form onsubmit={executeSearch} class="flex flex-col gap-4">
				<div class="flex flex-col gap-2 sm:flex-row">
					<InputGroup.Root class="flex-1">
						<InputGroup.Addon>
							<SearchIcon />
						</InputGroup.Addon>
						<InputGroup.Input
							type="search"
							placeholder={t.search.inputPlaceholder}
							bind:value={query}
							aria-label={t.search.inputAria}
							aria-invalid={response?.status === 'error' || Boolean(networkError)}
						/>
					</InputGroup.Root>

					<Button type="submit" disabled={loading} class="w-full sm:w-36">
						{#if loading}
							<Spinner data-icon="inline-start" />
							{t.search.searchingBtn}
						{:else}
							<SearchIcon data-icon="inline-start" />
							{t.search.searchBtn}
						{/if}
					</Button>
				</div>

				<!-- Mode Selector & Option Toggles -->
				<div class="flex flex-col gap-3.5 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between sm:gap-4">
					<div class="flex w-full flex-col gap-1.5 sm:w-auto sm:flex-row sm:items-center sm:gap-3">
						<span class="text-xs font-medium text-muted-foreground">{t.search.rankingMode}</span>
						<ToggleGroup.Root
							type="single"
							value={mode}
							onValueChange={(v) => {
								if (v === 'bm25' || v === 'tfidf' || v === 'boolean') {
									mode = v;
									if (hasSearched && query.trim()) void executeSearch();
								}
							}}
							variant="outline"
							size="sm"
							class="w-full sm:w-auto"
						>
							<ToggleGroup.Item value="bm25" class="flex-1 sm:flex-initial">BM25</ToggleGroup.Item>
							<ToggleGroup.Item value="tfidf" class="flex-1 sm:flex-initial">TF-IDF</ToggleGroup.Item>
							<ToggleGroup.Item value="boolean" class="flex-1 sm:flex-initial">Boolean</ToggleGroup.Item>
						</ToggleGroup.Root>
					</div>

					<div class="flex flex-wrap items-center gap-x-5 gap-y-2.5">
						<div class="flex items-center gap-2">
							<Switch
								id="toggle-fuzzy"
								bind:checked={fuzzy}
								onCheckedChange={() => {
									if (hasSearched && query.trim()) void executeSearch();
								}}
							/>
							<Label for="toggle-fuzzy" class="cursor-pointer text-xs font-normal">
								{t.search.typoTolerance}
							</Label>
						</div>

						<div class="flex items-center gap-2">
							<Switch
								id="toggle-no-accent"
								bind:checked={accentInsensitive}
								onCheckedChange={() => {
									if (hasSearched && query.trim()) void executeSearch();
								}}
							/>
							<Label for="toggle-no-accent" class="cursor-pointer text-xs font-normal">
								{t.search.accentInsensitive}
							</Label>
						</div>
					</div>
				</div>
			</form>

			<Separator />

			<!-- Quick sample queries & Query Tree shortcut -->
			<div class="flex flex-col gap-2.5 text-xs sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
				<div class="flex flex-wrap items-center gap-1.5">
					<span class="text-muted-foreground">{t.search.tryExamples}</span>
					{#each EXAMPLE_QUERIES as ex (ex.label)}
						<button
							type="button"
							onclick={() => applyExample(ex)}
							class="rounded-md border bg-muted/40 px-2.5 py-1.5 text-left font-mono text-[11px] break-words text-foreground transition-colors hover:bg-secondary"
						>
							{ex.label}
						</button>
					{/each}
				</div>

				<Button variant="ghost" size="sm" href={queryTreeHref} class="w-full justify-center sm:w-auto">
					<GitBranchIcon data-icon="inline-start" />
					{t.search.openFullTree}
					<ExternalLinkIcon data-icon="inline-end" />
				</Button>
			</div>
		</Card.Content>
	</Card.Root>

	<!-- Error / Syntax Feedback -->
	{#if networkError}
		<Alert.Root variant="destructive">
			<CircleAlertIcon />
			<Alert.Title>{t.search.requestErrorTitle}</Alert.Title>
			<Alert.Description>{networkError}</Alert.Description>
		</Alert.Root>
	{:else if response?.status === 'error'}
		<Alert.Root variant="destructive">
			<CircleAlertIcon />
			<Alert.Title>{t.search.syntaxErrorTitle}</Alert.Title>
			<Alert.Description class="flex flex-col gap-2">
				<span>{response.error}</span>
				{#if response.error_pos !== null && response.error_pos !== undefined}
					<pre
						class="overflow-x-auto rounded bg-background/80 p-2 font-mono text-xs text-foreground">{query}
{' '.repeat(Math.max(0, Math.min(query.length, response.error_pos)))}^</pre>
				{/if}
			</Alert.Description>
		</Alert.Root>
	{/if}

	<!-- Timing Readout, Spell Corrections & Collapsible AST Preview -->
	{#if response && response.status === 'ok'}
		<div class="flex flex-col gap-3">
			<div
				class="flex flex-col gap-2.5 rounded-lg border bg-card px-3.5 py-2.5 text-xs sm:flex-row sm:flex-wrap sm:items-center sm:justify-between sm:gap-3 sm:px-4"
			>
				<div class="flex flex-wrap items-center gap-2.5 sm:gap-3">
					<span class="font-medium">
						<span class="font-mono tabular-nums">{response.total_hits}</span>
						{response.total_hits === 1 ? t.search.docMatchedSingular : t.search.docMatchedPlural}
					</span>
					<Badge variant="outline" class="font-mono uppercase">
						{response.mode} · {response.mode_used ?? 'engine'}
					</Badge>
				</div>

				<!-- Compact Timing Readout -->
				<div
					class="grid grid-cols-2 gap-x-4 gap-y-1 font-mono text-xs text-muted-foreground tabular-nums sm:flex sm:flex-wrap sm:items-center sm:gap-3"
				>
					<span
						>parse_ms: <strong class="text-foreground"
							>{response.timings.parse_ms.toFixed(2)}</strong
						></span
					>
					<span class="hidden sm:inline">·</span>
					<span
						>core_ms: <strong class="text-foreground">{response.timings.core_ms.toFixed(2)}</strong
						></span
					>
					<span class="hidden sm:inline">·</span>
					<span
						>snippet_ms: <strong class="text-foreground"
							>{response.timings.snippet_ms.toFixed(2)}</strong
						></span
					>
					<span class="hidden sm:inline">·</span>
					<span
						>{t.search.totalLabel}:
						<strong class="text-foreground">{response.timings.total_ms.toFixed(2)} ms</strong></span
					>
				</div>
			</div>

			{#if spellEntries.length > 0}
				<Alert.Root>
					<SparklesIcon />
					<Alert.Title>{t.search.typoAppliedTitle}</Alert.Title>
					<Alert.Description class="font-mono text-xs">
						{#each spellEntries as [orig, suggestions], idx (orig)}
							{#if idx > 0} · {/if}
							<span>{orig} → {suggestions.join(', ')}</span>
						{/each}
					</Alert.Description>
				</Alert.Root>
			{/if}

			<!-- Collapsible Embedded Query Tree Visualizer Panel -->
			<Collapsible.Root bind:open={showTreePanel} class="rounded-lg border bg-card">
				<div class="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 sm:px-4">
					<Collapsible.Trigger
						class="inline-flex min-w-0 flex-1 items-center gap-2 text-left text-xs font-medium hover:text-foreground"
					>
						<GitBranchIcon class="size-4 shrink-0 text-muted-foreground" />
						<span class="break-words">{t.search.inlineTreeTitle}</span>
						<ChevronDownIcon
							class="size-4 shrink-0 text-muted-foreground transition-transform {showTreePanel
								? 'rotate-180'
								: ''}"
						/>
					</Collapsible.Trigger>

					<Button variant="ghost" size="sm" href={queryTreeHref} class="shrink-0">
						{t.search.fullScreenBtn}
						<ExternalLinkIcon data-icon="inline-end" />
					</Button>
				</div>

				<Collapsible.Content class="border-t p-3 sm:p-4">
					<QueryTreeVisualizer
						astRaw={response.ast_raw}
						astOptimized={response.ast_optimized}
						defaultView="split"
						heightClass="h-[280px] sm:h-[340px]"
					/>
				</Collapsible.Content>
			</Collapsible.Root>

			<!-- Ranked Results List -->
			{#if response.results.length === 0}
				<Empty.Root class="border">
					<Empty.Header>
						<Empty.Media variant="icon">
							<FileTextIcon />
						</Empty.Media>
						<Empty.Title>{t.search.noMatchTitle}</Empty.Title>
						<Empty.Description>
							{t.search.noMatchDescPrefix}
							<a href="/admin" class="underline underline-offset-4">/admin</a>.
						</Empty.Description>
					</Empty.Header>
				</Empty.Root>
			{:else}
				<div class="flex flex-col gap-3">
					{#each response.results as item (item.doc_id)}
						<Card.Root class="transition-colors hover:border-foreground/25">
							<Card.Header class="pb-2">
								<div class="flex flex-wrap items-start justify-between gap-2">
									<div class="flex min-w-0 flex-1 flex-col gap-1">
										<Card.Title class="text-base font-medium leading-snug break-words">
											{item.title}
										</Card.Title>
										<div
											class="flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-xs text-muted-foreground tabular-nums"
										>
											<span>doc_id #{item.doc_id}</span>
											{#if item.file_type}
												<span>·</span>
												<Badge variant="outline" class="text-[10px]">{item.file_type}</Badge>
											{/if}
											{#if item.filename}
												<span>·</span>
												<span class="break-all sm:break-words">{item.filename}</span>
											{/if}
										</div>
									</div>

									{#if response.mode !== 'boolean' && item.score !== null}
										<Badge variant="secondary" class="shrink-0 font-mono text-xs tabular-nums">
											{t.search.scoreLabel}: {item.score.toFixed(4)}
										</Badge>
									{/if}
								</div>
							</Card.Header>

							<Card.Content>
								<p class="text-sm leading-relaxed break-words text-muted-foreground">
									<!-- Sanitized strictly to strip all tags/attributes except <mark> -->
									{@html sanitizeSnippetHtml(item.snippet_html)}
								</p>
							</Card.Content>
						</Card.Root>
					{/each}
				</div>
			{/if}
		</div>
	{:else if !hasSearched}
		<Empty.Root class="border">
			<Empty.Header>
				<Empty.Media variant="icon">
					<SearchIcon />
				</Empty.Media>
				<Empty.Title>{t.search.readyTitle}</Empty.Title>
				<Empty.Description>
					{t.search.readyDescPrefix}
					<a href="/admin" class="underline underline-offset-4">/admin</a>
					{t.search.readyDescSuffix}
				</Empty.Description>
			</Empty.Header>
		</Empty.Root>
	{/if}
</div>
