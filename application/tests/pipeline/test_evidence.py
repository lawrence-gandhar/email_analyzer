"""Finding the AI's quotes in the email so the page can highlight them."""

from app.pipeline.evidence import highlights

BODY = "Hello Team,\n  I am   FURIOUS about the invoice.\nPlease refund me."


def marked(result):
    return [(part.text, part.kinds) for part in result.segments if part.kinds]


def test_the_segments_always_rebuild_the_email_exactly():
    result = highlights(BODY, ["I am   FURIOUS"], ["refund"])
    assert "".join(part.text for part in result.segments) == BODY


def test_a_quote_is_marked_as_written():
    assert marked(highlights(BODY, ["Please refund me."], [])) == [("Please refund me.", ("sentiment",))]


def test_case_and_spacing_do_not_stop_a_quote_matching():
    result = highlights(BODY, ["i am furious about"], ["the invoice.   please refund"])
    assert marked(result) == [("I am   FURIOUS about", ("sentiment",)), ("the invoice.\nPlease refund", ("category",))]


def test_text_both_answers_rely_on_carries_both_kinds_and_splits_at_the_overlap():
    result = highlights(BODY, ["FURIOUS about the invoice"], ["the invoice. Please refund"])
    assert marked(result) == [("FURIOUS about ", ("sentiment",)), ("the invoice", ("category", "sentiment")),
                              (".\nPlease refund", ("category",))]


def test_a_quote_that_is_not_in_the_email_is_reported_not_dropped():
    result = highlights(BODY, ["I will sue you"], ["refund", "  "])
    assert result.missing == [("sentiment", "I will sue you")] and len(marked(result)) == 1


def test_an_email_with_no_quotes_is_one_plain_segment_and_an_empty_one_has_none():
    assert [(p.text, p.kinds) for p in highlights(BODY, [], []).segments] == [(BODY, ())]
    assert highlights("", ["x"], []).segments == [] and highlights("", ["x"], []).missing == [("sentiment", "x")]
