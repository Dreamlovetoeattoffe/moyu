"""SQLite-backed, per-account catch history with idempotent message handling."""

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .game import (
    MAX_PAGE,
    PAGE_SIZE,
    RARITIES,
    Draw,
    draw_catch,
    format_size,
    species_tier_rank,
)


@dataclass(frozen=True)
class Cast:
    id: int
    draw: Draw
    caught_at: str
    duplicate: bool = False

    def as_card(self, tz) -> dict:
        species, rarity = self.draw.species, self.draw.rarity
        if species is None or rarity is None:
            raise ValueError("An empty cast cannot be shown as a collectible")
        return {
            "id": self.id,
            "name": species.name,
            "rarity": rarity.name,
            "stars": rarity.stars,
            "size_text": format_size(species, self.draw.size_mm),
            "caught_at": datetime.fromisoformat(self.caught_at)
            .astimezone(tz)
            .strftime("%Y-%m-%d %H:%M"),
        }


@dataclass(frozen=True)
class Inventory:
    records: tuple[Cast, ...]
    page: int
    total_pages: int
    total: int
    species_count: int
    rarity_counts: dict[str, int]


class FishingStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    @contextmanager
    def _connection(self):
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute(
                """CREATE TABLE IF NOT EXISTS catches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    platform TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    event_key TEXT NOT NULL,
                    caught_at TEXT NOT NULL,
                    species_key TEXT,
                    size_mm INTEGER CHECK(size_mm IS NULL OR size_mm > 0),
                    rarity_stars INTEGER CHECK(rarity_stars BETWEEN 1 AND 5),
                    UNIQUE(platform, user_id, event_key),
                    CHECK(
                        (species_key IS NULL AND size_mm IS NULL
                            AND rarity_stars IS NULL)
                        OR (species_key IS NOT NULL AND rarity_stars IS NOT NULL)
                    )
                )"""
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_catches_inventory "
                "ON catches(platform, user_id, id DESC) WHERE species_key IS NOT NULL"
            )
            connection.execute(
                """CREATE TABLE IF NOT EXISTS players (
                    platform TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    nickname TEXT NOT NULL DEFAULT '',
                    qq_nickname TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(platform, user_id)
                )"""
            )
            connection.execute(
                """CREATE TABLE IF NOT EXISTS player_groups (
                    platform TEXT NOT NULL,
                    group_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    card TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(platform, group_id, user_id)
                )"""
            )
            self._ensure_player_columns(connection)
            self._migrate_legacy_casts(connection)

    @staticmethod
    def _ensure_player_columns(connection) -> None:
        """Add the QQ-nickname column to databases created before it existed."""
        columns = {row[1] for row in connection.execute("PRAGMA table_info(players)")}
        if "qq_nickname" not in columns:
            connection.execute(
                "ALTER TABLE players ADD COLUMN qq_nickname TEXT NOT NULL DEFAULT ''"
            )

    @staticmethod
    def _migrate_legacy_casts(connection) -> None:
        """Copy catches from the pre-v2 roll table, then retire it."""
        legacy = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='casts'"
        ).fetchone()
        if not legacy:
            return
        connection.execute(
            """INSERT OR IGNORE INTO catches
            (platform,user_id,event_key,caught_at,species_key,size_mm,rarity_stars)
            SELECT platform,user_id,event_key,caught_at,species_key,size_mm,rarity_stars
            FROM casts"""
        )
        connection.execute("DROP TABLE casts")

    @staticmethod
    def _identity(platform: str, user_id: str) -> None:
        if not platform or not user_id:
            raise ValueError("无法识别平台或用户，暂时不能访问个人鱼库")

    @staticmethod
    def _cast(row, duplicate=False) -> Cast:
        return Cast(
            row["id"],
            Draw(row["species_key"], row["size_mm"], row["rarity_stars"]),
            row["caught_at"],
            duplicate,
        )

    def cast(
        self,
        platform: str,
        user_id: str,
        event_key: str,
        now: datetime,
        rng=None,
        nickname: str = "",
        group_id: str = "",
        card: str = "",
    ) -> Cast:
        self._identity(platform, user_id)
        if not event_key:
            raise ValueError("Event key cannot be empty")
        if now.utcoffset() is None:
            raise ValueError("Catch time must include a timezone")
        stamp = now.astimezone(timezone.utc).isoformat(timespec="seconds")
        with self._connection() as connection:
            # Serialize duplicate check and insert across concurrent message handlers.
            connection.execute("BEGIN IMMEDIATE")
            name = " ".join(str(nickname or "").split())[:40]
            connection.execute(
                """INSERT INTO players (platform,user_id,nickname,qq_nickname,updated_at)
                VALUES (?,?,?,?,?)
                ON CONFLICT(platform,user_id) DO UPDATE SET
                    nickname=CASE WHEN excluded.nickname != '' THEN excluded.nickname
                        ELSE players.nickname END,
                    qq_nickname=CASE WHEN excluded.qq_nickname != ''
                        THEN excluded.qq_nickname ELSE players.qq_nickname END,
                    updated_at=excluded.updated_at""",
                (platform, user_id, name, name, stamp),
            )
            if group_id:
                group_card = " ".join(str(card or "").split())[:40]
                connection.execute(
                    """INSERT INTO player_groups
                    (platform,group_id,user_id,card,updated_at)
                    VALUES (?,?,?,?,?)
                    ON CONFLICT(platform,group_id,user_id) DO UPDATE SET
                        card=CASE WHEN excluded.card != '' THEN excluded.card
                            ELSE player_groups.card END,
                        updated_at=excluded.updated_at""",
                    (platform, str(group_id), user_id, group_card, stamp),
                )
            row = connection.execute(
                "SELECT * FROM catches WHERE platform=? AND user_id=? AND event_key=?",
                (platform, user_id, event_key),
            ).fetchone()
            if row:
                return self._cast(row, duplicate=True)
            draw = draw_catch(rng)
            cursor = connection.execute(
                """INSERT INTO catches
                (platform,user_id,event_key,caught_at,species_key,size_mm,rarity_stars)
                VALUES (?,?,?,?,?,?,?)""",
                (
                    platform,
                    user_id,
                    event_key,
                    stamp,
                    draw.species_key,
                    draw.size_mm,
                    draw.rarity_stars,
                ),
            )
            return Cast(cursor.lastrowid, draw, stamp)

    def rainbow_board(
        self, platform: str, viewer: str, limit: int = 10, group_id: str = ""
    ) -> dict:
        """Return the 5-star leaderboard plus the viewer's own standing.

        Names prefer the group card of ``group_id``; people outside that group
        fall back to their QQ nickname.
        """
        if not platform:
            raise ValueError("无法识别平台，暂时不能查看炫彩排行榜")
        if not 1 <= limit <= 50:
            raise ValueError("排行榜人数须为 1～50")
        group = str(group_id or "")
        with self._connection() as connection:
            connection.execute("BEGIN")
            rows = connection.execute(
                """SELECT c.user_id AS user_id,
                    COALESCE(NULLIF(p.qq_nickname,''), p.nickname, '') AS qq_name,
                    COALESCE(NULLIF(g.card,''), '') AS group_card,
                    COUNT(*) AS total,
                    MAX(c.size_mm) AS biggest
                FROM catches c
                LEFT JOIN players p
                    ON p.platform=c.platform AND p.user_id=c.user_id
                LEFT JOIN player_groups g
                    ON g.platform=c.platform AND g.group_id=? AND g.user_id=c.user_id
                WHERE c.platform=? AND c.rarity_stars=5 AND c.species_key IS NOT NULL
                GROUP BY c.user_id
                ORDER BY total DESC, biggest DESC, c.user_id ASC""",
                (group, platform),
            ).fetchall()
            detail = connection.execute(
                """SELECT user_id, species_key, COUNT(*) AS amount
                FROM catches
                WHERE platform=? AND rarity_stars=5 AND species_key IS NOT NULL
                GROUP BY user_id, species_key
                ORDER BY amount DESC, species_key ASC""",
                (platform,),
            ).fetchall()
        species_by_user = {}
        for row in detail:
            species_by_user.setdefault(row["user_id"], []).append(
                (row["species_key"], row["amount"])
            )
        entries = [
            {
                "user_id": row["user_id"],
                "nickname": row["group_card"] or row["qq_name"],
                "group_card": row["group_card"],
                "qq_nickname": row["qq_name"],
                "total": row["total"],
                "species": species_by_user.get(row["user_id"], []),
            }
            for row in rows
        ]
        top = entries[:limit]
        mine = next(
            (entry for entry in entries if entry["user_id"] == str(viewer or "")), None
        )
        rank = None
        if mine is not None:
            rank = next(
                index
                for index, entry in enumerate(entries, start=1)
                if entry["user_id"] == mine["user_id"]
            )
        return {
            "top": top,
            "total_players": len(entries),
            "viewer": mine,
            "viewer_rank": rank,
            "limit": limit,
        }

    def inventory(
        self, platform: str, user_id: str, page: int = 1, page_size: int = PAGE_SIZE
    ) -> Inventory:
        self._identity(platform, user_id)
        if not 1 <= page <= MAX_PAGE:
            raise ValueError("鱼库页码超出允许范围")
        if not 4 <= page_size <= 20:
            raise ValueError("每页收藏数量须为 4～20")
        with self._connection() as connection:
            connection.execute("BEGIN")
            rows = connection.execute(
                """SELECT * FROM catches
                WHERE platform=? AND user_id=? AND species_key IS NOT NULL""",
                (platform, user_id),
            ).fetchall()
        records = [self._cast(row) for row in rows]
        # Sort by species quality, then by stars, then by size, newest last.
        records.sort(
            key=lambda cast: (
                species_tier_rank(cast.draw.species_key),
                cast.draw.rarity_stars or 0,
                cast.draw.size_mm or 0,
                cast.id,
            ),
            reverse=True,
        )
        rarity_counts = {rarity.name: 0 for rarity in RARITIES}
        for cast in records:
            rarity_counts[RARITIES[(cast.draw.rarity_stars or 1) - 1].name] += 1
        total = len(records)
        total_pages = max(1, (total + page_size - 1) // page_size)
        if page > total_pages:
            raise ValueError(
                f"你的鱼库目前共 {total_pages} 页，请发送「鱼库 {total_pages}」查看"
            )
        species_count = len({cast.draw.species_key for cast in records})
        start = (page - 1) * page_size
        return Inventory(
            tuple(records[start : start + page_size]),
            page,
            total_pages,
            total,
            species_count,
            rarity_counts,
        )
