from __future__ import annotations
from shared.interfaces import SearchIndexInterface
from .parser import ASTNode, AndNode, NotNode, OrNode, PhraseNode, TermNode


def levenshtein_distance(a: str, b: str) -> int:
    """Khoảng cách chỉnh sửa Levenshtein chuẩn (thỏa mãn chặt bất đẳng thức tam giác)."""
    if a == b:
        return 0
    la, lb = len(a), len(b)
    if la == 0:
        return lb
    if lb == 0:
        return la
    if la < lb:
        a, b = b, a
        la, lb = lb, la

    prev = list(range(lb + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i] + [0] * lb
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            del_cost = prev[j] + 1
            ins_cost = curr[j - 1] + 1
            sub_cost = prev[j - 1] + cost
            curr[j] = del_cost if del_cost < ins_cost else ins_cost
            if sub_cost < curr[j]:
                curr[j] = sub_cost
        prev = curr
    return prev[-1]


class _BKNode:
    __slots__ = ("word", "df", "children")

    def __init__(self, word: str, df: int = 1):
        self.word: str = word
        self.df: int = df
        self.children: dict[int, _BKNode] = {}


class BKTree:
    """Cây Burkhard-Keller cho tìm kiếm gần đúng (sửa lỗi chính tả tiếng Việt)."""

    def __init__(self, min_df: int = 1, min_word_len: int = 2):
        self.root: _BKNode | None = None
        self.size: int = 0
        self.min_df: int = min_df
        self.min_word_len: int = min_word_len

    def insert(self, word: str, df: int = 1) -> bool:
        """Chèn từ vào cây BK (không dùng đệ quy để an toàn với từ điển 100k+ từ)."""
        if not word or df < self.min_df or len(word) < self.min_word_len:
            return False

        if self.root is None:
            self.root = _BKNode(word, df)
            self.size = 1
            return True

        node = self.root
        while True:
            dist = levenshtein_distance(word, node.word)
            if dist == 0:
                if df > node.df:
                    node.df = df
                return False
            nxt = node.children.get(dist)
            if nxt is None:
                node.children[dist] = _BKNode(word, df)
                self.size += 1
                return True
            node = nxt

    @classmethod
    def build_from_index(
        cls,
        index: SearchIndexInterface,
        accent_sensitive: bool = True,
        min_df: int = 1,
        min_word_len: int = 2,
    ) -> BKTree:
        """Dựng cây BK từ từ điển của chỉ mục; ưu tiên từ có df cao gần gốc."""
        tree = cls(min_df=min_df, min_word_len=min_word_len)
        vocab = index.get_vocabulary(accent_sensitive=accent_sensitive)
        weighted: list[tuple[int, str]] = []
        for term in vocab:
            if len(term) < min_word_len:
                continue
            df = index.get_df(term, accent_sensitive=accent_sensitive)
            if df >= min_df:
                weighted.append((df, term))

        weighted.sort(key=lambda item: (-item[0], item[1]))
        for df, term in weighted:
            tree.insert(term, df=df)
        return tree

    def search(
        self, query: str, max_dist: int = 1
    ) -> tuple[list[tuple[str, int, int]], dict[str, int]]:
        """
        Trả về danh sách (word, distance, df) có khoảng cách <= max_dist
        kèm thống kê cắt tỉa: nodes_visited, total_nodes.
        """
        if self.root is None or max_dist < 0:
            return [], {"nodes_visited": 0, "total_nodes": self.size}

        matches: list[tuple[str, int, int]] = []
        visited = 0
        stack: list[_BKNode] = [self.root]

        while stack:
            node = stack.pop()
            visited += 1
            dist = levenshtein_distance(query, node.word)
            if dist <= max_dist:
                matches.append((node.word, dist, node.df))

            low = dist - max_dist
            high = dist + max_dist
            for edge_dist, child in node.children.items():
                if low <= edge_dist <= high:
                    stack.append(child)

        matches.sort(key=lambda item: (item[1], -item[2], item[0]))
        return matches, {"nodes_visited": visited, "total_nodes": self.size}

    def suggest(
        self,
        term: str,
        max_dist: int = 2,
        top_k: int = 3,
        min_query_len: int = 3,
    ) -> list[str]:
        """
        Gợi ý sửa lỗi thích ứng: ưu tiên tìm d=1 trước cho nhanh;
        chỉ mở rộng d=2 khi d=1 rỗng và từ đủ dài (>= 4 ký tự).
        """
        if self.root is None or len(term) < min_query_len or max_dist <= 0 or top_k <= 0:
            return []

        matches_d1, _ = self.search(term, max_dist=1)
        candidates = [w for w, d, _ in matches_d1 if d > 0]
        if candidates:
            return candidates[:top_k]

        if max_dist >= 2 and len(term) >= 4:
            matches_d2, _ = self.search(term, max_dist=2)
            candidates = [w for w, d, _ in matches_d2 if d > 0]
            return candidates[:top_k]

        return []


def expand_ast_fuzzy(
    node: ASTNode,
    index: SearchIndexInterface,
    bk_tree: BKTree,
    accent_sensitive: bool = True,
    max_dist: int = 2,
    top_k: int = 3,
) -> tuple[ASTNode, dict[str, list[str]]]:
    """
    Mở rộng tự động các từ ngoài từ điển (df == 0) trên cây AST bằng BK-Tree
    mà không làm thay đổi cây gốc ast_raw.
    """
    corrections: dict[str, list[str]] = {}

    def _walk(curr: ASTNode) -> ASTNode:
        if isinstance(curr, TermNode):
            if index.get_df(curr.term, accent_sensitive) > 0:
                return TermNode(curr.term)
            suggestions = bk_tree.suggest(
                curr.term, max_dist=max_dist, top_k=top_k
            )
            if not suggestions:
                return TermNode(curr.term)
            corrections[curr.term] = suggestions
            if len(suggestions) == 1:
                return TermNode(suggestions[0])
            return OrNode(
                children=[TermNode(s) for s in suggestions],
                note=f"fuzzy:{curr.term}",
            )

        if isinstance(curr, PhraseNode):
            new_terms: list[str] = []
            for t in curr.terms:
                if index.get_df(t, accent_sensitive) > 0:
                    new_terms.append(t)
                else:
                    sug = bk_tree.suggest(t, max_dist=max_dist, top_k=1)
                    if sug:
                        corrections[t] = sug
                        new_terms.append(sug[0])
                    else:
                        new_terms.append(t)
            return PhraseNode(raw_phrase=" ".join(new_terms), terms=new_terms)

        if isinstance(curr, NotNode):
            return NotNode(_walk(curr.child))

        if isinstance(curr, AndNode):
            return AndNode(children=[_walk(c) for c in curr.children], note=curr.note)

        if isinstance(curr, OrNode):
            return OrNode(children=[_walk(c) for c in curr.children], note=curr.note)

        return curr

    expanded = _walk(node)
    return expanded, corrections