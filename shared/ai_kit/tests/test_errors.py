from ai_kit.errors import MESSAGES, message


def test_extra_messages_come_first_then_shared_then_the_general_one():
    assert message("own", {"own": "Mine."}) == "Mine."
    assert message("queue_unavailable") == "The job queue is unavailable. Try again."
    assert message("unheard_of") == MESSAGES["internal_error"]
