from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any
from shared.interfaces import SearchIndexInterface
from .lexer import QuerySyntaxError, Token, TokenType, tokenize_query


class ASTNode:
    def to_dict(
        self, index: SearchIndexInterface | None = None, accent_sensitive: bool = True
    ) -> dict[str, Any]:
        raise NotImplementedError


@dataclass
class TermNode(ASTNode):
    term: str

    def to_dict(
        self, index: SearchIndexInterface | None = None, accent_sensitive: bool = True
    ) -> dict[str, Any]:
        df = index.get_df(self.term, accent_sensitive) if index else None
        return {"type": "TERM", "label": self.term, "df": df, "children": []}


@dataclass
class PhraseNode(ASTNode):
    raw_phrase: str
    terms: list[str]

    def to_dict(
        self, index: SearchIndexInterface | None = None, accent_sensitive: bool = True
    ) -> dict[str, Any]:
        est_df = (
            min((index.get_df(t, accent_sensitive) for t in self.terms), default=0)
            if index
            else None
        )
        return {
            "type": "PHRASE",
            "label": f'"{self.raw_phrase}"',
            "df": est_df,
            "children": [],
        }


@dataclass
class NotNode(ASTNode):
    child: ASTNode

    def to_dict(
        self, index: SearchIndexInterface | None = None, accent_sensitive: bool = True
    ) -> dict[str, Any]:
        return {
            "type": "NOT",
            "label": "NOT",
            "df": None,
            "children": [self.child.to_dict(index, accent_sensitive)],
        }


@dataclass
class AndNode(ASTNode):
    children: list[ASTNode] = field(default_factory=list)
    note: str = ""

    def to_dict(
        self, index: SearchIndexInterface | None = None, accent_sensitive: bool = True
    ) -> dict[str, Any]:
        label = f"AND ({self.note})" if self.note else "AND"
        return {
            "type": "AND",
            "label": label,
            "df": None,
            "children": [c.to_dict(index, accent_sensitive) for c in self.children],
        }


@dataclass
class OrNode(ASTNode):
    children: list[ASTNode] = field(default_factory=list)
    note: str = ""

    def to_dict(
        self, index: SearchIndexInterface | None = None, accent_sensitive: bool = True
    ) -> dict[str, Any]:
        label = f"OR ({self.note})" if self.note else "OR"
        return {
            "type": "OR",
            "label": label,
            "df": None,
            "children": [c.to_dict(index, accent_sensitive) for c in self.children],
        }


class BooleanQueryParser:
    """Văn phạm ưu tiên chuẩn: NOT > AND > OR (hỗ trợ AND ngầm định)."""

    def __init__(
        self,
        tokens: list[Token],
        index: SearchIndexInterface,
        accent_sensitive: bool = True,
    ):
        self.tokens = tokens
        self.pos = 0
        self.index = index
        self.accent_sensitive = accent_sensitive

    def _current(self) -> Token:
        return self.tokens[self.pos]

    def _consume(self, expected: TokenType | None = None) -> Token:
        tok = self._current()
        if expected is not None and tok.type != expected:
            raise QuerySyntaxError(
                f"Mong đợi {expected.value} nhưng gặp '{tok.value or 'cuối chuỗi'}'.",
                tok.pos,
            )
        self.pos += 1
        return tok

    def parse(self) -> ASTNode:
        if self._current().type == TokenType.EOF:
            raise QuerySyntaxError("Truy vấn không được để trống.", 0)
        node = self._parse_or()
        if self._current().type != TokenType.EOF:
            tok = self._current()
            raise QuerySyntaxError(f"Token thừa không mong đợi '{tok.value}'.", tok.pos)
        return node

    def _parse_or(self) -> ASTNode:
        left = self._parse_and()
        while self._current().type == TokenType.OR:
            self._consume(TokenType.OR)
            right = self._parse_and()
            left = OrNode([left, right])
        return left

    def _can_start_not(self, tok: Token) -> bool:
        return tok.type in (
            TokenType.NOT,
            TokenType.LPAREN,
            TokenType.PHRASE,
            TokenType.TERM,
        )

    def _parse_and(self) -> ASTNode:
        left = self._parse_not()
        while self._current().type == TokenType.AND or self._can_start_not(
            self._current()
        ):
            if self._current().type == TokenType.AND:
                self._consume(TokenType.AND)
            right = self._parse_not()
            left = AndNode([left, right])
        return left

    def _parse_not(self) -> ASTNode:
        if self._current().type == TokenType.NOT:
            self._consume(TokenType.NOT)
            return NotNode(self._parse_not())
        return self._parse_atom()

    def _parse_atom(self) -> ASTNode:
        tok = self._current()

        if tok.type == TokenType.LPAREN:
            self._consume(TokenType.LPAREN)
            if self._current().type == TokenType.RPAREN:
                raise QuerySyntaxError("Biểu thức trong ngoặc () không được rỗng.", tok.pos)
            node = self._parse_or()
            if self._current().type != TokenType.RPAREN:
                raise QuerySyntaxError("Thiếu dấu ngoặc đóng ')'.", self._current().pos)
            self._consume(TokenType.RPAREN)
            return node

        if tok.type == TokenType.PHRASE:
            self._consume(TokenType.PHRASE)
            terms = self.index.normalize(tok.value, self.accent_sensitive)
            if not terms:
                raise QuerySyntaxError("Cụm từ không chứa từ khóa hợp lệ.", tok.pos)
            return PhraseNode(raw_phrase=" ".join(terms), terms=terms)

        if tok.type == TokenType.TERM:
            self._consume(TokenType.TERM)
            terms = self.index.normalize(tok.value, self.accent_sensitive)
            if not terms:
                raise QuerySyntaxError(f"Từ khóa '{tok.value}' không hợp lệ.", tok.pos)
            if len(terms) == 1:
                return TermNode(terms[0])
            return PhraseNode(raw_phrase=" ".join(terms), terms=terms)

        raise QuerySyntaxError(
            f"Thiếu từ khóa hoặc biểu thức trước '{tok.value or 'cuối chuỗi'}'.",
            tok.pos,
        )


def parse_boolean_query(
    raw_query: str, index: SearchIndexInterface, accent_sensitive: bool = True
) -> ASTNode:
    tokens = tokenize_query(raw_query)
    return BooleanQueryParser(tokens, index, accent_sensitive).parse()