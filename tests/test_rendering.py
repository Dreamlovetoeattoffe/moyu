"""Regression tests for the local fishing inventory renderer."""

from datetime import datetime, timedelta
from io import BytesIO

import pytest
from astrbot_plugin_aling_fishing.rendering import MAX_RECORDS, render_inventory
from PIL import Image

FONT = "C:/Windows/Fonts/msyh.ttc"


def record(index: int, caught_at: str, rarity: str = "白") -> dict:
    return {
        "id": index,
        "name": (
            "鲈鱼",
            "草鱼",
            "石斑鱼",
            "鲤鱼",
            "金枪鱼",
            "乌龟",
            "咸鱼",
            "天依的小笼包",
            "阿绫彩蛋",
        )[index % 9],
        "rarity": rarity,
        "stars": index % 5 + 1,
        "size_text": "体长 35.2 cm" if index % 2 else "收藏品 · 不计尺寸",
        "caught_at": caught_at,
    }


def decode(data: bytes) -> Image.Image:
    image = Image.open(BytesIO(data))
    image.load()
    return image


def egg_record() -> dict:
    return {
        "id": 1,
        "name": "阿绫悄悄放在这里的彩蛋",
        "rarity": "炫彩",
        "stars": 5,
        "size_text": "收藏品 · 不计尺寸",
        "caught_at": "2026-12-10 03:00",
    }


def render_egg(**kwargs) -> Image.Image:
    return decode(
        render_inventory(
            "阿绫",
            [egg_record()],
            page=1,
            total_pages=1,
            total=1,
            species_count=1,
            rarity_counts={"白": 0, "蓝": 0, "紫": 0, "金": 0, "炫彩": 1},
            font_path=FONT,
            **kwargs,
        )
    )


def test_egg_card_uses_configured_photo_instead_of_drawn_avatar(tmp_path):
    from astrbot_plugin_aling_fishing.rendering import CARD_HEIGHT, _load_egg_image

    photo = tmp_path / "egg.jpg"
    Image.new("RGB", (720, 404), (200, 20, 40)).save(photo, quality=95)
    cover = _load_egg_image(str(photo))
    assert cover is not None
    assert cover.size == (506, CARD_HEIGHT)
    pixel = cover.getpixel((5, 81))
    assert pixel[0] > pixel[1]
    assert pixel[0] - pixel[1] > 100

    plain = render_egg()
    custom = render_egg(egg_image_path=str(photo))
    assert custom.size == plain.size
    assert custom.tobytes() != plain.tobytes()
    # The egg card shows no avatar: the photo alone fills the card, including
    # the area the drawn avatar used to occupy on other species.
    photo_pixel = (44 + 506 - 26, 386 + 100)
    tint = custom.getpixel(photo_pixel)
    assert tint[0] > tint[1] and tint[0] > tint[2]
    assert tint[0] - min(tint[1], tint[2]) > 25
    assert plain.getpixel(photo_pixel) == (255, 255, 255)
    assert render_egg(egg_image_path=str(photo)).tobytes() == custom.tobytes()


def test_egg_photo_is_cached_by_path_and_modification(tmp_path):
    from astrbot_plugin_aling_fishing.rendering import _load_egg_image

    photo = tmp_path / "egg.jpg"
    Image.new("RGB", (720, 404), (200, 20, 40)).save(photo)
    first = _load_egg_image(str(photo))
    assert _load_egg_image(str(photo)) is first
    Image.new("RGB", (720, 404), (20, 20, 200)).save(photo)
    refreshed = _load_egg_image(str(photo))
    assert refreshed is not first
    assert refreshed.getpixel((5, 81))[2] > refreshed.getpixel((5, 81))[0]


def test_catch_card_is_png_and_keeps_every_rarity_theme():
    from astrbot_plugin_aling_fishing.rendering import render_catch

    sizes = set()
    for rarity in ("白", "蓝", "紫", "金", "炫彩"):
        data = render_catch(
            "乌龟",
            rarity,
            3,
            "背甲长 18.3 cm",
            "摸到了乌龟，龟龟的壳应该很好摸罢",
            FONT,
        )
        image = decode(data)
        assert image.format == "PNG"
        assert image.width == 900
        assert image.height < 2400
        assert len(data) < 2 * 1024 * 1024
        sizes.add(image.height)
    assert len(sizes) == 1


