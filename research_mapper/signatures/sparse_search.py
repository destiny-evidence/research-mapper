import dspy

from research_mapper.models.common import UserQuery
from research_mapper.models.sparse_search import LuceneQuery, QuerySuggestion


# How the repository's search reads a query: Elasticsearch's query string syntax, as
# checked against DESTINY. Every example here passes check_query (see the tests), so
# the agent is never taught a query the tool would refuse.
SEARCH_SYNTAX = """
Search syntax (Elasticsearch query string):
- Bare terms search the title and abstract. Terms with no operator between them are
  combined with OR, not AND: vaccine uptake matches either word. Write the operator.
- Operators are capitals: AND, OR, NOT (lowercase and is searched as a word). -term
  excludes and +term requires. Bracket every OR you mix with AND:
  (flooding OR drought) AND Bangladesh.
- "exact phrase" in double quotes. "vaccine hesitancy"~3 allows up to 3 words between
  or around them, catching word order and phrasing variants.
- vaccin* matches a word family (vaccine, vaccination, vaccinated); vacc?ne one
  character. Wildcards don't work inside quotes: join phrase variants with OR.
- helth~ matches near spellings of one word.
- Fields: title:, abstract:, authors: (plural), publication_year:. No others exist:
  any other field matches nothing. Several values in one field go in brackets:
  abstract:(uptake OR coverage).
- publication_year takes a year or a range: publication_year:2023,
  publication_year:[2015 TO 2019] (inclusive), publication_year:>=2020.
"""

STRATEGY = """
How to search:
- Run every query before suggesting it, and read its total. Repository-wide terms
  can match tens of thousands of references.
- Put the concept the question is about in title: for precision, and widen with
  abstract:(...) or bare terms where recall matters, e.g.
  title:(vaccin* OR immuni*) AND abstract:(uptake OR coverage OR hesitan*)
- Use word families (*) and proximity ("..."~n) rather than listing every variant.
- Only the first 10,000 results of any query can be retrieved. If a query matches
  more and all of it is wanted, split it by publication_year ranges into queries
  that each match fewer; otherwise narrow it with more specific terms or fields
  rather than leave the cut to relevance order.
- Results come in relevance order, 20 to a page. Before settling on an amount, read
  a later page near that cut (the page is roughly amount / 20) to check the results
  there are still on topic, and lower the amount where they stop being.
- Prefer a few queries that cover different parts of the question over many that
  overlap: a reference found by several queries is only screened once, but
  overlapping queries add little.
- Search authors: only when the question names them.
- If a query matches nothing, remove one condition at a time to find which is too
  narrow.
"""


INTRO = """
Draft search queries for an academic evidence repository, test each against it with
run_query, and suggest the queries worth running, each with how many of its results to
take forward.

The results are screened for relevance afterwards, a reference at a time, so a query
should find what the question needs without sweeping in much that it doesn't: every
result taken forward costs a screening decision.
"""


class SuggestSearchQueries(dspy.Signature):
    __doc__ = INTRO + SEARCH_SYNTAX + STRATEGY

    original_query: UserQuery = dspy.InputField(
        desc="The user's original query/question."
    )
    guidance: str = dspy.InputField(
        desc="Direction from the user for this attempt, if any. Follow it over the "
        "general advice where they conflict."
    )
    search_queries: list[QuerySuggestion] = dspy.OutputField(
        desc="The queries to run, each tested with run_query, with how many of its "
        "results to take forward and why."
    )


class GatherEvidenceFromSearchQuery(dspy.Signature):
    """
    Retrieve sources from the DESTINY climate and health academic repository with a preset search query.
    """

    original_query: UserQuery = dspy.InputField(
        desc="The original user query for context."
    )
    search_query: LuceneQuery = dspy.InputField(
        desc="The search query that has been fixed for use."
    )
    search_summary: str = dspy.OutputField(
        desc="Brief summary of what was retrieved and how it relates to the query."
    )
    stopping_reason: str = dspy.OutputField(
        desc="The reason for stopping the search, i.e. not including more results."
    )
