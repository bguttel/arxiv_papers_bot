import datetime
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch
import requests

from arxiv_paper_bot.utils import load_environment_variables, load_my_criteria, Criteria
from arxiv_paper_bot.arxiv_api import (
    calculate_score,
    create_message,
    filter_papers_by_paper_list,
    format_message,
    get_paper_score,
    get_quant_ph_papers,
    get_specific_paper,
    sort_papers_by_score,
)

# --- Helper Class ---


class DummyPaper:
    def __init__(self, title, summary, authors, published, paper_id):
        self.title = title
        self.summary = summary
        self.authors = [{"name": name} for name in authors]
        self.published = published
        self.id = paper_id


my_criteria: Criteria = load_my_criteria(json_file_name="my_criteria_example")


# --- Tests ---


def test_calculate_score_matches_good_keyword():
    score: int = calculate_score(
        "This paper covers superconducting circuits.", [("superconducting", 4)]
    )
    assert score == 4


def test_calculate_score_does_not_match_partial_word():
    score: int = calculate_score(
        "This is not superconductingness.", [("superconducting", 4)]
    )
    assert score == 0


def test_calculate_score_ignores_case():
    score: int = calculate_score(
        "This paper mentions Neural nets and NEUTRAL topics.",
        [("neural", 3), ("neutral", 5)],
    )
    assert score == 8


def test_get_paper_score_searches_title_and_abstract_for_keywords():
    paper = DummyPaper(
        title="Neutral networks in quantum systems",
        summary="This abstract also contains the neutral keyword.",
        authors=["Einstein"],
        published="2026-04-14T00:00:00Z",
        paper_id="http://arxiv.org/abs/1234.5678",
    )
    criteria = Criteria(good_keywords=[("neutral", 5)])

    total, author_score, keyword_score = get_paper_score(paper, criteria)
    assert author_score == 0
    assert keyword_score == 10
    assert total == 10


def test_evironment_variables_and_my_criteria_loaded():
    load_my_criteria(json_file_name="my_criteria_example")
    load_environment_variables(environment_file_name="local_settings_example.env")
    assert os.getenv("TRIGGER_COMMAND") is not None


def test_get_paper_score_counts_author_and_keywords():
    paper = DummyPaper(
        title="A superconducting qubit experiment",
        summary="This paper introduces a quantum simulation method, based on atomic qubits interacting with a superconducting cavity in a black hole.",
        authors=["Einstein", "Other Author"],
        published="2026-04-14T00:00:00Z",
        paper_id="http://arxiv.org/abs/1234.5678",
    )
    total, author_score, keyword_score = get_paper_score(paper, my_criteria)
    assert author_score >= 0
    assert keyword_score >= 2
    assert total == author_score + keyword_score


def test_format_message_splits_long_text():
    raw = "line\n" * 1200
    parts = format_message(raw, max_characters=1000)
    assert len(parts) > 1
    for part in parts:
        assert len(part) <= 1000


def test_sort_papers_by_score():
    papers = ["paper_a", "paper_b", "paper_c"]
    scores = [(1, 0, 0), (10, 5, 5), (5, 2, 3)]
    sorted_papers, sorted_scores = sort_papers_by_score(papers, scores)
    assert sorted_papers == ["paper_b", "paper_c", "paper_a"]
    assert sorted_scores == [(10, 5, 5), (5, 2, 3), (1, 0, 0)]


def test_filter_papers_by_paper_list_skips_existing_titles():
    papers = [
        DummyPaper("A paper", "summary", ["One"], "2026-04-14T00:00:00Z", "id1"),
        DummyPaper("B paper", "summary", ["Two"], "2026-04-14T00:00:00Z", "id2"),
    ]
    # Using tempfile context manager similarly to original
    with tempfile.NamedTemporaryFile("w+", delete=False, suffix=".json") as tmp:
        json.dump([["A paper", "2026-04-14"]], tmp)
        tmp_path = Path(tmp.name)

    try:
        new_papers, new_titles = filter_papers_by_paper_list(papers, json_file=tmp_path)
        assert len(new_papers) == 1
        assert new_titles == ["B paper"]
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


@patch("arxiv_paper_bot.arxiv_api.feedparser.parse")
@patch("arxiv_paper_bot.arxiv_api.requests.get")
def test_get_quant_ph_papers_uses_arxiv_api(mock_get, mock_parse):
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.content = b"<xml></xml>"
    mock_response.raise_for_status.return_value = None
    mock_get.return_value = mock_response

    mock_feed = MagicMock()
    mock_feed.entries = ["entry1", "entry2"]
    mock_feed.bozo_exception = None
    mock_parse.return_value = mock_feed

    result = get_quant_ph_papers(datetime.datetime(2026, 4, 14), days_back=3)
    assert result == (["entry1", "entry2"], None)
    mock_get.assert_called_once()
    mock_parse.assert_called_once_with(mock_response.content)


def test_fetch_arxiv_papers_integration():
    entries, err = get_quant_ph_papers(datetime.datetime.now(), days_back=3)
    assert entries
    first = entries[0]
    assert hasattr(first, "title") or ("title" in first)


def test_scoring_of_real_paper():
    result = get_specific_paper()
    assert result
    print(result)


def test_create_message_contains_star_for_high_score():
    paper = DummyPaper(
        title="Superconducting experiment",
        summary="Good summary",
        authors=["Rosenblum"],
        published="2026-04-14T00:00:00Z",
        paper_id="http://arxiv.org/abs/1234.5678",
    )
    message = create_message(
        [paper], [(20, 10, 10)], datetime.datetime(2026, 4, 14), threshold_star=15
    )
    assert ":star:" in message