def test_catch_card_height_follows_the_original_wording():
    from astrbot_plugin_aling_fishing.rendering import render_catch

    short = decode(render_catch("鲈鱼", "蓝", 2, "体长 30.0 cm", "摸到了鲈鱼", FONT))
    long = decode(
        render_catch(
            "阿绫悄悄放在这里的彩蛋",
            "炫彩",
            5,
            "收藏品 · 不计尺寸",
            "恭喜你摸到了阿绫留下来的彩蛋哦~\n有这运气为什么不去买张彩票呢",
            FONT,
        )
    )
    assert long.height > short.height
    assert long.width == short.width


def test_catch_card_clamps_stars_and_falls_back_for_unknown_rarity():
    from astrbot_plugin_aling_fishing.rendering import render_catch

    baseline = decode(render_catch("草鱼", "白", 1, "体长 40.0 cm", "摸到了草鱼", FONT))
    assert (
        decode(render_catch("草鱼", "橙色", 1, "体长 40.0 cm", "摸到了草鱼", FONT))
        .tobytes()
        == baseline.tobytes()
    )
    assert (
        decode(render_catch("草鱼", "白", 99, "体长 40.0 cm", "摸到了草鱼", FONT))
        .tobytes()
        == decode(
            render_catch("草鱼", "白", 8, "体长 40.0 cm", "摸到了草鱼", FONT)
        ).tobytes()
    )


def test_catch_card_without_words_still_renders():
    from astrbot_plugin_aling_fishing.rendering import render_catch

    image = decode(render_catch("咸鱼", "金", 4, "成品长 21.7 cm", "", FONT))
    assert image.format == "PNG"


def test_help_footer_shows_the_given_quote():
    from astrbot_plugin_aling_fishing.game import HELP_TITLE, help_sections
    from astrbot_plugin_aling_fishing.rendering import render_help

    short = decode(render_help(HELP_TITLE, help_sections(8), FONT, "短句。"))
    long = decode(
        render_help(
            HELP_TITLE,
            help_sections(8),
            FONT,
            "阿绫说，认真摸鱼的人运气都不会太差；" * 6,
        )
    )
    assert short.format == "PNG"
    assert long.width == short.width
    # Longer quotes wrap into extra lines and grow the card.
    assert long.height > short.height
    fallback = decode(render_help(HELP_TITLE, help_sections(8), FONT))
    assert fallback.format == "PNG"


def test_rainbow_board_renders_players_and_empty_state():
    from astrbot_plugin_aling_fishing.rendering import render_rainbow_board

    board = {
        "top": [
            {
                "user_id": "1",
                "nickname": "阿绫",
                "total": 3,
                "species": [("whale_shark", 2), ("oarfish", 1)],
            },
            {
                "user_id": "2",
                "nickname": "天依",
                "total": 1,
                "species": [("basking_shark", 1)],
            },
        ],
        "total_players": 2,
        "viewer": {"user_id": "2", "nickname": "天依", "total": 1, "species": []},
        "viewer_rank": 2,
        "limit": 10,
    }
    names = {"whale_shark": "鲸鲨", "oarfish": "皇带鱼", "basking_shark": "姥鲨"}
    data = render_rainbow_board("aiocqhttp", board, "天依", FONT, names)
    image = decode(data)
    assert image.format == "PNG"
    assert image.width == 1120
    assert image.height < 2400
    assert len(data) < 2 * 1024 * 1024

    empty = decode(
        render_rainbow_board(
            "aiocqhttp",
            {
                "top": [],
                "total_players": 0,
                "viewer": None,
                "viewer_rank": None,
                "limit": 10,
            },
            "阿绫",
            FONT,
            names,
        )
    )
    assert empty.format == "PNG"
    assert empty.height < image.height


