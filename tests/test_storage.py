"""Verify durability, isolation, pagination, and concurrent duplicate handling."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from astrbot_plugin_aling_fishing.game import Draw
from astrbot_plugin_aling_fishing.storage import FishingStore

UTC = timezone.utc
NOW = datetime(2026, 12, 9, 20, 7, tzinfo=UTC)


@pytest.fixture
def store(tmp_path):
    result = FishingStore(tmp_path / "fishing.sqlite3")
    result.initialize()
    return result


def cast_with(store, platform, user, event_key, draw, when=NOW):
    with patch("astrbot_plugin_aling_fishing.storage.draw_catch", return_value=draw):
        return store.cast(platform, user, event_key, when)


def test_catches_survive_new_store_and_misses_never_enter_inventory(store):
    caught = cast_with(store, "qq", "123", "message:a", Draw("grass_carp", 600, 3))
    cast_with(store, "qq", "123", "message:b", Draw())
    reopened = FishingStore(store.path)
    reopened.initialize()
    inventory = reopened.inventory("qq", "123")
    assert inventory.total == 1
    stored = inventory.records[0]
    assert stored.id == caught.id
    assert stored.draw.species_key == "grass_carp"
    assert stored.draw.size_mm == 600
    assert stored.draw.rarity_stars == 3
    assert stored.draw.weight_g and stored.draw.weight_g > 0
    assert inventory.species_count == 1
    assert inventory.rarity_counts == {"白": 1, "蓝": 0, "紫": 0, "金": 0, "炫彩": 0}
    assert caught.as_card(timezone(timedelta(hours=8))) == {
        "id": caught.id,
        "name": "草鱼",
        "rarity": "白",
        "stars": 3,
        "size_text": "体长 60.0 cm",
        "weight_text": "3.02 kg",
        "caught_at": "2026-12-10 04:07",
    }


def test_personal_isolation_and_safe_unusual_identifiers(store):
    users = (
        ("qq-1", "123"),
        ("qq-1", "456"),
        ("qq-2", "123"),
        ("qq-1", "a' OR 1=1--"),
    )
    for platform, user in users:
        cast_with(store, platform, user, "same-message", Draw("carp", 400, 2))
    for platform, user in users:
        assert store.inventory(platform, user).total == 1
    assert store.inventory("qq-1", "unknown").total == 0


def test_pagination_is_newest_first_and_preserves_every_individual_catch(store):
    ids = []
    for index in range(19):
        caught = cast_with(
            store, "qq", "123", f"event:{index}", Draw("bass", 200 + index, 2)
        )
        ids.append(caught.id)
    pages = [store.inventory("qq", "123", page) for page in (1, 2, 3)]
    assert [len(page.records) for page in pages] == [8, 8, 3]
    assert all(
        page.total == 19 and page.total_pages == 3 and page.species_count == 1
        for page in pages
    )
    assert [cast.id for page in pages for cast in page.records] == ids[::-1]
    assert pages[0].rarity_counts["蓝"] == 19
    with pytest.raises(ValueError, match="共 3 页"):
        store.inventory("qq", "123", 4)


def test_replayed_message_returns_same_draw_without_randomizing_again(store):
    original = cast_with(store, "qq", "123", "message:1", Draw("bun", 45, 5))
    with patch(
        "astrbot_plugin_aling_fishing.storage.draw_catch",
        side_effect=AssertionError("must not redraw"),
    ):
        duplicate = store.cast("qq", "123", "message:1", NOW + timedelta(days=2))
    assert duplicate.id == original.id and duplicate.duplicate
    assert duplicate.draw == original.draw
    assert duplicate.caught_at == original.caught_at
    assert store.inventory("qq", "123").total == 1


def test_concurrent_duplicate_casts_only_create_one_collectible(store):
    def cast(_):
        with patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch",
            return_value=Draw("tuna", 1000, 4),
        ):
            return store.cast("qq", "123", "one-event", NOW)

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(cast, range(24)))
    assert len({result.id for result in results}) == 1
    assert sum(not result.duplicate for result in results) == 1
    assert store.inventory("qq", "123").total == 1


def test_same_message_number_in_different_groups_is_distinct(store):
    for origin in ("qq:GroupMessage:100", "qq:GroupMessage:200"):
        cast_with(store, "qq", "123", f"message:{origin}:42", Draw("carp", 300, 2))
    assert store.inventory("qq", "123").total == 2


def test_failure_rolls_back_transaction_and_can_be_retried(store):
    with patch(
        "astrbot_plugin_aling_fishing.storage.draw_catch",
        side_effect=RuntimeError("provider exploded"),
    ):
        with pytest.raises(RuntimeError):
            store.cast("qq", "123", "failed", NOW)
    caught = cast_with(store, "qq", "123", "failed", Draw("carp", 300, 2))
    assert not caught.duplicate
    assert store.inventory("qq", "123").total == 1


@pytest.mark.parametrize(
    "page,page_size", [(0, 8), (-1, 8), (1000001, 8), (1, 0), (1, 21)]
)
def test_invalid_pagination_is_rejected(store, page, page_size):
    with pytest.raises(ValueError):
        store.inventory("qq", "123", page, page_size)


def test_empty_inventory_has_one_page_and_no_collections(store):
    page = store.inventory("qq", "123")
    assert (page.page, page.total_pages, page.total, page.species_count) == (1, 1, 0, 0)
    assert not page.records
    with pytest.raises(ValueError):
        store.inventory("", "123")
    with pytest.raises(ValueError):
        store.cast("qq", "", "key", NOW)
    with pytest.raises(ValueError):
        store.cast("qq", "123", "", NOW)
    with pytest.raises(ValueError):
        store.cast("qq", "123", "key", NOW.replace(tzinfo=None))


def test_rainbow_board_ranks_players_and_lists_their_species(store):
    def add(user, key, draw, nickname=""):
        with patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch", return_value=draw
        ):
            store.cast("qq", user, key, NOW, nickname=nickname)

    add("1", "a1", Draw("tuna", 900, 5), "阿绫")
    add("1", "a2", Draw("bluefin_tuna", 2000, 6), "阿绫")
    add("2", "b1", Draw("tuna", 800, 5), "天依")
    add("2", "b2", Draw("carp", 500, 2), "天依")
    add("3", "c1", Draw("tuna", 900, 3), "路人")

    board = store.rainbow_board("qq", "2", 10)
    assert board["total_players"] == 3
    assert [entry["user_id"] for entry in board["top"]] == ["1", "2", "3"]
    assert board["top"][0]["total"] == 2
    assert board["top"][0]["nickname"] == "阿绫"
    assert board["top"][0]["species"] == [("bluefin_tuna", 1), ("tuna", 1)]
    assert board["viewer"]["total"] == 1
    assert board["viewer_rank"] == 2
    assert board["top"][1]["nickname"] == "天依"


def test_rainbow_board_limits_and_empty_and_unknown_viewer(store):
    for index in range(12):
        cast_with(store, "qq", str(index), f"k{index}", Draw("tuna", 900, 5))
    board = store.rainbow_board("qq", "nobody", 5)
    assert len(board["top"]) == 5
    assert board["total_players"] == 12
    assert board["viewer"] is None and board["viewer_rank"] is None
    assert store.rainbow_board("other", "1")["total_players"] == 0
    with pytest.raises(ValueError):
        store.rainbow_board("qq", "1", 0)
    with pytest.raises(ValueError):
        store.rainbow_board("qq", "1", 51)
    with pytest.raises(ValueError):
        store.rainbow_board("", "1")


def test_nickname_upsert_keeps_last_non_empty_name(store):
    cast_with(store, "qq", "9", "n1", Draw("tuna", 900, 5))
    store.cast("qq", "9", "n2", NOW, nickname="新名字")
    with patch(
        "astrbot_plugin_aling_fishing.storage.draw_catch",
        return_value=Draw(),
    ):
        store.cast("qq", "9", "n3", NOW, nickname="")
    board = store.rainbow_board("qq", "9", 10)
    assert board["top"][0]["nickname"] == "新名字"


def test_inventory_sorts_by_quality_then_stars(store):
    def add(key, draw, nickname=""):
        with patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch", return_value=draw
        ):
            return store.cast("qq", "123", f"k:{key}:{draw.size_mm}", NOW, nickname)

    add("crucian", Draw("crucian", 300, 2))  # 白档
    add("tuna", Draw("tuna", 900, 5))  # 炫彩档
    add("bass", Draw("bass", 600, 2))  # 蓝档
    add("bass", Draw("bass", 700, 3))  # 蓝档
    add("grouper", Draw("grouper", 800, 4))  # 紫档
    add("bass", Draw("bass", 500, 1))  # 蓝档

    order = [cast.draw.species_key for cast in store.inventory("qq", "123").records]
    assert order == ["tuna", "grouper", "bass", "bass", "bass", "crucian"]
    stars = [cast.draw.rarity_stars for cast in store.inventory("qq", "123").records]
    assert stars == [5, 4, 3, 2, 1, 2]
    keys = [(cast.draw.species_key, cast.draw.size_mm) for cast in store.inventory("qq", "123").records]
    assert keys[2] == ("bass", 700) and keys[3] == ("bass", 600)


def test_board_shows_group_card_inside_the_group_and_qq_name_outside(store):
    def add(user, key, draw, qq, group, card):
        with patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch", return_value=draw
        ):
            store.cast(
                "qq",
                user,
                key,
                NOW,
                nickname=qq,
                group_id=group,
                card=card,
            )

    add("1", "a1", Draw("tuna", 900, 5), "QQ阿绫", "100", "群里的阿绫")
    add("2", "b1", Draw("bluefin_tuna", 2000, 6), "QQ天依", "200", "别的群的天依")

    inside = store.rainbow_board("qq", "1", 10, group_id="100")
    names = {entry["user_id"]: entry["nickname"] for entry in inside["top"]}
    assert names == {"1": "群里的阿绫", "2": "QQ天依"}

    other = store.rainbow_board("qq", "1", 10, group_id="999")
    names = {entry["user_id"]: entry["nickname"] for entry in other["top"]}
    assert names == {"1": "QQ阿绫", "2": "QQ天依"}

    private = store.rainbow_board("qq", "1", 10)
    names = {entry["user_id"]: entry["nickname"] for entry in private["top"]}
    assert names == {"1": "QQ阿绫", "2": "QQ天依"}


def test_players_table_gains_qq_nickname_column_on_old_database(tmp_path):
    import sqlite3

    path = tmp_path / "old.sqlite3"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE players (
            platform TEXT NOT NULL, user_id TEXT NOT NULL,
            nickname TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL,
            PRIMARY KEY(platform, user_id));
        INSERT INTO players VALUES ('qq','1','老名字','2026-12-01T00:00:00+00:00');
        """
    )
    connection.commit()
    connection.close()

    store = FishingStore(path)
    store.initialize()
    with patch(
        "astrbot_plugin_aling_fishing.storage.draw_catch",
        return_value=Draw("tuna", 900, 5),
    ):
        store.cast("qq", "1", "k1", NOW, nickname="新名字")
    columns = {
        row[1] for row in sqlite3.connect(path).execute("PRAGMA table_info(players)")
    }
    assert "qq_nickname" in columns
    board = store.rainbow_board("qq", "1", 10)
    assert board["top"][0]["nickname"] == "新名字"


