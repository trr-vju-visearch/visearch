<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import type { SearchMode, SearchResponse } from '#lib/types/api';
	import { localeState } from '#lib/i18n/index.svelte.js';
	import QueryTreeVisualizer from '#lib/components/query-tree/QueryTreeVisualizer.svelte';
	import { Button } from '#lib/components/ui/button';
	import { Badge } from '#lib/components/ui/badge';
	import * as Card from '#lib/components/ui/card';
	import * as Alert from '#lib/components/ui/alert';
	import * as InputGroup from '#lib/components/ui/input-group';
	import { Switch } from '#lib/components/ui/switch';
	import { Label } from '#lib/components/ui/label';
	import { Spinner } from '#lib/components/ui/spinner';
	import GitBranchIcon from '@lucide/svelte/icons/git-branch';
	import PlayIcon from '@lucide/svelte/icons/play';
	import CircleAlertIcon from '@lucide/svelte/icons/circle-alert';
	import ArrowLeftIcon from '@lucide/svelte/icons/arrow-left';

	let t = $derived(localeState.t);

	let astPresets = $derived([
		{
			name: t.queryTree.presetDeMorgan,
			expr: 'NOT (thuế OR "ngân sách nhà nước")'
		},
		{
			name: t.queryTree.presetDiff,
			expr: 'luật AND doanh nghiệp AND NOT thuế'
		},
		{
			name: t.queryTree.presetFlatten,
			expr: '(việt nam AND kinh tế) AND ("doanh nghiệp" OR đầu tư) AND NOT mật'
		}
	]);

	let query = $state(page.url.searchParams.get('q') || 'NOT (thuế OR "ngân sách nhà nước")');
	let mode = $state<SearchMode>((page.url.searchParams.get('mode') as SearchMode) || 'boolean');
	let fuzzy = $state(page.url.searchParams.get('fuzzy') !== '0');
	let accentInsensitive = $state(page.url.searchParams.get('no_accent') === '1');

	let loading = $state(false);
	let errorMsg = $state<string | null>(null);
	let response = $state.raw<SearchResponse | null>(null);

	async function analyzeQuery(syncUrl = true): Promise<void> {
		const trimmed = query.trim();
		if (!trimmed) {
			errorMsg = t.queryTree.emptyExprError;
			return;
		}

		if (syncUrl) {
			const params = new URLSearchParams();
			params.set('q', trimmed);
			params.set('mode', mode);
			params.set('fuzzy', fuzzy ? '1' : '0');
			params.set('no_accent', accentInsensitive ? '1' : '0');
			void goto(`/query-tree?${params.toString()}`, {
				replaceState: true
			});
		}

		loading = true;
		errorMsg = null;
		try {
			const res = await fetch('/api/search', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({
					query: trimmed,
					mode,
					top_k: 10,
					fuzzy,
					fuzzy_max_dist: 2,
					accent_insensitive: accentInsensitive
				})
			});
			const payload = (await res.json()) as SearchResponse & { detail?: string };
			if (payload && (payload.status === 'ok' || payload.status === 'error')) {
				response = payload;
				if (payload.status === 'error') {
					errorMsg = payload.error ?? 'Syntax error while parsing Boolean AST.';
				}
			} else {
				errorMsg = payload?.detail ?? `Request failed (HTTP ${res.status}).`;
			}
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Unable to reach backend parser.';
		} finally {
			loading = false;
		}
	}

	onMount(() => {
		void analyzeQuery(false);
	});
</script>

<svelte:head>
	<title>{t.queryTree.pageTitle}</title>
</svelte:head>

