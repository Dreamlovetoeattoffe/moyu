"""Draw a bounded, local-only ocean-themed fishing inventory with Pillow."""

from io import BytesIO
from math import cos, pi, sin
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from PIL.ImageColor import getrgb

FONT_CANDIDATES = (
    Path("C:/Windows/Fonts/msyh.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
    Path("/System/Library/Fonts/PingFang.ttc"),
)
MAX_RECORDS = 20
MAX_STARS = 8
MAX_IMAGE_HEIGHT = 2400
MAX_PNG_BYTES = 2 * 1024 * 1024
WIDTH = 1120
MARGIN = 44
CARD_HEIGHT = 162
CARD_GAP = 14
CONTENT_TOP = 386
INK = "#173f50"
MUTED = "#617d89"
RED = "#d95f5e"
EGG_NAME = "阿绫悄悄放在这里的彩蛋"
BUN_NAME = "天依的小笼包"
CATCH_WIDTH = 900
CATCH_THEMES = {
    "白": ("#f6fafb", "#93a7b1", "#eef4f6"),
    "蓝": ("#eef5fd", "#3f86cc", "#dbe9f9"),
    "紫": ("#f3eefc", "#7f56c9", "#e8ddf8"),
    "金": ("#fff7e6", "#c8912f", "#f8e9c4"),
    "炫彩": ("#fdf0f7", "#d2648f", "#f9dbe8"),
}
RAINBOW = ("#e0709c", "#dfa53f", "#63c2a8", "#5f9fdc")
RARITIES = {
    "白": ("#f2f6f8", "#c3d0d7", "#526a78"),
    "蓝": ("#e9f3ff", "#99c0ed", "#28649e"),
    "紫": ("#f4edff", "#c2a5e8", "#7d4ba4"),
    "金": ("#fff5d8", "#e7c36e", "#94671b"),
    "炫彩": ("#fff0f6", "#e4a6c6", "#a24c82"),
}


def display_name(value: str, fallback: str = "摸鱼搭子") -> str:
    """Remove control characters and cap names before font measurement."""
    text = "".join(character for character in str(value) if character.isprintable())
    return text.strip()[:60] or fallback


def find_font(configured_path: str = "") -> Path:
    """Prefer an explicit font and otherwise use installed CJK fonts."""
    if configured_path:
        path = Path(configured_path).expanduser()
        if not path.is_file():
            raise OSError("配置的中文字体不存在，请检查 font_path。")
        return path
    for path in FONT_CANDIDATES:
        if path.is_file():
            return path
    raise OSError("未找到中文字体，请在插件设置中填写 font_path。")


def _fit(draw, text, font, width):
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text + "…"


def _count(value):
    value = min(max(int(value), 0), 999_999_999_999)
    if value < 10_000:
        return f"{value:,}"
    divisor, suffix = (10_000, "万") if value < 100_000_000 else (100_000_000, "亿")
    return f"{value / divisor:.1f}".rstrip("0").rstrip(".") + suffix


def _star(draw, center, radius, fill, outline=None):
    cx, cy = center
    points = []
    for index in range(10):
        angle = -pi / 2 + index * pi / 5
        distance = radius if index % 2 == 0 else radius * 0.45
        points.append((cx + cos(angle) * distance, cy + sin(angle) * distance))
    draw.polygon(points, fill=fill, outline=outline)


def _icon(name, size=84):
    """Draw icons at double resolution rather than relying on emoji fonts."""
    scale = 2
    icon = Image.new("RGBA", (96 * scale, 96 * scale))
    draw = ImageDraw.Draw(icon)

    def box(values):
        return tuple(round(value * scale) for value in values)

    def ellipse(values, fill, outline=None, width=1):
        draw.ellipse(box(values), fill=fill, outline=outline, width=width * scale)

    def line(values, fill, width=2):
        draw.line(
            [(x * scale, y * scale) for x, y in values], fill=fill, width=width * scale
        )

    def polygon(values, fill, outline=None):
        draw.polygon(
            [(x * scale, y * scale) for x, y in values], fill=fill, outline=outline
        )

    if name == "乌龟":
        for values in (
            (13, 26, 34, 44),
            (62, 26, 83, 44),
            (14, 61, 34, 78),
            (62, 61, 82, 78),
        ):
            ellipse(values, "#7ab99a")
        ellipse((38, 8, 59, 33), "#83c5a3", "#4b8771", 2)
        polygon(((43, 76), (49, 90), (54, 76)), "#6ca98e")
        ellipse((24, 24, 72, 81), "#568c72", "#3d745f", 2)
        polygon(
            ((48, 33), (63, 43), (61, 62), (48, 71), (33, 62), (33, 43)),
            "#91bb7b",
            "#cae0a3",
        )
        line(((48, 33), (48, 24)), "#cae0a3", 1)
        line(((33, 43), (25, 39)), "#cae0a3", 1)
        line(((63, 43), (71, 39)), "#cae0a3", 1)
        line(((33, 62), (26, 68)), "#cae0a3", 1)
        line(((61, 62), (70, 68)), "#cae0a3", 1)
        line(((48, 71), (48, 80)), "#cae0a3", 1)
        ellipse((42, 16, 45, 19), "#244e43")
        ellipse((52, 16, 55, 19), "#244e43")
    elif name == "天依的小笼包":
        ellipse((8, 68, 89, 88), "#e7bb81", "#c99a61", 2)
        ellipse((13, 23, 83, 80), "#fff2d5", "#dfbc88", 2)
        polygon(
            ((33, 29), (38, 17), (47, 23), (58, 16), (64, 31)), "#fff2d5", "#dfbc88"
        )
        for points in (
            ((47, 28), (30, 38), (23, 55)),
            ((47, 28), (39, 43), (36, 60)),
            ((50, 28), (59, 43), (61, 59)),
            ((52, 28), (70, 38), (76, 54)),
        ):
            line(points, "#dfbc88", 2)
        ellipse((39, 55, 58, 68), "#77b9a5")
        line(((46, 58), (49, 64), (53, 58)), "#e1f5d0", 1)
        line(((19, 79), (77, 79)), "#c99a61", 1)
    elif name == "阿绫彩蛋":
        ellipse((22, 9, 75, 86), "#f6c6b8", "#df9588", 2)
        draw.arc(
            box((23, 18, 74, 50)), start=0, end=180, fill="#fff1da", width=8 * scale
        )
        draw.arc(
            box((21, 39, 76, 72)), start=0, end=180, fill="#e37b7d", width=9 * scale
        )
        line(((32, 20), (29, 31)), "#ffe9df", 3)
        _star(draw, (50 * scale, 51 * scale), 12 * scale, "#fff2bd", "#d69167")
        polygon(((49, 74), (40, 89), (50, 84), (58, 90), (58, 75)), "#d95f5e")
        ellipse((44, 72, 58, 82), "#f4b9ad")
    else:
        colors = {
            "鲈鱼": ("#7cb6c5", "#427e96"),
            "草鱼": ("#83b994", "#4b8b6b"),
            "石斑鱼": ("#dda28c", "#a8736d"),
            "鲤鱼": ("#f3ae68", "#d9814d"),
            "金枪鱼": ("#77a5d1", "#4c739d"),
            "咸鱼": ("#aabac1", "#7c929f"),
        }
        body, fin = colors.get(name, colors["鲈鱼"])
        polygon(((65, 42), (88, 26), (84, 49), (89, 71), (64, 59)), fin)
        polygon(((35, 34), (45, 20), (59, 36)), fin)
        polygon(((39, 63), (51, 78), (59, 61)), fin)
        ellipse((11, 31, 76, 69), body, fin, 2)
        draw.arc(
            box((17, 38, 68, 68)), start=0, end=170, fill="#daecea", width=2 * scale
        )
        draw.arc(box((16, 35, 40, 65)), start=285, end=75, fill=fin, width=2 * scale)
        polygon(((45, 48), (57, 53), (44, 60)), fin)
        if name == "咸鱼":
            line(((22, 41), (29, 48)), "#4b6573", 2)
            line(((22, 48), (29, 41)), "#4b6573", 2)
        else:
            ellipse((23, 41, 29, 47), "#21485b")
            ellipse((23, 41, 25, 43), "#ffffff")
        if name == "石斑鱼":
            for x, y in ((42, 41), (52, 38), (61, 44), (57, 60), (41, 61)):
                ellipse((x, y, x + 4, y + 4), fin)
        line(((10, 51), (18, 52)), fin, 1)
    return icon.resize((size, size), Image.Resampling.LANCZOS)


def _badge(draw, rect, rarity, font):
    background, border, foreground = RARITIES.get(rarity, RARITIES["白"])
    x1, y1, x2, y2 = rect
    draw.rounded_rectangle(rect, radius=12, fill=background, outline=border)
    if rarity == "炫彩":
        for index, color in enumerate(("#e79fbf", "#e9c27f", "#91cbbc", "#8abbdc")):
            draw.line(
                (x1 + 10 + index * 14, y2 - 4, x1 + 22 + index * 14, y2 - 4),
                fill=color,
                width=2,
            )
    draw.text(
        ((x1 + x2) / 2, (y1 + y2) / 2 - 1),
        rarity,
        font=font,
        fill=foreground,
        anchor="mm",
    )


def _header(image, draw, owner, total, species_count, rarity_counts, fonts):
    for y in range(345):
        progress = y / 344
        color = tuple(
            round(start + (end - start) * progress)
            for start, end in zip((214, 246, 248), (241, 250, 251), strict=True)
        )
        draw.line((0, y, WIDTH, y), fill=color)
    draw.rectangle((0, 0, WIDTH, 5), fill="#53bfc6")
    draw.rectangle((0, 0, 178, 5), fill=RED)
    draw.ellipse((866, -92, 1192, 217), fill="#c7edf0")
    draw.ellipse((940, -34, 1156, 182), outline="#b3e3e7", width=2)
    draw.text(
        (46, 29), "ALING'S FISHING JOURNAL", font=fonts[17], fill="#4d8c96", anchor="lt"
    )
    draw.text((42, 60), "阿绫摸鱼 · 鱼库", font=fonts[46], fill=INK, anchor="lt")
    owner_text = _fit(draw, display_name(owner) + " 的鱼库", fonts[24], 765)
    draw.text((46, 126), owner_text, font=fonts[24], fill="#497785", anchor="lt")
    draw.line(((925, 24), (963, 47), (983, 95)), fill="#5c929c", width=2)
    draw.ellipse((976, 83, 990, 103), fill="#ffffff", outline=RED, width=2)
    draw.pieslice((976, 83, 990, 103), 0, 180, fill=RED)
    fish = _icon("鲤鱼", 110)
    image.paste(fish, (955, 44), fish)
    for x, y, radius in ((911, 91, 7), (1057, 40, 5), (1043, 125, 4)):
        draw.ellipse(
            (x - radius, y - radius, x + radius, y + radius), outline="#7bbdc7", width=2
        )
    draw.rounded_rectangle(
        (44, 173, 1076, 259), radius=20, fill="#ffffff", outline="#c9e7e9"
    )
    for x, label, value in (
        (68, "累计捕获", _count(total)),
        (326, "已集物种", _count(species_count)),
    ):
        draw.text((x, 186), label, font=fonts[18], fill=MUTED, anchor="lt")
        draw.text((x, 213), value, font=fonts[32], fill=INK, anchor="lt")
    draw.line((292, 192, 292, 241), fill="#d9ecee", width=2)
    draw.line((548, 192, 548, 241), fill="#d9ecee", width=2)
    draw.text(
        (579, 191), "把好运收进小小鱼库", font=fonts[22], fill="#327b86", anchor="lt"
    )
    draw.text(
        (579, 227), "每一次摸鱼，都值得收藏", font=fonts[18], fill=MUTED, anchor="lt"
    )
    chip_width = (WIDTH - 2 * MARGIN - 4 * 10) / 5
    for index, rarity in enumerate(RARITIES):
        x = MARGIN + index * (chip_width + 10)
        background, border, foreground = RARITIES[rarity]
        draw.rounded_rectangle(
            (x, 276, x + chip_width, 324), radius=14, fill=background, outline=border
        )
        _star(draw, (x + 20, 300), 7, foreground)
        draw.text((x + 36, 300), rarity, font=fonts[20], fill=foreground, anchor="lm")
        draw.text(
            (x + chip_width - 15, 300),
            _count(rarity_counts.get(rarity, 0)),
            font=fonts[20],
            fill=foreground,
            anchor="rm",
        )


def _paste_cover(image, cover, x, y, width, height, veil=198):
    """Fill a rounded card with a cover-cropped photo and a readable veil."""
    photo = cover.resize((max(1, width), max(1, height)), Image.Resampling.LANCZOS)
    layer = photo.convert("RGBA")
    wash = Image.new("RGBA", layer.size, (255, 255, 255, veil))
    composed = Image.alpha_composite(layer, wash).convert("RGB")
    mask = Image.new("L", (max(1, width), max(1, height)), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, width - 1, height - 1), radius=20, fill=255
    )
    image.paste(composed, (x, y), mask)


