"""
Service: POI Normalizer

Responsible for converting raw DiscoveredPOI instances into verified, 
canonical NormalizedPOI instances. Applies administrative boundary matching 
and bounding box verification BEFORE venues are sent to the LLM.
"""

from dataclasses import dataclass
from backend.domain.models.poi import DiscoveredPOI
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.bounding_box import BoundingBox
from backend.domain.services.poi_processing import _haversine_km

@dataclass(frozen=True)
class NormalizedPOI:
    poi_id: str
    name: str
    category: str        # e.g., "museum", "park", "restaurant"
    sub_category: str    # "activity" | "dining"
    latitude: float
    longitude: float
    province: str | None = None
    city: str | None = None
    district: str | None = None
    formatted_address: str | None = None
    canonical_place_id: str = ""
    business_status: str = "OPERATIONAL"
    day: int | None = None  # To be set later during allocation

class POINormalizer:
    DINING_CATEGORIES = {
        "food",
        "dining",
        "restaurant",
        "cafe",
        "bar",
        "bakery",
        "fast_food",
        "pub",
        "meyhane",
        "tapas",
        "bistro",
        "eatery",
        "bbq",
        "ice_cream",
        "breakfast",
    }

    def normalize(self, poi: DiscoveredPOI, canonical: CanonicalPlace) -> NormalizedPOI:
        """
        Convert a raw DiscoveredPOI to a NormalizedPOI.
        Derives sub_category based on the primary category.
        """
        cat = poi.category.lower() if poi.category else "venue"
        is_dining = cat in self.DINING_CATEGORIES or any(
            d in cat for d in ("restaurant", "cafe", "food", "dining", "bakery", "bar", "pub", "meyhane")
        )
        sub_cat = "dining" if is_dining else "activity"
        
        # Determine province (state) from canonical if POI lacks it, since POI is discovered relative to it.
        # But prefer OSM's explicit tags if they existed (in future).
        province = poi.province or canonical.administrative_area
        city = poi.city or canonical.name
        
        return NormalizedPOI(
            poi_id=poi.id or "unknown",
            name=poi.name,
            category=cat,
            sub_category=sub_cat,
            latitude=poi.latitude,
            longitude=poi.longitude,
            province=province,
            city=city,
            district=poi.district,
            formatted_address=poi.address,
            canonical_place_id=canonical.name,
            business_status=poi.business_status
        )

    # Distant districts that must not be mixed into the central metropolitan itinerary
    DISTANT_DISTRICTS_BY_CITY = {
        "antalya": {
            "kas", "kash", "kalkan", "kemer", "alanya", "manavgat", "side", 
            "demre", "kale", "finike", "kumluca", "gazipasa", "akseki", 
            "ibradi", "gundogmus", "korkuteli", "elmali", "serik"
        },
        "istanbul": {
            "sile", "sivriada", "adalar", "catalca", "silivri"
        },
        "izmir": {
            "cesme", "alacati", "bergama", "dikili", "kinik", "odemis", "tire", "kiraz", "beydag"
        }
    }

    def is_valid_for_destination(
        self, 
        poi: NormalizedPOI, 
        canonical: CanonicalPlace, 
        bbox: BoundingBox | None = None
    ) -> bool:
        """
        Verify if a POI truly belongs to the requested canonical destination.
        Applies distance cap from canonical center, district filtering,
        bounding box verification, and province-level matching.
        """
        # 1. Strict distance cap from canonical city center (e.g. max 35km for Antalya)
        if canonical.latitude is not None and canonical.longitude is not None:
            dist = _haversine_km(canonical.latitude, canonical.longitude, poi.latitude, poi.longitude)
            if dist > 35.0:
                return False

        # 2. Distant district check (prevent Kemer, Kaş, Alanya from leaking into Antalya center)
        canonical_name_norm = canonical.name.lower().replace("ili", "").replace("province", "").strip()
        tr_map = str.maketrans("çğıöşü", "cgiosu")
        canonical_key = canonical_name_norm.translate(tr_map).split(",")[0].strip()

        if poi.district and canonical_key in self.DISTANT_DISTRICTS_BY_CITY:
            poi_dist_norm = poi.district.lower().translate(tr_map).strip()
            if poi_dist_norm in self.DISTANT_DISTRICTS_BY_CITY[canonical_key]:
                return False

        # 3. Bounding Box check (if available)
        if bbox:
            if not bbox.contains(poi.latitude, poi.longitude):
                return False

        # 4. Administrative Area (Province/State) string match
        # E.g. Prevent POIs from "Hatay" (Antakya) leaking into "Antalya"
        if poi.province and canonical.administrative_area:
            if not self._names_match(poi.province, canonical.administrative_area):
                return False
                
        return True

    def _names_match(self, name1: str, name2: str) -> bool:
        """Fuzzy match for Turkish administrative names."""
        def normalize_str(s: str) -> str:
            s = s.lower().replace(" ili", "").replace(" province", "").strip()
            # Basic TR character normalization for comparison
            tr_map = str.maketrans("çğıöşü", "cgiosu")
            return s.translate(tr_map)
            
        n1 = normalize_str(name1)
        n2 = normalize_str(name2)
        
        return n1 == n2 or n1 in n2 or n2 in n1
