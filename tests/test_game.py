"""Verify the weighted species table, size-driven stars, and commands."""

from collections import Counter

import pytest

from astrbot_plugin_aling_fishing.game import (
    MAX_STARS,
    SPECIES,
    SPECIES_BY_KEY,
    TIER_MAX_STARS,
    TOTAL_WEIGHT,
    Draw,
    draw_catch,
    parse_command,
    pick_species,
    stars_for_size,
)


class Rolls:
    def __init__(self, *values):
        self.values = list(values)

    def randint(self, lower, upper):
        value = self.values.pop(0)
        assert lower <= value <= upper
        return value


def test_table_holds_about_one_hundred_species_with_unique_keys_and_names():
    assert 90 <= len(SPECIES) <= 110
    assert len({species.key for species in SPECIES}) == len(SPECIES)
    assert len({species.name for species in SPECIES}) == len(SPECIES)
    assert TOTAL_WEIGHT == sum(species.weight for species in SPECIES)


def test_every_species_uses_its_tier_cap_and_a_positive_range():
    for species in SPECIES:
        assert (species.min_stars, species.max_stars) == (
            1,
            TIER_MAX_STARS[species.tier],
        )
        assert species.reply.strip()
        if species.minimum_mm is None:
            assert species.maximum_mm is None
        else:
            assert 0 < species.minimum_mm < species.maximum_mm


def test_longer_catches_never_score_lower_inside_one_species():
    for species in SPECIES:
        if species.minimum_mm is None:
            continue
        previous = 0
        for size in range(species.minimum_mm, species.maximum_mm + 1, 7):
            stars = stars_for_size(species, size)
            assert stars >= previous
            assert species.min_stars <= stars <= species.max_stars
            previous = stars
        assert stars_for_size(species, species.maximum_mm) == species.max_stars


def test_smallest_catch_lands_on_the_lowest_allowed_star():
    for species in SPECIES:
        if species.minimum_mm is None:
            continue
        assert stars_for_size(species, species.minimum_mm) == species.min_stars


def test_quality_caps_grow_from_three_to_eight_stars():
    assert TIER_MAX_STARS == {"白": 3, "蓝": 5, "紫": 6, "金": 7, "炫彩": 8}
    assert MAX_STARS == 8
    assert {s.tier for s in SPECIES} == set(TIER_MAX_STARS)
    assert all(s.max_stars == TIER_MAX_STARS[s.tier] for s in SPECIES)
    assert any(species.max_stars == 3 for species in SPECIES)


def test_weight_table_is_reachable_and_monotonic():
    seen = []
    for roll in range(1, TOTAL_WEIGHT + 1):
        species = pick_species(roll)
        if not seen or seen[-1] is not species:
            seen.append(species)
    assert seen == list(SPECIES)
    with pytest.raises(ValueError):
        pick_species(0)
    with pytest.raises(ValueError):
        pick_species(TOTAL_WEIGHT + 1)


def test_weights_favour_common_tiers():
    by_tier = Counter()
    for species in SPECIES:
        by_tier[species.tier] += species.weight
    assert by_tier["白"] > by_tier["蓝"] > by_tier["紫"] > by_tier["金"] > by_tier["炫彩"]


def test_draw_uses_the_size_for_stars():
    carp = SPECIES_BY_KEY["carp"]
    base = 1 + sum(s.weight for s in SPECIES[: SPECIES.index(carp)])
    smallest = draw_catch(Rolls(base, carp.minimum_mm))
    assert smallest.species_key == "carp"
    assert smallest.rarity_stars == carp.min_stars
    largest = draw_catch(Rolls(base, carp.maximum_mm))
    assert largest.rarity_stars == carp.max_stars
    assert largest.rarity.name == carp.tier


