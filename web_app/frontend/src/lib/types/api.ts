export type SearchMode = 'bm25' | 'tfidf' | 'boolean';

export interface ASTNode {
	type: 'TERM' | 'PHRASE' | 'NOT' | 'AND' | 'OR' | string;
	label: string;
	df: number | null;
	children: ASTNode[];
}

export interface SearchTimings {
	parse_ms: number;
	core_ms: number;
	snippet_ms: number;
	total_ms: number;
	fuzzy_expand_ms?: number;
	optimize_ms?: number;
	eval_ms?: number;
}

export interface SearchResultItem {
	doc_id: number;
	title: string;
	filename?: string | null;
	file_type?: 'PDF' | 'DOCX' | 'TXT' | string | null;
	uploaded_at?: string | null;
	score: number | null;
	snippet_html: string;
}

export interface SearchResponse {
	status: 'ok' | 'error';
	error: string | null;
	error_pos?: number | null;
	mode: SearchMode;
	mode_used: string | null;
	doc_ids: number[];
	total_hits: number;
	results: SearchResultItem[];
	spell_corrections: Record<string, string[]>;
	fuzzy_terms: string[];
	ast_raw: ASTNode | null;
	ast_optimized: ASTNode | null;
	timings: SearchTimings;
	metrics?: SearchTimings;
}

export interface DocumentRecord {
	doc_id: number;
	title: string;
	filename: string;
	file_type: 'PDF' | 'DOCX' | 'TXT';
	file_size_bytes: number;
	token_count: number;
	uploaded_at: string;
	deleted_at: string | null;
	status: 'active' | 'deleted';
}

export interface PaginatedDocumentsResponse {
	items: DocumentRecord[];
	total: number;
	active_count: number;
	deleted_count: number;
	page: number;
	page_size: number;
	total_pages: number;
}

export interface ModeLatencySummary {
	mode: string;
	count: number;
	p50_ms: number;
	p95_ms: number;
	mean_ms: number;
	max_ms: number;
}

export interface LatencyBucket {
	bucket: string;
	count: number;
}

export interface CodecComparisonRow {
	codec: string;
	label: string;
	compressed_bytes: number;
	bits_per_element: number;
	ratio_vs_raw_u32: number;
	source: 'live_index' | 'benchmark_reference';
	notes: string;
}

export interface AdminStatsResponse {
	active_docs: number;
	deleted_docs: number;
	total_docs: number;
	total_active_tokens: number;
	avg_doc_length: number;
	vocab_accent: number;
	vocab_no_accent: number;
	active_codec: string;
	total_queries_logged: number;
	overall_p50_ms: number;
	overall_p95_ms: number;
	latency_by_mode: ModeLatencySummary[];
	latency_histogram: LatencyBucket[];
	thresholds_ms: {
		boolean_median_ms: number;
		ranked_median_ms: number;
		ranked_p95_ms: number;
	};
	codec_comparison: CodecComparisonRow[];
}

export interface CategoryEvalSummary {
	category: string;
	num_queries: number;
	precision_at_10: number;
	map_score: number;
	ndcg_at_10: number;
}

export interface CohenKappaSummary {
	graded_kappa: number;
	binary_kappa: number;
	observed_agreement: number;
	num_judged_pairs: number;
	interpretation: string;
}

export interface EvalMetricsResponse {
	num_queries: number;
	k: number;
	precision_at_k: number;
	map_score: number;
	ndcg_at_k: number;
	cohen_kappa: CohenKappaSummary;
	by_category: CategoryEvalSummary[];
	data_origin?: string;
	is_seeded_baseline?: boolean;
	notes?: string;
}

export interface BenchmarkSystemRow {
	run_id: string;
	system_name: string;
	corpus_size: number;
	median_latency_ms: number;
	p95_latency_ms: number;
	compressed_index_mb: number;
	ndcg_at_10: number;
	precision_at_10: number | null;
	map_score: number | null;
	data_origin?: string;
	metric_provenance?: Record<string, string>;
	created_at: string;
}

export interface BenchmarkTargetsCheck {
	latency_ratio_vs_lucene: number;
	latency_target_max_ratio: number;
	latency_passed: boolean;
	index_size_ratio_vs_lucene: number;
	index_size_target_max_ratio: number;
	index_size_passed: boolean;
	ndcg_delta_vs_lucene: number;
	ndcg_max_allowed_drop: number;
	ndcg_passed: boolean;
}

export interface EvalBenchmarkResponse {
	rows: BenchmarkSystemRow[];
	targets: BenchmarkTargetsCheck | null;
	data_origin?: string;
	is_seeded_baseline?: boolean;
	notes?: string;
}