def test_rainbow_board_uses_the_configured_background(tmp_path):
    from astrbot_plugin_aling_fishing.rendering import render_rainbow_board

    photo = tmp_path / "board.jpg"
    Image.new("RGB", (1080, 1920), (30, 60, 200)).save(photo, quality=92)
    board = {
        "top": [
            {"user_id": "1", "nickname": "阿绫", "total": 2, "species": []},
        ],
        "total_players": 1,
        "viewer": {"user_id": "1", "nickname": "阿绫", "total": 2, "species": []},
        "viewer_rank": 1,
        "limit": 10,
    }
    plain = decode(render_rainbow_board("aiocqhttp", board, "阿绫", FONT))
    covered = decode(
        render_rainbow_board(
            "aiocqhttp", board, "阿绫", FONT, {}, str(photo)
        )
    )
    assert covered.size == plain.size
    corner = (covered.width - 12, covered.height - 12)
    tint = covered.getpixel(corner)
    assert tint[2] > tint[0] and tint[2] > tint[1]
    assert plain.getpixel(corner) != tint
    assert (
        render_rainbow_board(
            "aiocqhttp", board, "阿绫", FONT, {}, str(tmp_path / "absent.jpg")
        )
        == render_rainbow_board("aiocqhttp", board, "阿绫", FONT)
    )


def test_rainbow_board_rejects_too_many_rows():
    from astrbot_plugin_aling_fishing.rendering import render_rainbow_board

    board = {
        "top": [
            {"user_id": str(i), "nickname": f"p{i}", "total": 1, "species": []}
            for i in range(51)
        ],
        "total_players": 51,
        "viewer": None,
        "viewer_rank": None,
        "limit": 51,
    }
    with pytest.raises(ValueError):
        render_rainbow_board("aiocqhttp", board, "阿绫", FONT)


def test_catch_chip_hides_the_star_cap():
    from astrbot_plugin_aling_fishing.rendering import render_catch

    three = decode(render_catch("草鱼", "蓝", 3, "体长 60.0 cm", "摸到了草鱼", FONT))
    eight = decode(render_catch("草鱼", "蓝", 8, "体长 60.0 cm", "摸到了草鱼", FONT))
    # Both cards are the same size; only the earned stars are painted.
    assert three.size == eight.size
    band_y = 196 + 52
    left = three.crop((56, band_y - 30, 300, band_y + 30))
    left_eight = eight.crop((56, band_y - 30, 300, band_y + 30))
    assert left.tobytes() != left_eight.tobytes()


def test_catch_card_can_use_a_solid_plate_colour():
    from astrbot_plugin_aling_fishing.rendering import render_catch

    plain = decode(render_catch("天依的小笼包", "炫彩", 5, "直径 4.6 cm", "恭喜你", FONT))
    plate = decode(
        render_catch(
            "天依的小笼包",
            "炫彩",
            5,
            "直径 4.6 cm",
            "恭喜你",
            FONT,
            background_color="#66ccff",
        )
    )
    assert plate.size == plain.size
    corner = (plate.width - 12, plate.height - 12)
    assert plate.getpixel(corner) == (102, 204, 255)
    assert plain.getpixel(corner) != (102, 204, 255)
    # A broken colour falls back to the rarity gradient.
    assert (
        render_catch(
            "天依的小笼包",
            "炫彩",
            5,
            "直径 4.6 cm",
            "恭喜你",
            FONT,
            background_color="not-a-colour",
        )
        == render_catch("天依的小笼包", "炫彩", 5, "直径 4.6 cm", "恭喜你", FONT)
    )


def test_photo_card_uses_red_outline_and_no_rarity_band(tmp_path):
    from astrbot_plugin_aling_fishing.rendering import CATCH_WIDTH, MARGIN, render_catch

    background = tmp_path / "backdrop.jpg"
    Image.new("RGB", (900, 600), (40, 90, 60)).save(background, quality=92)
    photo = decode(
        render_catch(
            "阿绫悄悄放在这里的彩蛋",
            "炫彩",
            5,
            "收藏品 · 不计尺寸",
            "恭喜你摸到了阿绫留下来的彩蛋哦",
            FONT,
            str(background),
            "",
            False,
        )
    )
    plain = decode(
        render_catch(
            "乌龟", "金", 4, "背甲长 18.3 cm", "摸到了乌龟", FONT
        )
    )
    reds = sum(
        1
        for pixel in photo.get_flattened_data()
        if pixel[0] >= 220 and pixel[1] <= 40 and pixel[2] <= 40
    )
    whites = sum(
        1
        for pixel in photo.get_flattened_data()
        if pixel[0] >= 250 and pixel[1] >= 250 and pixel[2] >= 250
    )
    assert reds > 300
    assert whites > 300
    blues = sum(
        1
        for pixel in photo.get_flattened_data()
        if pixel[0] <= 120 and pixel[1] >= 180 and pixel[2] >= 230
    )
    assert blues > 80
    # The rarity band is gone: the photo card is shorter than a banded card.
    assert photo.height < plain.height
    # Right alignment: the header row keeps the left margin clear of text.
    left = photo.getpixel((MARGIN + 10, 74))
    assert left[1] > left[0] and left[1] > left[2]


