"""Feature registry. Teammates: add your module here (one line) to plug it into the agent."""

from foodtruck.features import memory, scout

FEATURES = [
    scout,
    memory,
    # compliance,   # permits / inspections (City Hall track)
    # monitor,      # what changed since last check
    # competitors,  # who else is parked nearby
]
