from abc import ABC, abstractmethod


class SearchIndexInterface(ABC):
    """Hợp đồng giao tiếp chung: TV1 (chỉ mục) & TV3 (tiếng Việt) triển khai; TV2 gọi dùng."""

    @abstractmethod
    def normalize(self, text: str, accent_sensitive: bool = True) -> list[str]:
        """Chuẩn hóa Unicode NFC, dấu thanh tiếng Việt và tách âm tiết (TV3)."""
        raise NotImplementedError

    @abstractmethod
    def get_df(self, term: str, accent_sensitive: bool = True) -> int:
        """Trả về số tài liệu chứa term trong O(1) để tối ưu thứ tự giao (TV1)."""
        raise NotImplementedError

    @abstractmethod
    def get_postings(self, term: str, accent_sensitive: bool = True) -> list[int]:
        """Trả về danh sách doc_id tăng dần chứa term, đã lọc tombstone (TV1)."""
        raise NotImplementedError

    @abstractmethod
    def get_positions(
        self, term: str, doc_id: int, accent_sensitive: bool = True
    ) -> list[int]:
        """Trả về danh sách vị trí xuất hiện tăng dần của term trong doc_id (TV1)."""
        raise NotImplementedError

    @abstractmethod
    def get_active_docs(self) -> list[int]:
        """Trả về toàn bộ doc_id còn hiệu lực, đã loại tài liệu bị xóa (TV1)."""
        raise NotImplementedError

    @abstractmethod
    def get_vocabulary(self, accent_sensitive: bool = True) -> list[str]:
        """Trả về tập từ điển T để TV2 dựng cây BK (TV1)."""
        raise NotImplementedError