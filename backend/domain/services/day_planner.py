"""
Domain service: puts a day's verified places in order.

The program decides where the trip goes, in which order and when. The language model is
only asked for one sentence about each place, so it cannot invent, repeat or scatter them.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Iterable, Sequence

from backend.domain.models.itinerary import ActivityBlock, Day, MealSuggestion
from backend.domain.models.trip_request import BudgetLevel
from backend.domain.services.evening_rules import suits_evening
from backend.domain.services.geographic_clustering import is_cafe
from backend.domain.services.poi_normalizer import NormalizedPOI
from backend.domain.services.travel import street_km, travel_minutes

SLOTS = ("morning", "afternoon", "evening")
MEALS = ("breakfast", "lunch", "dinner")
_ORDER_OF_DAY = ("breakfast", "morning", "lunch", "afternoon", "evening", "dinner")
MAX_PLACES_PER_SLOT = 3
MAX_PLACES_PER_DAY = 7  # two in the morning, three in the afternoon, two in the evening

# Names of the places of each slot and the restaurant of each meal
DayPlan = dict[str, list[str]]

# Starts the text of a slot for which no place is left
FREE_TIME = "Free time around"

# When a slot starts and ends, in minutes after midnight
_HOURS = {
    "morning": (9 * 60, 12 * 60 + 30),
    "afternoon": (13 * 60 + 45, 17 * 60 + 30),
    "evening": (18 * 60, 20 * 60),
}
# The longest visit in minutes. Places of a full slot share its time in the same proportion.
_VISIT_MINUTES = {"museum": 150, "castle": 150, "gallery": 120, "beach": 150, "historic": 90, "park": 90, "nature": 90}
_DEFAULT_VISIT_MINUTES = 75


# ── Choosing the order ────────────────────────────────────────────────────────


def _km(a: NormalizedPOI, b: NormalizedPOI) -> float:
    return street_km(a.latitude, a.longitude, b.latitude, b.longitude)


def _slot_sizes(places: int, for_evening: int) -> tuple[int, int, int]:
    """How many places the morning, afternoon and evening get."""
    if places == 1:
        return 1, 0, 0
    if places == 2:
        return 1, 1, 0
    evening = min(for_evening, places // 3, MAX_PLACES_PER_SLOT)
    morning = min((places - evening) // 2, MAX_PLACES_PER_SLOT)
    return morning, min(places - evening - morning, MAX_PLACES_PER_SLOT), evening


def _shortest_order(
    places: Sequence[NormalizedPOI], morning: int, evening: int, cafes: Sequence[NormalizedPOI],
    lunch: NormalizedPOI | None, dinner: NormalizedPOI | None,
) -> list[NormalizedPOI]:
    """
    The shortest way through all places, whose last `evening` ones are open in the evening.
    It starts at one of the cafes, has lunch after `morning` places and ends at dinner.
    """
    count = len(places)
    km = [[_km(a, b) for b in places] for a in places]
    over_lunch = [[_km(a, lunch) + _km(lunch, b) for b in places] for a in places] if lunch else km
    to_dinner = [_km(p, dinner) if dinner else 0.0 for p in places]
    late = [suits_evening(p.name, p.category) for p in places]

    def allowed(place: int, position: int) -> bool:
        return position < count - evening or late[place]

    # Shortest way through a set of places that ends at one of them
    ways = {
        (1 << i, i): (min((_km(cafe, places[i]) for cafe in cafes), default=0.0), (i,))
        for i in range(count) if allowed(i, 0)
    }
    for position in range(1, count):
        step = over_lunch if position == morning else km
        longer: dict[tuple[int, int], tuple[float, tuple[int, ...]]] = {}
        for (seen, last), (length, way) in ways.items():
            for i in range(count):
                if seen >> i & 1 or not allowed(i, position):
                    continue
                candidate = (length + step[last][i], (*way, i))
                key = (seen | 1 << i, i)
                if key not in longer or candidate < longer[key]:
                    longer[key] = candidate
        ways = longer
    best = min((length + to_dinner[last], way) for (_, last), (length, way) in ways.items())
    return [places[i] for i in best[1]]


def _pick_meals(route: dict[str, list[NormalizedPOI]], restaurants: Iterable[NormalizedPOI]) -> DayPlan:
    """A cafe near the first place, lunch between morning and afternoon, dinner near the last place."""
    stops = [p for slot in SLOTS for p in route[slot]]
    before_lunch = (route["morning"] or stops)[-1:]
    after_lunch = (route["afternoon"] or stops)[:1]
    near = {"breakfast": stops[:1], "lunch": before_lunch + after_lunch, "dinner": stops[-1:]}

    free = list(restaurants)
    meals: DayPlan = {meal: [] for meal in MEALS}

    def way(meal: str, poi: NormalizedPOI) -> float:
        return sum(_km(poi, stop) for stop in near[meal])

    cafes = [p for p in free if is_cafe(p)]
    if cafes:
        breakfast = min(cafes, key=lambda p: way("breakfast", p))
        meals["breakfast"] = [breakfast.name]
        free.remove(breakfast)
    # A real restaurant for lunch and dinner before a second cafe
    free = sorted(free, key=is_cafe)
    wanted = ["lunch", "dinner"]  # few restaurants serve breakfast
    enough = [p for p in free if not is_cafe(p)]
    pool = enough if len(enough) >= len(wanted) else free[:len(wanted)]
    wanted = wanted[:len(pool)]
    if wanted:
        best = min(
            itertools.permutations(pool, len(wanted)),
            key=lambda chosen: sum(map(way, wanted, chosen)),
        )
        for meal, poi in zip(wanted, best):
            meals[meal] = [poi.name]
    return meals


def plan_day(activities: Sequence[NormalizedPOI], restaurants: Iterable[NormalizedPOI]) -> DayPlan:
    """Spreads a day's places over morning, afternoon and evening along the shortest way."""
    places, restaurants = list(activities)[:MAX_PLACES_PER_DAY], list(restaurants)
    sizes = _slot_sizes(len(places), sum(suits_evening(p.name, p.category) for p in places))
    morning, afternoon, evening = sizes
    cafes = [p for p in restaurants if is_cafe(p)]
    kitchens = [p for p in restaurants if not is_cafe(p)]
    named = {p.name: p for p in [*restaurants, *places]}

    def plan(lunch: NormalizedPOI | None, dinner: NormalizedPOI | None) -> DayPlan:
        ordered = _shortest_order(places[:sum(sizes)], morning, evening, cafes, lunch, dinner)
        route = {
            "morning": ordered[:morning],
            "afternoon": ordered[morning:morning + afternoon],
            "evening": ordered[morning + afternoon:],
        }
        return {**{slot: [p.name for p in route[slot]] for slot in SLOTS}, **_pick_meals(route, restaurants)}

    def length(day: DayPlan) -> float:
        stops = [named[n] for part in _ORDER_OF_DAY for n in day[part]]
        return sum(_km(a, b) for a, b in itertools.pairwise(stops))

    # Which restaurant is best for lunch depends on the way, and the other way round
    meals = list(itertools.permutations(kitchens, 2)) or [(k, None) for k in kitchens] or [(None, None)]
    return min((plan(*pair) for pair in meals), key=length)


