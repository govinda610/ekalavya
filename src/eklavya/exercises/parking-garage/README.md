# Design a parking garage

The classic object-oriented design round. Interviewers do not want fifty classes; they want to add a rule in the last ten minutes and see how much of your code has to change. Here, part 3 is that rule.

## Your job

Write the classes in `src/garage/garage.py` and `src/garage/fees.py`. Run the tests with **Run tests**.

## Rules

**Part 1.** A `Garage(spots, fees, clock)` has `spots`, a list of `Spot(name, size)`. Sizes are `"small"`, `"medium"`, `"large"`. A vehicle is `Motorbike`, `Car` or `Van`, made with its plate, and knows its size: small, medium, large. `enter(vehicle)` takes the smallest free spot that is large enough, the first in the list if several, and returns a `Ticket` with `plate`, `spot` (its name) and `entered`. It raises `Full` if there is none and `ValueError` if that plate is inside already. `leave(ticket)` frees the spot and returns the price in cents; a ticket that is not in use raises `ValueError`. `free(size)` counts the free spots of exactly that size.

**Part 2.** `HourlyFee(cents, free_minutes=0)`: every started hour costs `cents` (exactly 60 minutes are one hour); up to and including `free_minutes` nothing at all is paid. `DailyCap(fee, cents)` wraps another fee and limits it for every started day of 24 hours: full days cost at most the cap each, the rest is priced as a stay of its own, up to the cap. `fees` maps a vehicle class to its fee, and a class without an entry uses that of its parent class. Times from `clock()` are minutes.

**Part 3.** An `ElectricCar` is a `Car` that must have a spot with `charger=True` if one that fits is free, and otherwise takes any other. Other vehicles take a spot with a charger only if nothing else that fits is free. `ChargingFee(fee, cents_per_hour)` adds to another fee an amount per started hour, for stays on a spot with a charger only.
