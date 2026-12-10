"""One set of colours for the sentiment labels."""

from app.sentiment import LABELS, TONES


def test_every_label_has_a_tone_and_mixed_stands_out():
    assert set(TONES) == set(LABELS) and TONES["mixed"] == "warning"
