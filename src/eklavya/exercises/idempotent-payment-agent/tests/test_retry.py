from payments.errors import CardDeclined, PaymentTimeout, ServerError
from payments.retry import backoff_delays, is_retryable


def test_backoff_doubles_and_is_capped():
    assert backoff_delays(7) == [0.5, 1.0, 2.0, 4.0, 8.0, 8.0]


def test_timeouts_and_server_errors_are_retryable():
    assert is_retryable(PaymentTimeout("slow"))
    assert is_retryable(ServerError("503"))


def test_declined_card_is_not_retryable():
    assert not is_retryable(CardDeclined("no"))
