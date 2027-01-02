import pytest

from backend.api.v1.routers.itineraries import _sanitize_description, _tidy_meal_text


@pytest.mark.parametrize("text, shown", [
    ("Coffee & pastries ($~10/person)", "Coffee & pastries (~$10/person)"),
    ("Pasta (~~$10)", "Pasta (~$10)"),
    ("Kebab ($~15-$20)", "Kebab (~$15-$20)"),
    ("Pasta ~$10 per person)", "Pasta ~$10 per person"),
    ("Cafe — Ouen-sur-Seine) - Croissant (~$5/person)", "Cafe — Ouen-sur-Seine - Croissant (~$5/person)"),
    ("Grill (Old Town) — Steak (~20€)", "Grill (Old Town) — Steak (~20€)"),
    ("", ""),
])
def test_meal_prices_are_written_one_way(text, shown):
    assert _tidy_meal_text(text) == shown


@pytest.mark.parametrize("text, shown", [
    ("Pantheon (€5 for museum access)", "Pantheon (for museum access)"),
    ("Dinner at a nearby restaurant ($~25/person)", "Dinner at a nearby restaurant"),
    ("Costs $10-15/person", ""),
    ("Lunch $10-15 for two", "Lunch for two"),
    ("Entry $10 - $15 each", "each"),
])
def test_removed_activity_price_leaves_nothing_behind(text, shown):
    assert _sanitize_description(text) == shown


@pytest.mark.parametrize("text, shown", [
    ("Louvre ($17 - 2h)", "Louvre (2h)"),
    ("Louvre ($17-2h)", "Louvre (2h)"),
    ("Tour ~$20 - 3 temples", "Tour - 3 temples"),
    ("Ticket 5€ – 90 min walk", "90 min walk"),
])
def test_number_after_a_price_is_not_taken_for_a_price_range(text, shown):
    assert _sanitize_description(text) == shown


@pytest.mark.parametrize("text, shown", [
    ("Visit the palace; entrance fee is around $20. Explore its rooms.", "Visit the palace. Explore its rooms."),
    ("Tour the pavilion. Entrance fee is approximately $4.", "Tour the pavilion."),
    ("09:00 - 12:00 — Colosseum — See the arena, which costs around €18.", "09:00 - 12:00 — Colosseum — See the arena."),
    ("Dinner by the river (~$20 for", "Dinner by the river."),
    ("Hill walk (an hour away; entrance fee around $8 for a tour", "Hill walk."),
    ("09:00 — Market (~2h, ~$5)\n11:00 — Old Bridge, €3", "09:00 — Market (~2h)\n11:00 — Old Bridge"),
])
def test_a_sentence_does_not_hang_without_its_price(text, shown):
    assert _sanitize_description(text) == shown
