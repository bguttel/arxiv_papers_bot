import json
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass
class Criteria:
    authors: list[tuple[str, int]] = field(default_factory=list)
    good_keywords: list[tuple[str, int]] = field(default_factory=list)
    bad_keywords: list[tuple[str, int]] = field(default_factory=list)


def load_my_criteria(
    json_file_name: str | Path = "my_criteria",
) -> Criteria:
    with open(Path(PROJECT_ROOT, json_file_name).with_suffix(".json"), "r") as f:
        criteria_dict = json.load(f)

    my_criteria = Criteria(
        authors=criteria_dict.get("authors", []),
        good_keywords=criteria_dict.get("good_keywords", []),
        bad_keywords=criteria_dict.get("bad_keywords", []),
    )

    return my_criteria


def load_environment_variables(environment_file_name: str = "local_settings"):
    load_dotenv(
        dotenv_path=Path(PROJECT_ROOT, environment_file_name).with_suffix(".env")
    )


def get_last_published_json_path() -> Path:
    return Path(PROJECT_ROOT, "last_published").with_suffix(".json")
