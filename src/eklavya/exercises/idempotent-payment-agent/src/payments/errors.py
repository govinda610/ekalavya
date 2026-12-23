class PaymentError(Exception):
    """Anything that went wrong while charging."""


class PaymentTimeout(PaymentError):
    """No answer in time. The charge may or may not have gone through."""


class ServerError(PaymentError):
    """The provider failed (a 5xx). Nothing was charged."""


class CardDeclined(PaymentError):
    """The card was refused. Asking again gives the same answer."""
