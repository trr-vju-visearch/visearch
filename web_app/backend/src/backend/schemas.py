"""Pydantic v2 request and response contracts conforming to shared/ast_schema_sample.json."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ASTNodeModel(BaseModel):
    type: str
    label: str
    df: int | None = None
    children: list[ASTNodeModel] = Field(default_factory=list)


ASTNodeModel.model_rebuild()


class SearchRequestModel(BaseModel):
    query: str = Field(..., description="Vietnamese search query (keywords, quotes, AND/OR/NOT)")
    mode: Literal["boolean", "bm25", "tfidf"] = "bm25"
    top_k: int = Field(default=10, ge=1, le=100)
    fuzzy: bool = True
    fuzzy_max_dist: Literal[1, 2] = 2
    accent_insensitive: bool = False


class SearchTimingsModel(BaseModel):
    parse_ms: float
    core_ms: float
    snippet_ms: float
    total_ms: float
    fuzzy_expand_ms: float = 0.0
    optimize_ms: float = 0.0
    eval_ms: float = 0.0


class SearchResultItemModel(BaseModel):
    doc_id: int
    title: str
    filename: str | None = None
    file_type: str | None = None
    uploaded_at: str | None = None
    score: float | None = None
    snippet_html: str


class SearchResponseModel(BaseModel):
    status: Literal["ok", "error"]
    error: str | None = None
    error_pos: int | None = None
    mode: Literal["boolean", "bm25", "tfidf"]
    mode_used: str | None = None
    doc_ids: list[int] = Field(default_factory=list)
    total_hits: int = 0
    results: list[SearchResultItemModel] = Field(default_factory=list)
    spell_corrections: dict[str, list[str]] = Field(default_factory=dict)
    fuzzy_terms: list[str] = Field(default_factory=list)
    ast_raw: ASTNodeModel | None = None
    ast_optimized: ASTNodeModel | None = None
    timings: SearchTimingsModel
    metrics: SearchTimingsModel


class DocumentRecordModel(BaseModel):
    doc_id: int
    title: str
    filename: str
    file_type: Literal["PDF", "DOCX", "TXT"]
    file_size_bytes: int
    token_count: int
    uploaded_at: str
    deleted_at: str | None = None
    status: Literal["active", "deleted"]


class PaginatedDocumentsResponse(BaseModel):
    items: list[DocumentRecordModel]
    total: int
    active_count: int
    deleted_count: int
    page: int
    page_size: int
    total_pages: int


class DocumentUploadResponse(BaseModel):
    status: Literal["ok"] = "ok"
    document: DocumentRecordModel


class DocumentDeleteResponse(BaseModel):
    status: Literal["ok"] = "ok"
    doc_id: int
    deleted: bool


class ModeLatencySummaryModel(BaseModel):
    mode: str
    count: int
    p50_ms: float
    p95_ms: float
    mean_ms: float
    max_ms: float


class LatencyBucketModel(BaseModel):
    bucket: str
    count: int


class CodecComparisonRowModel(BaseModel):
    codec: str
    label: str
    compressed_bytes: int
    bits_per_element: float
    ratio_vs_raw_u32: float
    source: Literal["live_index", "benchmark_reference"]
    notes: str


class AdminStatsResponse(BaseModel):
    active_docs: int
    deleted_docs: int
    total_docs: int
    total_active_tokens: int
    avg_doc_length: float
    vocab_accent: int
    vocab_no_accent: int
    active_codec: str
    total_queries_logged: int
    overall_p50_ms: float
    overall_p95_ms: float
    latency_by_mode: list[ModeLatencySummaryModel]
    latency_histogram: list[LatencyBucketModel]
    thresholds_ms: dict[str, float]
    codec_comparison: list[CodecComparisonRowModel]


class CategoryEvalSummaryModel(BaseModel):
    category: str
    num_queries: int
    precision_at_10: float
    map_score: float
    ndcg_at_10: float


class CohenKappaSummaryModel(BaseModel):
    graded_kappa: float
    binary_kappa: float
    observed_agreement: float
    num_judged_pairs: int
    interpretation: str


class EvalMetricsResponse(BaseModel):
    num_queries: int
    k: int
    precision_at_k: float
    map_score: float
    ndcg_at_k: float
    cohen_kappa: CohenKappaSummaryModel
    by_category: list[CategoryEvalSummaryModel]
    data_origin: str = "seeded_demo_baseline"
    is_seeded_baseline: bool = True
    notes: str = ""


class BenchmarkSystemRowModel(BaseModel):
    run_id: str
    system_name: str
    corpus_size: int
    median_latency_ms: float
    p95_latency_ms: float
    compressed_index_mb: float
    ndcg_at_10: float
    precision_at_10: float | None = None
    map_score: float | None = None
    data_origin: str = "hybrid_tv3_verified_and_reference"
    metric_provenance: dict[str, str] = Field(default_factory=dict)
    created_at: str


class BenchmarkTargetsCheckModel(BaseModel):
    latency_ratio_vs_lucene: float
    latency_target_max_ratio: float = 5.0
    latency_passed: bool
    index_size_ratio_vs_lucene: float
    index_size_target_max_ratio: float = 1.5
    index_size_passed: bool
    ndcg_delta_vs_lucene: float
    ndcg_max_allowed_drop: float = 0.02
    ndcg_passed: bool


class EvalBenchmarkResponse(BaseModel):
    rows: list[BenchmarkSystemRowModel]
    targets: BenchmarkTargetsCheckModel | None = None
    data_origin: str = "hybrid_tv3_verified_and_reference"
    is_seeded_baseline: bool = True
    notes: str = ""
