"""ArXiv API and messaging utilities."""

import datetime
import json
import logging
import re
import time
from pathlib import Path

import feedparser
import requests

from .utils import Criteria, get_last_published_json_path

logger = logging.getLogger(__name__)


def get_quant_ph_papers(
    date: datetime.datetime, days_back: int, retries: int = 3, timeout: int = 10
) -> tuple[list[feedparser.FeedParserDict], str | None]:
    """
    Fetch papers from arXiv for the quant-ph category.

    Args:
        date: The date to query around
        days_back: Number of days back to query
        retries: Number of retries on failure (default: 3)
        timeout: Request timeout in seconds (default: 10)

    Returns:
        Tuple of (List of paper entries, Error message or None)
    """
    base_url = "https://export.arxiv.org/api/query?"
    start_date = date - datetime.timedelta(days=days_back)
    date_from = start_date.strftime("%Y%m%d") + "0000"
    date_to = date.strftime("%Y%m%d") + "2359"
    query = (
        "search_query=cat:quant-ph+AND+submittedDate:["
        f"{date_from}+TO+{date_to}]&sortBy=submittedDate&sortOrder=ascending&max_results=2000"
    )

    url = base_url + query
    headers = {"User-Agent": "arxiv_papers_bot/1.0"}

    for attempt in range(retries):
        try:
            response = requests.get(url, headers=headers, timeout=timeout)
            response.raise_for_status()  # Raise exception for bad status codes

            feed = feedparser.parse(response.content)
            if hasattr(feed, "bozo_exception") and feed.bozo_exception:
                logger.warning(
                    f"Malformed feed on attempt {attempt + 1}: {feed.bozo_exception}"
                )
                if attempt < retries - 1:
                    time.sleep(2**attempt)  # Exponential backoff
                    continue
                return ([], f"Malformed feed: {feed.bozo_exception}")

            return (feed.entries, None) if feed.entries else ([], None)

        except requests.exceptions.Timeout:
            logger.warning(f"Request timeout on attempt {attempt + 1}/{retries}")
            if attempt < retries - 1:
                time.sleep(2**attempt)
                continue
            return ([], "Request timed out after multiple attempts")
        except requests.exceptions.ConnectionError as e:
            logger.warning(f"Connection error on attempt {attempt + 1}/{retries}: {e}")
            if attempt < retries - 1:
                time.sleep(2**attempt)
                continue
            return ([], "Connection error after multiple attempts")
        except requests.exceptions.HTTPError as e:
            status_code = (
                e.response.status_code if e.response is not None else "unknown"
            )
            logger.error(f"HTTP error {status_code}: {e}")
            if status_code in {429, 500, 502, 503, 504} and attempt < retries - 1:
                time.sleep(2**attempt)
                continue
            return ([], f"HTTP error {status_code} after multiple attempts")
        except Exception as e:
            logger.error(f"Unexpected error fetching papers: {e}")
            return ([], f"Unexpected error: {e}")

    return ([], "Failed to fetch papers after multiple attempts")


def get_specific_paper(
    arxiv_id: str = "2112.03923", retries: int = 3, timeout: float = 10.0
):
    """
    Fetch a specific paper from arXiv by ID.

    Args:
        arxiv_id: The arXiv paper ID (e.g., "2112.03923")
        retries: Number of retries on failure (default: 3)
        timeout: Request timeout in seconds (default: 10)

    Returns:
        Paper entry if found, or None on failure
    """
    base_url = "https://export.arxiv.org/api/query?"
    query = f"id_list={arxiv_id}"
    url = base_url + query
    headers = {"User-Agent": "arxiv_papers_bot/1.0"}

    for attempt in range(retries):
        try:
            response = requests.get(url, headers=headers, timeout=timeout)
            response.raise_for_status()

            feed = feedparser.parse(response.content)
            if hasattr(feed, "bozo_exception") and feed.bozo_exception:
                logger.warning(
                    f"Malformed feed on attempt {attempt + 1}: {feed.bozo_exception}"
                )
                if attempt < retries - 1:
                    time.sleep(2**attempt)
                    continue
                return None

            if feed.entries:
                return feed.entries[0]
            else:
                logger.warning(f"No entries found for arxiv_id: {arxiv_id}")
                return None

        except requests.exceptions.Timeout:
            logger.warning(f"Request timeout on attempt {attempt + 1}/{retries}")
            if attempt < retries - 1:
                timeout *= 2  # Exponential backoff
                continue
            return None
        except requests.exceptions.ConnectionError as e:
            logger.warning(f"Connection error on attempt {attempt + 1}/{retries}: {e}")
            if attempt < retries - 1:
                time.sleep(2**attempt)
                continue
            return None
        except requests.exceptions.HTTPError as e:
            status_code = (
                e.response.status_code if e.response is not None else "unknown"
            )
            logger.error(f"HTTP error {status_code}: {e}")
            if status_code in {429, 500, 502, 503, 504} and attempt < retries - 1:
                time.sleep(2**attempt)
                continue
            return None
        except Exception as e:
            logger.error(f"Unexpected error fetching paper {arxiv_id}: {e}")
            return None

    return None


def filter_papers_by_most_recent_date(papers):
    if not papers:
        return []

    most_recent_date = datetime.datetime.strptime(
        papers[-1].published, "%Y-%m-%dT%H:%M:%SZ"
    ).date()
    return [
        paper
        for paper in papers
        if datetime.datetime.strptime(paper.published, "%Y-%m-%dT%H:%M:%SZ").date()
        == most_recent_date
    ]


