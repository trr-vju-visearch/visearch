from bisect import bisect_left
from shared.interfaces import SearchIndexInterface
from .parser import ASTNode, AndNode, NotNode, OrNode, PhraseNode, TermNode


def intersect_sorted(a: list[int], b: list[int]) -> list[int]:
    """Phép giao hai danh sách doc_id đã sắp xếp tăng dần - O(|A| + |B|)."""
    res: list[int] = []
    i = j = 0
    la, lb = len(a), len(b)
    while i < la and j < lb:
        if a[i] == b[j]:
            res.append(a[i])
            i += 1
            j += 1
        elif a[i] < b[j]:
            i += 1
        else:
            j += 1
    return res


def union_sorted(a: list[int], b: list[int]) -> list[int]:
    """Phép hợp hai danh sách doc_id đã sắp xếp tăng dần - O(|A| + |B|)."""
    res: list[int] = []
    i = j = 0
    la, lb = len(a), len(b)
    while i < la and j < lb:
        if a[i] == b[j]:
            res.append(a[i])
            i += 1
            j += 1
        elif a[i] < b[j]:
            res.append(a[i])
            i += 1
        else:
            res.append(b[j])
            j += 1
    if i < la:
        res.extend(a[i:])
    if j < lb:
        res.extend(b[j:])
    return res


def diff_sorted(a: list[int], b: list[int]) -> list[int]:
    """Phép hiệu A \\ B trên hai danh sách doc_id đã sắp xếp tăng dần - O(|A| + |B|)."""
    res: list[int] = []
    i = j = 0
    la, lb = len(a), len(b)
    while i < la and j < lb:
        if a[i] == b[j]:
            i += 1
            j += 1
        elif a[i] < b[j]:
            res.append(a[i])
            i += 1
        else:
            j += 1
    if i < la:
        res.extend(a[i:])
    return res


def _has_consecutive_positions(pos_lists: list[list[int]]) -> bool:
    """Kiểm tra có tồn tại vị trí p trong pos_lists[0] sao cho p+k thuộc pos_lists[k]."""
    for start_pos in pos_lists[0]:
        matched_all = True
        for offset in range(1, len(pos_lists)):
            target = start_pos + offset
            plist = pos_lists[offset]
            idx = bisect_left(plist, target)
            if idx >= len(plist) or plist[idx] != target:
                matched_all = False
                break
        if matched_all:
            return True
    return False


def evaluate_phrase(
    terms: list[str], index: SearchIndexInterface, accent_sensitive: bool = True
) -> list[int]:
    """Tìm tất cả doc_id chứa chính xác cụm từ liên tiếp dùng chỉ mục vị trí (F2)."""
    if not terms:
        return []
    if len(terms) == 1:
        return list(index.get_postings(terms[0], accent_sensitive))

    unique_terms = sorted(set(terms), key=lambda t: index.get_df(t, accent_sensitive))
    candidates = list(index.get_postings(unique_terms[0], accent_sensitive))
    for term in unique_terms[1:]:
        if not candidates:
            return []
        candidates = intersect_sorted(
            candidates, index.get_postings(term, accent_sensitive)
        )

    matched_docs: list[int] = []
    for doc_id in candidates:
        pos_lists = [index.get_positions(t, doc_id, accent_sensitive) for t in terms]
        if any(not pl for pl in pos_lists):
            continue
        if _has_consecutive_positions(pos_lists):
            matched_docs.append(doc_id)

    return matched_docs


def evaluate_ast(
    node: ASTNode, index: SearchIndexInterface, accent_sensitive: bool = True
) -> list[int]:
    """Thực thi cây AST đã tối ưu và trả về danh sách doc_id tăng dần."""
    if isinstance(node, TermNode):
        return list(index.get_postings(node.term, accent_sensitive))

    if isinstance(node, PhraseNode):
        return evaluate_phrase(node.terms, index, accent_sensitive)

    if isinstance(node, NotNode):
        universe = index.get_active_docs()
        excluded = evaluate_ast(node.child, index, accent_sensitive)
        return diff_sorted(universe, excluded)

    if isinstance(node, AndNode):
        pos_nodes = [c for c in node.children if not isinstance(c, NotNode)]
        neg_nodes = [c for c in node.children if isinstance(c, NotNode)]

        if pos_nodes:
            res = evaluate_ast(pos_nodes[0], index, accent_sensitive)
            for child in pos_nodes[1:]:
                if not res:
                    return []
                res = intersect_sorted(res, evaluate_ast(child, index, accent_sensitive))
            for neg in neg_nodes:
                if not res:
                    return []
                res = diff_sorted(res, evaluate_ast(neg.child, index, accent_sensitive))
            return res

        res = index.get_active_docs()
        for neg in neg_nodes:
            if not res:
                return []
            res = diff_sorted(res, evaluate_ast(neg.child, index, accent_sensitive))
        return res

    if isinstance(node, OrNode):
        res: list[int] = []
        for child in node.children:
            res = union_sorted(res, evaluate_ast(child, index, accent_sensitive))
        return res

    raise TypeError(f"Không hỗ trợ loại nút AST: {type(node)}")