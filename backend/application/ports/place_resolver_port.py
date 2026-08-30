import abc
from backend.domain.models.place import CanonicalPlace

class IPlaceResolver(abc.ABC):
    """
    Port for resolving raw place strings into canonical geographic identities.
    """
    
    @abc.abstractmethod
    async def resolve(self, query: str) -> CanonicalPlace:
        """
        Resolve a raw location query (e.g. 'Kyoto' or 'Kadıköy') into a CanonicalPlace.
        Should never raise an exception for a failed lookup; instead return an unverified CanonicalPlace.
        """
        pass
