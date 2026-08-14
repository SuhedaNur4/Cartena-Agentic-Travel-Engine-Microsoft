import asyncio
import json
import os
import aiosqlite
from pathlib import Path

# Paths
BASE_DIR = Path(r"c:\Users\suhed\Desktop\cartena-source (2)")
DB_PATH = BASE_DIR / "backend" / "data" / "registry.db"
GEO_PATH = BASE_DIR / "backend" / "data" / "world_geography.json"

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS registry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    country TEXT NOT NULL,
    region TEXT,
    lat REAL,
    lon REAL,
    population INTEGER,
    timezone TEXT
);
CREATE INDEX IF NOT EXISTS idx_registry_name ON registry(name COLLATE NOCASE);
"""

# Hardcoded test cities for the PoC (with coordinates)
POC_CITIES = [
    ("Kayseri", "Turkey", "Central Anatolia", 38.7205, 35.4826, 1400000, "Europe/Istanbul"),
    ("Izmir", "Turkey", "Aegean", 38.4237, 27.1428, 4300000, "Europe/Istanbul"),
    ("Ankara", "Turkey", "Central Anatolia", 39.9334, 32.8597, 5600000, "Europe/Istanbul"),
    ("Tokyo", "Japan", "Kanto", 35.6762, 139.6503, 14000000, "Asia/Tokyo"),
    ("Paris", "France", "Île-de-France", 48.8566, 2.3522, 2100000, "Europe/Paris"),
    ("Reykjavik", "Iceland", "Capital Region", 64.1466, -21.9426, 130000, "Atlantic/Reykjavik"),
    ("Cape Town", "South Africa", "Western Cape", -33.9249, 18.4241, 4600000, "Africa/Johannesburg"),
    ("Istanbul", "Turkey", "Marmara", 41.0082, 28.9784, 15000000, "Europe/Istanbul"),
    ("Kyoto", "Japan", "Kansai", 35.0116, 135.7681, 1400000, "Asia/Tokyo"),
]

async def seed():
    print(f"Seeding registry to {DB_PATH}...")
    
    # Ensure dir exists
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("DROP TABLE IF EXISTS registry;")
        await db.executescript(_CREATE_TABLE)
        
        # Insert PoC cities first
        for city in POC_CITIES:
            await db.execute(
                "INSERT INTO registry (name, country, region, lat, lon, population, timezone) VALUES (?, ?, ?, ?, ?, ?, ?)",
                city
            )
            
        # Parse world_geography.json to add more cities (without coordinates, just to show scale)
        if GEO_PATH.exists():
            with open(GEO_PATH, "r", encoding="utf-8") as f:
                geo_data = json.load(f)
            
            count = 0
            for country in geo_data.get("countries", []):
                country_name = country.get("name")
                for city_name in country.get("cities", []):
                    # Skip if already in POC
                    if city_name in [c[0] for c in POC_CITIES]:
                        continue
                        
                    await db.execute(
                        "INSERT INTO registry (name, country) VALUES (?, ?)",
                        (city_name, country_name)
                    )
                    count += 1
            print(f"Inserted {len(POC_CITIES)} PoC cities and {count} other cities from geography data.")
            
        await db.commit()
        
    print("Registry seed completed successfully.")

if __name__ == "__main__":
    asyncio.run(seed())