def test_catch_card_without_avatar_drops_the_circle(tmp_path):
    from astrbot_plugin_aling_fishing.rendering import render_catch

    background = tmp_path / "backdrop.jpg"
    Image.new("RGB", (1440, 900), (30, 60, 200)).save(background, quality=92)
    plain = decode(render_catch("鲈鱼", "蓝", 2, "体长 36.0 cm", "摸到了鲈鱼", FONT))
    bare = decode(
        render_catch(
            "鲈鱼",
            "蓝",
            2,
            "体长 36.0 cm",
            "摸到了鲈鱼",
            FONT,
            "",
            "",
            False,
        )
    )
    assert bare.size == plain.size
    # Without an avatar the circle area shows the card background instead.
    centre = (56 + 52, 40 + 52)
    assert bare.getpixel(centre) != plain.getpixel(centre)
    assert bare.getpixel(centre) != (255, 255, 255)
    assert bare.tobytes() != plain.tobytes()
    # A backdrop still works without an avatar.
    covered = decode(
        render_catch(
            "鲈鱼",
            "蓝",
            2,
            "体长 36.0 cm",
            "摸到了鲈鱼",
            FONT,
            str(background),
            "",
            False,
        )
    )
    band = covered.getpixel((450, 18))
    assert band[2] > band[0] and band[2] > band[1]


def test_catch_card_uses_backdrop_and_avatar_when_configured(tmp_path):
    from astrbot_plugin_aling_fishing.rendering import render_catch

    background = tmp_path / "backdrop.jpg"
    Image.new("RGB", (1440, 900), (30, 60, 200)).save(background, quality=92)
    avatar = tmp_path / "avatar.png"
    Image.new("RGBA", (64, 64), (10, 210, 20, 255)).save(avatar)

    plain = decode(render_catch("鲈鱼", "蓝", 2, "体长 36.0 cm", "摸到了鲈鱼", FONT))
    custom = decode(
        render_catch(
            "鲈鱼",
            "蓝",
            2,
            "体长 36.0 cm",
            "摸到了鲈鱼",
            FONT,
            str(background),
            str(avatar),
        )
    )
    assert custom.width == plain.width
    # The photo card drops the rarity band, so it is shorter.
    assert custom.height < plain.height
    # The header band carries the photo, above the translucent text plate.
    band = (450, 18)
    tint = custom.getpixel(band)
    assert tint[2] > tint[0] and tint[2] > tint[1]
    assert plain.getpixel(band) != tint
    # The configured avatar fills the circle instead of the drawn icon.
    centre = custom.getpixel((56 + 52, 40 + 52))
    assert centre[1] > centre[0] and centre[1] > centre[2]


def test_catch_card_falls_back_when_backdrop_or_avatar_is_unreadable(tmp_path):
    from astrbot_plugin_aling_fishing.rendering import render_catch

    broken = tmp_path / "broken.jpg"
    broken.write_bytes(b"not an image")
    baseline = render_catch("草鱼", "紫", 3, "体长 55.0 cm", "摸到了草鱼", FONT)
    assert (
        render_catch(
            "草鱼",
            "紫",
            3,
            "体长 55.0 cm",
            "摸到了草鱼",
            FONT,
            str(broken),
            str(broken),
        )
        == baseline
    )
    assert (
        render_catch(
            "草鱼", "紫", 3, "体长 55.0 cm", "摸到了草鱼", FONT, "", ""
        )
        == baseline
    )