def calculate_score(
    text: str, keywords: list[tuple[str, int]], is_bad: bool = False
) -> int:
    score = 0
    for keyword, keyword_score in keywords:
        if re.search(r"\b" + re.escape(keyword) + r"\b", text, flags=re.IGNORECASE):
            score += -keyword_score if is_bad else keyword_score
    return score


def get_paper_score(paper, criteria: Criteria) -> tuple[int, int, int]:
    authors = ", ".join([author["name"] for author in paper.authors])
    title = paper.title
    abstract = paper.summary

    author_score = calculate_score(text=authors, keywords=criteria.authors)
    keyword_score = calculate_score(text=title, keywords=criteria.good_keywords)
    keyword_score += calculate_score(
        text=title, keywords=criteria.bad_keywords, is_bad=True
    )
    keyword_score += calculate_score(text=abstract, keywords=criteria.good_keywords)
    keyword_score += calculate_score(
        text=abstract, keywords=criteria.bad_keywords, is_bad=True
    )

    total_score = author_score + keyword_score
    return total_score, author_score, keyword_score


def filter_papers_by_score(papers, criteria: Criteria, threshold_score: int):
    filtered_papers = []
    scores = []

    for paper in papers:
        score = get_paper_score(paper, criteria)
        if score[0] > threshold_score:
            filtered_papers.append(paper)
            scores.append(score)

    return filtered_papers, scores


def filter_papers_by_paper_list(papers, json_file: Path):
    existing_titles = []
    try:
        with open(json_file, "r", encoding="utf-8") as file:
            paper_data = json.load(file)
            existing_titles = [title for title, _ in paper_data]
    except (FileNotFoundError, json.JSONDecodeError):
        pass

    new_papers = []
    new_titles = []
    for paper in papers:
        current_title = re.sub(r"\s+", " ", paper.title)
        if current_title not in existing_titles:
            new_papers.append(paper)
            new_titles.append(current_title)

    return new_papers, new_titles


def sort_papers_by_score(papers, scores):
    sorted_papers_scores = sorted(
        zip(papers, scores), key=lambda x: x[1][0], reverse=True
    )
    if not sorted_papers_scores:
        return [], []

    sorted_papers, sorted_scores = zip(*sorted_papers_scores)
    return list(sorted_papers), list(sorted_scores)


def write_last_published(papers):
    json_file = get_last_published_json_path()
    existing_data = []
    try:
        with open(json_file, "r", encoding="utf-8") as file:
            existing_data = [tuple(item) for item in json.load(file)]
    except (FileNotFoundError, json.JSONDecodeError):
        pass

    paper_data = []
    for paper in papers:
        title = re.sub(r"\s+", " ", paper.title)
        publish_date = (
            datetime.datetime.strptime(paper.published, "%Y-%m-%dT%H:%M:%SZ")
            .date()
            .strftime("%Y-%m-%d")
        )
        paper_data.append((title, publish_date))

    combined_data = [list(item) for item in set(existing_data) | set(paper_data)]
    json.dumps(combined_data)

    with open(json_file, "w", encoding="utf-8") as file:
        json.dump(combined_data, file, indent=4)


def remove_entries_older_than_days(days_ago: int):
    json_file = get_last_published_json_path()
    try:
        with open(json_file, "r", encoding="utf-8") as file:
            existing_data = json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        return

    cutoff_date = datetime.datetime.now().date() - datetime.timedelta(days=days_ago)
    filtered_data = [
        entry
        for entry in existing_data
        if datetime.datetime.strptime(entry[1], "%Y-%m-%d").date() >= cutoff_date
    ]
    json.dumps(filtered_data)

    with open(json_file, "w", encoding="utf-8") as file:
        json.dump(filtered_data, file, indent=4)


def format_message(raw_message: str, max_characters: int) -> list[str]:
    lines = raw_message.splitlines(keepends=True)
    parts = []
    current_part = ""

    for line in lines:
        if len(current_part) + len(line) <= max_characters:
            current_part += line
        else:
            parts.append(current_part)
            current_part = line

    if current_part:
        parts.append(current_part)

    return parts


def create_message(
    relevant_papers, scores, current_date: datetime.datetime, threshold_star: int = 15
) -> str:
    message = f"**Papers for {current_date.strftime('%a, %d %b %Y')}**:\n"
    for paper, score_tuple in zip(relevant_papers, scores):
        total_score, author_score, _ = score_tuple
        title = paper.title.replace("\n", "").replace("  ", " ")
        url = paper.id
        score_str = f"(score: {total_score})"

        if total_score <= threshold_star:
            message += f"-  {title} - <{url}> {score_str}\n"
        else:
            icon = ":star:"
            if author_score > 0:
                icon += " :scientist:"
            message += f"- {icon} {title} - <{url}> {score_str}\n"

    message += "\n"
    return message


def parse_args(arg: str, threshold_score: int) -> tuple[int, bool]:
    new_flag = False
    args = arg.split()

    for i, a in enumerate(args):
        if a.lower() == "new":
            new_flag = True
        elif a.lower() == "threshold":
            try:
                threshold_score = int(args[i + 1])
            except (IndexError, ValueError):
                return None, None

    return threshold_score, new_flag
