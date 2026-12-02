"""Queries the repository would run, but not as written: refused with how to fix them."""

from unittest.mock import patch

import pytest

from research_mapper.models.sparse_search import LuceneQuery, check_query
from research_mapper.signatures.sparse_search import SuggestSearchQueries
from research_mapper.taxonomy import RepoCommunity
from research_mapper.tools.sparse_search import QueryRunner

WELL_FORMED = [
    "vaccine",
    '"vaccine uptake"',
    "vaccine AND uptake",
    "(flooding OR drought) AND Bangladesh",
    "flooding NOT insurance",
    "+vaccine -adult",
    "vaccine -adult",
    'title:"urban heat"',
    "abstract:(adaptation OR mitigation) AND title:Kenya NOT title:review",
    'authors:("Jane Smith" OR "John Doe")',
    'title:climat* AND authors:("Jane Smith" OR "John Doe") AND publication_year:2023',
    "publication_year:[2015 TO 2019]",
    "publication_year:>=2020",
    '"change climate"~2',
    "helth~",
    "vacc?ne",
    "title:/vacc.*/",
    "title:vaccine^2 OR abstract:vaccine",
    "_exists_:abstract",
]


@pytest.mark.parametrize("query", WELL_FORMED)
def test_queries_that_search_what_they_say_pass(query):
    check_query(query)


@pytest.mark.parametrize(
    ("query", "fix"),
    [
        ("author:Smith", "authors, plural"),
        ("keywords:vaccine", "The fields are title, abstract, authors"),
        ("_exists_:keywords", "_exists_: takes one of the fields"),
        ('"climat* adaptation"', "Join the variants with OR"),
        ("vaccine and uptake", "operators are capitals, AND"),
        ("vaccine or uptake", "operators are capitals, OR"),
        ("vaccine uptake", "combined with OR"),
        ("title:vaccine uptake", "combined with OR"),
        ("climate change AND health", "combined with OR"),
    ],
)
def test_queries_that_wouldnt_are_refused_with_the_fix(query, fix):
    with pytest.raises(ValueError, match=fix):
        check_query(query)


def test_names_the_terms_missing_an_operator_not_the_whole_group():
    with pytest.raises(ValueError) as refused:
        check_query("abstract:(footprint OR data center*)")
    message = str(refused.value)
    assert message.startswith("data center*: terms with no operator")
    # Quoting it would put a wildcard in quotes: the variants are offered instead.
    assert '"data center" OR "data centers"' in message
    assert '"data center*"' not in message


def test_every_problem_is_named_at_once():
    query = (
        'abstract:("carbon emission*" OR footprint OR data center*) AND author:Smith'
    )
    with pytest.raises(ValueError) as refused:
        check_query(query)
    message = str(refused.value)
    for problem in ("data center*:", '"carbon emission*" would match', "author:"):
        assert problem in message


def test_saved_queries_from_before_the_checks_still_load():
    """The checks guard new queries only: LuceneQuery also loads old sessions'."""
    assert LuceneQuery(query="vaccine uptake").query == "vaccine uptake"
    assert LuceneQuery(query="author:Smith").query == "author:Smith"


# Every query the agent's instructions show must pass the checks the agent's tool
# applies, or it would be taught to write queries it then has refused.
TAUGHT = [
    "(flooding OR drought) AND Bangladesh",
    '"vaccine hesitancy"~3',
    "abstract:(uptake OR coverage)",
    "publication_year:2023",
    "publication_year:[2015 TO 2019]",
    "publication_year:>=2020",
    "title:(vaccin* OR immuni*) AND abstract:(uptake OR coverage OR hesitan*)",
]


@pytest.mark.parametrize("query", TAUGHT)
def test_every_query_the_agent_is_shown_passes(query):
    assert query in SuggestSearchQueries.instructions
    check_query(query)


def test_the_agent_is_told_the_fields_and_that_bare_terms_are_ored():
    instructions = SuggestSearchQueries.instructions
    for field in ("title:", "abstract:", "authors:", "publication_year:"):
        assert field in instructions
    assert "combined with OR, not AND" in instructions


def test_the_agents_tool_refuses_before_searching():
    with patch("research_mapper.tools.sparse_search.search_references") as search:
        with pytest.raises(ValueError, match="authors, plural"):
            QueryRunner(RepoCommunity.HPV).run_query("author:Smith")
    search.assert_not_called()