# ── Reading what the model wrote ──────────────────────────────────────────────

# What the model cannot know: figures, prices, lines and tickets
_CLAIM = re.compile(
    r"\d|[$€£¥₺₹%]|\b(?:usd|eur|euros?|dollars?|free entry|free admission|tickets?|passes|metro|subway|tram|bus|"
    r"lines?|cards?|price[ds]?|costs?|fees?|"
    # ... and where things are, which a small model mostly gets wrong
    r"located|situated|near|nearby|next to|between|world war)\b",
    re.IGNORECASE,
)
_OTHER_PART_OF_DAY = re.compile(r"\b(?:breakfast|lunch|dinner)\b", re.IGNORECASE)
_BRACKETS = re.compile(r"\([^()]*\)|\[[^\[\]]*\]")
# "Commerce Square is ...": the sentence has a subject of its own, which is another place
_OTHER_SUBJECT = re.compile(r"(?:[A-ZÀ-ÞİŞĞ][\w'’-]+\s+){2,}(?:is|are|was|has|offers|features)\b")
_MIN_WORDS, _MAX_WORDS = 4, 25


def _clean(text: str) -> str:
    text = _BRACKETS.sub("", text)
    text = re.sub(r"[*_`#\"“”]", "", text)
    return re.sub(r"\s+([.,;:!?])", r"\1", re.sub(r"\s+", " ", text)).strip(" \t-–—:;,•")