# --- Robustness Tests ---


@patch("arxiv_paper_bot.arxiv_api.feedparser.parse")
@patch("arxiv_paper_bot.arxiv_api.requests.get")
def test_get_quant_ph_papers_handles_timeout(mock_get, mock_parse):
    """Test that timeout exceptions are caught and empty list returned."""

    mock_get.side_effect = requests.exceptions.Timeout()

    result = get_quant_ph_papers(
        datetime.datetime(2026, 4, 14), days_back=3, retries=1, timeout=5
    )
    assert result[0] == []


@patch("arxiv_paper_bot.arxiv_api.feedparser.parse")
@patch("arxiv_paper_bot.arxiv_api.requests.get")
def test_get_quant_ph_papers_handles_connection_error(mock_get, mock_parse):
    """Test that connection errors are caught and empty list returned."""

    mock_get.side_effect = requests.exceptions.ConnectionError()

    result = get_quant_ph_papers(
        datetime.datetime(2026, 4, 14), days_back=3, retries=1, timeout=5
    )
    assert result[0] == []


@patch("arxiv_paper_bot.arxiv_api.feedparser.parse")
@patch("arxiv_paper_bot.arxiv_api.requests.get")
def test_get_quant_ph_papers_handles_http_error(mock_get, mock_parse):
    """Test that HTTP errors are caught and empty list returned."""

    mock_response = MagicMock()
    mock_response.status_code = 500
    mock_response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        "500 Server Error"
    )
    mock_get.return_value = mock_response

    result = get_quant_ph_papers(
        datetime.datetime(2026, 4, 14), days_back=3, retries=1, timeout=5
    )
    assert result[0] == []


@patch("arxiv_paper_bot.arxiv_api.feedparser.parse")
@patch("arxiv_paper_bot.arxiv_api.requests.get")
def test_get_quant_ph_papers_handles_empty_entries(mock_get, mock_parse):
    """Test that empty feeds are handled gracefully."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.content = b"<xml></xml>"
    mock_response.raise_for_status.return_value = None
    mock_get.return_value = mock_response

    mock_feed = MagicMock()
    mock_feed.entries = []
    mock_feed.bozo_exception = None
    mock_parse.return_value = mock_feed

    result = get_quant_ph_papers(datetime.datetime(2026, 4, 14), days_back=3)
    assert result == ([], None)


@patch("arxiv_paper_bot.arxiv_api.feedparser.parse")
@patch("arxiv_paper_bot.arxiv_api.requests.get")
def test_get_quant_ph_papers_retries_on_timeout(mock_get, mock_parse):
    """Test that retries work on transient failures."""

    # First call fails, second call succeeds
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.content = b"<xml></xml>"
    mock_response.raise_for_status.return_value = None
    mock_get.side_effect = [requests.exceptions.Timeout(), mock_response]

    mock_feed = MagicMock()
    mock_feed.entries = ["entry1"]
    mock_feed.bozo_exception = None
    mock_parse.return_value = mock_feed

    result = get_quant_ph_papers(
        datetime.datetime(2026, 4, 14), days_back=3, retries=2, timeout=5
    )
    assert result == (["entry1"], None)
    assert mock_get.call_count == 2


@patch("arxiv_paper_bot.arxiv_api.feedparser.parse")
@patch("arxiv_paper_bot.arxiv_api.requests.get")
def test_get_specific_paper_handles_timeout(mock_get, mock_parse):
    """Test that get_specific_paper handles timeout gracefully."""

    mock_get.side_effect = requests.exceptions.Timeout()

    result = get_specific_paper("2112.03923", retries=1, timeout=5)
    assert result is None


@patch("arxiv_paper_bot.arxiv_api.feedparser.parse")
@patch("arxiv_paper_bot.arxiv_api.requests.get")
def test_get_specific_paper_handles_empty_result(mock_get, mock_parse):
    """Test that get_specific_paper returns None for empty results."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.content = b"<xml></xml>"
    mock_response.raise_for_status.return_value = None
    mock_get.return_value = mock_response

    mock_feed = MagicMock()
    mock_feed.entries = []
    mock_feed.bozo_exception = None
    mock_parse.return_value = mock_feed

    result = get_specific_paper("invalid_id", timeout=5)
    assert result is None


@patch("arxiv_paper_bot.arxiv_api.feedparser.parse")
@patch("arxiv_paper_bot.arxiv_api.requests.get")
def test_get_specific_paper_returns_first_entry(mock_get, mock_parse):
    """Test that get_specific_paper returns the first entry."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.content = b"<xml></xml>"
    mock_response.raise_for_status.return_value = None
    mock_get.return_value = mock_response

    mock_feed = MagicMock()
    mock_entry = MagicMock()
    mock_entry.title = "Test Paper"
    mock_feed.entries = [mock_entry]
    mock_feed.bozo_exception = None
    mock_parse.return_value = mock_feed

    result = get_specific_paper("2112.03923")
    assert result == mock_entry


@patch("arxiv_paper_bot.arxiv_api.time.sleep")
@patch("arxiv_paper_bot.arxiv_api.requests.get")
def test_retry_on_service_unavailable(mock_get, sleep):
    unavailable = requests.Response()
    unavailable.status_code = 503
    mock_get.return_value = unavailable

    _, error = get_quant_ph_papers(datetime.datetime.now(), days_back=3, retries=2)
    assert "503" in error
    assert mock_get.call_count == 2
    sleep.assert_called_once_with(1)
