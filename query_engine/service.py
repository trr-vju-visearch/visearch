from __future__ import annotations
import time
from typing import Any
from shared.interfaces import SearchIndexInterface
from .bk_tree import BKTree, expand_ast_fuzzy
from .evaluator import evaluate_ast
from .lexer import QuerySyntaxError
from .optimizer import optimize_ast
from .parser import parse_boolean_query


class BooleanQueryService:
    """Dịch vụ truy vấn Boole + sửa lỗi BK-Tree + xuất JSON AST chuẩn cho hệ thống."""

    def __init__(
        self,
        index: SearchIndexInterface,
        bktree_min_df: int = 1,
        bktree_min_word_len: int = 2,
        eager_build_bktree: bool = False,
    ):
        self.index = index
        self.bktree_min_df = bktree_min_df
        self.bktree_min_word_len = bktree_min_word_len
        self._bk_trees: dict[bool, BKTree] = {}

        if eager_build_bktree:
            self.get_bktree(accent_sensitive=True)
            self.get_bktree(accent_sensitive=False)

    def get_bktree(self, accent_sensitive: bool = True) -> BKTree:
        tree = self._bk_trees.get(accent_sensitive)
        if tree is None:
            tree = BKTree.build_from_index(
                self.index,
                accent_sensitive=accent_sensitive,
                min_df=self.bktree_min_df,
                min_word_len=self.bktree_min_word_len,
            )
            self._bk_trees[accent_sensitive] = tree
        return tree

    def invalidate_bktree(self) -> None:
        """Gọi sau khi thêm/xóa tài liệu để dựng lại cây BK theo từ điển mới."""
        self._bk_trees.clear()

    def suggest_for_free_query(
        self,
        raw_query: str,
        accent_sensitive: bool = True,
        max_dist: int = 2,
        top_k: int = 3,
    ) -> tuple[dict[str, list[str]], list[str], float]:
        """
        Hàm tiện ích nối với WAND tự do của TV3 (vn_ranker/service.py):
        trả về (spell_corrections, fuzzy_terms, fuzzy_expand_ms).
        """
        t0 = time.perf_counter()
        tokens = self.index.normalize(raw_query, accent_sensitive=accent_sensitive)
        bk_tree = self.get_bktree(accent_sensitive=accent_sensitive)

        corrections: dict[str, list[str]] = {}
        fuzzy_terms: list[str] = []
        seen_fuzzy: set[str] = set()

        for tok in tokens:
            if self.index.get_df(tok, accent_sensitive=accent_sensitive) > 0:
                continue
            if tok in corrections:
                continue
            sug = bk_tree.suggest(tok, max_dist=max_dist, top_k=top_k)
            if sug:
                corrections[tok] = sug
                for s in sug:
                    if s not in seen_fuzzy:
                        seen_fuzzy.add(s)
                        fuzzy_terms.append(s)

        elapsed_ms = round((time.perf_counter() - t0) * 1000, 4)
        return corrections, fuzzy_terms, elapsed_ms

    def search(
        self,
        raw_query: str,
        accent_sensitive: bool = True,
        enable_fuzzy: bool = True,
        max_fuzzy_dist: int = 2,
        top_k_fuzzy: int = 3,
    ) -> dict[str, Any]:
        """Thực thi đầy đủ pipeline Boole và trả JSON khớp shared/ast_schema_sample.json."""
        t_total = time.perf_counter()

        # 1. Parse cú pháp thành ast_raw
        t0 = time.perf_counter()
        try:
            ast_raw = parse_boolean_query(
                raw_query, self.index, accent_sensitive=accent_sensitive
            )
        except QuerySyntaxError as exc:
            parse_ms = round((time.perf_counter() - t0) * 1000, 4)
            total_ms = round((time.perf_counter() - t_total) * 1000, 4)
            return {
                "status": "error",
                "error": str(exc),
                "error_pos": exc.pos,
                "mode_used": "boolean",
                "doc_ids": [],
                "total_hits": 0,
                "spell_corrections": {},
                "fuzzy_terms": [],
                "ast_raw": None,
                "ast_optimized": None,
                "metrics": {
                    "parse_ms": parse_ms,
                    "fuzzy_expand_ms": 0.0,
                    "optimize_ms": 0.0,
                    "eval_ms": 0.0,
                    "total_ms": total_ms,
                },
            }
        parse_ms = round((time.perf_counter() - t0) * 1000, 4)

        # 2. Mở rộng sửa lỗi chính tả bằng BK-Tree (chỉ áp dụng cho từ có df == 0)
        t1 = time.perf_counter()
        if enable_fuzzy:
            bk_tree = self.get_bktree(accent_sensitive=accent_sensitive)
            ast_expanded, spell_corrections = expand_ast_fuzzy(
                ast_raw,
                self.index,
                bk_tree,
                accent_sensitive=accent_sensitive,
                max_dist=max_fuzzy_dist,
                top_k=top_k_fuzzy,
            )
        else:
            ast_expanded = ast_raw
            spell_corrections = {}
        fuzzy_expand_ms = round((time.perf_counter() - t1) * 1000, 4)

        fuzzy_terms: list[str] = []
        seen_f: set[str] = set()
        for cands in spell_corrections.values():
            for c in cands:
                if c not in seen_f:
                    seen_f.add(c)
                    fuzzy_terms.append(c)

        # 3. Tối ưu cây AST (De Morgan + sắp xếp df tăng dần + phép hiệu)
        t2 = time.perf_counter()
        ast_opt = optimize_ast(
            ast_expanded, self.index, accent_sensitive=accent_sensitive
        )
        optimize_ms = round((time.perf_counter() - t2) * 1000, 4)

        # 4. Thực thi tìm tập doc_ids
        t3 = time.perf_counter()
        doc_ids = evaluate_ast(
            ast_opt, self.index, accent_sensitive=accent_sensitive
        )
        eval_ms = round((time.perf_counter() - t3) * 1000, 4)
        total_ms = round((time.perf_counter() - t_total) * 1000, 4)

        return {
            "status": "ok",
            "error": None,
            "mode_used": "boolean",
            "doc_ids": doc_ids,
            "total_hits": len(doc_ids),
            "spell_corrections": spell_corrections,
            "fuzzy_terms": fuzzy_terms,
            "ast_raw": ast_raw.to_dict(self.index, accent_sensitive),
            "ast_optimized": ast_opt.to_dict(self.index, accent_sensitive),
            "metrics": {
                "parse_ms": parse_ms,
                "fuzzy_expand_ms": fuzzy_expand_ms,
                "optimize_ms": optimize_ms,
                "eval_ms": eval_ms,
                "total_ms": total_ms,
            },
        }