import datetime
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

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
    mock_get.return_value = mock_response

    mock_feed = MagicMock()
    mock_feed.entries = ["entry1", "entry2"]
    mock_parse.return_value = mock_feed

    result = get_quant_ph_papers(datetime.datetime(2026, 4, 14), days_back=3)
    assert result == ["entry1", "entry2"]
    mock_get.assert_called_once()
    mock_parse.assert_called_once_with(mock_response.content)


def test_fetch_arxiv_papers_integration():
    result = get_quant_ph_papers(datetime.datetime.now(), days_back=3)
    assert result
    assert hasattr(result[0], "title")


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
