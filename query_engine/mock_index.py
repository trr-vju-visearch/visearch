import re
import unicodedata
from collections import defaultdict
from shared.interfaces import SearchIndexInterface

try:
    from vn_ranker.normalizer import normalize as _vn_normalize
except ImportError:
    _vn_normalize = None

SAMPLE_DOCS: dict[int, str] = {
    1: "Nghị định của Chính phủ quy định chi tiết luật thuế thu nhập doanh nghiệp.",
    2: "Quốc hội thông qua nghị quyết về dự toán ngân sách nhà nước năm 2026.",
    3: "Bộ Tài chính ban hành thông tư hướng dẫn quản lý ngân sách nhà nước và thuế.",
    4: "Quy chế đào tạo đại học và đánh giá học phần toán rời rạc.",
    5: "Luận văn xây dựng máy tìm kiếm văn bản tiếng Việt với chỉ mục ngược.",
    6: "Chính phủ chỉ đạo cải cách thủ tục hành chính và công văn điện tử.",
    7: "Văn bản quy phạm pháp luật về thuế giá trị gia tăng không áp dụng cho nhóm này.",
    8: "Tài liệu nội bộ hướng dẫn lưu trữ công văn và quy chế cơ quan.",
}


def strip_vietnamese_accents(text: str) -> str:
    """Bóc dấu tiếng Việt chuẩn (xử lý cả chữ đ/Đ)."""
    text = text.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", text)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return unicodedata.normalize("NFC", stripped)


class MockIndex(SearchIndexInterface):
    def __init__(self, docs: dict[int, str] | None = None):
        self.docs: dict[int, str] = {}
        self.tombstones: set[int] = set()
        self._postings_acc: dict[str, list[int]] = defaultdict(list)
        self._postings_noacc: dict[str, list[int]] = defaultdict(list)
        self._pos_acc: dict[tuple[str, int], list[int]] = defaultdict(list)
        self._pos_noacc: dict[tuple[str, int], list[int]] = defaultdict(list)

        for doc_id, content in (docs or SAMPLE_DOCS).items():
            self.add_document(doc_id, content)

    def normalize(self, text: str, accent_sensitive: bool = True) -> list[str]:
        if _vn_normalize is not None:
            return _vn_normalize(text, accent_sensitive=accent_sensitive)
        text = unicodedata.normalize("NFC", text).lower()
        if not accent_sensitive:
            text = strip_vietnamese_accents(text)
        return re.findall(r"[^\W_]+", text, flags=re.UNICODE)

    def add_document(self, doc_id: int, content: str) -> None:
        self.docs[doc_id] = content
        self.tombstones.discard(doc_id)

        for accent_sensitive, post_map, pos_map in (
            (True, self._postings_acc, self._pos_acc),
            (False, self._postings_noacc, self._pos_noacc),
        ):
            tokens = self.normalize(content, accent_sensitive=accent_sensitive)
            seen_terms: set[str] = set()
            for idx, tok in enumerate(tokens):
                pos_map[(tok, doc_id)].append(idx)
                if tok not in seen_terms:
                    post_map[tok].append(doc_id)
                    post_map[tok].sort()
                    seen_terms.add(tok)

    def delete_document(self, doc_id: int) -> None:
        """Giả lập xóa tài liệu bằng tombstone (F5)."""
        if doc_id in self.docs:
            self.tombstones.add(doc_id)

    def _active_filter(self, doc_ids: list[int]) -> list[int]:
        if not self.tombstones:
            return doc_ids
        return [d for d in doc_ids if d not in self.tombstones]

    def get_df(self, term: str, accent_sensitive: bool = True) -> int:
        return len(self.get_postings(term, accent_sensitive))

    def get_postings(self, term: str, accent_sensitive: bool = True) -> list[int]:
        post_map = self._postings_acc if accent_sensitive else self._postings_noacc
        return self._active_filter(post_map.get(term, []))

    def get_positions(
        self, term: str, doc_id: int, accent_sensitive: bool = True
    ) -> list[int]:
        if doc_id in self.tombstones:
            return []
        pos_map = self._pos_acc if accent_sensitive else self._pos_noacc
        return pos_map.get((term, doc_id), [])

    def get_active_docs(self) -> list[int]:
        return sorted(d for d in self.docs if d not in self.tombstones)

    def get_vocabulary(self, accent_sensitive: bool = True) -> list[str]:
        post_map = self._postings_acc if accent_sensitive else self._postings_noacc
        return sorted(post_map.keys())