def test_catch_card_backdrop_is_loaded_at_card_size(tmp_path):
    from astrbot_plugin_aling_fishing.rendering import _load_backdrop

    background = tmp_path / "backdrop.jpg"
    Image.new("RGB", (1440, 900), (30, 60, 200)).save(background, quality=92)
    assert _load_backdrop(str(background), 900, 640).size == (900, 640)
    assert _load_backdrop(str(tmp_path / "absent.jpg"), 900, 640) is None
    assert _load_backdrop("", 900, 640) is None


def test_bun_card_hides_the_rarity_band():
    from astrbot_plugin_aling_fishing.rendering import render_catch

    kwargs = {
        "background_color": "#66ccff",
    }
    with_chip = decode(
        render_catch("天依的小笼包", "炫彩", 5, "直径 4.6 cm", "恭喜你", FONT, **kwargs)
    )
    without_chip = decode(
        render_catch(
            "天依的小笼包",
            "炫彩",
            5,
            "直径 4.6 cm",
            "恭喜你",
            FONT,
            show_chip=False,
            **kwargs,
        )
    )
    assert without_chip.width == with_chip.width
    # Dropping the band shortens the card by roughly the band height.
    assert with_chip.height - without_chip.height >= 120
    # The band area now shows the plain #66ccff plate instead of the rainbow.
    band_point = (450, 198)
    assert without_chip.getpixel(band_point) == (102, 204, 255)
    assert with_chip.getpixel(band_point) != (102, 204, 255)


def test_bun_card_uses_avatar_photo_and_blue_background(tmp_path):
    avatar = tmp_path / "bun.png"
    Image.new("RGBA", (64, 64), (10, 200, 10, 255)).save(avatar)
    records = [
        {
            "id": 3,
            "name": "天依的小笼包",
            "rarity": "炫彩",
            "stars": 5,
            "size_text": "直径 4.6 cm",
            "caught_at": "2026-12-10 04:12",
        }
    ]
    plain = decode(
        render_inventory(
            "阿绫",
            records,
            page=1,
            total_pages=1,
            total=1,
            species_count=1,
            rarity_counts={"炫彩": 1},
            font_path=FONT,
        )
    )
    custom = decode(
        render_inventory(
            "阿绫",
            records,
            page=1,
            total_pages=1,
            total=1,
            species_count=1,
            rarity_counts={"炫彩": 1},
            font_path=FONT,
            bun_image_path=str(avatar),
            bun_background="#66ccff",
        )
    )
    assert custom.size == plain.size
    # Plate colour away from text and badge.
    assert custom.getpixel((44 + 490, 386 + 140)) == (102, 204, 255)
    assert plain.getpixel((44 + 490, 386 + 140)) == (255, 255, 255)
    # Circular avatar uses the supplied image.
    centre = custom.getpixel((44 + 58, 386 + 68))
    assert centre[1] > centre[0] and centre[1] > centre[2]


def test_bun_background_survives_a_missing_avatar(tmp_path):
    records = [
        {
            "id": 4,
            "name": "天依的小笼包",
            "rarity": "金",
            "stars": 4,
            "size_text": "直径 5.2 cm",
            "caught_at": "2026-12-10 04:20",
        }
    ]
    image = decode(
        render_inventory(
            "阿绫",
            records,
            page=1,
            total_pages=1,
            total=1,
            species_count=1,
            rarity_counts={"金": 1},
            font_path=FONT,
            bun_image_path=str(tmp_path / "absent.png"),
            bun_background="#66ccff",
        )
    )
    assert image.getpixel((44 + 490, 386 + 140)) == (102, 204, 255)


def test_bun_avatar_is_cropped_square_and_cached(tmp_path):
    from astrbot_plugin_aling_fishing.rendering import _load_avatar

    picture = tmp_path / "wide.png"
    Image.new("RGBA", (200, 100), (0, 0, 255, 255)).save(picture)
    avatar = _load_avatar(str(picture))
    assert avatar is not None
    assert avatar.size == (82, 82)
    assert _load_avatar(str(picture)) is avatar
    assert _load_avatar("") is None


