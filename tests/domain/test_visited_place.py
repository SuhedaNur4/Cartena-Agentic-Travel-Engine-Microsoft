import pytest
from backend.domain.models.visited_place import VisitedPlace

def test_valid_visited_place():
    place = VisitedPlace(country="Japan", latitude=35.6, longitude=139.6)
    assert place.country == "Japan"
    assert place.city is None

def test_invalid_latitude():
    with pytest.raises(ValueError, match="Invalid latitude"):
        VisitedPlace(country="Japan", latitude=100.0, longitude=139.6)

def test_invalid_longitude():
    with pytest.raises(ValueError, match="Invalid longitude"):
        VisitedPlace(country="Japan", latitude=35.6, longitude=200.0)

def test_missing_country():
    with pytest.raises(ValueError, match="Country must not be empty"):
        VisitedPlace(country="", latitude=35.6, longitude=139.6)
