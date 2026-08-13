"""
Infrastructure: SQLite implementation for the Destination Registry.
"""

import aiosqlite

from backend.application.ports.registry_repo_port import IDestinationRegistryRepository
from backend.domain.models.destination_registry import DestinationContext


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


class SQLiteRegistryRepository(IDestinationRegistryRepository):
    def __init__(self, db_path: str):
        self._db_path = db_path
        self._initialized = False

    async def _ensure_schema(self, db: aiosqlite.Connection) -> None:
        if not self._initialized:
            await db.executescript(_CREATE_TABLE)
            await db.commit()
            self._initialized = True

    async def get_destination(self, name: str) -> DestinationContext | None:
        async with aiosqlite.connect(self._db_path) as db:
            await self._ensure_schema(db)
            db.row_factory = aiosqlite.Row
            # Try exact match (case-insensitive due to COLLATE NOCASE)
            async with db.execute(
                "SELECT * FROM registry WHERE name = ? COLLATE NOCASE LIMIT 1",
                (name,)
            ) as cursor:
                row = await cursor.fetchone()
                
            if not row:
                # Try LIKE match
                async with db.execute(
                    "SELECT * FROM registry WHERE name LIKE ? COLLATE NOCASE LIMIT 1",
                    (f"{name}%",)
                ) as cursor:
                    row = await cursor.fetchone()
                    
            if not row:
                return None
                
            return DestinationContext(
                name=row["name"],
                country=row["country"],
                region=row["region"],
                lat=row["lat"],
                lon=row["lon"],
                population=row["population"],
                timezone=row["timezone"],
            )

    async def search_destinations(self, query: str, limit: int = 10) -> list[DestinationContext]:
        async with aiosqlite.connect(self._db_path) as db:
            await self._ensure_schema(db)
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM registry WHERE name LIKE ? COLLATE NOCASE ORDER BY population DESC LIMIT ?",
                (f"{query}%", limit)
            ) as cursor:
                rows = await cursor.fetchall()
                
            return [
                DestinationContext(
                    name=row["name"],
                    country=row["country"],
                    region=row["region"],
                    lat=row["lat"],
                    lon=row["lon"],
                    population=row["population"],
                    timezone=row["timezone"],
                )
                for row in rows
            ]