_EGG_CACHE = {}
_AVATAR_CACHE = {}


def _load_egg_image(configured_path):
    """Load and cover-crop the egg card photo, or return None when unusable."""
    if not configured_path:
        return None
    path = Path(configured_path).expanduser()
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    if key in _EGG_CACHE:
        return _EGG_CACHE[key]
    try:
        with Image.open(path) as source:
            photo = source.convert("RGB")
            ratio = max(506 / photo.width, CARD_HEIGHT / photo.height)
            target = (
                max(1, round(photo.width * ratio)),
                max(1, round(photo.height * ratio)),
            )
            photo = photo.resize(target, Image.Resampling.LANCZOS)
            left = (photo.width - 506) // 2
            top = (photo.height - CARD_HEIGHT) // 2
            cover = photo.crop((left, top, left + 506, top + CARD_HEIGHT))
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    _EGG_CACHE[key] = cover
    return cover


def _load_avatar(configured_path, size=82):
    """Load a square avatar cropped around the centre, or None when unusable."""
    if not configured_path:
        return None
    path = Path(configured_path).expanduser()
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (str(path.resolve()), stat.st_mtime_ns, stat.st_size, size)
    if key in _AVATAR_CACHE:
        return _AVATAR_CACHE[key]
    try:
        with Image.open(path) as source:
            image = source.convert("RGBA")
            side = min(image.width, image.height)
            left = (image.width - side) // 2
            top = (image.height - side) // 2
            image = image.crop((left, top, left + side, top + side))
            avatar = image.resize((size, size), Image.Resampling.LANCZOS)
            mask = Image.new("L", (size, size), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
            avatar.putalpha(mask)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    _AVATAR_CACHE[key] = avatar
    return avatar


def _card(image, draw, record, x, y, width, fonts, cover=None, avatar=None, plate=None):
    name = display_name(record.get("name", ""), "未知收藏")
    rarity = str(record.get("rarity", "白"))
    if rarity not in RARITIES:
        rarity = "白"
    tint, border, foreground = RARITIES[rarity]
    card_plate = plate or "#ffffff"
    on_color = plate is not None
    draw.rounded_rectangle(
        (x, y + 3, x + width, y + CARD_HEIGHT + 3), radius=20, fill="#dfedef"
    )
    draw.rounded_rectangle(
        (x, y, x + width, y + CARD_HEIGHT), radius=20, fill=card_plate, outline=border
    )
    if cover is not None:
        # The egg card uses the photo as its plate and keeps no avatar.
        _paste_cover(image, cover, round(x), round(y), round(width), CARD_HEIGHT)
        draw.rounded_rectangle(
            (x + 1, y + 23, x + 5, y + CARD_HEIGHT - 23), radius=2, fill=border
        )
        text_left = x + 26
        text_width = width - 132
    else:
        draw.rounded_rectangle(
            (x + 1, y + 23, x + 5, y + CARD_HEIGHT - 23), radius=2, fill=border
        )
        draw.ellipse((x + 15, y + 25, x + 101, y + 111), fill=tint)
        icon = avatar if avatar is not None else _icon(name, 82)
        image.paste(icon, (round(x + 17), round(y + 28)), icon)
        text_left = x + 112
        text_width = width - 218
    draw.text(
        (text_left, y + 19),
        _fit(draw, name, fonts[26], text_width),
        font=fonts[26],
        fill="#0f3546" if on_color else INK,
        anchor="lt",
    )
    _badge(draw, (x + width - 86, y + 20, x + width - 17, y + 53), rarity, fonts[18])
    stars = min(max(int(record.get("stars", 1)), 1), MAX_STARS)
    for index in range(MAX_STARS):
        _star(
            draw,
            (text_left + 9 + index * 17, y + 68),
            7,
            "#e4b153" if index < stars else ("#3f8fb8" if on_color else "#e1ebee"),
        )
    size = display_name(
        record.get("size_text", "收藏品 · 不计尺寸"), "收藏品 · 不计尺寸"
    )
    weight = display_name(record.get("weight_text", ""), "")
    if weight:
        size = f"{size} · {weight}"
    draw.text(
        (text_left, y + 86),
        _fit(draw, size, fonts[21], width - 132),
        font=fonts[21],
        fill="#1b4a63" if on_color else "#4d7483",
        anchor="lt",
    )
    caught_at = display_name(record.get("caught_at", ""), "时间未知")
    draw.text(
        (text_left, y + 124),
        _fit(draw, caught_at, fonts[17], width - 132),
        font=fonts[17],
        fill="#1d5266" if on_color else MUTED,
        anchor="lt",
    )
    if cover is None:
        identifier = "#" + str(record.get("id", "?"))[:12]
        draw.text(
            (x + 58, y + 129),
            _fit(draw, identifier, fonts[17], 90),
            font=fonts[17],
            fill=foreground,
            anchor="mt",
        )


def _wrap(draw, text, font, width):
    lines = []
    line = ""
    for character in text:
        if line and draw.textlength(line + character, font=font) > width:
            lines.append(line)
            line = character
        else:
            line += character
    if line:
        lines.append(line)
    return lines or [""]


def render_help(title, sections, font_path="", quote="") -> bytes:
    """Render the help booklet image; sections are (heading, rows) pairs."""
    if not title.strip() or not sections:
        raise ValueError("帮助图片需要标题和至少一个条目。")
    font_file = str(find_font(font_path))
    fonts = {
        size: ImageFont.truetype(font_file, size)
        for size in (17, 18, 20, 22, 24, 28, 32, 44)
    }
    measure = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    body_width = WIDTH - 2 * MARGIN - 96
    blocks = []
    top = 208
    for heading, rows in sections:
        body = [
            line for row in rows for line in _wrap(measure, row, fonts[22], body_width)
        ]
        height = 76 + len(body) * 38
        blocks.append((top, height, heading, body))
        top += height + 16
    quote = str(quote or "").strip() or "发「摸鱼」开始，发「鱼库」看收藏。"
    footer_lines = _wrap(measure, quote, fonts[18], body_width)
    footer_top = top + 12
    height = footer_top + 40 + len(footer_lines) * 30 + 30
    if height > MAX_IMAGE_HEIGHT:
        raise ValueError("帮助图片超过尺寸上限。")
    image = Image.new("RGB", (WIDTH, height), "#f1fafb")
    draw = ImageDraw.Draw(image)
    for y in range(180):
        progress = y / 179
        color = tuple(
            round(start + (end - start) * progress)
            for start, end in zip((214, 246, 248), (241, 250, 251), strict=True)
        )
        draw.line((0, y, WIDTH, y), fill=color)
    draw.rectangle((0, 0, WIDTH, 5), fill="#53bfc6")
    draw.rectangle((0, 0, 178, 5), fill=RED)
    draw.ellipse((880, -110, 1200, 190), fill="#c7edf0")
    draw.text(
        (46, 34), "ALING'S FISHING GUIDE", font=fonts[17], fill="#4d8c96", anchor="lt"
    )
    draw.text((42, 62), title, font=fonts[44], fill=INK, anchor="lt")
    draw.text(
        (46, 130),
        "摸一摸，看看今天水里藏着什么",
        font=fonts[22],
        fill="#497785",
        anchor="lt",
    )
    fish = _icon("鲤鱼", 96)
    image.paste(fish, (952, 46), fish)
    for top, height, heading, body in blocks:
        draw.rounded_rectangle(
            (MARGIN, top, WIDTH - MARGIN, top + height),
            radius=20,
            fill="#ffffff",
            outline="#d6e8eb",
        )
        draw.rounded_rectangle(
            (MARGIN + 1, top + 22, MARGIN + 5, top + height - 22), radius=2, fill=RED
        )
        draw.text(
            (MARGIN + 28, top + 18),
            heading,
            font=fonts[28],
            fill="#147dae",
            anchor="lt",
        )
        y = top + 62
        for line in body:
            draw.text(
                (MARGIN + 28, y), line, font=fonts[22], fill="#2c5566", anchor="lt"
            )
            y += 38
    draw.text((MARGIN, footer_top), "随机一言", font=fonts[20], fill=RED, anchor="lt")
    y = footer_top + 34
    for line in footer_lines:
        draw.text((MARGIN, y), line, font=fonts[18], fill=MUTED, anchor="lt")
        y += 30
    buffer = BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    data = buffer.getvalue()
    if len(data) > MAX_PNG_BYTES:
        raise ValueError("帮助图片超过文件大小上限。")
    return data


def _rainbow_bar(draw, box, radius=0, alpha=None):
    x1, y1, x2, y2 = box
    step = (x2 - x1) / len(RAINBOW)
    for index, color in enumerate(RAINBOW):
        left = x1 + index * step
        fill = getrgb(color) + (alpha,) if alpha is not None else color
        draw.rectangle((left, y1, left + step + 1, y2), fill=fill)
    if radius:
        draw.rounded_rectangle(box, radius=radius, outline="#ffffff", width=2)


_BACKDROP_CACHE = {}


def _load_backdrop(configured_path, width, height):
    """Cover-crop the configured photo to the whole card, or return None."""
    if not configured_path:
        return None
    path = Path(configured_path).expanduser()
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (str(path.resolve()), stat.st_mtime_ns, stat.st_size, width, height)
    if key in _BACKDROP_CACHE:
        return _BACKDROP_CACHE[key]
    try:
        with Image.open(path) as source:
            photo = source.convert("RGB")
            ratio = max(width / photo.width, height / photo.height)
            target = (
                max(1, round(photo.width * ratio)),
                max(1, round(photo.height * ratio)),
            )
            photo = photo.resize(target, Image.Resampling.LANCZOS)
            left = (photo.width - width) // 2
            top = (photo.height - height) // 2
            backdrop = photo.crop((left, top, left + width, top + height))
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    _BACKDROP_CACHE[key] = backdrop
    return backdrop


def _backdrop_ready(configured_path):
    """Return True when the photo exists and can be decoded."""
    if not configured_path:
        return False
    try:
        with Image.open(Path(configured_path).expanduser()) as source:
            source.verify()
    except (OSError, ValueError, Image.DecompressionBombError):
        return False
    return True


def render_catch(
    name,
    rarity,
    stars,
    size_text,
    reply_text,
    font_path="",
    background_path="",
    avatar_path="",
    show_avatar=True,
    background_color="",
    show_chip=True,
) -> bytes:
    """Render one catch as a rarity-themed card with an avatar and backdrop."""
    label = display_name(name, "未知收藏")
    theme = CATCH_THEMES.get(str(rarity))
    rarity = str(rarity) if theme else "白"
    base, accent, soft = CATCH_THEMES[rarity]
    stars = min(max(int(stars), 1), MAX_STARS)
    size = display_name(size_text, "收藏品 · 不计尺寸")
    body = str(reply_text or "").strip() or label
    try:
        plate = getrgb(str(background_color).strip()) if background_color else None
    except ValueError:
        plate = None

    font_file = str(find_font(font_path))
    fonts = {
        value: ImageFont.truetype(font_file, value)
        for value in (18, 20, 22, 24, 26, 34, 44, 52)
    }
    measure = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    inner = CATCH_WIDTH - 2 * MARGIN - 88
    lines = [
        line
        for paragraph in body.splitlines()
        for line in _wrap(measure, paragraph, fonts[26], inner)
    ] or [label]

    avatar_size = 104
    photo = _backdrop_ready(background_path)
    chip_top = 196
    compact = photo or not show_chip
    quote_top = 200 if compact else chip_top + 132
    quote_height = 44 + len(lines) * 46
    footer_top = quote_top + quote_height + 30
    # Keep the footer line close to the bottom edge.
    height = footer_top + 26 + 16

    image = Image.new("RGBA", (CATCH_WIDTH, height), (255, 255, 255, 255))
    draw = ImageDraw.Draw(image, "RGBA")
    backdrop = _load_backdrop(background_path, CATCH_WIDTH, height) if photo else None
    photo = backdrop is not None
    if photo:
        # The egg card shows the whole photo; text sits on it with a red outline.
        image.alpha_composite(backdrop.convert("RGBA"))
        image.alpha_composite(
            Image.new("RGBA", (CATCH_WIDTH, height), (255, 255, 255, 46))
        )
        draw = ImageDraw.Draw(image, "RGBA")
    else:
        if plate is not None:
            draw.rectangle((0, 0, CATCH_WIDTH, height), fill=plate + (255,))
        else:
            for y in range(height):
                progress = min(1.0, y / 299)
                color = tuple(
                    round(start + (end - start) * progress)
                    for start, end in zip(getrgb(soft), (255, 255, 255), strict=True)
                )
                draw.line((0, y, CATCH_WIDTH, y), fill=color)
            draw.ellipse((CATCH_WIDTH - 210, -130, CATCH_WIDTH + 130, 210), fill=base)
            draw.ellipse(
                (CATCH_WIDTH - 150, -70, CATCH_WIDTH + 70, 150),
                outline=accent,
                width=2,
            )
    if rarity == "炫彩":
        _rainbow_bar(draw, (0, 0, CATCH_WIDTH, 8))
    else:
        draw.rectangle((0, 0, CATCH_WIDTH, 8), fill=accent)
    if show_avatar:
        avatar = _load_avatar(avatar_path, avatar_size) if avatar_path else None
        if avatar is None:
            avatar = _icon(label, avatar_size)
        avatar_box = (MARGIN, 40, MARGIN + avatar_size, 40 + avatar_size)
        draw.ellipse(
            (
                avatar_box[0] - 4,
                avatar_box[1] - 4,
                avatar_box[2] + 4,
                avatar_box[3] + 4,
            ),
            fill="#ffffff",
        )
        image.paste(avatar, (avatar_box[0], avatar_box[1]), avatar)
        draw.ellipse(
            (
                avatar_box[0] - 4,
                avatar_box[1] - 4,
                avatar_box[2] + 4,
                avatar_box[3] + 4,
            ),
            outline=accent,
            width=3,
        )
        title_left = MARGIN + avatar_size + 24
    else:
        title_left = MARGIN + 20
    outline = {"stroke_width": 2, "stroke_fill": "#EE0000"} if photo else {}
    header_anchor = "rt" if photo else "lt"
    header_x = CATCH_WIDTH - MARGIN if photo else title_left
    header_width = CATCH_WIDTH - 2 * MARGIN
    draw.text(
        (header_x, 44),
        "ALING'S CATCH",
        font=fonts[18],
        fill="#ffffff" if photo else accent,
        anchor=header_anchor,
        **outline,
    )
    draw.text(
        (header_x, 68),
        _fit(
            draw,
            label,
            fonts[44],
            header_width if photo else CATCH_WIDTH - title_left - MARGIN,
        ),
        font=fonts[44],
        fill="#ffffff" if photo else INK,
        anchor=header_anchor,
        **outline,
    )
    draw.text(
        (header_x, 128),
        _fit(
            draw,
            size,
            fonts[24],
            header_width if photo else CATCH_WIDTH - title_left - MARGIN,
        ),
        font=fonts[24],
        fill="#ffffff" if photo else "#3f6675",
        anchor=header_anchor,
        **outline,
    )
    if not photo and show_chip:
        chip = (MARGIN, chip_top, CATCH_WIDTH - MARGIN, chip_top + 104)
        if rarity == "炫彩":
            _rainbow_bar(draw, chip, radius=22)
        else:
            draw.rounded_rectangle(chip, radius=22, fill=accent)
        draw.text(
            (MARGIN + 30, chip_top + 52),
            f"{rarity} · {'★' * stars}",
            font=fonts[34],
            fill="#ffffff",
            anchor="lm",
        )
        # Only the stars actually earned are drawn; the cap stays hidden.
        for index in range(stars):
            _star(
                draw,
                (CATCH_WIDTH - MARGIN - 48 - index * 32, chip_top + 52),
                12,
                "#fff3d6",
            )
    if not photo:
        draw.rounded_rectangle(
            (MARGIN, quote_top, CATCH_WIDTH - MARGIN, quote_top + quote_height),
            radius=20,
            fill="#ffffff",
            outline=soft if rarity != "白" else "#d6e8eb",
        )
        draw.rounded_rectangle(
            (MARGIN + 1, quote_top + 22, MARGIN + 7, quote_top + quote_height - 22),
            radius=3,
            fill=accent,
        )
    y = quote_top + 34
    for line in lines:
        draw.text(
            (MARGIN + 40, y),
            line,
            font=fonts[26],
            fill="#ffffff" if photo else "#2c5566",
            anchor="lt",
            **outline,
        )
        y += 46
    footer_outline = {"stroke_width": 2, "stroke_fill": "#66ccff"} if photo else outline
    draw.text(
        (MARGIN, footer_top),
        "已收入鱼库 · 发送「鱼库」查看收藏",
        font=fonts[20],
        fill="#ffffff" if photo else MUTED,
        anchor="lt",
        **footer_outline,
    )
    buffer = BytesIO()
    image.convert("RGB").save(buffer, format="PNG", optimize=True)
    data = buffer.getvalue()
    if len(data) > MAX_PNG_BYTES:
        raise ValueError("摸鱼结果图片超过文件大小上限。")
    return data


def render_rainbow_board(
    platform_label,
    board,
    viewer_name,
    font_path="",
    species_names=None,
    background_path="",
) -> bytes:
    """Draw the five-star leaderboard with each player's rainbow species."""
    names = species_names or {}
    top = board.get("top") or []
    if len(top) > 50:
        raise ValueError("排行榜最多 50 人。")
    font_file = str(find_font(font_path))
    fonts = {
        size: ImageFont.truetype(font_file, size)
        for size in (18, 20, 22, 24, 26, 30, 34, 40, 48)
    }
    measure = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    row_width = WIDTH - 2 * MARGIN - 60
    rows = []
    top_pad = 250
    y = top_pad
    for index, entry in enumerate(top, start=1):
        label = display_name(entry.get("nickname") or entry.get("user_id"), "摸鱼人")
        detail_parts = []
        for key, amount in entry.get("species") or []:
            name = names.get(key, key)
            detail_parts.append(f"{name}×{amount}" if amount > 1 else name)
        detail = " · ".join(detail_parts[:4]) or "还没留下炫彩"
        if len(detail_parts) > 4:
            detail += f" 等 {len(detail_parts)} 种"
        detail_lines = _wrap(measure, detail, fonts[20], row_width - 150)
        height = 78 + len(detail_lines) * 30
        rows.append((index, y, height, label, entry.get("total", 0), detail_lines))
        y += height + 12
    if not top:
        empty_height = 180
    else:
        empty_height = 0
    footer_top = y + 8
    height = footer_top + 96 + 26
    if height > MAX_IMAGE_HEIGHT:
        raise ValueError("排行榜图片超过尺寸上限。")

    image = Image.new("RGBA", (WIDTH, height), (253, 246, 249, 255))
    draw = ImageDraw.Draw(image, "RGBA")
    backdrop = _load_backdrop(background_path, WIDTH, height)
    photo = backdrop is not None
    if photo:
        image.alpha_composite(backdrop.convert("RGBA"))
        image.alpha_composite(Image.new("RGBA", (WIDTH, height), (255, 255, 255, 132)))
        draw = ImageDraw.Draw(image, "RGBA")
    else:
        for line_y in range(210):
            progress = line_y / 209
            color = tuple(
                round(start + (end - start) * progress)
                for start, end in zip(getrgb("#fbe9f1"), (255, 255, 255), strict=True)
            )
            draw.line((0, line_y, WIDTH, line_y), fill=color)
    outline = {"stroke_width": 2, "stroke_fill": "#ffffff"} if photo else {}
    draw.rectangle((0, 0, WIDTH, 6), fill=RAINBOW[0])
    for index, color in enumerate(RAINBOW):
        draw.rectangle((index * WIDTH / 4, 0, (index + 1) * WIDTH / 4, 6), fill=color)
    draw.text(
        (MARGIN, 34),
        "ALING'S RAINBOW BOARD",
        font=fonts[18],
        fill="#b06a86",
        anchor="lt",
        **outline,
    )
    draw.text(
        (MARGIN - 4, 62),
        "炫彩排行榜",
        font=fonts[48],
        fill=INK,
        anchor="lt",
        **outline,
    )
    draw.text(
        (MARGIN, 132),
        f"平台：{display_name(platform_label, '未知平台')}",
        font=fonts[22],
        fill="#6b5560",
        anchor="lt",
        **outline,
    )
    draw.text(
        (MARGIN, 168),
        f"共 {board.get('total_players', 0)} 人摸到过炫彩 · 显示前 {len(top)} 名",
        font=fonts[20],
        fill=MUTED,
        anchor="lt",
        **outline,
    )
    if not top:
        draw.rounded_rectangle(
            (MARGIN, top_pad, WIDTH - MARGIN, top_pad + empty_height),
            radius=22,
            fill=(255, 255, 255, 236) if photo else "#ffffff",
            outline="#f0d6e2",
        )
        draw.text(
            (WIDTH / 2, top_pad + 52),
            "还没有人摸到炫彩",
            font=fonts[30],
            fill=INK,
            anchor="mt",
        )
        draw.text(
            (WIDTH / 2, top_pad + 104),
            "发「摸鱼」试试手气，第一名等你来拿",
            font=fonts[22],
            fill=MUTED,
            anchor="mt",
        )
    for index, row_y, row_height, label, total, detail_lines in rows:
        highlight = label == viewer_name and viewer_name
        row_fill = "#fff4f9" if highlight else "#ffffff"
        if photo:
            row_fill = (255, 244, 249, 240) if highlight else (255, 255, 255, 236)
        draw.rounded_rectangle(
            (MARGIN, row_y, WIDTH - MARGIN, row_y + row_height),
            radius=20,
            fill=row_fill,
            outline="#efc9da" if highlight else "#f0d6e2",
        )
        badge_color = RAINBOW[min(index - 1, len(RAINBOW) - 1)]
        draw.ellipse(
            (MARGIN + 18, row_y + 20, MARGIN + 66, row_y + 68), fill=badge_color
        )
        draw.text(
            (MARGIN + 42, row_y + 44),
            str(index),
            font=fonts[24],
            fill="#ffffff",
            anchor="mm",
        )
        draw.text(
            (MARGIN + 84, row_y + 18),
            _fit(draw, label, fonts[26], 360),
            font=fonts[26],
            fill=INK,
            anchor="lt",
        )
        draw.text(
            (WIDTH - MARGIN - 20, row_y + 20),
            f"{total} 条",
            font=fonts[26],
            fill="#b03a63",
            anchor="rt",
        )
        text_y = row_y + 58
        for line in detail_lines:
            draw.text(
                (MARGIN + 84, text_y), line, font=fonts[20], fill="#6b5560", anchor="lt"
            )
            text_y += 30
    draw.rounded_rectangle(
        (MARGIN, footer_top, WIDTH - MARGIN, footer_top + 88),
        radius=20,
        fill=(255, 255, 255, 236) if photo else "#ffffff",
        outline="#f0d6e2",
    )
    viewer = board.get("viewer")
    if viewer:
        mine = (
            f"你：第 {board.get('viewer_rank')} 名 · 炫彩 {viewer.get('total', 0)} 条"
        )
    else:
        mine = "你：还没摸到过炫彩，去试试手气吧"
    draw.text(
        (MARGIN + 24, footer_top + 18),
        _fit(draw, mine, fonts[24], WIDTH - 2 * MARGIN - 48),
        font=fonts[24],
        fill=INK,
        anchor="lt",
    )
    draw.text(
        (MARGIN + 24, footer_top + 52),
        "同平台账号跨群共享；发「炫彩排行 20」可指定人数",
        font=fonts[18],
        fill=MUTED,
        anchor="lt",
    )
    buffer = BytesIO()
    image.convert("RGB").save(buffer, format="PNG", optimize=True)
    data = buffer.getvalue()
    if len(data) > MAX_PNG_BYTES:
        raise ValueError("排行榜图片超过文件大小上限。")
    return data


def render_weight_board(
    platform_label,
    board,
    viewer_name,
    font_path="",
    species_names=None,
    background_path="",
) -> bytes:
    """Draw the heaviest-catch leaderboard: one fish per player."""
    names = species_names or {}
    top = board.get("top") or []
    if len(top) > 50:
        raise ValueError("排行榜最多 50 人。")
    font_file = str(find_font(font_path))
    fonts = {
        size: ImageFont.truetype(font_file, size)
        for size in (18, 20, 22, 24, 26, 30, 34, 40, 48)
    }
    measure = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    row_width = WIDTH - 2 * MARGIN - 60
    rows = []
    top_pad = 250
    y = top_pad
    for entry in top:
        label = display_name(entry.get("nickname") or entry.get("user_id"), "摸鱼人")
        fish = names.get(entry.get("species_key"), entry.get("species_key") or "未知")
        detail = f"{fish} · {entry.get('size_text', '')}"
        detail_lines = _wrap(measure, detail, fonts[20], row_width - 150)
        height = 78 + len(detail_lines) * 30
        rows.append((entry, y, height, label, detail_lines))
        y += height + 12
    empty_height = 180 if not top else 0
    footer_top = y + 8
    height = footer_top + 96 + 26
    if height > MAX_IMAGE_HEIGHT:
        raise ValueError("排行榜图片超过尺寸上限。")

    image = Image.new("RGBA", (WIDTH, height), (253, 246, 249, 255))
    draw = ImageDraw.Draw(image, "RGBA")
    backdrop = _load_backdrop(background_path, WIDTH, height)
    photo = backdrop is not None
    if photo:
        image.alpha_composite(backdrop.convert("RGBA"))
        image.alpha_composite(Image.new("RGBA", (WIDTH, height), (255, 255, 255, 132)))
        draw = ImageDraw.Draw(image, "RGBA")
    else:
        for line_y in range(210):
            progress = line_y / 209
            color = tuple(
                round(start + (end - start) * progress)
                for start, end in zip(getrgb("#e8f1fb"), (255, 255, 255), strict=True)
            )
            draw.line((0, line_y, WIDTH, line_y), fill=color)
    outline = {"stroke_width": 2, "stroke_fill": "#ffffff"} if photo else {}
    draw.rectangle((0, 0, WIDTH, 6), fill="#3f86cc")
    for index, color in enumerate(("#3f86cc", "#5f9fdc", "#63c2a8", "#7f56c9")):
        draw.rectangle((index * WIDTH / 4, 0, (index + 1) * WIDTH / 4, 6), fill=color)
    draw.text(
        (MARGIN, 34),
        "ALING'S HEAVIEST CATCH",
        font=fonts[18],
        fill="#3f6f9c",
        anchor="lt",
        **outline,
    )
    draw.text(
        (MARGIN - 4, 62),
        "体重榜",
        font=fonts[48],
        fill=INK,
        anchor="lt",
        **outline,
    )
    draw.text(
        (MARGIN, 132),
        f"平台：{display_name(platform_label, '未知平台')}",
        font=fonts[22],
        fill="#55687d",
        anchor="lt",
        **outline,
    )
    draw.text(
        (MARGIN, 168),
        f"共 {board.get('total_players', 0)} 人上榜 · 每人只显示最重的一条",
        font=fonts[20],
        fill=MUTED,
        anchor="lt",
        **outline,
    )
    if not top:
        draw.rounded_rectangle(
            (MARGIN, top_pad, WIDTH - MARGIN, top_pad + empty_height),
            radius=22,
            fill=(255, 255, 255, 236) if photo else "#ffffff",
            outline="#cfe0f0",
        )
        draw.text(
            (WIDTH / 2, top_pad + 52),
            "还没有人体重上榜",
            font=fonts[30],
            fill=INK,
            anchor="mt",
        )
        draw.text(
            (WIDTH / 2, top_pad + 104),
            "发「摸鱼」钓一条大的，第一名等你来拿",
            font=fonts[22],
            fill=MUTED,
            anchor="mt",
        )
    for entry, row_y, row_height, label, detail_lines in rows:
        highlight = label == viewer_name and viewer_name
        row_fill = "#eef6ff" if highlight else "#ffffff"
        if photo:
            row_fill = (238, 246, 255, 240) if highlight else (255, 255, 255, 236)
        draw.rounded_rectangle(
            (MARGIN, row_y, WIDTH - MARGIN, row_y + row_height),
            radius=20,
            fill=row_fill,
            outline="#cfe0f0",
        )
        badge_color = RAINBOW[min(entry.get("rank", 1) - 1, len(RAINBOW) - 1)]
        draw.ellipse(
            (MARGIN + 18, row_y + 20, MARGIN + 66, row_y + 68), fill=badge_color
        )
        draw.text(
            (MARGIN + 42, row_y + 44),
            str(entry.get("rank", "-")),
            font=fonts[24],
            fill="#ffffff",
            anchor="mm",
        )
        draw.text(
            (MARGIN + 84, row_y + 18),
            _fit(draw, label, fonts[26], 360),
            font=fonts[26],
            fill=INK,
            anchor="lt",
        )
        draw.text(
            (WIDTH - MARGIN - 20, row_y + 20),
            entry.get("weight_text", ""),
            font=fonts[26],
            fill="#1f5c8f",
            anchor="rt",
        )
        text_y = row_y + 58
        for line in detail_lines:
            draw.text(
                (MARGIN + 84, text_y), line, font=fonts[20], fill="#55687d", anchor="lt"
            )
            text_y += 30
    draw.rounded_rectangle(
        (MARGIN, footer_top, WIDTH - MARGIN, footer_top + 88),
        radius=20,
        fill=(255, 255, 255, 236) if photo else "#ffffff",
        outline="#cfe0f0",
    )
    viewer = board.get("viewer")
    if viewer:
        mine = (
            f"你：第 {board.get('viewer_rank')} 名 · "
            f"{names.get(viewer.get('species_key'), viewer.get('species_key') or '')}"
            f" {viewer.get('weight_text', '')}"
        )
    else:
        mine = "你：还没上体重榜，去钓一条大的吧"
    draw.text(
        (MARGIN + 24, footer_top + 18),
        _fit(draw, mine, fonts[24], WIDTH - 2 * MARGIN - 48),
        font=fonts[24],
        fill=INK,
        anchor="lt",
    )
    draw.text(
        (MARGIN + 24, footer_top + 52),
        "按单条最重排序；发「体重榜 20」可指定人数",
        font=fonts[18],
        fill=MUTED,
        anchor="lt",
    )
    buffer = BytesIO()
    image.convert("RGB").save(buffer, format="PNG", optimize=True)
    data = buffer.getvalue()
    if len(data) > MAX_PNG_BYTES:
        raise ValueError("排行榜图片超过文件大小上限。")
    return data


def _empty(image, draw, fonts):
    draw.rounded_rectangle(
        (44, CONTENT_TOP, 1076, CONTENT_TOP + 326),
        radius=24,
        fill="#ffffff",
        outline="#d6e8eb",
    )
    for name, x, y in (
        ("乌龟", 371, 416),
        ("鲤鱼", 489, 400),
        ("天依的小笼包", 607, 416),
    ):
        icon = _icon(name, 124)
        image.paste(icon, (x, y), icon)
    draw.arc((427, 515, 695, 556), 0, 180, fill="#b4dce1", width=3)
    draw.arc((453, 526, 669, 554), 0, 180, fill="#d5ebee", width=2)
    draw.text(
        (WIDTH / 2, 579),
        "鱼库还空着，先去摸一竿吧",
        font=fonts[30],
        fill=INK,
        anchor="mt",
    )
    draw.text(
        (WIDTH / 2, 634),
        "发送「摸鱼」，和阿绫一起把好运钓上来",
        font=fonts[22],
        fill=MUTED,
        anchor="mt",
    )


def _footer(draw, top, page, total_pages, fonts):
    draw.rounded_rectangle((44, top, 1076, top + 110), radius=20, fill="#e1f0f2")
    page_text = f"第 {page} / {total_pages} 页"
    draw.text(
        (66, top + 20),
        _fit(draw, page_text, fonts[22], 470),
        font=fonts[22],
        fill=RED,
        anchor="lt",
    )
    draw.text(
        (1054, top + 24),
        "按品质排序 · 同种星级高者在前",
        font=fonts[18],
        fill=MUTED,
        anchor="rt",
    )
    navigation = []
    if page > 1:
        navigation.append(f"上一页：鱼库 {page - 1}")
    if page < total_pages:
        navigation.append(f"下一页：鱼库 {page + 1}")
    navigation.append(
        "指定页：鱼库 N" if total_pages > 1 else "发送「鱼库 N」翻页，例如「鱼库 1」"
    )
    draw.text(
        (66, top + 66),
        _fit(draw, "    ·    ".join(navigation), fonts[20], 988),
        font=fonts[20],
        fill="#456d7a",
        anchor="lt",
    )


def render_inventory(
    owner: str,
    records: list[dict],
    *,
    page: int,
    total_pages: int,
    total: int,
    species_count: int,
    rarity_counts: dict[str, int],
    font_path: str = "",
    egg_image_path: str = "",
    bun_image_path: str = "",
    bun_background: str = "",
) -> bytes:
    """Render up to twenty caller-ordered records without touching runtime state."""
    if len(records) > MAX_RECORDS:
        raise ValueError(f"单张鱼库图片最多 {MAX_RECORDS} 条记录。")
    if (
        not isinstance(page, int)
        or not isinstance(total_pages, int)
        or not 1 <= page <= total_pages
    ):
        raise ValueError("鱼库页码必须在 1 到总页数之间。")
    if total < len(records) or not 0 <= species_count <= total:
        raise ValueError("鱼库总数或物种数量无效。")
    ordered_records = sorted(
        records,
        key=lambda record: str(record.get("caught_at", "")),
        reverse=True,
    )
    rows = (len(ordered_records) + 1) // 2
    body_height = rows * CARD_HEIGHT + max(0, rows - 1) * CARD_GAP if records else 326
    footer_top = CONTENT_TOP + body_height + 24
    height = footer_top + 110 + 28
    if height > MAX_IMAGE_HEIGHT:
        raise ValueError("鱼库图片超过尺寸上限。")
    font_file = str(find_font(font_path))
    fonts = {
        size: ImageFont.truetype(font_file, size)
        for size in (17, 18, 20, 21, 22, 24, 26, 30, 32, 46)
    }
    image = Image.new("RGB", (WIDTH, height), "#f1fafb")
    draw = ImageDraw.Draw(image)
    _header(image, draw, owner, total, species_count, rarity_counts, fonts)
    draw.text((44, 348), "我的收藏", font=fonts[24], fill=INK, anchor="lt")
    draw.text(
        (1076, 353), f"本页 {len(records)} 条", font=fonts[18], fill=MUTED, anchor="rt"
    )
    if records:
        card_width = (WIDTH - 2 * MARGIN - 20) // 2
        egg_cover = _load_egg_image(egg_image_path)
        bun_avatar = _load_avatar(bun_image_path)
        for index, record in enumerate(ordered_records):
            x = MARGIN + (index % 2) * (card_width + 20)
            y = CONTENT_TOP + (index // 2) * (CARD_HEIGHT + CARD_GAP)
            name = display_name(record.get("name", ""), "")
            cover = egg_cover if egg_cover is not None and name == EGG_NAME else None
            avatar = bun_avatar if bun_avatar is not None and name == BUN_NAME else None
            plate = bun_background if name == BUN_NAME and bun_background else None
            _card(
                image,
                draw,
                record,
                x,
                y,
                card_width,
                fonts,
                cover,
                avatar,
                plate,
            )
    else:
        _empty(image, draw, fonts)
    _footer(draw, footer_top, page, total_pages, fonts)
    buffer = BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    data = buffer.getvalue()
    if len(data) > MAX_PNG_BYTES:
        raise ValueError("鱼库图片超过文件大小上限。")
    return data
