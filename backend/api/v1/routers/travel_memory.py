"""
Router for Travel Memory (Visited Places).
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.domain.models.visited_place import VisitedPlace
from backend.application.use_cases.travel_memory.add_place import DuplicatePlaceError

router = APIRouter(prefix="/travel-memory", tags=["Travel Memory"])


class VisitedPlaceRequestDTO(BaseModel):
    country: str = Field(..., max_length=100)
    city: str | None = Field(default=None, max_length=100)
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)


class VisitedPlaceResponseDTO(BaseModel):
    id: str
    country: str
    city: str | None
    latitude: float
    longitude: float
    visited_at: str | None


from fastapi import Request


def _get_container(request: Request):
    return request.app.state.container


@router.post("", response_model=VisitedPlaceResponseDTO)
async def add_visited_place(
    request: VisitedPlaceRequestDTO, container=Depends(_get_container)
):
    from backend.application.use_cases.travel_memory.add_place import (
        AddVisitedPlaceUseCase,
    )

    use_case = AddVisitedPlaceUseCase(container.visited_place_repo)

    try:
        place = VisitedPlace(
            country=request.country,
            city=request.city,
            latitude=request.latitude,
            longitude=request.longitude,
        )
        saved_place = await use_case.execute(place)

        return VisitedPlaceResponseDTO(
            id=saved_place.id,
            country=saved_place.country,
            city=saved_place.city,
            latitude=saved_place.latitude,
            longitude=saved_place.longitude,
            visited_at=(
                saved_place.visited_at.isoformat() if saved_place.visited_at else None
            ),
        )
    except DuplicatePlaceError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("", response_model=list[VisitedPlaceResponseDTO])
async def list_visited_places(container=Depends(_get_container)):
    from backend.application.use_cases.travel_memory.list_places import (
        ListVisitedPlacesUseCase,
    )

    use_case = ListVisitedPlacesUseCase(container.visited_place_repo)
    places = await use_case.execute()

    return [
        VisitedPlaceResponseDTO(
            id=p.id,
            country=p.country,
            city=p.city,
            latitude=p.latitude,
            longitude=p.longitude,
            visited_at=p.visited_at.isoformat() if p.visited_at else None,
        )
        for p in places
    ]


@router.delete("/{place_id}")
async def remove_visited_place(place_id: str, container=Depends(_get_container)):
    from backend.application.use_cases.travel_memory.remove_place import (
        RemoveVisitedPlaceUseCase,
    )

    use_case = RemoveVisitedPlaceUseCase(container.visited_place_repo)
    success = await use_case.execute(place_id)

    if not success:
        raise HTTPException(status_code=404, detail="Place not found.")

    return {"status": "ok"}


@router.get("/search")
async def search_location(q: str = Query(..., min_length=1, max_length=200), container=Depends(_get_container)):
    """Geographic search endpoint using GeocodingService"""
    from backend.application.services.geocoding_service import GeocodingService

    # We can use a dedicated service instead of putting it on the container for MVP
    # Or just instantiate it here directly to keep things simple
    service = GeocodingService()
    result = await service.search(q)

    if not result:
        return {"results": []}

    return {
        "results": [
            {
                "country": result.country,
                "city": result.city,
                "latitude": result.latitude,
                "longitude": result.longitude,
            }
        ]
    }
