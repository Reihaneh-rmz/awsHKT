ALLOWED = {
    "CREATED": {"ANALYZING"},
    "ANALYZING": {"ACTION_REQUIRED", "READY_FOR_REVIEW"},
    "ACTION_REQUIRED": {"WAITING_FOR_USER", "ANALYZING"},
    "WAITING_FOR_USER": {"ACTION_REQUIRED", "ANALYZING"},
    "READY_FOR_REVIEW": {"WAITING_FOR_APPROVAL"},
    "WAITING_FOR_APPROVAL": {"SUBMITTED_SIMULATED", "READY_FOR_REVIEW"},
    "SUBMITTED_SIMULATED": set(),
}


class InvalidTransition(Exception):
    pass


def check_transition(old: str, new: str):
    if new != old and new not in ALLOWED.get(old, set()):
        raise InvalidTransition(f"{old} -> {new}")
