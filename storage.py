"""SQLite-backed, per-account catch history with idempotent message handling."""

import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .game import (
    MAX_PAGE,
    PAGE_SIZE,
    QUALITIES,
    SPECIES_BY_KEY,
    Draw,
    draw_catch,
    format_size,
    format_weight,
    quality_keys,
    species_tier_rank,
    weight_for,
)

CAST_RETRIES = 4
CAST_RETRY_DELAY = 0.4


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
            "weight_text": format_weight(self.draw.weight_g),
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
                    weight_g INTEGER CHECK(weight_g IS NULL OR weight_g > 0),
                    rarity_stars INTEGER CHECK(rarity_stars BETWEEN 1 AND 8),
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
            self._ensure_catch_columns(connection)
            self._migrate_legacy_casts(connection)
            self._migrate_star_cap(connection)
            self._clamp_historical_stars(connection)
            self._backfill_weights(connection)

    @staticmethod
    def _ensure_catch_columns(connection) -> None:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(catches)")}
        if "weight_g" not in columns:
            connection.execute(
                "ALTER TABLE catches ADD COLUMN weight_g INTEGER "
                "CHECK(weight_g IS NULL OR weight_g > 0)"
            )

    @staticmethod
    def _backfill_weights(connection) -> None:
        """Estimate weights for catches recorded before the column existed."""
        rows = connection.execute(
            """SELECT id, species_key, size_mm FROM catches
            WHERE weight_g IS NULL AND species_key IS NOT NULL"""
        ).fetchall()
        for row_id, key, size_mm in rows:
            species = SPECIES_BY_KEY.get(key)
            if species is None:
                continue
            weight = weight_for(species, size_mm)
            if weight:
                connection.execute(
                    "UPDATE catches SET weight_g=? WHERE id=?", (weight, row_id)
                )

    @staticmethod
    def _clamp_historical_stars(connection) -> None:
        """Cap stars recorded under the old five-star scale at today's limits."""
        rows = connection.execute(
            """SELECT species_key, rarity_stars, COUNT(*) FROM catches
            WHERE species_key IS NOT NULL AND rarity_stars IS NOT NULL
            GROUP BY species_key, rarity_stars"""
        ).fetchall()
        for key, stars, _ in rows:
            species = SPECIES_BY_KEY.get(key)
            if species is None or stars <= species.max_stars:
                continue
            connection.execute(
                "UPDATE catches SET rarity_stars=? WHERE species_key=? AND rarity_stars=?",
                (species.max_stars, key, stars),
            )

    @staticmethod
    def _migrate_star_cap(connection) -> None:
        """Rebuild catches when the old table capped stars at five."""
        row = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='catches'"
        ).fetchone()
        if not row or "BETWEEN 1 AND 5" not in (row[0] or ""):
            return
        connection.execute("ALTER TABLE catches RENAME TO catches_v1")
        connection.execute(
            """CREATE TABLE catches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                platform TEXT NOT NULL,
                user_id TEXT NOT NULL,
                event_key TEXT NOT NULL,
                caught_at TEXT NOT NULL,
                species_key TEXT,
                size_mm INTEGER CHECK(size_mm IS NULL OR size_mm > 0),
                rarity_stars INTEGER CHECK(rarity_stars BETWEEN 1 AND 8),
                UNIQUE(platform, user_id, event_key),
                CHECK(
                    (species_key IS NULL AND size_mm IS NULL
                        AND rarity_stars IS NULL)
                    OR (species_key IS NOT NULL AND rarity_stars IS NOT NULL)
                )
            )"""
        )
        connection.execute(
            """INSERT INTO catches
            (id,platform,user_id,event_key,caught_at,species_key,size_mm,rarity_stars)
            SELECT id,platform,user_id,event_key,caught_at,species_key,size_mm,rarity_stars
            FROM catches_v1"""
        )
        connection.execute("DROP TABLE catches_v1")
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_catches_inventory "
            "ON catches(platform, user_id, id DESC) WHERE species_key IS NOT NULL"
        )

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
            Draw(
                row["species_key"],
                row["size_mm"],
                row["rarity_stars"],
                row["weight_g"] if "weight_g" in row.keys() else None,
            ),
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
        # A concurrent writer (backup, dashboard, another plugin) may hold the
        # write lock for a moment; retry a few times before surfacing an error.
        last_error = None
        for attempt in range(CAST_RETRIES):
            try:
                return self._cast_once(
                    platform, user_id, event_key, now, rng, nickname, group_id, card
                )
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
                    raise
                last_error = exc
                time.sleep(CAST_RETRY_DELAY * (attempt + 1))
        raise last_error

    def _cast_once(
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
            weight = draw.weight_g
            if weight is None and draw.species_key in SPECIES_BY_KEY:
                weight = weight_for(SPECIES_BY_KEY[draw.species_key], draw.size_mm)
            cursor = connection.execute(
                """INSERT INTO catches
                (platform,user_id,event_key,caught_at,species_key,size_mm,
                    rarity_stars,weight_g)
                VALUES (?,?,?,?,?,?,?,?)""",
                (
                    platform,
                    user_id,
                    event_key,
                    stamp,
                    draw.species_key,
                    draw.size_mm,
                    draw.rarity_stars,
                    weight,
                ),
            )
            return Cast(
                cursor.lastrowid,
                Draw(draw.species_key, draw.size_mm, draw.rarity_stars, weight),
                stamp,
            )

    def rainbow_board(
        self, platform: str, viewer: str, limit: int = 10, group_id: str = ""
    ) -> dict:
        """Return the rainbow-quality leaderboard plus the viewer's standing.

        Names prefer the group card of ``group_id``; people outside that group
        fall back to their QQ nickname.
        """
        if not platform:
            raise ValueError("无法识别平台，暂时不能查看炫彩排行榜")
        if not 1 <= limit <= 50:
            raise ValueError("排行榜人数须为 1～50")
        group = str(group_id or "")
        rainbow_keys = quality_keys("炫彩")
        if not rainbow_keys:
            raise ValueError("没有炫彩品质的鱼，排行榜不可用")
        marks = ",".join("?" * len(rainbow_keys))
        with self._connection() as connection:
            connection.execute("BEGIN")
            rows = connection.execute(
                f"""SELECT c.user_id AS user_id,
                    COALESCE(NULLIF(p.qq_nickname,''), p.nickname, '') AS qq_name,
                    COALESCE(NULLIF(g.card,''), '') AS group_card,
                    COUNT(*) AS total,
                    MAX(c.size_mm) AS biggest,
                    MAX(c.caught_at) AS reached_at
                FROM catches c
                LEFT JOIN players p
                    ON p.platform=c.platform AND p.user_id=c.user_id
                LEFT JOIN player_groups g
                    ON g.platform=c.platform AND g.group_id=? AND g.user_id=c.user_id
                WHERE c.platform=? AND c.species_key IN ({marks})
                    AND c.species_key IS NOT NULL
                GROUP BY c.user_id
                ORDER BY total DESC, reached_at ASC, c.user_id ASC""",
                (group, platform, *rainbow_keys),
            ).fetchall()
            detail = connection.execute(
                f"""SELECT user_id, species_key, COUNT(*) AS amount
                FROM catches
                WHERE platform=? AND species_key IN ({marks})
                GROUP BY user_id, species_key
                ORDER BY amount DESC, species_key ASC""",
                (platform, *rainbow_keys),
            ).fetchall()
        species_by_user = {}
        for row in detail:
            species_by_user.setdefault(row["user_id"], []).append(
                (row["species_key"], row["amount"])
            )
        entries = []
        rank = 0
        previous_total = None
        for row in rows:
            total = row["total"]
            if previous_total is None or total != previous_total:
                rank = len(entries) + 1
                previous_total = total
            entries.append(
                {
                    "user_id": row["user_id"],
                    "nickname": row["group_card"] or row["qq_name"],
                    "group_card": row["group_card"],
                    "qq_nickname": row["qq_name"],
                    "total": total,
                    "rank": rank,
                    "species": species_by_user.get(row["user_id"], []),
                }
            )
        top = entries[:limit]
        mine = next(
            (entry for entry in entries if entry["user_id"] == str(viewer or "")), None
        )
        return {
            "top": top,
            "total_players": len(entries),
            "viewer": mine,
            "viewer_rank": mine["rank"] if mine else None,
            "limit": limit,
        }

    def weight_board(
        self, platform: str, viewer: str, limit: int = 10, group_id: str = ""
    ) -> dict:
        """Rank players by their single heaviest catch."""
        if not platform:
            raise ValueError("无法识别平台，暂时不能查看体重榜")
        if not 1 <= limit <= 50:
            raise ValueError("排行榜人数须为 1～50")
        group = str(group_id or "")
        with self._connection() as connection:
            connection.execute("BEGIN")
            rows = connection.execute(
                """SELECT c.user_id AS user_id, c.species_key AS species_key,
                    c.size_mm AS size_mm, c.weight_g AS weight_g,
                    c.caught_at AS caught_at,
                    COALESCE(NULLIF(p.qq_nickname,''), p.nickname, '') AS qq_name,
                    COALESCE(NULLIF(g.card,''), '') AS group_card
                FROM catches c
                LEFT JOIN players p
                    ON p.platform=c.platform AND p.user_id=c.user_id
                LEFT JOIN player_groups g
                    ON g.platform=c.platform AND g.group_id=? AND g.user_id=c.user_id
                WHERE c.platform=? AND c.weight_g IS NOT NULL
                ORDER BY c.weight_g DESC, c.caught_at ASC""",
                (group, platform),
            ).fetchall()
        best = {}
        for row in rows:
            best.setdefault(row["user_id"], row)
        ordered = list(best.values())
        entries = []
        rank = 0
        previous_weight = None
        for row in ordered:
            weight = row["weight_g"]
            if previous_weight is None or weight != previous_weight:
                rank = len(entries) + 1
                previous_weight = weight
            entries.append(
                {
                    "user_id": row["user_id"],
                    "nickname": row["group_card"] or row["qq_name"],
                    "group_card": row["group_card"],
                    "qq_nickname": row["qq_name"],
                    "species_key": row["species_key"],
                    "size_mm": row["size_mm"],
                    "weight_g": weight,
                    "weight_text": format_weight(weight),
                    "size_text": (
                        format_size(SPECIES_BY_KEY[row["species_key"]], row["size_mm"])
                        if row["species_key"] in SPECIES_BY_KEY
                        else "收藏品 · 不计尺寸"
                    ),
                    "rank": rank,
                }
            )
        top = entries[:limit]
        mine = next(
            (entry for entry in entries if entry["user_id"] == str(viewer or "")), None
        )
        return {
            "top": top,
            "total_players": len(entries),
            "viewer": mine,
            "viewer_rank": mine["rank"] if mine else None,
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
        rarity_counts = dict.fromkeys(QUALITIES, 0)
        for cast in records:
            quality = cast.draw.quality
            if quality in rarity_counts:
                rarity_counts[quality] += 1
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
