"""
Core: DI Container

Manual dependency injection wiring.
Single source of truth for which concrete adapter implements each port.
Constructed once during app lifespan — no global mutable state exposed.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from backend.application.ports.embedding_port import IEmbeddingClient
from backend.application.ports.itinerary_repo_port import IItineraryRepository
from backend.application.ports.llm_port import ILLMClient
from backend.application.ports.online_adapter_port import IOnlineAdapter
from backend.application.ports.vector_store_port import IVectorStore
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
from backend.application.ports.checkpoint_repo_port import ICheckpointRepository
from backend.application.ports.trace_repo_port import ITraceRepository
from backend.infrastructure.persistence.sqlite_checkpoint_repo import (
    SQLiteCheckpointRepository,
)
from backend.infrastructure.repositories.json_trace_repo import JSONFileTraceRepository
import os
from backend.infrastructure.adapters.online_stubs import POIAdapter
from backend.application.adapters.weather_adapter import WeatherAdapter
from backend.infrastructure.knowledge_base.ingestion_service import IngestionService
from backend.infrastructure.persistence.sqlite_itinerary_repo import (
    SQLiteItineraryRepository,
)
from backend.infrastructure.vector_store.chroma_adapter import ChromaAdapter
from backend.infrastructure.knowledge_base.resolver import DestinationResolver
from backend.infrastructure.knowledge_base.local_provider import LocalKnowledgeProvider
from backend.infrastructure.knowledge_base.wikipedia_provider import WikipediaProvider
from backend.application.services.knowledge_service import KnowledgeService
from backend.application.use_cases.allocation.engine import AllocationEngine


@dataclass
class Container:
    """
    Holds all instantiated services and use cases.

    To swap an implementation (e.g., replace ChromaDB with Qdrant):
      1. Create a new adapter implementing IVectorStore
      2. Change the single line in `build()` that constructs vector_store
      3. Nothing else changes
    """

    # ── Ports ─────────────────────────────────────────────────────────────────
    llm_client: ILLMClient
    embedding_client: IEmbeddingClient
    vector_store: IVectorStore
    itinerary_repo: IItineraryRepository
    checkpoint_repo: ICheckpointRepository
    trace_repo: ITraceRepository
    visited_place_repo: "IVisitedPlaceRepository"
    online_adapters: list[IOnlineAdapter]

    # ── Services ──────────────────────────────────────────────────────────────
    ingestion_service: IngestionService
    knowledge_service: KnowledgeService
    allocation_engine: AllocationEngine
    registry_resolver: Any
    place_resolver: Any
    poi_discovery: Any

    # ── Use Cases ─────────────────────────────────────────────────────────────
    generate_itinerary: GenerateItineraryUseCase
    get_itinerary: GetItineraryUseCase
    list_itineraries: ListItinerariesUseCase
    export_itinerary: ExportItineraryUseCase
    list_destinations: ListDestinationsUseCase
    update_day: UpdateDayUseCase
    toggle_favorite: ToggleFavoriteUseCase
    mark_completed: MarkCompletedUseCase
    resume_workflow: ResumeWorkflowUseCase
    delete_itinerary: DeleteItineraryUseCase


def build(settings: Settings) -> Container:
    """
    Construct and wire the entire application dependency graph.
    Called once during FastAPI lifespan startup.
    """
    from backend.infrastructure.embeddings.ollama_embedding_adapter import (
        OllamaEmbeddingAdapter,
    )

    # ── Infrastructure ────────────────────────────────────────────────────────
    from backend.infrastructure.llm.ollama_llm_adapter import OllamaLLMAdapter

    llm_client = OllamaLLMAdapter(
        base_url=settings.ollama_base_url,
        model=settings.ollama_llm_model,
    )

    # Embeddings — Ollama nomic-embed-text (768-dim) running in local Docker container.
    # LocalEmbeddingAdapter (sentence-transformers, all-MiniLM-L6-v2, 384-dim) is kept
    # as a documented fallback but is NOT wired here.
    # IMPORTANT: ChromaDB collection must be rebuilt when switching embedding models
    # because dimension mismatch (384 vs 768) will cause insert errors.
    embedding_client = OllamaEmbeddingAdapter(
        base_url=settings.ollama_base_url,
        model=settings.ollama_embedding_model,
    )

    vector_store = ChromaAdapter(
        persist_dir=settings.chroma_persist_dir,
        collection_name=settings.chroma_collection,
    )

    checkpoint_repo = SQLiteCheckpointRepository(
        db_path=settings.sqlite_db_path
    )

    trace_repo = JSONFileTraceRepository(
        directory=os.path.join(os.path.dirname(settings.sqlite_db_path), ".traces")
    )

    itinerary_repo = SQLiteItineraryRepository(
        db_path=settings.sqlite_db_path,
    )

    from backend.infrastructure.persistence.sqlite_visited_place_repo import (
        SQLiteVisitedPlaceRepository,
    )

    visited_place_repo = SQLiteVisitedPlaceRepository(
        db_path=settings.sqlite_db_path,
    )

    online_adapters: list[IOnlineAdapter] = [
        WeatherAdapter(),
        POIAdapter(),
    ]

    # ── Internal services ─────────────────────────────────────────────────────
    from backend.infrastructure.persistence.sqlite_registry_repo import (
        SQLiteRegistryRepository,
    )
    from backend.domain.services.destination_resolver import (
        DestinationResolver as DomainDestinationResolver,
    )

    registry_db_path = os.path.join(
        os.path.dirname(os.path.dirname(__file__)), "data", "registry.db"
    )
    registry_repo = SQLiteRegistryRepository(registry_db_path)
    registry_resolver = DomainDestinationResolver(registry_repo)

    from backend.infrastructure.adapters.nominatim_place_resolver import NominatimPlaceResolver
    place_resolver = NominatimPlaceResolver(
        db_path=os.path.join(os.path.dirname(settings.sqlite_db_path), "place_resolution_cache.sqlite")
    )

    from backend.infrastructure.adapters.overpass_poi_adapter import OverpassPOIAdapter
    from backend.application.services.cached_poi_provider import CachedPOIProvider
    poi_discovery = CachedPOIProvider(
        inner_provider=OverpassPOIAdapter(timeout=10.0),
        db_path=getattr(settings, "poi_cache_db_path", "./data/poi_cache.sqlite"),
        ttl_days=getattr(settings, "poi_cache_ttl_days", 7)
    )

    ingestion_service = IngestionService(
        vector_store=vector_store,
        embedding_client=embedding_client,
    )

    kb_resolver = DestinationResolver()
    local_provider = LocalKnowledgeProvider(
        embedding_client=embedding_client,
        vector_store=vector_store,
    )
    wiki_provider = WikipediaProvider()
    knowledge_service = KnowledgeService(
        resolver=kb_resolver,
        providers=[local_provider, wiki_provider],
    )

    allocation_engine = AllocationEngine(llm_client=llm_client)

    from backend.application.services.geocoding_service import GeocodingService
    from backend.application.services.route_leg_builder import RouteLegBuilder
    from backend.application.services.transport_research_service import (
        TransportResearchService,
    )

    geocoding_service = GeocodingService(
        db_path=os.path.join(
            os.path.dirname(settings.sqlite_db_path), "geocache.sqlite"
        )
    )
    route_leg_builder = RouteLegBuilder(geocoding_service=geocoding_service)
    transport_service = TransportResearchService(geocoding_service=geocoding_service)

    # ── Use cases ─────────────────────────────────────────────────────────────
    generate_uc = GenerateItineraryUseCase(
        llm_client=llm_client,
        embedding_client=embedding_client,
        vector_store=vector_store,
        itinerary_repo=itinerary_repo,
        checkpoint_repo=checkpoint_repo,
        trace_repo=trace_repo,
        online_adapters=online_adapters,
        allocation_engine=allocation_engine,
        knowledge_service=knowledge_service,
        registry_resolver=registry_resolver,
        place_resolver=place_resolver,
        poi_discovery=poi_discovery,
        transport_service=transport_service,
        route_leg_builder=route_leg_builder,
    )
    get_uc = GetItineraryUseCase(itinerary_repo)
    list_uc = ListItinerariesUseCase(itinerary_repo)
    export_uc = ExportItineraryUseCase(repo=itinerary_repo)
    list_dest_uc = ListDestinationsUseCase(repo=itinerary_repo)
    update_day_uc = UpdateDayUseCase(repo=itinerary_repo)
    toggle_favorite_uc = ToggleFavoriteUseCase(repo=itinerary_repo)
    mark_completed_uc = MarkCompletedUseCase(
        repo=itinerary_repo, visited_place_repo=visited_place_repo
    )
    delete_itinerary_uc = DeleteItineraryUseCase(repo=itinerary_repo)
    resume_workflow_uc = ResumeWorkflowUseCase(
        checkpoint_repo=checkpoint_repo,
        generate_itinerary_use_case=generate_uc,
    )

    return Container(
        llm_client=llm_client,
        embedding_client=embedding_client,
        vector_store=vector_store,
        itinerary_repo=itinerary_repo,
        checkpoint_repo=checkpoint_repo,
        trace_repo=trace_repo,
        online_adapters=online_adapters,
        ingestion_service=ingestion_service,
        knowledge_service=knowledge_service,
        allocation_engine=allocation_engine,
        registry_resolver=registry_resolver,
        place_resolver=place_resolver,
        poi_discovery=poi_discovery,
        generate_itinerary=generate_uc,
        get_itinerary=get_uc,
        list_itineraries=list_uc,
        export_itinerary=export_uc,
        list_destinations=list_dest_uc,
        update_day=update_day_uc,
        toggle_favorite=toggle_favorite_uc,
        mark_completed=mark_completed_uc,
        delete_itinerary=delete_itinerary_uc,
        resume_workflow=resume_workflow_uc,
        visited_place_repo=visited_place_repo,
    )


def build_container(settings: Settings | None = None) -> Container:
    """Convenience factory function that defaults to global application settings."""
    if settings is None:
        from backend.core.config import get_settings
        settings = get_settings()
    return build(settings)