def test_bun_settings_do_not_touch_other_species(tmp_path):
    avatar = tmp_path / "bun.png"
    Image.new("RGBA", (64, 64), (10, 200, 10, 255)).save(avatar)
    records = [record(0, "2026-12-10 03:00")]
    with_settings = decode(
        render_inventory(
            "阿绫",
            records,
            page=1,
            total_pages=1,
            total=1,
            species_count=1,
            rarity_counts={},
            font_path=FONT,
            bun_image_path=str(avatar),
            bun_background="#66ccff",
        )
    )
    without_settings = decode(
        render_inventory(
            "阿绫",
            records,
            page=1,
            total_pages=1,
            total=1,
            species_count=1,
            rarity_counts={},
            font_path=FONT,
        )
    )
    assert with_settings.tobytes() == without_settings.tobytes()


def test_egg_photo_falls_back_when_missing_or_unreadable(tmp_path):
    broken = tmp_path / "broken.jpg"
    broken.write_bytes(b"not an image")
    baseline = render_egg().tobytes()
    assert render_egg(egg_image_path=str(tmp_path / "absent.jpg")).tobytes() == baseline
    assert render_egg(egg_image_path=str(broken)).tobytes() == baseline
    assert render_egg(egg_image_path="").tobytes() == baseline


def test_other_species_ignore_the_egg_photo(tmp_path):
    photo = tmp_path / "egg.jpg"
    Image.new("RGB", (300, 300), (200, 20, 40)).save(photo)
    records = [record(0, "2026-12-10 03:00")]
    with_photo = decode(
        render_inventory(
            "阿绫",
            records,
            page=1,
            total_pages=1,
            total=1,
            species_count=1,
            rarity_counts={},
            font_path=FONT,
            egg_image_path=str(photo),
        )
    )
    without_photo = decode(
        render_inventory(
            "阿绫",
            records,
            page=1,
            total_pages=1,
            total=1,
            species_count=1,
            rarity_counts={},
            font_path=FONT,
        )
    )
    assert with_photo.tobytes() == without_photo.tobytes()


def test_empty_inventory_is_png_and_invites_fishing():
    data = render_inventory(
        "控制\n用户" * 40,
        [],
        page=1,
        total_pages=1,
        total=0,
        species_count=0,
        rarity_counts={"白": 0, "蓝": 0, "紫": 0, "金": 0, "炫彩": 0},
        font_path=FONT,
    )
    image = decode(data)
    assert image.format == "PNG"
    assert image.width == 1120
    assert image.height < 2400
    assert len(data) < 2 * 1024 * 1024


def test_full_inventory_is_bounded_and_sorted_newest_first():
    base = datetime(2026, 12, 10, 3)
    records = [
        record(
            index,
            (base + timedelta(minutes=index)).strftime("%Y-%m-%d %H:%M"),
            ("白", "蓝", "紫", "金", "炫彩")[index % 5],
        )
        for index in range(20)
    ]
    original_ids = [item["id"] for item in records]
    data = render_inventory(
        "阿绫的摸鱼搭子",
        records,
        page=2,
        total_pages=4,
        total=80,
        species_count=9,
        rarity_counts={"白": 16, "蓝": 16, "紫": 16, "金": 16, "炫彩": 16},
        font_path=FONT,
    )
    image = decode(data)
    assert image.width == 1120
    assert image.height < 2400
    assert len(data) < 2 * 1024 * 1024
    assert [item["id"] for item in records] == original_ids


@pytest.mark.parametrize(
    "kwargs",
    [
        {"page": 0, "total_pages": 1, "total": 0, "species_count": 0},
        {"page": 2, "total_pages": 1, "total": 0, "species_count": 0},
        {"page": 1, "total_pages": 1, "total": -1, "species_count": 0},
        {"page": 1, "total_pages": 1, "total": 0, "species_count": 1},
    ],
)
def test_invalid_page_or_totals_are_rejected(kwargs):
    with pytest.raises(ValueError):
        render_inventory("owner", [], rarity_counts={}, font_path=FONT, **kwargs)


def test_more_than_twenty_records_are_rejected():
    records = [record(index, "2026-12-10 03:00") for index in range(MAX_RECORDS + 1)]
    with pytest.raises(ValueError, match="20"):
        render_inventory(
            "owner",
            records,
            page=1,
            total_pages=2,
            total=MAX_RECORDS + 1,
            species_count=9,
            rarity_counts={},
            font_path=FONT,
        )
