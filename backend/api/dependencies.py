"""API: FastAPI dependency resolvers."""

from __future__ import annotations

from fastapi import Request

from backend.application.use_cases.export_itinerary import ExportItineraryUseCase
from backend.application.use_cases.generate_itinerary import GenerateItineraryUseCase
from backend.application.use_cases.get_itinerary import GetItineraryUseCase
from backend.application.use_cases.list_itineraries import ListItinerariesUseCase
from backend.application.use_cases.list_destinations import ListDestinationsUseCase
from backend.application.use_cases.update_day import UpdateDayUseCase
from backend.application.use_cases.toggle_favorite import ToggleFavoriteUseCase
from backend.application.use_cases.mark_completed import MarkCompletedUseCase
from backend.application.use_cases.resume_workflow import ResumeWorkflowUseCase
from backend.application.use_cases.delete_itinerary import DeleteItineraryUseCase
from backend.core.container import Container


def _get_container(request: Request) -> Container:
    if hasattr(request.app.state, "container") and request.app.state.container is not None:
        return request.app.state.container
    from backend.core.container import build_container
    container = build_container()
    request.app.state.container = container
    return container


def get_generate_use_case(request: Request) -> GenerateItineraryUseCase:
    return _get_container(request).generate_itinerary


def get_get_use_case(request: Request) -> GetItineraryUseCase:
    return _get_container(request).get_itinerary


def get_list_use_case(request: Request) -> ListItinerariesUseCase:
    return _get_container(request).list_itineraries


def get_export_use_case(request: Request) -> ExportItineraryUseCase:
    return _get_container(request).export_itinerary


def get_list_destinations_use_case(request: Request) -> ListDestinationsUseCase:
    return _get_container(request).list_destinations


def get_update_day_use_case(request: Request) -> UpdateDayUseCase:
    return _get_container(request).update_day


def get_toggle_favorite_use_case(request: Request) -> ToggleFavoriteUseCase:
    return _get_container(request).toggle_favorite


def get_mark_completed_use_case(request: Request) -> MarkCompletedUseCase:
    return _get_container(request).mark_completed


def get_resume_workflow_use_case(request: Request) -> ResumeWorkflowUseCase:
    return _get_container(request).resume_workflow


def get_destination_resolver(request: Request):
    return _get_container(request).registry_resolver


def get_place_resolver(request: Request):
    return _get_container(request).place_resolver


def get_poi_discovery(request: Request):
    return _get_container(request).poi_discovery


def get_delete_itinerary_use_case(request: Request) -> DeleteItineraryUseCase:
    return _get_container(request).delete_itinerary