def test_rainbow_board_only_counts_rainbow_quality(store):
    """Only 金枪鱼 / 蓝鳍金枪鱼 / 两个隐藏款 count; other five-star fish do not."""

    def add(user, key, draw, nickname=""):
        with patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch", return_value=draw
        ):
            store.cast("qq", user, key, NOW, nickname=nickname)

    add("1", "a1", Draw("carp", 600, 5), "五星鲤鱼")
    add("1", "a2", Draw("whale_shark", 9000, 8), "五星鲤鱼")
    add("1", "a3", Draw("tuna", 900, 5), "五星鲤鱼")
    add("2", "b1", Draw("bluefin_tuna", 2000, 7), "蓝鳍")

    board = store.rainbow_board("qq", "1", 10)
    assert board["total_players"] == 2
    assert board["top"][0]["nickname"] == "五星鲤鱼"
    assert board["top"][0]["total"] == 1
    assert board["top"][0]["species"] == [("tuna", 1)]
    assert board["top"][1]["nickname"] == "蓝鳍"


def test_rainbow_board_ties_share_rank_and_earlier_winner_comes_first(store):
    from datetime import timedelta

    def add(user, key, when, nickname):
        with patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch",
            return_value=Draw("bluefin_tuna", 2000, 8, 1_000_000),
        ):
            store.cast("qq", user, key, when, nickname=nickname)

    early = NOW
    late = NOW + timedelta(hours=2)
    add("1", "a1", early, "先到")
    add("2", "b1", late, "后到")
    add("3", "c1", late + timedelta(hours=1), "更晚")

    board = store.rainbow_board("qq", "3", 10)
    ranks = {entry["nickname"]: entry["rank"] for entry in board["top"]}
    assert ranks == {"先到": 1, "后到": 1, "更晚": 1}
    assert [entry["nickname"] for entry in board["top"]] == ["先到", "后到", "更晚"]

    add("2", "b2", late + timedelta(minutes=5), "后到")
    board = store.rainbow_board("qq", "3", 10)
    assert [(e["nickname"], e["rank"]) for e in board["top"]] == [
        ("后到", 1),
        ("先到", 2),
        ("更晚", 2),
    ]


