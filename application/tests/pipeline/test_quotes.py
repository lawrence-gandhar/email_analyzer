"""A reply carries the mails before it; only what its sender newly wrote is analyzed."""

from app.pipeline.quotes import fingerprint, split_html, split_reply

HISTORY = "Can you send the invoice?"


def test_text_without_quotes_is_unchanged():
    assert split_reply("Thanks, that works.\n\nSee you Monday.") == ("Thanks, that works.\n\nSee you Monday.", "")


def test_gmail_style_top_post_cuts_everything_after_the_attribution():
    text = f"Sent it just now.\n\nOn Mon, 3 Mar 2025 at 10:00, Bob <bob@x.com> wrote:\n> {HISTORY}\n> Thanks\n"
    new, quoted = split_reply(text)
    assert new == "Sent it just now."
    assert HISTORY in quoted and "On Mon" in quoted


def test_wrapped_attribution_line_is_found():
    text = "Done.\n\nOn Mon, 3 Mar 2025 at 10:00, Bob Example\n<bob@example.com> wrote:\n\nold words here\n"
    new, quoted = split_reply(text)
    assert new == "Done." and "old words here" in quoted


def test_outlook_original_message_marker():
    text = "Approved.\n\n-----Original Message-----\nFrom: Bob\nSent: Monday\nSubject: Invoice\n\nold words"
    new, quoted = split_reply(text)
    assert new == "Approved." and "old words" in quoted


def test_outlook_header_block_without_a_marker():
    text = "Looks good.\n\nFrom: Bob <bob@x.com>\nSent: Monday, March 3, 2025 10:00 AM\nTo: Ann\nSubject: RE: Invoice\n\nold words"
    new, quoted = split_reply(text)
    assert new == "Looks good." and "old words" in quoted


def test_underscore_rule_before_a_header_block():
    text = "Yes.\n\n________________________________\nFrom: Bob\nSent: Monday\n\nold words"
    assert split_reply(text)[0] == "Yes."


def test_a_from_line_alone_is_not_a_quote():
    text = "Please note\nFrom: the finance team, with thanks\nfor the quick answer."
    assert split_reply(text) == (text, "")


def test_bottom_posted_quote_lines_are_dropped_but_answers_between_them_stay():
    text = f"On Mon, Bob wrote:\n> Q1: {HISTORY}\nA1: yes, attached.\n> Q2: anything else?\nA2: no."
    new, quoted = split_reply(text)
    assert new == "A1: yes, attached.\nA2: no."
    assert HISTORY in quoted and "Q2" in quoted


def test_plain_quote_lines_without_an_attribution():
    new, quoted = split_reply("> old line\nMy answer\n>> older line")
    assert new == "My answer" and quoted == "> old line\n>> older line"


def test_nothing_left_keeps_the_whole_text_so_nothing_is_lost():
    text = f"> {HISTORY}\n> more"
    assert split_reply(text) == (text, "")


def test_a_short_reply_is_still_a_reply():
    new, quoted = split_reply(f"Thanks!\n\nOn Mon, Bob wrote:\n> {HISTORY}")
    assert new == "Thanks!" and HISTORY in quoted


def test_other_languages_attribution():
    assert split_reply("Fait.\n\nLe lun. 3 mars 2025 à 10:00, Bob <b@x.com> a écrit :\n> vieux")[0] == "Fait."
    assert split_reply("Erledigt.\n\nAm 03.03.2025 um 10:00 schrieb Bob <b@x.com>:\n> alt")[0] == "Erledigt."


def test_html_blockquote_is_removed_and_kept_as_quoted():
    html = "<div>My answer</div><blockquote>old words<blockquote>older words</blockquote></blockquote><p>end</p>"
    new, quoted = split_html(html)
    assert "My answer" in new and "end" in new and "old words" not in new and "older words" not in new
    assert "old words" in quoted and "older words" in quoted


def test_html_without_blockquote_is_unchanged():
    assert split_html("<p>hi</p>") == ("<p>hi</p>", "")


def test_fingerprint_ignores_case_and_spacing_but_not_words():
    assert fingerprint("Hello   World\n") == fingerprint("hello world")
    assert fingerprint("hello world") != fingerprint("hello worlds")
    assert fingerprint("") == ""