_CAPITALISED = re.compile(r"(?<=[\s(/-])[A-ZÀ-ÞİŞĞ][\w]*")


def _names_unknown(sentence: str, facts: str) -> bool:
    """True when a sentence names a person, style or place that the given facts do not mention."""
    return any(word.lower() not in facts for word in _CAPITALISED.findall(sentence) if len(word) > 1)


def clean_sentence(text: str, other_names: Iterable[str] = (), facts: str | None = None) -> str:
    """
    The first usable sentence of a text, or "". Sentences with prices, figures, transport or
    directions are left out, as are cut-off ones and ones about another place. With `facts`,
    sentences with names that do not occur there are left out too: they are often made up.
    """
    for sentence in re.split(r"(?<=[.!?])\s+", _clean(text)):
        if _OTHER_SUBJECT.match(sentence):
            continue
        sentence = re.sub(r"^is\s+", "", sentence, flags=re.IGNORECASE)
        words = sentence.split()
        if not _MIN_WORDS <= len(words) <= _MAX_WORDS or "[" in sentence or "]" in sentence:
            continue
        if sentence.count("(") != sentence.count(")"):
            continue
        if facts is not None and _names_unknown(sentence, facts):
            continue
        if _CLAIM.search(sentence) or any(n.lower() in sentence.lower() for n in other_names):
            continue
        if re.search(r"\b(?:and|or|the|a|an|of|to|for|with|at|in|on)[.!?]?$", sentence, re.IGNORECASE):
            continue
        sentence = sentence[0].upper() + sentence[1:]
        return sentence if sentence[-1] in ".!?" else f"{sentence}."
    return ""


def _written_about(name: str, answer: str) -> list[str]:
    """
    What the model wrote behind a place's name, one entry for each line that starts with it:
    "Old Bridge — A stone bridge." or "Old Bridge crosses the river."
    """
    start = re.compile(
        rf"^\W*(?:(?:breakfast|lunch|dinner)\W+)?{re.escape(name)}\W*?(?:\([^()\n]*\))?"
        r"(?:\s*[—–:\-]+\s*|\s+)(\w.*)",
        re.IGNORECASE,
    )
    return [m.group(1) for line in answer.splitlines() if (m := start.search(line))]


_ABOUT = {
    "museum": ("Look at the main collection first and leave the rest for another visit.",
               "Take your time in the main rooms of the collection."),
    "gallery": ("See the current exhibition and the main rooms.",),
    "castle": ("Walk through the main rooms and the courtyards.", "See the state rooms and the grounds."),
    "historic": ("One of the landmarks of the city; take your time for the details.",
                 "Take in the place and its surroundings."),
    "monument": ("Stop for a look and a photo.", "See the monument up close and walk around it."),
    "temple": ("Walk through the grounds and look at the main hall.",),
    "shrine": ("Walk through the grounds and look at the main hall.",),
    "park": ("Stroll along the paths and take a break on a bench.", "A green break between the sights."),
    "nature": ("Walk at an easy pace and enjoy the scenery.",),
    "beach": ("Time by the water for a swim or a walk along the shore.", "Relax by the sea."),
    "viewpoint": ("Enjoy the view over the city.", "Stop for the view and some photos."),
    "shopping": ("Browse the shops and stalls.",),
    "market": ("Look around the stalls and try something small.",),
}
_ABOUT_OTHERS = ("Look around and take in the atmosphere.", "Walk around the area at your own pace.",
                 "Stop here for a look around and some photos.")


def _stock_sentence(poi: NormalizedPOI) -> str:
    """A plain sentence that is true for every place of the kind."""
    options = _ABOUT.get(poi.category, _ABOUT_OTHERS)
    return options[sum(map(ord, poi.name)) % len(options)]


# ── Building the day ──────────────────────────────────────────────────────────


def _clock(minutes: float) -> str:
    return f"{int(minutes) // 60:02d}:{int(minutes) % 60:02d}"


def _five_minutes(minutes: float) -> int:
    return round(minutes / 5) * 5


