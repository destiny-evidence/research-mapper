"""Answer validation."""

from research_mapper.engine.enums import DecisionType
from research_mapper.engine.models import Decision


class InvalidAnswer(ValueError):
    """An answer does not satisfy the decision it responds to."""


def validate_answer(decision: Decision, answer: list[dict]) -> None:
    """Check an answer against its decision's options and constraints."""
    if not isinstance(answer, list) or not all(
        isinstance(item, dict) for item in answer
    ):
        msg = "an answer is a list of records"
        raise InvalidAnswer(msg)

    minimum = decision.constraints.get("min", 0)
    maximum = decision.constraints.get("max")
    if len(answer) < minimum:
        msg = f"pick at least {minimum}"
        raise InvalidAnswer(msg)
    if maximum is not None and len(answer) > maximum:
        msg = f"pick at most {maximum}"
        raise InvalidAnswer(msg)

    # `unique` names a field no two records may share, e.g. "name" for edited lists.
    if unique := decision.constraints.get("unique"):
        values = [item.get(unique) for item in answer]
        if duplicates := sorted(
            {
                str(value)
                for value in values
                if value is not None and values.count(value) > 1
            }
        ):
            msg = f"{unique}s must be unique: {', '.join(duplicates)}"
            raise InvalidAnswer(msg)

    exclusive = decision.constraints.get("exclusive", [])
    if len(answer) > 1 and any(item in exclusive for item in answer):
        msg = "that option has to be chosen on its own"
        raise InvalidAnswer(msg)

    if decision.type == DecisionType.AMOUNTS:
        _check_amounts(answer, decision.constraints.get("max_amount"))

    if not decision.constraints.get("allow_new"):
        # `match` names the field that says which option a record answers, for
        # records the user edits (an amount) rather than picks whole.
        match = decision.constraints.get("match")
        offered = [
            option["value"].get(match) if match else option["value"]
            for option in decision.options
        ]
        if unoffered := [
            item
            for item in answer
            if (item.get(match) if match else item) not in offered
        ]:
            msg = f"{len(unoffered)} of {len(answer)} records were not offered"
            raise InvalidAnswer(msg)


def _check_amounts(answer: list[dict], maximum: int | None) -> None:
    """Every record's `amount` is a whole number from 0 up to `maximum`."""
    for item in answer:
        amount = item.get("amount")
        if (
            not isinstance(amount, int)
            or isinstance(amount, bool)
            or amount < 0
            or (maximum is not None and amount > maximum)
        ):
            bound = f" to {maximum:,}" if maximum is not None else " or more"
            msg = f"amounts are whole numbers from 0{bound}"
            raise InvalidAnswer(msg)
