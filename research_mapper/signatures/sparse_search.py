import dspy

from research_mapper.models.common import UserQuery
from research_mapper.models.sparse_search import LuceneQuery, QuerySuggestion


class SuggestSearchQueries(dspy.Signature):
    """
    Draft Lucene search queries for searching an academic evidence repository, test
    each against it with run_query, and suggest the queries worth running, each with
    how many of its results to take forward.

    The results are screened for relevance afterwards, a reference at a time, so a
    query should find what the question needs without sweeping in much that it
    doesn't: every result taken forward costs a screening decision.

    - Run every query before suggesting it, and read its total. Repository-wide terms
      can match tens of thousands of references.
    - Only the first 10,000 results of any query can be retrieved. If a query matches
      more, narrow it (more specific terms, AND, phrases, fields) rather than leave
      the cut to relevance order.
    - Results come in relevance order, 20 to a page. Before settling on an amount,
      read a later page near that cut (the page is roughly amount / 20) to check the
      results there are still on topic, and lower the amount where they stop being.
    - Prefer a few queries that cover different parts of the question over many that
      overlap: a reference found by several queries is only screened once, but
      overlapping queries add little.
    """

    original_query: UserQuery = dspy.InputField(
        desc="The user's original query/question."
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
