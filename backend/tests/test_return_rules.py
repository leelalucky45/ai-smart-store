"""Return eligibility rules (spec tests 9-12, 14 and 17), checked without a database.

check_item is pure: the same facts and time always give the same answer, so these
tests pin the time and build the facts by hand.
"""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.returns import ItemFacts, ReturnChoice, calculate_refund_amount, check_item

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


def facts(**changes) -> ItemFacts:
    """A delivered pair of shoes: returnable for 15 days, delivered 3 days ago."""
    return ItemFacts(**{
        "order_id": uuid.uuid4(),
        "order_ref": "ORD-TEST",
        "order_status": "delivered",
        "delivered_at": NOW - timedelta(days=3),
        "order_item_id": uuid.uuid4(),
        "product_id": uuid.uuid4(),
        "product_name": "Trail Shoes",
        "unit_price": Decimal("2499.00"),
        "quantity": 2,
        "return_eligibility": "returnable",
        "return_window_days": 15,
        "return_policy": "Unworn, with tags.",
        "allowed_resolutions": ["refund", "replacement"],
        "stock": 5,
    } | changes)


def codes(result):
    return [problem.code for problem in result.problems]


def test_delivered_item_within_its_window_is_eligible():
    result = check_item(facts(), NOW)
    assert result.eligible and result.problems == []
    assert (result.days_left, result.returnable_quantity) == (12, 2)
    assert result.return_deadline == NOW + timedelta(days=12)
    assert result.allowed_resolutions == ["refund", "replacement"]
    assert result.summary == "You can return this item until 29 Dec 2026 (12 days left of its 15-day window)."


def test_window_is_counted_from_delivery_not_from_the_order():
    # Ordered long ago, delivered only yesterday: still open.
    assert check_item(facts(delivered_at=NOW - timedelta(days=1)), NOW).days_left == 14


def test_last_hours_of_the_window_count_as_a_day():
    result = check_item(facts(delivered_at=NOW - timedelta(days=15) + timedelta(hours=2)), NOW)
    assert result.eligible and result.days_left == 1


def test_return_after_the_window_closes_is_refused():
    result = check_item(facts(delivered_at=NOW - timedelta(days=15, seconds=1)), NOW)
    assert not result.eligible and codes(result) == ["window_closed"]
    assert result.returnable_quantity == 0
    # The customer is told the real dates from the order.
    assert result.summary == (
        "The 15-day return window for this item closed on 17 Dec 2026 "
        "(it was delivered on 2 Dec 2026)."
    )


def test_non_returnable_product_is_refused():
    result = check_item(facts(return_eligibility="non_returnable", allowed_resolutions=[]), NOW)
    assert codes(result) == ["non_returnable"]
    assert result.allowed_reasons == []


def test_zero_day_window_means_not_returnable():
    assert codes(check_item(facts(return_window_days=0), NOW)) == ["non_returnable"]


@pytest.mark.parametrize("status", ["placed", "confirmed", "shipped", "out_for_delivery"])
def test_undelivered_order_cannot_be_returned(status):
    result = check_item(facts(order_status=status, delivered_at=None), NOW)
    assert codes(result) == ["not_delivered"] and result.return_deadline is None


def test_cancelled_order_cannot_be_returned():
    assert codes(check_item(facts(order_status="cancelled", delivered_at=None), NOW)) == ["order_cancelled"]


def test_open_return_request_blocks_another():
    result = check_item(facts(active_quantity=2, active_return_ref="RET-ABC"), NOW)
    assert codes(result) == ["return_in_progress"]
    assert "RET-ABC" in result.summary


def test_returned_item_cannot_be_returned_again():
    assert codes(check_item(facts(returned_quantity=2), NOW)) == ["already_returned"]


def test_partly_returned_item_can_return_the_rest():
    result = check_item(facts(returned_quantity=1), NOW, ReturnChoice(quantity=2))
    assert result.returnable_quantity == 1
    assert codes(result) == ["invalid_quantity"]
    assert check_item(facts(returned_quantity=1), NOW, ReturnChoice(quantity=1)).eligible


@pytest.mark.parametrize("quantity", [0, -1, 3])
def test_quantity_must_be_within_what_was_bought(quantity):
    assert codes(check_item(facts(), NOW, ReturnChoice(quantity=quantity))) == ["invalid_quantity"]


def test_refund_comes_from_the_order_price_and_quantity():
    result = check_item(facts(), NOW, ReturnChoice(quantity=2, resolution="refund"))
    assert result.eligible and result.refund_amount == Decimal("4998.00")
    assert calculate_refund_amount(Decimal("19.99"), 3) == Decimal("59.97")


