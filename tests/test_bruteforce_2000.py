import random
import time
from query_engine.evaluator import evaluate_ast
from query_engine.mock_index import MockIndex
from query_engine.optimizer import optimize_ast
from query_engine.parser import (
    ASTNode,
    AndNode,
    NotNode,
    OrNode,
    PhraseNode,
    TermNode,
    parse_boolean_query,
)

VOCAB_POOL = [
    "nghị", "định", "chính", "phủ", "thuế", "ngân", "sách", "nhà", "nước",
    "luật", "quốc", "hội", "quy", "chế", "công", "văn", "tài", "liệu",
    "nội", "bộ", "tìm", "kiếm", "chỉ", "mục", "ngược", "toán", "rời", "rạc",
    "doanh", "nghiệp", "thông", "tư", "hướng", "dẫn", "quản", "lý", "học",
]

OOV_WORDS = ["khongtontai", "vũtrụ", "lượngtử"]


def build_synthetic_corpus(num_docs: int = 150, seed: int = 42) -> MockIndex:
    rng = random.Random(seed)
    docs: dict[int, str] = {}
    for doc_id in range(1, num_docs + 1):
        length = rng.randint(15, 45)
        words = [rng.choice(VOCAB_POOL) for _ in range(length)]
        docs[doc_id] = " ".join(words)

    index = MockIndex(docs)
    for deleted_id in rng.sample(range(1, num_docs + 1), 15):
        index.delete_document(deleted_id)
    return index


def _contains_subsequence(tokens: list[str], phrase: list[str]) -> bool:
    m = len(phrase)
    if m == 0 or m > len(tokens):
        return False
    for i in range(len(tokens) - m + 1):
        if tokens[i : i + m] == phrase:
            return True
    return False


def brute_force_eval(
    node: ASTNode,
    doc_tokens: dict[int, list[str]],
    doc_token_sets: dict[int, set[str]],
    active_set: set[int],
) -> set[int]:
    """Đánh giá vét cạn trực tiếp trên văn bản gốc và cây AST chưa tối ưu."""
    if isinstance(node, TermNode):
        return {d for d in active_set if node.term in doc_token_sets[d]}
    if isinstance(node, PhraseNode):
        return {
            d for d in active_set if _contains_subsequence(doc_tokens[d], node.terms)
        }
    if isinstance(node, NotNode):
        return active_set - brute_force_eval(
            node.child, doc_tokens, doc_token_sets, active_set
        )
    if isinstance(node, AndNode):
        res = set(active_set)
        for c in node.children:
            res &= brute_force_eval(c, doc_tokens, doc_token_sets, active_set)
        return res
    if isinstance(node, OrNode):
        res: set[int] = set()
        for c in node.children:
            res |= brute_force_eval(c, doc_tokens, doc_token_sets, active_set)
        return res
    raise TypeError(f"Unknown AST node: {type(node)}")


def generate_random_query(rng: random.Random, depth: int = 0) -> str:
    """Sinh ngẫu nhiên truy vấn Boole gồm AND, OR, NOT, ngoặc và cụm từ."""
    if depth >= 3 or (depth >= 1 and rng.random() < 0.45):
        kind = rng.random()
        if kind < 0.25:
            k = rng.choice([2, 3])
            phrase = " ".join(rng.choice(VOCAB_POOL) for _ in range(k))
            return f'"{phrase}"'
        if kind < 0.32:
            return rng.choice(OOV_WORDS)
        return rng.choice(VOCAB_POOL)

    op = rng.choices(["AND", "OR", "NOT"], weights=[0.45, 0.35, 0.20])[0]
    if op == "NOT":
        sub = generate_random_query(rng, depth + 1)
        return f"NOT ({sub})"
    left = generate_random_query(rng, depth + 1)
    right = generate_random_query(rng, depth + 1)
    return f"({left} {op} {right})"


def run_2000_bruteforce_tests() -> None:
    index = build_synthetic_corpus(num_docs=150, seed=42)
    active_set = set(index.get_active_docs())

    raw_tokens_map: dict[bool, dict[int, list[str]]] = {}
    raw_sets_map: dict[bool, dict[int, set[str]]] = {}
    for acc in (True, False):
        toks = {
            d: index.normalize(index.docs[d], accent_sensitive=acc) for d in active_set
        }
        raw_tokens_map[acc] = toks
        raw_sets_map[acc] = {d: set(t) for d, t in toks.items()}

    rng = random.Random(2026)
    total_queries = 2000
    t0 = time.perf_counter()

    for idx in range(1, total_queries + 1):
        accent_sensitive = idx <= 1500
        query_str = generate_random_query(rng)

        ast_raw = parse_boolean_query(query_str, index, accent_sensitive)
        ast_opt = optimize_ast(ast_raw, index, accent_sensitive)

        actual = evaluate_ast(ast_opt, index, accent_sensitive)
        expected = sorted(
            brute_force_eval(
                ast_raw,
                raw_tokens_map[accent_sensitive],
                raw_sets_map[accent_sensitive],
                active_set,
            )
        )

        assert actual == expected, (
            f"SAI KHỚP tại truy vấn #{idx}: {query_str}\n"
            f"  accent_sensitive={accent_sensitive}\n"
            f"  actual  ={actual[:10]} (len={len(actual)})\n"
            f"  expected={expected[:10]} (len={len(expected)})"
        )

    elapsed_ms = (time.perf_counter() - t0) * 1000
    print(
        f"[PASS] Khớp 100% ({total_queries}/{total_queries}) truy vấn Boole & cụm từ "
        f"so với vét cạn trong {elapsed_ms:.1f} ms."
    )


if __name__ == "__main__":
    run_2000_bruteforce_tests()