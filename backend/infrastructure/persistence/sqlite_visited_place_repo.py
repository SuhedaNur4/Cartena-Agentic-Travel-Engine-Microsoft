"""
Infrastructure: SQLiteVisitedPlaceRepository

Implements IVisitedPlaceRepository using aiosqlite for fully async SQLite access.
Shares the same database file (e.g., cartena.db) as itineraries but manages
its own table schema (visited_places).
"""

import logging
from datetime import datetime
from typing import Any

import aiosqlite

from backend.application.ports.visited_place_repo_port import IVisitedPlaceRepository
from backend.domain.models.visited_place import VisitedPlace

logger = logging.getLogger(__name__)

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS visited_places (
    id          TEXT PRIMARY KEY,
    country     TEXT NOT NULL,
    city        TEXT,
    latitude    REAL NOT NULL,
    longitude   REAL NOT NULL,
    visited_at  TEXT,
    created_at  TEXT NOT NULL
)
"""

# Like itineraries, future migrations can be added here
_MIGRATIONS: list[tuple[str, str]] = []


class SQLiteVisitedPlaceRepository(IVisitedPlaceRepository):
    """
    SQLite implementation for Travel Memory persistence.
    """

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._initialized = False

    async def _ensure_schema(self, db: aiosqlite.Connection) -> None:
        if not self._initialized:
            await db.execute(_CREATE_TABLE)
            await db.commit()
            
            # Forward migration approach (same as itineraries)
            async with db.execute("PRAGMA table_info(visited_places)") as cur:
                existing = {row[1] async for row in cur}
                
            for col_name, alter_sql in _MIGRATIONS:
                if col_name not in existing:
                    await db.execute(alter_sql)
                    logger.info("DB migration: added column '%s' to visited_places", col_name)
                    
            await db.commit()
            self._initialized = True

    async def save(self, place: VisitedPlace) -> None:
        async with aiosqlite.connect(self._db_path) as db:
            await self._ensure_schema(db)
            
            visited_str = place.visited_at.isoformat() if place.visited_at else None
            now_str = datetime.utcnow().isoformat()
            
            # Upsert
            query = """
            INSERT INTO visited_places (id, country, city, latitude, longitude, visited_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                country=excluded.country,
                city=excluded.city,
                latitude=excluded.latitude,
                longitude=excluded.longitude,
                visited_at=excluded.visited_at
            """
            
            await db.execute(
                query,
                (
                    place.id,
                    place.country,
                    place.city,
                    place.latitude,
                    place.longitude,
                    visited_str,
                    now_str,
                ),
            )
            await db.commit()

    async def get_all(self) -> list[VisitedPlace]:
        async with aiosqlite.connect(self._db_path) as db:
            await self._ensure_schema(db)
            
            query = "SELECT id, country, city, latitude, longitude, visited_at FROM visited_places ORDER BY created_at DESC"
            
            places = []
            async with db.execute(query) as cur:
                async for row in cur:
                    visited_at = datetime.fromisoformat(row[5]) if row[5] else None
                    place = VisitedPlace(
                        id=row[0],
                        country=row[1],
                        city=row[2],
                        latitude=row[3],
                        longitude=row[4],
                        visited_at=visited_at
                    )
                    places.append(place)
            return places

    async def get_by_id(self, place_id: str) -> VisitedPlace | None:
        async with aiosqlite.connect(self._db_path) as db:
            await self._ensure_schema(db)
            
            query = "SELECT id, country, city, latitude, longitude, visited_at FROM visited_places WHERE id = ?"
            async with db.execute(query, (place_id,)) as cur:
                row = await cur.fetchone()
                if not row:
                    return None
                    
                visited_at = datetime.fromisoformat(row[5]) if row[5] else None
                return VisitedPlace(
                    id=row[0],
                    country=row[1],
                    city=row[2],
                    latitude=row[3],
                    longitude=row[4],
                    visited_at=visited_at
                )

    async def delete(self, place_id: str) -> bool:
        async with aiosqlite.connect(self._db_path) as db:
            await self._ensure_schema(db)
            
            query = "DELETE FROM visited_places WHERE id = ?"
            cursor = await db.execute(query, (place_id,))
            await db.commit()
            
            return cursor.rowcount > 0
