"""Request bodies the API refuses before anything reaches the database."""

import pytest
from pydantic import ValidationError

from research_mapper.api.schemas import CreateSession

BODY = {"workflow": "evidence_map", "question": "q"}


@pytest.mark.parametrize("params", [{}, {"mode": "both"}, {"mode": "taxonomy"}])
def test_every_community_can_only_be_searched_by_query(params):
    with pytest.raises(ValidationError, match="only be searched by query"):
        CreateSession(**BODY, community="all", params=params)


def test_every_community_by_query_is_accepted():
    CreateSession(**BODY, community="all", params={"mode": "sparse"})


@pytest.mark.parametrize("mode", ["both", "sparse", "taxonomy"])
def test_a_community_with_a_taxonomy_takes_any_mode(mode):
    CreateSession(**BODY, community="hpv", params={"mode": mode})
