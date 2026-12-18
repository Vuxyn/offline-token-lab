"""Replay attack: submit an already-accepted token a second time.

Without a rollback the device must reject it (counter is not increasing
and the token id is in the used-token registry). The interesting case is
replay *after* a rollback, covered in rollback.py.
"""

from core.token_generator import Token


def replay_attack(device, token: Token) -> dict:
    """Submit the token twice. Returns both outcomes."""
    first = device.validate(token)
    second = device.validate(token)
    return {
        "first_accepted": first.accepted,
        "first_reason": first.reason,
        "replay_accepted": second.accepted,
        "replay_reason": second.reason,
    }
