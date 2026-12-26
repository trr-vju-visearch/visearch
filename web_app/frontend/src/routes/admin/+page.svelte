<script lang="ts">
	import { onMount } from 'svelte';
	import type {
		AdminStatsResponse,
		DocumentRecord,
		EvalBenchmarkResponse,
		EvalMetricsResponse,
		PaginatedDocumentsResponse
	} from '#lib/types/api';
	import { localeState } from '#lib/i18n/index.svelte.js';
	import LatencyChart from '#lib/components/admin/LatencyChart.svelte';
	import { toast } from 'svelte-sonner';
	import { Button } from '#lib/components/ui/button';
	import { Input } from '#lib/components/ui/input';
	import { Badge } from '#lib/components/ui/badge';
	import { Progress } from '#lib/components/ui/progress';
	import { Spinner } from '#lib/components/ui/spinner';
	import * as Card from '#lib/components/ui/card';
	import * as Tabs from '#lib/components/ui/tabs';
	import * as Table from '#lib/components/ui/table';
	import * as Field from '#lib/components/ui/field';
	import * as Alert from '#lib/components/ui/alert';
	import * as AlertDialog from '#lib/components/ui/alert-dialog';
	import * as Empty from '#lib/components/ui/empty';
	import UploadIcon from '@lucide/svelte/icons/upload';
	import Trash2Icon from '@lucide/svelte/icons/trash-2';
	import RefreshCwIcon from '@lucide/svelte/icons/refresh-cw';
	import FileTextIcon from '@lucide/svelte/icons/file-text';
	import CircleAlertIcon from '@lucide/svelte/icons/circle-alert';
	import CheckCircle2Icon from '@lucide/svelte/icons/check-circle-2';
	import ChevronLeftIcon from '@lucide/svelte/icons/chevron-left';
	import ChevronRightIcon from '@lucide/svelte/icons/chevron-right';

	let t = $derived(localeState.t);

	let activeTab = $state('documents');
	let loadingDashboard = $state(true);
	let loadError = $state<string | null>(null);

	let docsPage = $state.raw<PaginatedDocumentsResponse | null>(null);
	let stats = $state.raw<AdminStatsResponse | null>(null);
	let evalMetrics = $state.raw<EvalMetricsResponse | null>(null);
	let benchmark = $state.raw<EvalBenchmarkResponse | null>(null);

	let currentPage = $state(1);
	const PAGE_SIZE = 10;

	// Upload state
	let selectedFile = $state<File | null>(null);
	let customTitle = $state('');
	let uploading = $state(false);
	let uploadProgress = $state(0);
	let uploadError = $state<string | null>(null);
	let fileInputKey = $state(0);

	// Delete confirmation dialog state
	let deleteTarget = $state<DocumentRecord | null>(null);
	let deleteDialogOpen = $state(false);
	let deletingId = $state<number | null>(null);

	async function fetchDocuments(pageNum = currentPage): Promise<void> {
		const res = await fetch(`/api/documents?page=${pageNum}&page_size=${PAGE_SIZE}`);
		if (!res.ok) {
			throw new Error(`Failed to fetch documents (HTTP ${res.status})`);
		}
		docsPage = (await res.json()) as PaginatedDocumentsResponse;
		currentPage = docsPage.page;
	}

	async function refreshAll(): Promise<void> {
		loadingDashboard = true;
		loadError = null;
		try {
			const [docsRes, statsRes, metricsRes, benchRes] = await Promise.all([
				fetch(`/api/documents?page=${currentPage}&page_size=${PAGE_SIZE}`),
				fetch('/api/admin/stats'),
				fetch('/api/eval/metrics?k=10'),
				fetch('/api/eval/benchmark')
			]);

			if (!docsRes.ok || !statsRes.ok || !metricsRes.ok || !benchRes.ok) {
				throw new Error('One or more protected admin endpoints returned an error.');
			}

			docsPage = (await docsRes.json()) as PaginatedDocumentsResponse;
			stats = (await statsRes.json()) as AdminStatsResponse;
			evalMetrics = (await metricsRes.json()) as EvalMetricsResponse;
			benchmark = (await benchRes.json()) as EvalBenchmarkResponse;
		} catch (err) {
			loadError = err instanceof Error ? err.message : 'Unable to load dashboard data.';
		} finally {
			loadingDashboard = false;
		}
	}

	onMount(() => {
		void refreshAll();
	});

	function handleFileChange(e: Event): void {
		const target = e.currentTarget as HTMLInputElement;
		const file = target.files?.[0] ?? null;
		uploadError = null;

		if (!file) {
			selectedFile = null;
			return;
		}
		const ext = file.name.split('.').pop()?.toLowerCase() ?? '';
		if (!['pdf', 'docx', 'txt'].includes(ext)) {
			uploadError = `${t.admin.unsupportedExtPrefix} ".${ext}". ${t.admin.unsupportedExtSuffix}`;
			selectedFile = null;
			return;
		}
		selectedFile = file;
	}

	function handleUploadSubmit(e: SubmitEvent): void {
		e.preventDefault();
		if (!selectedFile) {
			uploadError = t.admin.selectFileError;
			return;
		}

		uploading = true;
		uploadProgress = 5;
		uploadError = null;

		const formData = new FormData();
		formData.append('file', selectedFile);
		if (customTitle.trim()) {
			formData.append('title', customTitle.trim());
		}

		const xhr = new XMLHttpRequest();
		xhr.open('POST', '/api/documents/upload');

		xhr.upload.onprogress = (ev) => {
			if (ev.lengthComputable) {
				uploadProgress = Math.min(95, Math.round((ev.loaded / ev.total) * 100));
			}
		};

		xhr.onload = async () => {
			uploading = false;
			if (xhr.status >= 200 && xhr.status < 300) {
				uploadProgress = 100;
				toast.success(`${t.admin.toastIndexedPrefix} "${selectedFile?.name}"`);
				selectedFile = null;
				customTitle = '';
				fileInputKey += 1;
				await refreshAll();
				uploadProgress = 0;
			} else {
				uploadProgress = 0;
				try {
					const body = JSON.parse(xhr.responseText) as { detail?: string; error?: string };
					uploadError = body.detail ?? body.error ?? `Upload failed (HTTP ${xhr.status}).`;
				} catch {
					uploadError = `Upload failed (HTTP ${xhr.status}).`;
				}
			}
		};

		xhr.onerror = () => {
			uploading = false;
			uploadProgress = 0;
			uploadError = 'Network error during file upload.';
		};

		xhr.send(formData);
	}

	async function confirmDeleteDocument(): Promise<void> {
		if (!deleteTarget) return;
		const docId = deleteTarget.doc_id;
		deletingId = docId;
		try {
			const res = await fetch(`/api/documents/${docId}`, { method: 'DELETE' });
			if (!res.ok) {
				const errBody = (await res.json().catch(() => ({}))) as { detail?: string };
				throw new Error(errBody.detail ?? `Delete failed (HTTP ${res.status})`);
			}
			toast.success(`${t.admin.toastDeletedPrefix}${docId} ${t.admin.toastDeletedSuffix}`);
			deleteDialogOpen = false;
			deleteTarget = null;
			await refreshAll();
		} catch (err) {
			toast.error(err instanceof Error ? err.message : 'Failed to delete document');
		} finally {
			deletingId = null;
		}
	}

	function formatBytes(bytes: number): string {
		if (bytes < 1024) return `${bytes} B`;
		if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
		return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
	}

	function formatDate(iso: string): string {
		try {
			return new Date(iso).toLocaleString(localeState.current === 'vi' ? 'vi-VN' : 'en-US');
		} catch {
			return iso;
		}
	}
