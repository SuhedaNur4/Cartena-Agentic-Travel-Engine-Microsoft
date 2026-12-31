"""
Domain service: şehir adı normalizasyonu.

Saf fonksiyon — I/O yok, bağımlılık yok (stdlib).

Neden var: ChromaDB metadata filtresi birebir string eşitliği yapar.
KB'de şehirler Title Case ("Tokyo"), kullanıcı ise ne yazarsa yazar.
Normalize edilmeden 'tokyo' hiçbir chunk bulamaz ve RAG sessizce kapanır.
"""

from __future__ import annotations

import unicodedata

# Türkçe nokta tuzağı: 'İ'.lower() 'i' + U+0307 (birleşen nokta) üretir,
# bu da 'i' ile eşleşmez. Noktalı/noktasız i harflerini casefold'dan ÖNCE
# sade 'i'ye indiriyoruz.
_I_VARIANTS = str.maketrans({"İ": "i", "I": "i", "ı": "i"})


# Other spellings of cities in the catalogue, by their folded form
_OTHER_SPELLINGS = {
    "munih": "munich",
    "munchen": "munich",
    "roma": "rome",
    "barselona": "barcelona",
    "edinburg": "edinburgh",
    "sidney": "sydney",
}


def city_key(name: str) -> str:
    """
    Key of a city in the catalogue, whichever way it is written.

    >>> city_key("Münih, Almanya")
    'munich'
    """
    key = normalize_city(name.split(",")[0])
    return _OTHER_SPELLINGS.get(key, key)


def spellings(key: str) -> list[str]:
    """The folded names a text may use for the city with this key."""
    return [key, *(other for other, city in _OTHER_SPELLINGS.items() if city == key)]


def normalize_city(raw: str) -> str:
    """
    Şehir adını karşılaştırılabilir bir anahtara indirger.

    Hem ingestion (metadata yazarken) hem sorgu (filtre kurarken)
    aynı fonksiyondan geçmelidir.

    >>> normalize_city("Tokyo")
    'tokyo'
    >>> normalize_city("İstanbul")
    'istanbul'
    >>> normalize_city("  NEW   YORK ")
    'new york'
    """
    return " ".join(fold_text(raw).split())


def fold_text(text: str) -> str:
    """Text without case and accents, for comparing names."""
    s = text.translate(_I_VARIANTS).casefold()
    s = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in s if not unicodedata.combining(ch))
