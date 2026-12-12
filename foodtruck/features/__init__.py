"""Feature registry. Teammates: add your module here (one line) to plug it into the agent."""

from foodtruck.features import scout, vendor_access

FEATURES = [
    scout,
    vendor_access,  # can a truck actually sell at that spot?
    # compliance,   # permits / inspections (City Hall track)
    # monitor,      # what changed since last check
    # competitors,  # who else is parked nearby
]
