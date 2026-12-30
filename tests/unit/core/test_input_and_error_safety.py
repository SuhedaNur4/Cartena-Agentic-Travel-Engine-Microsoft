"""Client input is bounded and internal error details stay in the log."""

import pytest
from pydantic import ValidationError as PydanticValidationError

from backend.api.schemas.requests import ReplanRequestDTO, TripRequestDTO
from backend.application.services.knowledge_service import DestinationResolutionError
from backend.application.use_cases.allocation.engine import AllocationError
from backend.core.exceptions import LLMUnavailableError, public_error_message


def trip(**overrides):
    return TripRequestDTO(
        **{"destinations": ["Rome"], "duration_days": 2, "budget": "medium", "interests": ["culture"], **overrides}
    )


@pytest.mark.parametrize("exc", [
    RuntimeError("no such column: password"),
    ValueError("token sk-123 rejected"),
    LLMUnavailableError("http://10.0.0.5:11434 refused"),
    ConnectionError("http://10.0.0.5:11434 refused"),
    TimeoutError("GENERATION_TIMEOUT"),
])
def test_internal_details_are_not_sent_to_the_client(exc):
    message = public_error_message(exc)
    assert message and str(exc) not in message


@pytest.mark.parametrize("exc", [
    DestinationResolutionError("Destination 'Fakeland' could not be resolved."),
    AllocationError("Total allocated days (3) does not match trip duration (2)."),
])
def test_messages_about_the_users_input_are_kept(exc):
    assert public_error_message(exc) == str(exc)


def leg(mode):
    place = {"from_destination": "Rome", "from_country": "Italy", "to_destination": "Paris", "to_country": "France"}
    return {"origin_city": "Rome", "origin_country": "Italy", "travel_legs": [{**place, "transport_mode": mode}]}


@pytest.mark.parametrize("overrides", [
    {"destinations": ["x" * 201]},
    {"destinations": [f"City {i}" for i in range(31)]},
    {"title": "x" * 201},
    {"allocations": {f"City {i}": 1 for i in range(31)}},
    {"trip_context": leg("teleport")},
])
def test_oversized_or_unknown_input_is_rejected(overrides):
    with pytest.raises(PydanticValidationError):
        trip(**overrides)


def test_replan_reason_is_bounded():
    with pytest.raises(PydanticValidationError):
        ReplanRequestDTO(reason="x" * 1001)


def test_valid_trip_context_reaches_the_domain():
    request = trip(trip_context=leg("train")).to_domain()
    assert request.trip_context.travel_legs[0].transport_mode == "train"