def _times(slot: str, places: Sequence[NormalizedPOI]) -> list[str]:
    """Splits the slot among its places, with time left to get from one to the next."""
    start, end = _HOURS[slot]
    ways = [travel_minutes(_km(a, b)) for a, b in zip(places, places[1:])]
    visits = [_VISIT_MINUTES.get(p.category, _DEFAULT_VISIT_MINUTES) for p in places]
    # Even with a long way between them, the visits get half of the slot
    share = min(1, max(end - start - sum(ways), (end - start) / 2) / sum(visits))
    times = []
    for visit, way in zip(visits, [*ways, 0]):
        leave = start + visit * share
        times.append(f"{_clock(_five_minutes(start))} - {_clock(_five_minutes(leave))}")
        start = leave + way
    return times


def _build_slot(
    slot: str, places: Sequence[NormalizedPOI], answer: str, all_names: set[str], facts: str
) -> ActivityBlock:
    blocks = []
    for poi, time in zip(places, _times(slot, places)):
        others = all_names - {poi.name}
        written = (
            clean_sentence(text, others, f"{poi.name} {facts}".lower())
            for text in _written_about(poi.name, answer)
            if answer.count(text) == 1  # the same words for two places describe neither
        )
        sentence = next(
            (s for s in written if s and not _OTHER_PART_OF_DAY.search(s)), ""
        ) or _stock_sentence(poi)
        blocks.append(ActivityBlock(
            description=f"{time} — {poi.name} — {sentence}",
            location=poi.name,
            is_verified=True,
            lat=poi.latitude,
            lon=poi.longitude,
        ))
    first, *more = blocks
    first.more_stops = more
    return first


def _free_time(slot: str, near: str) -> ActivityBlock:
    start, end = _HOURS[slot]
    return ActivityBlock(f"{_clock(start)} - {_clock(end)} — {FREE_TIME} {near}")


_SERVES = re.compile(
    r"^(?:is )?(?:offers?|serves?|serving|features?|provides?|(?:renowned|famous|known) for|"
    r"(?:delights|treats|welcomes) \w+ (?:with|through|to))\s+(?:its |their )?",
    re.IGNORECASE,
)


def _dish(restaurant: str, answer: str) -> str:
    """The food the model names for a restaurant, without prices."""
    for text in _written_about(restaurant, answer):
        dish = re.split(r"\s+[—–]\s+|[.;]\s", _clean(re.split(r"[~$€£¥₺]", text)[0]))[0].strip(" ,.-–—(")
        dish = _SERVES.sub("", dish)
        if re.match(r"(?:is|are|was|has)\b", dish, re.IGNORECASE):  # about the restaurant, not the food
            continue
        if dish and not re.search(r"\d|[\[\]]", dish) and len(dish.split()) <= 12:
            return dish[0].upper() + dish[1:]
    return ""


def compose_day(
    day_number: int,
    city: str,
    plan: DayPlan,
    places: Iterable[NormalizedPOI],
    answer: str,
    budget: BudgetLevel,
    tips: Iterable[str] = (),
    facts: Iterable[str] = (),
) -> Day:
    """
    The finished day: the planned places, with the model's sentences where they are usable.
    `facts` are the texts about the city that the model was given.
    """
    known = {p.name: p for p in places}
    route = {slot: [known[n] for n in plan[slot] if n in known] for slot in SLOTS}
    stops = [p.name for slot in SLOTS for p in route[slot]]
    names, known_facts = set(known), " ".join([city, *facts])

    slots = {
        slot: _build_slot(slot, route[slot], answer, names, known_facts) if route[slot] else _free_time(slot, stops[-1])
        for slot in SLOTS
    }
    meals = MealSuggestion()
    for meal in MEALS:
        restaurant = next((known[n] for n in plan[meal] if n in known), None)
        if not restaurant:
            kind = "Local cafe" if meal == "breakfast" else "Local restaurant"
            setattr(meals, meal, f"{kind} in {city}" if city else kind)
            continue
        dish = _dish(restaurant.name, answer)
        setattr(meals, meal, f"{restaurant.name} — {dish}" if dish else restaurant.name)
        setattr(meals, f"{meal}_venue", restaurant.name)
        setattr(meals, f"{meal}_lat", restaurant.latitude)
        setattr(meals, f"{meal}_lon", restaurant.longitude)

    first_places = [route[slot][0].name for slot in ("morning", "afternoon") if route[slot]]
    return Day(
        day_number=day_number,
        title=" & ".join(first_places),
        city=city,
        **slots,
        meals=meals,
        budget_estimate=budget,
        tips=[tip for tip in map(clean_sentence, tips) if tip],
    )