def test_weight_board_keeps_only_the_heaviest_fish_per_player(store):
    def add(user, key, draw, when=NOW, nickname=""):
        with patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch", return_value=draw
        ):
            store.cast("qq", user, key, when, nickname=nickname)

    add("1", "a1", Draw("carp", 400, 2, 1_500), nickname="阿绫")
    add("1", "a2", Draw("whale_shark", 9000, 8, 12_000_000), nickname="阿绫")
    add("1", "a3", Draw("crucian", 200, 1, 300), nickname="阿绫")
    add("2", "b1", Draw("tuna", 1500, 4, 300_000), nickname="天依")

    board = store.weight_board("qq", "1", 10)
    assert [entry["user_id"] for entry in board["top"]] == ["1", "2"]
    mine = board["top"][0]
    assert mine["species_key"] == "whale_shark"
    assert mine["weight_g"] == 12_000_000
    assert "吨" in mine["weight_text"]
    assert mine["rank"] == 1 and board["top"][1]["rank"] == 2
    assert board["viewer"]["species_key"] == "whale_shark"
    assert board["viewer_rank"] == 1

    assert store.weight_board("qq", "nobody", 10)["viewer"] is None
    assert store.weight_board("other", "1", 10)["total_players"] == 0


def test_cast_retries_when_the_database_is_locked(store):
    import sqlite3

    calls = {"n": 0}
    original = store._cast_once

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] < 3:
            raise sqlite3.OperationalError("database is locked")
        return original(*args, **kwargs)

    store._cast_once = flaky
    with patch(
        "astrbot_plugin_aling_fishing.storage.time.sleep", return_value=None
    ) as sleeper:
        cast = store.cast("qq", "123", "lock:1", NOW, nickname="阿绫")
    assert calls["n"] == 3
    assert sleeper.call_count == 2
    assert cast.draw.species_key
    assert store.inventory("qq", "123").total == 1