def test_replacement_has_no_refund():
    result = check_item(facts(), NOW, ReturnChoice(quantity=1, resolution="replacement"))
    assert result.eligible and result.refund_amount == Decimal("0.00")


def test_replacement_needs_stock():
    result = check_item(facts(stock=1), NOW, ReturnChoice(quantity=2, resolution="replacement"))
    assert codes(result) == ["resolution_not_allowed"]
    assert result.allowed_resolutions == ["refund"]
    assert "out of stock" in result.summary


def test_replacement_is_impossible_once_the_product_is_deleted():
    assert check_item(facts(product_id=None, stock=None), NOW).allowed_resolutions == ["refund"]


def test_only_the_resolutions_in_the_policy_are_offered():
    result = check_item(facts(allowed_resolutions=["refund"]), NOW, ReturnChoice(resolution="replacement"))
    assert codes(result) == ["resolution_not_allowed"]


def test_defects_only_product_allows_only_defect_reasons():
    personal_care = facts(return_eligibility="defects_only", return_window_days=7)
    assert check_item(personal_care, NOW).allowed_reasons == [
        "damaged", "defective", "wrong_item", "missing_parts"
    ]
    refused = check_item(personal_care, NOW, ReturnChoice(reason="changed_mind"))
    assert codes(refused) == ["reason_not_allowed"]
    assert check_item(personal_care, NOW, ReturnChoice(reason="defective", evidence_count=1)).eligible


def test_damaged_claim_needs_a_photo():
    without = check_item(facts(), NOW, ReturnChoice(reason="damaged", evidence_count=0))
    assert codes(without) == ["evidence_required"] and without.evidence_required == 1
    assert check_item(facts(), NOW, ReturnChoice(reason="damaged", evidence_count=2)).eligible


def test_at_most_three_photos():
    result = check_item(facts(), NOW, ReturnChoice(reason="damaged", evidence_count=4))
    assert codes(result) == ["too_many_images"]


@pytest.mark.parametrize("reason", ["size_fit", "changed_mind", "quality_issue"])
def test_other_reasons_need_no_photo(reason):
    result = check_item(facts(), NOW, ReturnChoice(reason=reason, evidence_count=0))
    assert result.eligible and result.evidence_required == 0


def test_other_needs_a_description():
    assert codes(check_item(facts(), NOW, ReturnChoice(reason="other", comments="bad"))) == ["comments_required"]
    assert check_item(facts(), NOW, ReturnChoice(reason="other", comments="The zip is stiff")).eligible


def test_unknown_reason_is_refused():
    assert codes(check_item(facts(), NOW, ReturnChoice(reason="free money"))) == ["invalid_reason"]


def test_choice_is_not_checked_when_the_item_is_not_returnable():
    result = check_item(facts(order_status="shipped", delivered_at=None), NOW,
                        ReturnChoice(quantity=99, reason="damaged", evidence_count=0))
    assert codes(result) == ["not_delivered"] and result.refund_amount is None


# Follow-up questions (Phase 16) ------------------------------------------------------

from app.returns import REASONS, clean_answers, get_return_questions, next_question  # noqa: E402

SIZE_ANSWERS = {"size_ordered": "UK 9", "fit_issue": "Too small", "used": "No", "tags_attached": "yes"}


def test_every_reason_has_its_questions():
    assert [q.id for q in get_return_questions("size_fit")] == list(SIZE_ANSWERS)
    assert get_return_questions("other") == []
    assert all(r in REASONS for r in ("damaged", "wrong_item", "changed_mind"))


def test_next_question_skips_what_was_answered():
    assert next_question("size_fit", {}).id == "size_ordered"
    assert next_question("size_fit", {"size_ordered": "UK 9", "used": "no"}).id == "fit_issue"
    assert next_question("size_fit", SIZE_ANSWERS) is None


def test_answers_are_tidied_and_answers_for_other_reasons_dropped():
    answers, problems = clean_answers("size_fit", SIZE_ANSWERS | {"received_instead": "A hat"})
    assert problems == []
    assert answers == {"size_ordered": "UK 9", "fit_issue": "Too small", "used": "no", "tags_attached": "yes"}


def test_missing_and_invalid_answers_are_reported():
    _, problems = clean_answers("size_fit", {"size_ordered": " ", "fit_issue": "Weird", "used": "maybe"})
    assert [p.code for p in problems] == ["answer_required", "invalid_answer", "invalid_answer", "answer_required"]
    assert problems[0].message == "Please answer: What size did you order?"


def test_check_item_reports_unanswered_questions():
    choice = ReturnChoice(quantity=1, reason="size_fit", resolution="refund", answers={})
    assert "answer_required" in codes(check_item(facts(), NOW, choice))
    choice.answers = SIZE_ANSWERS
    assert check_item(facts(), NOW, choice).eligible
