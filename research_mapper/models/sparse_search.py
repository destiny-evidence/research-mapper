from luqum import parser
from luqum.exceptions import ParseSyntaxError
from pydantic import BaseModel, Field, field_validator

# DESTINY's result window: neither paging nor /search/ids/ reaches past the first
# this many matches of a search, though its total counts every match.
MAX_RETRIEVABLE = 10_000


class LuceneQuery(BaseModel):
    """Validated Lucene query model."""

    query: str = Field(description="A valid Lucene query syntax string")

    @field_validator("query")
    @classmethod
    def validate_lucene_syntax(cls, v: str) -> str:
        """Validate that the query is valid Lucene syntax."""
        try:
            parser.parse(v)
            return v
        except ParseSyntaxError as e:
            raise ValueError(f"Invalid Lucene syntax: {e}") from e

    def __hash__(self) -> int:
        return hash(self.query)

    def __str__(self) -> str:
        return self.query


class QuerySuggestion(LuceneQuery):
    """A query the query agent suggests, with how many of its results to take."""

    amount: int = Field(
        ge=1,
        le=MAX_RETRIEVABLE,
        description="How many of the query's results, in relevance order, to take "
        "forward: where they stop being relevant, and never more than it matches.",
    )
    rationale: str = Field(
        description="Why this query, and why this many of its results, in a sentence "
        "or two."
    )


class SearchQuery(LuceneQuery):
    """A query with how many references it matches and how many of them to take."""

    total: int | None = Field(None, description="Every match, as DESTINY counts them.")
    amount: int | None = Field(None, ge=0, le=MAX_RETRIEVABLE)
    rationale: str = ""

    @property
    def retrievable(self) -> int | None:
        """How many of its matches DESTINY lets us reach."""
        return None if self.total is None else min(self.total, MAX_RETRIEVABLE)
