"""Core: Application exception hierarchy."""

from __future__ import annotations


class CartenaError(Exception):
    """Base class for all application-level errors."""


class LLMUnavailableError(CartenaError):
    """Raised when the Foundry Local LLM service is not reachable."""


class EmbeddingError(CartenaError):
    """Raised when the embedding model fails to generate a vector."""


class RAGError(CartenaError):
    """Raised when ChromaDB retrieval fails."""


class ItineraryNotFoundError(CartenaError):
    """Raised when a requested itinerary ID does not exist in the database."""


class ValidationError(CartenaError):
    """Raised when user input fails domain-level validation."""


class ParsingError(CartenaError):
    """Raised when the LLM response cannot be parsed into a structured itinerary."""


class MapUnavailableError(CartenaError):
    """Raised when none of the map servers answers. The message is written for the user."""


def public_error_message(exc: BaseException) -> str:
    """
    Text that is safe to send to a client. Only messages written for the user pass through;
    anything else may hold paths, addresses or credentials and belongs in the log.
    """
    if isinstance(exc, (ValidationError, ItineraryNotFoundError, MapUnavailableError)):
        return str(exc)
    if isinstance(exc, TimeoutError):
        return "The AI took too long to produce a valid itinerary. Please try again."
    if type(exc).__name__ in ("APIConnectionError", "ConnectError") or isinstance(
        exc, (LLMUnavailableError, ConnectionError)
    ):
        return "The AI service is not reachable or stopped answering. Check that Ollama is running."
    return "An error occurred during itinerary generation. Please try again."