</script>

<svelte:head>
	<title>{t.admin.pageTitle}</title>
</svelte:head>

<div class="mx-auto flex w-full max-w-7xl flex-col gap-5 px-3.5 py-5 sm:gap-6 sm:px-6 sm:py-8">
	<!-- Page Header -->
	<div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
		<div class="flex min-w-0 flex-col gap-1">
			<h1 class="text-xl font-semibold tracking-tight sm:text-2xl">{t.admin.heading}</h1>
			<p class="text-sm text-muted-foreground">{t.admin.subtitle}</p>
		</div>

		<Button
			variant="outline"
			size="sm"
			class="w-full shrink-0 sm:w-auto"
			onclick={() => void refreshAll()}
			disabled={loadingDashboard}
		>
			{#if loadingDashboard}
				<Spinner data-icon="inline-start" />
			{:else}
				<RefreshCwIcon data-icon="inline-start" />
			{/if}
			{t.admin.refreshBtn}
		</Button>
	</div>

	{#if loadError}
		<Alert.Root variant="destructive">
			<CircleAlertIcon />
			<Alert.Title>{t.admin.loadErrorTitle}</Alert.Title>
			<Alert.Description>{loadError}</Alert.Description>
		</Alert.Root>
	{/if}

	<!-- Top KPI Summary Row -->
	{#if stats && evalMetrics}
		<div class="grid gap-3.5 sm:grid-cols-2 sm:gap-4 lg:grid-cols-4">
			<Card.Root>
				<Card.Header class="pb-2">
					<Card.Description>{t.admin.kpiActiveDocs}</Card.Description>
					<Card.Title class="font-mono text-xl break-words tabular-nums sm:text-2xl">
						{stats.active_docs}
					</Card.Title>
				</Card.Header>
				<Card.Content class="text-xs text-muted-foreground">
					<span class="font-mono tabular-nums">{stats.deleted_docs}</span> {t.admin.kpiTombstoned} ·
					<span class="font-mono tabular-nums">{stats.vocab_accent}</span> {t.admin.kpiVocabTerms}
				</Card.Content>
			</Card.Root>

			<Card.Root>
				<Card.Header class="pb-2">
					<Card.Description>{t.admin.kpiLatency}</Card.Description>
					<Card.Title class="font-mono text-xl break-words tabular-nums sm:text-2xl">
						{stats.overall_p50_ms.toFixed(2)} / {stats.overall_p95_ms.toFixed(2)} ms
					</Card.Title>
				</Card.Header>
				<Card.Content class="text-xs text-muted-foreground">
					{t.admin.kpiAcross}
					<span class="font-mono tabular-nums">{stats.total_queries_logged}</span>
					{t.admin.kpiLoggedQueries}
				</Card.Content>
			</Card.Root>

			<Card.Root>
				<Card.Header class="pb-2">
					<Card.Description>
						nDCG@10 ({evalMetrics.num_queries} {t.admin.kpiNdcgQueries})
					</Card.Description>
					<Card.Title class="font-mono text-xl break-words tabular-nums sm:text-2xl">
						{evalMetrics.ndcg_at_k.toFixed(4)}
					</Card.Title>
				</Card.Header>
				<Card.Content class="text-xs text-muted-foreground">
					P@10 <span class="font-mono tabular-nums">{evalMetrics.precision_at_k.toFixed(4)}</span> ·
					MAP <span class="font-mono tabular-nums">{evalMetrics.map_score.toFixed(4)}</span>
				</Card.Content>
			</Card.Root>

			<Card.Root>
				<Card.Header class="pb-2">
					<Card.Description>{t.admin.kpiKappa}</Card.Description>
					<Card.Title class="font-mono text-xl break-words tabular-nums sm:text-2xl">
						{evalMetrics.cohen_kappa.graded_kappa.toFixed(4)}
					</Card.Title>
				</Card.Header>
				<Card.Content class="text-xs text-muted-foreground">
					Binary κ
					<span class="font-mono tabular-nums"
						>{evalMetrics.cohen_kappa.binary_kappa.toFixed(4)}</span
					>
					· <span class="font-mono tabular-nums">{evalMetrics.cohen_kappa.num_judged_pairs}</span>
					{t.admin.kpiPairs}
				</Card.Content>
			</Card.Root>
		</div>
	{/if}

	<!-- Main Workspace Tabs -->
	<Tabs.Root bind:value={activeTab} class="flex flex-col gap-4">
		<Tabs.List class="h-auto w-full flex-wrap justify-start gap-1 sm:h-9 sm:w-fit sm:flex-nowrap">
			<Tabs.Trigger
				value="documents"
				class="min-h-8 flex-1 py-1.5 text-xs whitespace-normal sm:flex-initial sm:py-1 sm:text-sm sm:whitespace-nowrap"
			>
				{t.admin.tabDocuments}
			</Tabs.Trigger>
			<Tabs.Trigger
				value="latency-index"
				class="min-h-8 flex-1 py-1.5 text-xs whitespace-normal sm:flex-initial sm:py-1 sm:text-sm sm:whitespace-nowrap"
			>
				{t.admin.tabLatencyIndex}
			</Tabs.Trigger>
			<Tabs.Trigger
				value="evaluation"
				class="min-h-8 flex-1 py-1.5 text-xs whitespace-normal sm:flex-initial sm:py-1 sm:text-sm sm:whitespace-nowrap"
			>
				{t.admin.tabEvaluation}
			</Tabs.Trigger>
		</Tabs.List>

		<!-- TAB 1: DOCUMENT MANAGEMENT -->
		<Tabs.Content value="documents" class="flex flex-col gap-6">
			<Card.Root>
				<Card.Header>
					<Card.Title class="text-base font-medium">{t.admin.uploadCardTitle}</Card.Title>
					<Card.Description>{t.admin.uploadCardDesc}</Card.Description>
				</Card.Header>
				<Card.Content>
					<form onsubmit={handleUploadSubmit} class="flex flex-col gap-4">
						<Field.FieldGroup class="grid gap-4 md:grid-cols-[1.2fr_1fr_auto] md:items-end">
							<Field.Field class="min-w-0" data-invalid={Boolean(uploadError) || undefined}>
								<Field.FieldLabel for="doc-file">{t.admin.fileLabel}</Field.FieldLabel>
								{#key fileInputKey}
									<input
										id="doc-file"
										type="file"
										accept=".pdf,.docx,.txt,application/pdf,text/plain,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
										onchange={handleFileChange}
										disabled={uploading}
										aria-invalid={Boolean(uploadError)}
										class="flex h-9 w-full max-w-full min-w-0 overflow-hidden rounded-md border border-input bg-transparent px-3 py-1 text-sm text-ellipsis file:mr-3 file:border-0 file:bg-secondary file:px-2.5 file:py-0.5 file:text-xs file:font-medium"
									/>
								{/key}
							</Field.Field>

							<Field.Field class="min-w-0">
								<Field.FieldLabel for="doc-title">{t.admin.titleLabel}</Field.FieldLabel>
								<Input
									id="doc-title"
									type="text"
									placeholder={t.admin.titlePlaceholder}
									bind:value={customTitle}
									disabled={uploading}
								/>
							</Field.Field>

							<Button type="submit" class="w-full md:w-auto" disabled={uploading || !selectedFile}>
								{#if uploading}
									<Spinner data-icon="inline-start" />
									{t.admin.indexingBtn}
								{:else}
									<UploadIcon data-icon="inline-start" />
									{t.admin.uploadBtn}
								{/if}
							</Button>
						</Field.FieldGroup>

						{#if uploading || uploadProgress > 0}
							<div class="flex flex-col gap-1.5">
								<div class="flex justify-between font-mono text-xs text-muted-foreground tabular-nums">
									<span>{t.admin.uploadingProgress}</span>
									<span>{uploadProgress}%</span>
								</div>
								<Progress value={uploadProgress} />
							</div>
						{/if}

						{#if uploadError}
							<Alert.Root variant="destructive">
								<CircleAlertIcon />
								<Alert.Title>{t.admin.uploadErrorTitle}</Alert.Title>
								<Alert.Description>{uploadError}</Alert.Description>
							</Alert.Root>
						{/if}
					</form>
				</Card.Content>
			</Card.Root>

			<Card.Root>
				<Card.Header class="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
					<div class="min-w-0">
						<Card.Title class="text-base font-medium">{t.admin.indexedDocsTitle}</Card.Title>
						<Card.Description>{t.admin.indexedDocsDesc}</Card.Description>
					</div>
					{#if docsPage}
						<Badge variant="outline" class="w-fit shrink-0 font-mono tabular-nums">
							{docsPage.active_count} {t.admin.activeCountLabel} · {docsPage.deleted_count}
							{t.admin.deletedCountLabel}
						</Badge>
					{/if}
				</Card.Header>

				<Card.Content>
					{#if !docsPage || docsPage.items.length === 0}
						<Empty.Root class="border">
							<Empty.Header>
								<Empty.Media variant="icon">
									<FileTextIcon />
								</Empty.Media>
								<Empty.Title>{t.admin.noDocsTitle}</Empty.Title>
								<Empty.Description>{t.admin.noDocsDesc}</Empty.Description>
							</Empty.Header>
						</Empty.Root>
					{:else}
						<!-- Mobile Stacked Card View (< md) -->
						<div class="flex flex-col gap-3 md:hidden">
							{#each docsPage.items as doc (doc.doc_id)}
								<div class="flex flex-col gap-2.5 rounded-lg border bg-muted/15 p-3.5">
									<div class="flex flex-wrap items-center justify-between gap-2">
										<div class="flex items-center gap-2">
											<span class="font-mono text-xs font-medium tabular-nums">#{doc.doc_id}</span>
											<Badge variant="outline" class="font-mono text-[11px]">{doc.file_type}</Badge>
										</div>
										{#if doc.status === 'active'}
											<Badge variant="secondary">{t.admin.statusActive}</Badge>
										{:else}
											<Badge variant="outline" class="text-muted-foreground">
												{t.admin.statusDeleted}
											</Badge>
										{/if}
									</div>

									<div class="flex min-w-0 flex-col gap-0.5">
										<span class="text-sm font-medium break-words">{doc.title}</span>
										<span class="text-xs break-all text-muted-foreground">
											{doc.filename} ({formatBytes(doc.file_size_bytes)})
										</span>
									</div>

									<div class="flex flex-wrap items-center justify-between gap-2 border-t pt-2.5">
										<div class="flex flex-col gap-0.5 font-mono text-[11px] text-muted-foreground tabular-nums">
											<span>{t.admin.colTokens}: {doc.token_count.toLocaleString()}</span>
											<span>{formatDate(doc.uploaded_at)}</span>
										</div>

										<Button
											variant="outline"
											size="sm"
											disabled={doc.status === 'deleted' || deletingId === doc.doc_id}
											onclick={() => {
												deleteTarget = doc;
												deleteDialogOpen = true;
											}}
										>
											<Trash2Icon data-icon="inline-start" />
											{t.admin.deleteBtn}
										</Button>
									</div>
								</div>
							{/each}
						</div>

						<!-- Desktop 7-Column Table (md+) -->
						<div class="hidden md:block">
							<Table.Root>
								<Table.Header>
									<Table.Row>
										<Table.Head class="w-20">{t.admin.colDocId}</Table.Head>
										<Table.Head>{t.admin.colTitleFile}</Table.Head>
										<Table.Head class="w-24">{t.admin.colType}</Table.Head>
										<Table.Head class="w-28 text-right">{t.admin.colTokens}</Table.Head>
										<Table.Head class="w-44">{t.admin.colUploadedAt}</Table.Head>
										<Table.Head class="w-28">{t.admin.colStatus}</Table.Head>
										<Table.Head class="w-24 text-right">{t.admin.colAction}</Table.Head>
									</Table.Row>
								</Table.Header>
								<Table.Body>
									{#each docsPage.items as doc (doc.doc_id)}
										<Table.Row>
											<Table.Cell class="font-mono text-xs tabular-nums">#{doc.doc_id}</Table.Cell>
											<Table.Cell>
												<div class="flex flex-col">
													<span class="font-medium">{doc.title}</span>
													<span class="text-xs text-muted-foreground">
														{doc.filename} ({formatBytes(doc.file_size_bytes)})
													</span>
												</div>
											</Table.Cell>
											<Table.Cell>
												<Badge variant="outline" class="font-mono text-xs">{doc.file_type}</Badge>
											</Table.Cell>
											<Table.Cell class="text-right font-mono text-xs tabular-nums">
												{doc.token_count.toLocaleString()}
											</Table.Cell>
											<Table.Cell class="font-mono text-xs text-muted-foreground tabular-nums">
												{formatDate(doc.uploaded_at)}
											</Table.Cell>
											<Table.Cell>
												{#if doc.status === 'active'}
													<Badge variant="secondary">{t.admin.statusActive}</Badge>
												{:else}
													<Badge variant="outline" class="text-muted-foreground">
														{t.admin.statusDeleted}
													</Badge>
												{/if}
											</Table.Cell>
											<Table.Cell class="text-right">
												<Button
													variant="ghost"
													size="sm"
													disabled={doc.status === 'deleted' || deletingId === doc.doc_id}
													onclick={() => {
														deleteTarget = doc;
														deleteDialogOpen = true;
													}}
												>
													<Trash2Icon data-icon="inline-start" />
													{t.admin.deleteBtn}
												</Button>
											</Table.Cell>
										</Table.Row>
									{/each}
								</Table.Body>
							</Table.Root>
						</div>
					{/if}
				</Card.Content>

				{#if docsPage && docsPage.total_pages > 1}
					<Card.Footer class="flex flex-col items-stretch gap-3 border-t pt-4 sm:flex-row sm:items-center sm:justify-between">
						<span class="font-mono text-xs text-muted-foreground tabular-nums">
							{t.admin.pageOf} {docsPage.page} {t.admin.of} {docsPage.total_pages} ({docsPage.total}
							{t.admin.totalUnit})
						</span>
						<div class="grid grid-cols-2 gap-2 sm:flex sm:items-center">
							<Button
								variant="outline"
								size="sm"
								class="w-full sm:w-auto"
								disabled={docsPage.page <= 1}
								onclick={() => void fetchDocuments(docsPage!.page - 1)}
							>
								<ChevronLeftIcon data-icon="inline-start" />
								{t.admin.prevBtn}
							</Button>
							<Button
								variant="outline"
								size="sm"
								class="w-full sm:w-auto"
								disabled={docsPage.page >= docsPage.total_pages}
								onclick={() => void fetchDocuments(docsPage!.page + 1)}
							>
								{t.admin.nextBtn}
								<ChevronRightIcon data-icon="inline-end" />
							</Button>
						</div>
					</Card.Footer>
				{/if}
			</Card.Root>
		</Tabs.Content>

		<!-- TAB 2: LATENCY DISTRIBUTION & INDEX COMPRESSION -->
		<Tabs.Content value="latency-index" class="flex flex-col gap-6">
			{#if stats}
				<LatencyChart
					latencyByMode={stats.latency_by_mode}
					histogram={stats.latency_histogram}
					overallP50={stats.overall_p50_ms}
					overallP95={stats.overall_p95_ms}
					totalQueries={stats.total_queries_logged}
					thresholds={stats.thresholds_ms}
				/>

				<Card.Root>
					<Card.Header>
						<div class="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-start sm:justify-between">
							<div class="min-w-0">
								<Card.Title class="text-base font-medium break-words">{t.admin.indexSizeTitle}</Card.Title>
								<Card.Description>
									{t.admin.activeDocsStat}
									<span class="font-mono tabular-nums">{stats.active_docs}</span> ·
									{t.admin.deletedDocsStat}
									<span class="font-mono tabular-nums">{stats.deleted_docs}</span> ·
									{t.admin.activeTokensStat}
									<span class="font-mono tabular-nums"
										>{stats.total_active_tokens.toLocaleString()}</span
									>
								</Card.Description>
							</div>
							<Badge variant="outline" class="w-fit font-mono">
								{t.admin.activeCodecLabel} {stats.active_codec}
							</Badge>
						</div>
					</Card.Header>
					<Card.Content class="flex flex-col gap-2">
						<p class="text-[11px] text-muted-foreground md:hidden">{t.admin.scrollHint}</p>
						<Table.Root>
							<Table.Header>
								<Table.Row>
									<Table.Head class="whitespace-nowrap">{t.admin.colCodec}</Table.Head>
									<Table.Head class="text-right whitespace-nowrap">{t.admin.colCompSize}</Table.Head>
									<Table.Head class="text-right whitespace-nowrap">{t.admin.colBpe}</Table.Head>
									<Table.Head class="text-right whitespace-nowrap">{t.admin.colRatio}</Table.Head>
									<Table.Head class="whitespace-nowrap">{t.admin.colSource}</Table.Head>
									<Table.Head class="min-w-52">{t.admin.colNotes}</Table.Head>
								</Table.Row>
							</Table.Header>
							<Table.Body>
								{#each stats.codec_comparison as row (row.codec)}
									<Table.Row>
										<Table.Cell class="font-medium whitespace-nowrap">{row.label}</Table.Cell>
										<Table.Cell class="text-right font-mono text-xs whitespace-nowrap tabular-nums">
											{formatBytes(row.compressed_bytes)}
										</Table.Cell>
										<Table.Cell class="text-right font-mono text-xs whitespace-nowrap tabular-nums">
											{row.bits_per_element.toFixed(2)} bpe
										</Table.Cell>
										<Table.Cell class="text-right font-mono text-xs whitespace-nowrap tabular-nums">
											{row.ratio_vs_raw_u32.toFixed(2)}x
										</Table.Cell>
										<Table.Cell class="whitespace-nowrap">
											<Badge variant={row.source === 'live_index' ? 'secondary' : 'outline'}>
												{row.source === 'live_index' ? t.admin.sourceLive : t.admin.sourceBench}
											</Badge>
										</Table.Cell>
										<Table.Cell class="min-w-52 text-xs text-muted-foreground">{row.notes}</Table.Cell>
									</Table.Row>
								{/each}
							</Table.Body>
						</Table.Root>
					</Card.Content>
				</Card.Root>
			{/if}
		</Tabs.Content>

		<!-- TAB 3: IR EVALUATION & LUCENE BENCHMARK -->
		<Tabs.Content value="evaluation" class="flex flex-col gap-6">
			{#if evalMetrics}
				<Card.Root>
					<Card.Header>
						<div class="flex flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-start sm:justify-between">
							<div class="min-w-0">
								<Card.Title class="text-base font-medium break-words">
									{t.admin.evalCardTitle} ({evalMetrics.num_queries} {t.admin.labeledQueriesUnit})
								</Card.Title>
								<Card.Description>
									{t.admin.evalCardDescPrefix} ({evalMetrics.cohen_kappa.interpretation})
								</Card.Description>
							</div>
							<div class="flex flex-wrap items-center gap-2">
								<Badge variant={evalMetrics.is_seeded_baseline !== false ? 'outline' : 'secondary'}>
									{evalMetrics.is_seeded_baseline !== false
										? t.admin.evalSeededBadge
										: t.admin.evalImportedBadge}
								</Badge>
								<Badge
									variant="secondary"
									class="h-auto max-w-full py-0.5 text-left font-mono whitespace-normal tabular-nums"
								>
									Cohen's κ = {evalMetrics.cohen_kappa.graded_kappa.toFixed(4)} ({t.admin
										.observedLabel} {(evalMetrics.cohen_kappa.observed_agreement * 100).toFixed(1)}%)
								</Badge>
							</div>
						</div>
					</Card.Header>

					<Card.Content class="flex flex-col gap-3">
						<p class="text-xs text-muted-foreground">
							{evalMetrics.is_seeded_baseline !== false
								? t.admin.evalSeededCaption
								: t.admin.evalImportedCaption}
						</p>
						<p class="text-[11px] text-muted-foreground md:hidden">{t.admin.scrollHint}</p>
						<Table.Root>
							<Table.Header>
								<Table.Row>
									<Table.Head class="whitespace-nowrap">{t.admin.colSubset}</Table.Head>
									<Table.Head class="text-right whitespace-nowrap">{t.admin.colQueries}</Table.Head>
									<Table.Head class="text-right whitespace-nowrap">Precision@10</Table.Head>
									<Table.Head class="text-right whitespace-nowrap">MAP</Table.Head>
									<Table.Head class="text-right whitespace-nowrap">nDCG@10</Table.Head>
								</Table.Row>
							</Table.Header>
							<Table.Body>
								{#each evalMetrics.by_category as cat (cat.category)}
									<Table.Row>
										<Table.Cell class="font-mono text-xs whitespace-nowrap">{cat.category}</Table.Cell>
										<Table.Cell class="text-right font-mono text-xs whitespace-nowrap tabular-nums">
											{cat.num_queries}
										</Table.Cell>
										<Table.Cell class="text-right font-mono text-xs whitespace-nowrap tabular-nums">
											{cat.precision_at_10.toFixed(4)}
										</Table.Cell>
										<Table.Cell class="text-right font-mono text-xs whitespace-nowrap tabular-nums">
											{cat.map_score.toFixed(4)}
										</Table.Cell>
										<Table.Cell class="text-right font-mono text-xs whitespace-nowrap tabular-nums">
											{cat.ndcg_at_10.toFixed(4)}
										</Table.Cell>
									</Table.Row>
								{/each}
								<Table.Row class="font-medium">
									<Table.Cell class="whitespace-nowrap">
										{t.admin.overallRow} ({evalMetrics.num_queries}
										{t.admin.kpiNdcgQueries})
									</Table.Cell>
									<Table.Cell class="text-right font-mono text-xs whitespace-nowrap tabular-nums">
										{evalMetrics.num_queries}
									</Table.Cell>
									<Table.Cell class="text-right font-mono text-xs whitespace-nowrap tabular-nums">
										{evalMetrics.precision_at_k.toFixed(4)}
									</Table.Cell>
									<Table.Cell class="text-right font-mono text-xs whitespace-nowrap tabular-nums">
										{evalMetrics.map_score.toFixed(4)}
									</Table.Cell>
									<Table.Cell class="text-right font-mono text-xs whitespace-nowrap tabular-nums">
										{evalMetrics.ndcg_at_k.toFixed(4)}
									</Table.Cell>
								</Table.Row>
							</Table.Body>
						</Table.Root>
					</Card.Content>
				</Card.Root>
			{/if}

			{#if benchmark}
				<Card.Root>
					<Card.Header>
						<div class="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-start sm:justify-between">
							<div class="min-w-0">
								<Card.Title class="text-base font-medium break-words">{t.admin.benchCardTitle}</Card.Title>
								<Card.Description>{t.admin.benchCardDesc}</Card.Description>
							</div>
							<Badge variant={benchmark.is_seeded_baseline !== false ? 'outline' : 'secondary'} class="w-fit">
								{benchmark.is_seeded_baseline !== false
									? t.admin.benchHybridBadge
									: t.admin.benchLiveBadge}
							</Badge>
						</div>
					</Card.Header>

					<Card.Content class="flex flex-col gap-4">
						<p class="text-xs text-muted-foreground">
							{benchmark.is_seeded_baseline !== false
								? t.admin.benchHybridCaption
								: t.admin.benchLiveCaption}
						</p>
						<p class="text-[11px] text-muted-foreground md:hidden">{t.admin.scrollHint}</p>
						<Table.Root>
							<Table.Header>
								<Table.Row>
									<Table.Head class="whitespace-nowrap">{t.admin.colSystem}</Table.Head>
									<Table.Head class="text-right whitespace-nowrap">{t.admin.colCorpus}</Table.Head>
									<Table.Head class="text-right whitespace-nowrap">{t.admin.colMedian}</Table.Head>
									<Table.Head class="text-right whitespace-nowrap">{t.admin.colP95}</Table.Head>
									<Table.Head class="text-right whitespace-nowrap">{t.admin.colCompIndex}</Table.Head>
									<Table.Head class="text-right whitespace-nowrap">nDCG@10</Table.Head>
								</Table.Row>
							</Table.Header>
							<Table.Body>
								{#each benchmark.rows as row (row.run_id)}
									<Table.Row>
										<Table.Cell class="font-medium whitespace-nowrap">{row.system_name}</Table.Cell>
										<Table.Cell class="text-right font-mono text-xs whitespace-nowrap tabular-nums">
											{row.corpus_size.toLocaleString()} {t.admin.docsUnit}
										</Table.Cell>
										<Table.Cell class="text-right font-mono text-xs whitespace-nowrap tabular-nums">
											{row.median_latency_ms.toFixed(2)} ms
										</Table.Cell>
										<Table.Cell class="text-right font-mono text-xs whitespace-nowrap tabular-nums">
											{row.p95_latency_ms.toFixed(2)} ms
										</Table.Cell>
										<Table.Cell class="text-right font-mono text-xs whitespace-nowrap tabular-nums">
											{row.compressed_index_mb.toFixed(1)} MB
										</Table.Cell>
										<Table.Cell class="text-right font-mono text-xs font-medium whitespace-nowrap tabular-nums">
											{row.ndcg_at_10.toFixed(4)}
										</Table.Cell>
									</Table.Row>
								{/each}
							</Table.Body>
						</Table.Root>

						{#if benchmark.targets}
							{@const tg = benchmark.targets}
							<div class="grid gap-3 border-t pt-4 md:grid-cols-3">
								<div class="flex items-center justify-between gap-2 rounded-md border p-3 text-xs">
									<div class="flex min-w-0 flex-col gap-0.5">
										<span class="break-words text-muted-foreground">{t.admin.targetLatency}</span>
										<span class="font-mono font-medium tabular-nums">
											{tg.latency_ratio_vs_lucene.toFixed(2)}x
										</span>
									</div>
									<Badge variant={tg.latency_passed ? 'secondary' : 'destructive'} class="shrink-0">
										<CheckCircle2Icon data-icon="inline-start" />
										{tg.latency_passed ? t.admin.passBadge : t.admin.failBadge}
									</Badge>
								</div>

								<div class="flex items-center justify-between gap-2 rounded-md border p-3 text-xs">
									<div class="flex min-w-0 flex-col gap-0.5">
										<span class="break-words text-muted-foreground">{t.admin.targetSize}</span>
										<span class="font-mono font-medium tabular-nums">
											{tg.index_size_ratio_vs_lucene.toFixed(2)}x
										</span>
									</div>
									<Badge variant={tg.index_size_passed ? 'secondary' : 'destructive'} class="shrink-0">
										<CheckCircle2Icon data-icon="inline-start" />
										{tg.index_size_passed ? t.admin.passBadge : t.admin.failBadge}
									</Badge>
								</div>

								<div class="flex items-center justify-between gap-2 rounded-md border p-3 text-xs">
									<div class="flex min-w-0 flex-col gap-0.5">
										<span class="break-words text-muted-foreground">{t.admin.targetNdcg}</span>
										<span class="font-mono font-medium tabular-nums">
											{tg.ndcg_delta_vs_lucene >= 0 ? '+' : ''}{tg.ndcg_delta_vs_lucene.toFixed(4)}
										</span>
									</div>
									<Badge variant={tg.ndcg_passed ? 'secondary' : 'destructive'} class="shrink-0">
										<CheckCircle2Icon data-icon="inline-start" />
										{tg.ndcg_passed ? t.admin.passBadge : t.admin.failBadge}
									</Badge>
								</div>
							</div>
						{/if}
					</Card.Content>
				</Card.Root>
			{/if}
		</Tabs.Content>
	</Tabs.Root>
</div>

<!-- Delete Confirmation AlertDialog -->
<AlertDialog.Root bind:open={deleteDialogOpen}>
	<AlertDialog.Content>
		<AlertDialog.Header>
			<AlertDialog.Title>{t.admin.deleteDialogTitle}</AlertDialog.Title>
			<AlertDialog.Description>
				{#if deleteTarget}
					{t.admin.deleteDialogPrefix}
					<strong class="text-foreground">#{deleteTarget.doc_id} ({deleteTarget.title})</strong>
					{t.admin.deleteDialogSuffix}
				{/if}
			</AlertDialog.Description>
		</AlertDialog.Header>
		<AlertDialog.Footer>
			<AlertDialog.Cancel>{t.admin.cancelBtn}</AlertDialog.Cancel>
			<AlertDialog.Action onclick={() => void confirmDeleteDocument()}>
				{t.admin.confirmDeleteBtn}
			</AlertDialog.Action>
		</AlertDialog.Footer>
	</AlertDialog.Content>
</AlertDialog.Root>
