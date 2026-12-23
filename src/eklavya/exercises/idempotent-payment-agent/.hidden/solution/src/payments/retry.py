from payments.errors import PaymentError, PaymentTimeout, ServerError


def is_retryable(error: PaymentError) -> bool:
    """Whether sending the same request again could succeed."""
    return isinstance(error, (PaymentTimeout, ServerError))


def backoff_delays(attempts: int, base: float = 0.5, cap: float = 8.0) -> list[float]:
    """Seconds to wait before each retry: 0.5, 1, 2, 4, ... never more than `cap`."""
    return [min(cap, base * 2**i) for i in range(attempts - 1)]
