import re
from pathlib import Path

from ckanext.spark import helpers
from ckanext.spark.topics import SPARK_TOPICS, TOPIC_STYLE

TOKENS = Path(__file__).resolve().parents[1] / "public" / "css" / "tokens.css"


def test_every_topic_has_a_style_and_nothing_extra():
    assert set(TOPIC_STYLE) == {name for name, _ in SPARK_TOPICS}


def test_tokens_css_matches_topic_style():
    css = dict(re.findall(r"\.sp-t-([a-z-]+) \{ --t: (#[0-9a-f]{6}); \}", TOKENS.read_text()))
    assert css == {name: colour for name, (colour, _) in TOPIC_STYLE.items()}


def test_area_helpers_merge_without_clashes():
    merged = helpers.get_helpers()
    assert merged["spark_topic_style"]("law-civil-rights")[0] == TOPIC_STYLE["law-civil-rights"][0]
    assert merged["spark_topic_style"]("nope") == (None, "")