<div class="mx-auto flex w-full max-w-7xl flex-col gap-5 px-3.5 py-5 sm:gap-6 sm:px-6 sm:py-8">
	<div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
		<div class="flex min-w-0 flex-col gap-1">
			<div class="flex flex-wrap items-center gap-2">
				<h1 class="text-xl font-semibold tracking-tight sm:text-2xl">{t.queryTree.heading}</h1>
				<Badge variant="outline">{t.queryTree.badge}</Badge>
			</div>
			<p class="text-sm text-muted-foreground">
				{t.queryTree.descriptionPrefix}
				<code class="font-mono">A AND (NOT B)</code>
				{t.queryTree.descriptionMid}
				<code class="font-mono">A \ B</code>, {t.queryTree.descriptionSuffix}<code
					class="font-mono">df</code
				>).
			</p>
		</div>

		<Button variant="outline" size="sm" href="/" class="w-full shrink-0 sm:w-auto">
			<ArrowLeftIcon data-icon="inline-start" />
			{t.queryTree.backToSearch}
		</Button>
	</div>

	<Card.Root>
		<Card.Content class="flex flex-col gap-4 pt-6">
			<form
				onsubmit={(e) => {
					e.preventDefault();
					void analyzeQuery(true);
				}}
				class="flex flex-col gap-3 sm:flex-row"
			>
				<InputGroup.Root class="flex-1">
					<InputGroup.Addon>
						<GitBranchIcon />
					</InputGroup.Addon>
					<InputGroup.Input
						type="text"
						bind:value={query}
						placeholder={t.queryTree.inputPlaceholder}
						aria-label={t.queryTree.inputAria}
					/>
				</InputGroup.Root>

				<Button type="submit" disabled={loading} class="w-full sm:w-auto">
					{#if loading}
						<Spinner data-icon="inline-start" />
						{t.queryTree.parsingBtn}
					{:else}
						<PlayIcon data-icon="inline-start" />
						{t.queryTree.visualizeBtn}
					{/if}
				</Button>
			</form>

			<div class="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between sm:gap-4">
				<div class="flex flex-wrap items-center gap-1.5 text-xs">
					<span class="text-muted-foreground">{t.queryTree.presetsLabel}</span>
					{#each astPresets as preset (preset.expr)}
						<button
							type="button"
							onclick={() => {
								query = preset.expr;
								mode = 'boolean';
								void analyzeQuery(true);
							}}
							class="rounded-md border bg-muted/40 px-2.5 py-1.5 text-left text-xs transition-colors hover:bg-secondary"
						>
							{preset.name}
						</button>
					{/each}
				</div>

				<div class="flex flex-wrap items-center gap-x-5 gap-y-2.5">
					<div class="flex items-center gap-2">
						<Switch
							id="qt-fuzzy"
							bind:checked={fuzzy}
							onCheckedChange={() => void analyzeQuery(true)}
						/>
						<Label for="qt-fuzzy" class="cursor-pointer text-xs font-normal">
							{t.queryTree.fuzzyToggle}
						</Label>
					</div>
					<div class="flex items-center gap-2">
						<Switch
							id="qt-noacc"
							bind:checked={accentInsensitive}
							onCheckedChange={() => void analyzeQuery(true)}
						/>
						<Label for="qt-noacc" class="cursor-pointer text-xs font-normal">
							{t.queryTree.noAccentToggle}
						</Label>
					</div>
				</div>
			</div>
		</Card.Content>
	</Card.Root>

	{#if errorMsg}
		<Alert.Root variant="destructive">
			<CircleAlertIcon />
			<Alert.Title>{t.queryTree.parseErrorTitle}</Alert.Title>
			<Alert.Description class="flex flex-col gap-2">
				<span>{errorMsg}</span>
				{#if response?.error_pos !== null && response?.error_pos !== undefined}
					<pre
						class="overflow-x-auto rounded bg-background/80 p-2 font-mono text-xs text-foreground">{query}
{' '.repeat(Math.max(0, Math.min(query.length, response.error_pos)))}^</pre>
				{/if}
			</Alert.Description>
		</Alert.Root>
	{/if}

	{#if response && response.status === 'ok'}
		<div
			class="flex flex-col gap-2 rounded-lg border bg-card px-3.5 py-2.5 font-mono text-xs text-muted-foreground tabular-nums sm:flex-row sm:flex-wrap sm:items-center sm:justify-between sm:px-4"
		>
			<span
				>{t.queryTree.matchedHits}:
				<strong class="text-foreground">{response.total_hits}</strong></span
			>
			<div class="grid grid-cols-2 gap-x-4 gap-y-1 sm:flex sm:flex-wrap sm:items-center sm:gap-3">
				<span
					>parse_ms: <strong class="text-foreground"
						>{response.timings.parse_ms.toFixed(2)}</strong
					></span
				>
				<span class="hidden sm:inline">·</span>
				<span
					>optimize_ms: <strong class="text-foreground"
						>{(response.timings.optimize_ms ?? 0).toFixed(2)}</strong
					></span
				>
				<span class="hidden sm:inline">·</span>
				<span
					>core_ms: <strong class="text-foreground">{response.timings.core_ms.toFixed(2)}</strong
					></span
				>
			</div>
		</div>
	{/if}

	<QueryTreeVisualizer
		astRaw={response?.ast_raw ?? null}
		astOptimized={response?.ast_optimized ?? null}
		defaultView="split"
		heightClass="h-[360px] sm:h-[460px] lg:h-[520px]"
	/>
</div>
