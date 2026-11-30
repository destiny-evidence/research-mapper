import uuid
from unittest.mock import MagicMock, patch

import pytest

from research_mapper.taxonomy import COMMUNITY_ANNOTATION_LABELS, RepoCommunity
from research_mapper.tools.reference_ids import IDS_TIMEOUT, search_reference_ids

IDS = [uuid.uuid4() for _ in range(3)]


@pytest.fixture
def http():
    """The SDK's underlying client, answering /search/ids/ with three ids of 12,000."""
    response = MagicMock()
    response.json.return_value = {
        "total": {"count": 12_000, "is_lower_bound": False},
        "reference_ids": [str(i) for i in IDS],
    }
    client = MagicMock()
    client.get.return_value = response
    destiny = MagicMock()
    destiny.get_client.return_value = client
    with patch(
        "research_mapper.tools.reference_ids.get_destiny_client", return_value=destiny
    ):
        yield client


def test_returns_ids_in_order_with_the_exact_total(http):
    result = search_reference_ids("malaria", RepoCommunity.HPV)

    assert result.reference_ids == IDS
    assert result.total.count == 12_000


def test_scopes_the_search_to_the_community(http):
    search_reference_ids("malaria AND vaccine", RepoCommunity.HPV)

    path = http.get.call_args.args[0]
    params = http.get.call_args.kwargs["params"]
    assert path == "/references/search/ids/"
    assert params == {
        "q": "malaria AND vaccine",
        "annotation": [
            f"domain-inclusion/{COMMUNITY_ANNOTATION_LABELS[RepoCommunity.HPV]}"
        ],
    }
    assert http.get.call_args.kwargs["timeout"] == IDS_TIMEOUT


def test_searches_every_community_without_a_domain_filter(http):
    search_reference_ids("malaria", RepoCommunity.ALL)

    assert http.get.call_args.kwargs["params"] == {"q": "malaria"}


def test_sends_concepts_ord_within_an_entry_and_the_sort(http):
    search_reference_ids(
        "*",
        RepoCommunity.HPV,
        concepts=["https://x/a", ["https://x/b", "https://x/c"]],
        sort="-publication_year",
    )

    params = http.get.call_args.kwargs["params"]
    assert params["concept"] == ["https://x/a", "https://x/b,https://x/c"]
    assert params["sort"] == "-publication_year"


def test_a_refused_search_raises(http):
    http.get.return_value.raise_for_status.side_effect = RuntimeError("400")

    with pytest.raises(RuntimeError):
        search_reference_ids("((", RepoCommunity.HPV)
