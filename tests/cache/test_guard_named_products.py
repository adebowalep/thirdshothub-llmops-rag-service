"""Found in the v2 comparison (case cache-02): seen during development."""

import pytest

from src.cache.guard import conflicts


def test_singular_and_plural_of_a_named_product_share_an_answer():
    assert not conflicts("What colour is the Frostline ball?", "What colour are the Frostline balls?")


@pytest.mark.parametrize(("asked", "cached"), [
    ("What colour is the Frostline ball?", "How much is the Frostline ball?"),
    ("What colour is the Frostline ball?", "What colour is the Dockside backpack?"),
    ("Do you sell outdoor balls?", "Do you sell indoor balls?"),
    ("Which paddles are over $160?", "Which paddles are under $160?"),
    ("What is the cheapest ball?", "What is the cheapest bag?"),
])
def test_questions_that_differ_still_miss(asked, cached):
    assert conflicts(asked, cached)