def test_fixed_collectibles_always_arrive_at_full_stars():
    for key in ("egg", "bun"):
        species = SPECIES_BY_KEY[key]
        index = SPECIES.index(species)
        roll = 1 + sum(s.weight for s in SPECIES[:index])
        result = draw_catch(Rolls(roll, 48) if key == "bun" else Rolls(roll))
        assert result.species_key == key
        assert result.rarity_stars == species.max_stars == 8
        assert "炫彩 · ★★★★★★★★" in result.reply()
        assert "/8" not in result.reply()


def test_miss_is_recorded_without_species():
    result = Draw()
    assert result.species is None
    assert result.reply() == "什么也没有摸到"


@pytest.mark.parametrize(
    "text,action,page",
    [
        ("摸鱼", "cast", 1),
        (" /摸鱼 ", "cast", 1),
        ("鱼库", "inventory", 1),
        ("/鱼库 2", "inventory", 2),
        ("鱼库\t3", "inventory", 3),
        ("鱼库   0002", "inventory", 2),
        ("摸鱼帮助", "help", 1),
        ("/鱼库帮助", "help", 1),
        ("鱼库 帮助", "help", 1),
        ("摸鱼 帮助", "help", 1),
    ],
)
def test_exact_command_parsing(text, action, page):
    command = parse_command(text)
    assert (command.action, command.page) == (action, page)


@pytest.mark.parametrize(
    "text,limit",
    [
        ("炫彩排行", 10),
        ("/炫彩榜", 10),
        ("炫彩排行 20", 20),
        ("炫彩榜\t5", 5),
    ],
)
def test_rainbow_commands_parse(text, limit):
    command = parse_command(text)
    assert command.action == "rainbow"
    assert command.limit == limit


@pytest.mark.parametrize("text", ["炫彩排行 0", "炫彩排行 51", "炫彩排行 一百", "炫彩排行 1.5"])
def test_rainbow_limit_must_be_in_range(text):
    with pytest.raises(ValueError):
        parse_command(text)


def test_rainbow_help_variants():
    for text in ("炫彩排行帮助", "炫彩榜帮助", "炫彩排行 帮助"):
        assert parse_command(text).action == "help"


def test_weight_rules_for_special_collectibles_and_growth():
    from astrbot_plugin_aling_fishing.game import (
        FIXED_WEIGHT_G,
        format_weight,
        weight_for,
    )

    egg = SPECIES_BY_KEY["egg"]
    bun = SPECIES_BY_KEY["bun"]
    assert weight_for(egg, None) is None
    assert format_weight(None) == "不计体重"
    assert weight_for(bun, 48) == FIXED_WEIGHT_G["bun"] == 712_000_000
    assert format_weight(712_000_000) == "712.00 吨"
    assert format_weight(12_000_000) == "12.00 吨"

    carp = SPECIES_BY_KEY["carp"]
    small = weight_for(carp, carp.minimum_mm)
    large = weight_for(carp, carp.maximum_mm)
    assert 0 < small < large
    assert format_weight(small).endswith(("g", "kg"))


def test_weight_commands_parse():
    for text in ("体重榜", "体重排行", "/体重榜 5"):
        assert parse_command(text).action == "weight"
    assert parse_command("体重榜 5").limit == 5
    assert parse_command("体重排行").limit == 10
    with pytest.raises(ValueError):
        parse_command("体重榜 0")
    assert parse_command("体重榜帮助").action == "help"


@pytest.mark.parametrize("text", ["今天想摸鱼", "摸鱼了吗", "看看鱼库", "摸鱼\n签到", "鱼库 2\n摸鱼", "//鱼库"])
def test_ordinary_chat_and_multicommand_messages_are_not_captured(text):
    assert parse_command(text) is None


@pytest.mark.parametrize(
    "text",
    ["鱼库 0", "鱼库 -1", "鱼库 1.5", "鱼库 ２", "鱼库 99999999", "鱼库\t2 3", "摸鱼 100", "摸鱼帮助 x"],
)
def test_invalid_arguments_return_usage_errors(text):
    with pytest.raises(ValueError):
        parse_command(text)
