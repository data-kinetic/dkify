"""Minor 3 (DK-OS PR 3, silent failures): a rejected request was charged its full
reservation. `Budget.client`'s `create()` settled EVERY exception (`except BaseException:
settle(reservation, None)`) at the full worst-case reservation — right for a connection
drop or a timeout (no evidence the provider did nothing), wrong for a 429/400/… the
provider raised BEFORE generating a single token: the reservation for those must settle
at 0, not book money for work that never happened.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from dkd.budget import Budget
from dkd.registry import ModelAlias
from dkd.telemetry.report import PriceRow


class _StatusError(Exception):
    def __init__(self, status_code: int, message: str = "rejected") -> None:
        super().__init__(f"HTTP {status_code}: {message}")
        self.status_code = status_code


def _model() -> ModelAlias:
    return ModelAlias("m", "openrouter", "vendor/m", False, 1_000_000, ("family:x",))


def _budget() -> Budget:
    return Budget(None, {"m": PriceRow(1.0, 1.0, 1.0, date.today())})


def _raising_client(exc: BaseException) -> SimpleNamespace:
    def create(**kwargs):
        raise exc

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


@pytest.mark.parametrize("status", [429, 400])
def test_a_provider_rejection_settles_at_zero(status: int) -> None:
    """The provider said no before generating anything: the worst-case reservation
    must be released in full, not booked as spend."""
    budget = _budget()
    client = budget.client(_raising_client(_StatusError(status)), _model())
    with pytest.raises(_StatusError):
        client.chat.completions.create(
            messages=[{"role": "user", "content": "hi"}], max_tokens=100
        )
    assert budget.reserved == 0.0
    assert budget.spent == 0.0


def test_a_connection_drop_still_books_the_full_reservation() -> None:
    """No status code at all — a lost connection, a timeout — is not evidence the call
    was free; the conservative full charge stays exactly as it was."""
    budget = _budget()
    client = budget.client(_raising_client(ConnectionError("boom")), _model())
    with pytest.raises(ConnectionError):
        client.chat.completions.create(
            messages=[{"role": "user", "content": "hi"}], max_tokens=100
        )
    assert budget.reserved == 0.0
    assert budget.spent > 0.0


def test_a_timeout_with_no_status_code_still_books_the_full_reservation() -> None:
    class _Timeout(Exception):
        pass

    budget = _budget()
    client = budget.client(_raising_client(_Timeout("timed out")), _model())
    with pytest.raises(_Timeout):
        client.chat.completions.create(
            messages=[{"role": "user", "content": "hi"}], max_tokens=100
        )
    assert budget.reserved == 0.0
    assert budget.spent > 0.0
