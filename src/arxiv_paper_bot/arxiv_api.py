"""ArXiv API and messaging utilities."""

import datetime
import json
import re
from pathlib import Path

import feedparser
import requests

from .utils import Criteria, get_last_published_json_path


def get_quant_ph_papers(date: datetime.datetime, days_back: int):
    base_url = "http://export.arxiv.org/api/query?"
    start_date = date - datetime.timedelta(days=days_back)
    date_from = start_date.strftime("%Y%m%d") + "0000"
    date_to = date.strftime("%Y%m%d") + "2359"
    query = (
        "search_query=cat:quant-ph+AND+submittedDate:["
        f"{date_from}+TO+{date_to}]&sortBy=submittedDate&sortOrder=ascending&max_results=2000"
    )

    url = base_url + query
    response = requests.get(url, headers={"User-Agent": "quant-ph-fetcher"})

    if response.status_code == 200:
        feed = feedparser.parse(response.content)
        return feed.entries

    raise Exception(f"Error fetching data from arXiv API: {response.status_code}")


def get_specific_paper(arxiv_id: str = "2112.03923"):
    base_url = "http://export.arxiv.org/api/query?"

    # Use id_list instead of search_query for specific papers
    query = f"id_list={arxiv_id}"

    url = base_url + query
    response = requests.get(url, headers={"User-Agent": "quant-ph-fetcher"})

    if response.status_code == 200:
        feed = feedparser.parse(response.content)
        # Returns a list, but for a single ID it will contain one entry
        return feed.entries[0] if feed.entries else None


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
        total_score, _, _ = get_paper_score(paper, criteria)
        if total_score > threshold_score:
            filtered_papers.append(paper)
            scores.append(get_paper_score(paper, criteria))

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
