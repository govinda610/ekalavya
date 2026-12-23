def simulate(grid: list[str], days: int, threshold: int = 1, sick_days: int | None = None,
             immune_days: int | None = None) -> list[str]:
    """The grid after `days` days."""
    raise NotImplementedError


def days_until_quiet(grid: list[str], threshold: int = 1, sick_days: int | None = None,
                     immune_days: int | None = None) -> int | None:
    """The first evening after which nothing ever changes, or None if that never comes."""
    raise NotImplementedError