def test_cast_gives_up_after_repeated_locks(store):
    import sqlite3

    def always_locked(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    store._cast_once = always_locked
    with patch("astrbot_plugin_aling_fishing.storage.time.sleep", return_value=None):
        with pytest.raises(sqlite3.OperationalError):
            store.cast("qq", "123", "lock:2", NOW)
    assert store.inventory("qq", "123").total == 0


def test_cast_does_not_retry_other_sql_errors(store):
    import sqlite3

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("no such table: nope")

    store._cast_once = broken
    with pytest.raises(sqlite3.OperationalError):
        store.cast("qq", "123", "lock:3", NOW)


def test_legacy_roll_table_is_migrated_once(tmp_path):
    import sqlite3

    path = tmp_path / "legacy.sqlite3"
    connection = sqlite3.connect(path)
    connection.execute(
        """CREATE TABLE casts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            platform TEXT NOT NULL, user_id TEXT NOT NULL, event_key TEXT NOT NULL,
            caught_at TEXT NOT NULL, outer_roll INTEGER NOT NULL, inner_roll INTEGER,
            species_key TEXT, size_mm INTEGER, rarity_stars INTEGER,
            UNIQUE(platform, user_id, event_key))"""
    )
    connection.execute(
        "INSERT INTO casts (platform,user_id,event_key,caught_at,outer_roll,"
        "inner_roll,species_key,size_mm,rarity_stars) VALUES "
        "('qq','123','old:1','2026-12-09T20:00:00+00:00',1,1,'egg',NULL,5)"
    )
    connection.commit()
    connection.close()

    store = FishingStore(path)
    store.initialize()
    store.initialize()
    inventory = store.inventory("qq", "123")
    assert inventory.total == 1
    assert inventory.records[0].draw.species_key == "egg"
    assert inventory.records[0].draw.rarity_stars == 5
    tables = {
        row[0]
        for row in sqlite3.connect(path).execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    assert "catches" in tables and "casts" not in tables
