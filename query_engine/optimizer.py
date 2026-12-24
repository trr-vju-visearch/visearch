from __future__ import annotations
from shared.interfaces import SearchIndexInterface
from .parser import ASTNode, AndNode, NotNode, OrNode, PhraseNode, TermNode


def _push_not_down(node: ASTNode, negated: bool = False) -> ASTNode:
    """Chuyển cây AST về dạng chuẩn phủ định (NNF) bằng luật De Morgan."""
    if isinstance(node, NotNode):
        return _push_not_down(node.child, negated=not negated)

    if isinstance(node, AndNode):
        if negated:
            # NOT (A AND B) => (NOT A) OR (NOT B)
            return OrNode(
                children=[_push_not_down(c, negated=True) for c in node.children],
                note="De Morgan",
            )
        return AndNode(
            children=[_push_not_down(c, negated=False) for c in node.children],
            note=node.note,
        )

    if isinstance(node, OrNode):
        if negated:
            # NOT (A OR B) => (NOT A) AND (NOT B)
            return AndNode(
                children=[_push_not_down(c, negated=True) for c in node.children],
                note="De Morgan",
            )
        return OrNode(
            children=[_push_not_down(c, negated=False) for c in node.children],
            note=node.note,
        )

    return NotNode(node) if negated else node


def _estimate_df(
    node: ASTNode, index: SearchIndexInterface, accent_sensitive: bool
) -> int:
    """Ước lượng nhanh kích thước tập kết quả của nút dựa trên df từ từ điển."""
    if isinstance(node, TermNode):
        return index.get_df(node.term, accent_sensitive)
    if isinstance(node, PhraseNode):
        if not node.terms:
            return 0
        return min(index.get_df(t, accent_sensitive) for t in node.terms)
    if isinstance(node, NotNode):
        return _estimate_df(node.child, index, accent_sensitive)
    if isinstance(node, AndNode):
        if not node.children:
            return 0
        return min(_estimate_df(c, index, accent_sensitive) for c in node.children)
    if isinstance(node, OrNode):
        return sum(_estimate_df(c, index, accent_sensitive) for c in node.children)
    return 0


def _flatten_and_reorder(
    node: ASTNode, index: SearchIndexInterface, accent_sensitive: bool
) -> ASTNode:
    """Làm phẳng AND/OR lồng nhau và sắp xếp thứ tự giao tăng dần theo df."""
    if isinstance(node, AndNode):
        flat: list[ASTNode] = []
        used_demorgan = "De Morgan" in node.note
        for child in node.children:
            opt_child = _flatten_and_reorder(child, index, accent_sensitive)
            if isinstance(opt_child, AndNode):
                if "De Morgan" in opt_child.note:
                    used_demorgan = True
                flat.extend(opt_child.children)
            else:
                flat.append(opt_child)

        if len(flat) == 1:
            return flat[0]

        pos_children = [c for c in flat if not isinstance(c, NotNode)]
        neg_children = [c for c in flat if isinstance(c, NotNode)]

        pos_children.sort(key=lambda c: _estimate_df(c, index, accent_sensitive))
        neg_children.sort(
            key=lambda c: _estimate_df(c.child, index, accent_sensitive), reverse=True
        )

        tags: list[str] = []
        if used_demorgan:
            tags.append("De Morgan")
        if pos_children:
            tags.append("sorted df")
        if neg_children:
            tags.append("diff")

        return AndNode(
            children=pos_children + neg_children,
            note=" + ".join(tags),
        )

    if isinstance(node, OrNode):
        flat_or: list[ASTNode] = []
        used_demorgan = "De Morgan" in node.note
        for child in node.children:
            opt_child = _flatten_and_reorder(child, index, accent_sensitive)
            if isinstance(opt_child, OrNode):
                if "De Morgan" in opt_child.note:
                    used_demorgan = True
                flat_or.extend(opt_child.children)
            else:
                flat_or.append(opt_child)

        if len(flat_or) == 1:
            return flat_or[0]

        return OrNode(
            children=flat_or,
            note="De Morgan" if used_demorgan else "",
        )

    if isinstance(node, NotNode):
        return NotNode(_flatten_and_reorder(node.child, index, accent_sensitive))

    return node


def optimize_ast(
    root: ASTNode, index: SearchIndexInterface, accent_sensitive: bool = True
) -> ASTNode:
    """Hàm chính tối ưu cây AST (T3) mà không sửa đổi cây gốc ast_raw."""
    nnf_tree = _push_not_down(root, negated=False)
    return _flatten_and_reorder(nnf_tree, index, accent_sensitive)