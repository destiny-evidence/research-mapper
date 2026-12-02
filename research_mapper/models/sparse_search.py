from luqum import parser, tree
from luqum.exceptions import ParseSyntaxError
from pydantic import BaseModel, Field, field_validator

# DESTINY's result window: neither paging nor /search/ids/ reaches past the first
# this many matches of a search, though its total counts every match.
MAX_RETRIEVABLE = 10_000


# The fields a query can search. DESTINY matches nothing, without an error, on any
# other: `author:` (singular), `keywords:`, `doi:` all quietly return 0.
FIELDS = ("title", "abstract", "authors", "publication_year")
EXISTS = "_exists_"
LOWERCASE_OPERATORS = {"and", "or", "not"}


def check_query(query: str) -> None:
    """
    Refuse a query that parses but wouldn't search what it says, with how to fix it.

    DESTINY returns no error for these, only fewer or more results than meant, so
    they're caught here, where a query is written: by the query agent's tool, whose
    error the agent reads, and by the search route, whose error the user reads. Not
    on LuceneQuery itself, which also loads queries saved before these checks. Every
    problem is named at once, so one correction can fix them all.
    """
    problems = list(dict.fromkeys(_problems(parser.parse(query))))
    if problems:
        raise ValueError(" ".join(problems))


def _problems(node: tree.Item) -> list[str]:
    found = []
    if isinstance(node, tree.SearchField):
        if node.name == EXISTS:
            if str(node.expr).strip() not in FIELDS:
                found.append(f"{EXISTS}: takes one of the fields: {', '.join(FIELDS)}.")
        elif node.name not in FIELDS:
            found.append(
                f"{node.name}: isn't a field, so it would match nothing. The fields "
                f"are {', '.join(FIELDS)} (authors, plural)."
            )
    elif isinstance(node, tree.Phrase) and any(c in node.value for c in "*?"):
        found.append(
            f"{node.value} would match nothing: wildcards don't work inside quotes. "
            'Join the variants with OR instead, e.g. "carbon emission" OR '
            '"carbon emissions".'
        )
    elif isinstance(node, tree.Word) and node.value in LOWERCASE_OPERATORS:
        found.append(
            f"'{node.value}' would be searched as a word: operators are capitals, "
            f"{node.value.upper()}."
        )
    elif isinstance(node, tree.UnknownOperation):
        # Required (+), excluded (-) and NOT terms sit beside the rest without an
        # operator by design: only plain terms side by side are combined with OR.
        children = node.children
        for left, right in zip(children, children[1:], strict=False):
            if _optional(left) and _optional(right) and not _lowercase(right):
                pair = f"{_edge(left, -1)} {_edge(right, 0)}"
                # Quoting a wildcard would be the next mistake: offer its variants.
                phrase = (
                    f'list the phrases with OR, e.g. "{pair.rstrip("*?")}" OR '
                    f'"{pair.rstrip("*?")}s"'
                    if any(c in pair for c in "*?")
                    else f'quote them: "{pair}"'
                )
                found.append(
                    f"{pair}: terms with no operator between them are combined "
                    f"with OR. Join them with AND or OR, or {phrase}."
                )
    for child in node.children:
        found.extend(_problems(child))
    return found


def _optional(node: tree.Item) -> bool:
    return not isinstance(node, tree.Plus | tree.Prohibit | tree.Not) and not (
        _lowercase(node)
    )


def _lowercase(node: tree.Item) -> bool:
    """A lowercase operator, reported on its own as the likelier slip."""
    return isinstance(node, tree.Word) and node.value in LOWERCASE_OPERATORS


def _edge(node: tree.Item, end: int) -> str:
    """The term at one end of a node, `end` 0 for its first and -1 for its last."""
    while node.children and not isinstance(node, tree.Phrase):
        node = node.children[end]
    return str(node).strip()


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
