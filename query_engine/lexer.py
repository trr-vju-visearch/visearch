import unicodedata
from dataclasses import dataclass
from enum import Enum


class TokenType(Enum):
    TERM = "TERM"
    PHRASE = "PHRASE"
    AND = "AND"
    OR = "OR"
    NOT = "NOT"
    LPAREN = "LPAREN"
    RPAREN = "RPAREN"
    EOF = "EOF"


@dataclass(frozen=True)
class Token:
    type: TokenType
    value: str
    pos: int


class QuerySyntaxError(ValueError):
    def __init__(self, message: str, pos: int):
        super().__init__(f"Lỗi cú pháp tại vị trí {pos}: {message}")
        self.message = message
        self.pos = pos


OPERATORS = {
    "AND": TokenType.AND,
    "OR": TokenType.OR,
    "NOT": TokenType.NOT,
}


def tokenize_query(raw_query: str) -> list[Token]:
    """Tách chuỗi truy vấn Boole thành danh sách Token kèm vị trí."""
    query = unicodedata.normalize("NFC", raw_query)
    tokens: list[Token] = []
    i = 0
    n = len(query)

    while i < n:
        ch = query[i]

        if ch.isspace():
            i += 1
            continue

        if ch == "(":
            tokens.append(Token(TokenType.LPAREN, "(", i))
            i += 1
            continue

        if ch == ")":
            tokens.append(Token(TokenType.RPAREN, ")", i))
            i += 1
            continue

        if ch == '"':
            start = i
            i += 1
            buf: list[str] = []
            closed = False
            while i < n:
                if query[i] == '"':
                    closed = True
                    i += 1
                    break
                buf.append(query[i])
                i += 1
            if not closed:
                raise QuerySyntaxError("Thiếu dấu ngoặc kép đóng '\"'.", start)
            phrase_text = "".join(buf).strip()
            if not phrase_text:
                raise QuerySyntaxError("Cụm từ trong ngoặc kép không được rỗng.", start)
            tokens.append(Token(TokenType.PHRASE, phrase_text, start))
            continue

        if ch.isalnum() or ch in ("_", "-"):
            start = i
            while i < n and (query[i].isalnum() or query[i] in ("_", "-")):
                i += 1
            word = query[start:i]
            upper = word.upper()
            if upper in OPERATORS:
                tokens.append(Token(OPERATORS[upper], upper, start))
            else:
                tokens.append(Token(TokenType.TERM, word, start))
            continue

        raise QuerySyntaxError(
            f"Ký tự không hợp lệ '{ch}'. Chỉ hỗ trợ chữ, số, ngoặc (), \"...\" và toán tử AND/OR/NOT.",
            i,
        )

    tokens.append(Token(TokenType.EOF, "", n))
    return tokens