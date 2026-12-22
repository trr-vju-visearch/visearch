"""ViSearch Thành viên 3 package: Vietnamese normalization, readers, BM25/TF-IDF, WAND, snippets."""

from .compact_index import CompactPostingIterator, CompactRankedIndex
from .corpus import iter_corpus
from .interfaces import NO_MORE_DOCS, PostingIterator, RankedIndexInterface
from .mock_ranked_index import ListPostingIterator, MockRankedIndex
from .normalizer import (
    normalize,
    normalize_vietnamese_tones,
    strip_vietnamese_accents,
    tokenize_with_spans,
)
from .readers import read_document, read_docx, read_pdf, read_txt
from .scoring import bm25_idf, bm25_term_score, term_score, tfidf_idf, tfidf_term_score
from .service import JsonlDocStore, create_http_server, hybrid_search, is_boolean_query
from .snippet import generate_snippet
from .tv1_adapter import TV1PostingIteratorAdapter, TV1RankedAdapter
from .wand import ScoredDoc, WandStats, exhaustive_search, wand_search

__all__ = [
    "NO_MORE_DOCS",
    "PostingIterator",
    "RankedIndexInterface",
    "CompactPostingIterator",
    "CompactRankedIndex",
    "iter_corpus",
    "ListPostingIterator",
    "MockRankedIndex",
    "TV1PostingIteratorAdapter",
    "TV1RankedAdapter",
    "normalize",
    "normalize_vietnamese_tones",
    "strip_vietnamese_accents",
    "tokenize_with_spans",
    "read_document",
    "read_txt",
    "read_pdf",
    "read_docx",
    "bm25_idf",
    "bm25_term_score",
    "tfidf_idf",
    "tfidf_term_score",
    "term_score",
    "ScoredDoc",
    "WandStats",
    "wand_search",
    "exhaustive_search",
    "generate_snippet",
    "JsonlDocStore",
    "is_boolean_query",
    "hybrid_search",
    "create_http_server",
]
