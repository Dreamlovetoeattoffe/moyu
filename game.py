"""Fishing rules: weighted species table, size-driven stars, and messages."""

import random
import re
from dataclasses import dataclass

from .species import (
    FIXED_MAX_RARITY,
    PRICE_TIERS,
    SPECIAL_WEIGHTS,
    SPECIES_ROWS,
    TIERS,
)

COMMAND_PATTERN = (
    r"\A/?(?:摸鱼|鱼库|炫彩排行|炫彩榜|体重排行|体重榜)"
    r"(?:帮助)?(?:[ \t]+[^\r\n]*)?\Z"
)
PAGE_SIZE = 8
MAX_PAGE = 1_000_000
RAINBOW_DEFAULT = 10
RAINBOW_MAX = 50
RAINBOW_COMMANDS = {"炫彩排行", "炫彩榜"}
WEIGHT_COMMANDS = {"体重排行", "体重榜"}
ALL_COMMANDS = {"摸鱼", "鱼库"} | RAINBOW_COMMANDS | WEIGHT_COMMANDS

TIER_REPLIES = {
    "白": "摸到了{name}，小小一条也挺可爱。",
    "蓝": "摸到了{name}，手感不错。",
    "紫": "摸到了{name}，这条可不好碰。",
    "金": "摸到了{name}，今天手气真好。",
    "炫彩": "摸到了{name}，这条够吹一年。",
}
TIER_RANK = {"白": 1, "蓝": 2, "紫": 3, "金": 4, "炫彩": 5}
# 品质决定星级上限，星级不影响品质。
TIER_MAX_STARS = {"白": 3, "蓝": 5, "紫": 6, "金": 7, "炫彩": 8}
MAX_STARS = max(TIER_MAX_STARS.values())
QUALITIES = ("白", "蓝", "紫", "金", "炫彩")

# 体重按 W(g) = a × 体长(cm)³ 估算，a 随体型调整。
DEFAULT_WEIGHT_A = 0.012
WEIGHT_A_OVERRIDES = {
    # 细长型
    "hairtail": 0.002,
    "eel": 0.0018,
    "conger": 0.0022,
    "oarfish": 0.0025,
    "sawbelly": 0.0025,
    "anchovy": 0.006,
    "icefish": 0.004,
    "sardine": 0.008,
    "baitiao": 0.007,
    "maisui": 0.008,
    # 扁平或圆胖型
    "silver_pomfret": 0.022,
    "pomfret": 0.022,
    "flounder": 0.02,
    "halibut": 0.02,
    "tonguefish": 0.012,
    "crucian": 0.018,
    "bream": 0.02,
    "carp": 0.016,
    "grass_carp": 0.014,
    "bighead_carp": 0.016,
    "silver_carp": 0.012,
    "catfish": 0.01,
    "giant_catfish": 0.01,
    "snakehead": 0.012,
    "puffer": 0.025,
    # 大型海鱼
    "whale_shark": 0.013,
    "basking_shark": 0.011,
    "megamouth": 0.012,
    "bluefin_tuna": 0.02,
    "tuna": 0.018,
    "bigeye_tuna": 0.018,
    "swordfish": 0.012,
    "sailfish": 0.008,
    "manta": 0.012,
    "stingray": 0.012,
    "chinese_paddlefish": 0.01,
    "chinese_sturgeon": 0.01,
    "kaluga": 0.011,
    "dabry_sturgeon": 0.01,
    "hybrid_sturgeon": 0.012,
}
# 隐藏款：彩蛋不计体重，小笼包固定 712 吨。
NO_WEIGHT_KEYS = frozenset({"egg"})
FIXED_WEIGHT_G = {"bun": 712_000_000}


def weight_for(species, size_mm):
    """Estimate a plausible weight in grams for this catch."""
    if species.key in NO_WEIGHT_KEYS:
        return None
    if species.key in FIXED_WEIGHT_G:
        return FIXED_WEIGHT_G[species.key]
    if size_mm is None:
        return None
    length_cm = size_mm / 10
    factor = WEIGHT_A_OVERRIDES.get(species.key, DEFAULT_WEIGHT_A)
    return max(1, round(factor * length_cm**3))


def format_weight(weight_g) -> str:
    if not weight_g:
        return "不计体重"
    if weight_g >= 1_000_000:
        return f"{weight_g / 1_000_000:.2f} 吨"
    if weight_g >= 1000:
        return f"{weight_g / 1000:.2f} kg"
    return f"{weight_g} g"


def species_tier_rank(key) -> int:
    species = SPECIES_BY_KEY.get(key)
    return TIER_RANK.get(species.tier, 0) if species else 0


def quality_keys(quality) -> tuple[str, ...]:
    """Species keys belonging to one quality tier."""
    return tuple(s.key for s in SPECIES if s.tier == quality)


@dataclass(frozen=True)
class Rarity:
    stars: int
    name: str


def rarity_of(species, stars) -> Rarity:
    """Stars carry the count; the name always comes from the species quality."""
    return Rarity(int(stars), species.tier if species else "白")


@dataclass(frozen=True)
class Species:
    key: str
    name: str
    reply: str
    minimum_mm: int | None
    maximum_mm: int | None
    measurement: str = "体长"
    tier: str = "白"
    min_stars: int = 1
    max_stars: int = 2
    weight: int = 1
    custom_reply: bool = False


def _build_species():
    table = []
    for key, name, low, high, tier, measurement, reply in SPECIES_ROWS:
        tier = PRICE_TIERS.get(key, tier)
        tier_weight = TIERS[tier][2]
        weight = SPECIAL_WEIGHTS.get(key, tier_weight)
        table.append(
            Species(
                key,
                name,
                reply or TIER_REPLIES[tier].format(name=name),
                low,
                high,
                measurement,
                tier,
                1,
                TIER_MAX_STARS[tier],
                weight,
                custom_reply=reply is not None,
            )
        )
    return tuple(table)


SPECIES = _build_species()
SPECIES_BY_KEY = {species.key: species for species in SPECIES}
TOTAL_WEIGHT = sum(species.weight for species in SPECIES)


def stars_for_size(species: Species, size_mm: int) -> int:
    """Map a size inside the species range onto its quality star cap."""
    cap = species.max_stars
    if species.minimum_mm is None or species.maximum_mm is None:
        return cap
    span = species.maximum_mm - species.minimum_mm
    position = 0.0 if span <= 0 else (size_mm - species.minimum_mm) / span
    position = min(1.0, max(0.0, position))
    return min(cap, max(1, 1 + int(position * cap)))


def format_size(species: Species, size_mm: int | None) -> str:
    if size_mm is None:
        return "收藏品 · 不计尺寸"
    return f"{species.measurement} {size_mm / 10:.1f} cm"


@dataclass(frozen=True)
class Draw:
    species_key: str | None = None
    size_mm: int | None = None
    rarity_stars: int | None = None
    weight_g: int | None = None

    @property
    def species(self) -> Species | None:
        return SPECIES_BY_KEY[self.species_key] if self.species_key else None

    @property
    def quality(self) -> str | None:
        species = self.species
        return species.tier if species else None

    @property
    def rarity(self) -> Rarity | None:
        species = self.species
        if species is None or not self.rarity_stars:
            return None
        return rarity_of(species, self.rarity_stars)

    def reply(self) -> str:
        species, rarity = self.species, self.rarity
        if species is None or rarity is None:
            return "什么也没有摸到"
        return (
            f"{species.reply}\n"
            f"{format_size(species, self.size_mm)} · {format_weight(self.weight_g)}"
            f"｜{rarity.name} · {'★' * rarity.stars}\n"
            "已收入鱼库，发送「鱼库」查看收藏"
        )


def pick_species(roll: int) -> Species:
    """Pick the species owning a 1..TOTAL_WEIGHT roll."""
    if not 1 <= roll <= TOTAL_WEIGHT:
        raise ValueError("Species roll is outside the weight table")
    upper = 0
    for species in SPECIES:
        upper += species.weight
        if roll <= upper:
            return species
    raise AssertionError("Unreachable species roll")


def draw_catch(rng=None) -> Draw:
    rng = rng or random.SystemRandom()
    species = pick_species(rng.randint(1, TOTAL_WEIGHT))
    if species.minimum_mm is None or species.maximum_mm is None:
        return Draw(species.key, None, species.max_stars, weight_for(species, None))
    size = rng.randint(species.minimum_mm, species.maximum_mm)
    stars = (
        species.max_stars if is_fixed_max(species) else stars_for_size(species, size)
    )
    return Draw(species.key, size, stars, weight_for(species, size))


def is_fixed_max(species: Species) -> bool:
    return species.key in FIXED_MAX_RARITY


@dataclass(frozen=True)
class Command:
    action: str
    page: int = 1
    limit: int = RAINBOW_DEFAULT


def parse_command(text: str) -> Command | None:
    text = str(text).strip()
    if not re.fullmatch(COMMAND_PATTERN, text):
        return None
    parts = re.split(r"[ \t]+", text.removeprefix("/"), maxsplit=1)
    command = parts[0]
    argument = parts[1].strip() if len(parts) == 2 else ""
    help_suffix = command.endswith("帮助") and len(command) > 2
    if help_suffix:
        command = command[:-2]
    if command in ALL_COMMANDS and (help_suffix or argument == "帮助"):
        if argument and argument != "帮助":
            raise ValueError("发送「摸鱼帮助」查看玩法，不需要再加参数")
        return Command("help")
    if command == "摸鱼":
        if argument:
            raise ValueError("直接发送「摸鱼」即可，发送「摸鱼帮助」查看玩法")
        return Command("cast")
    if command in RAINBOW_COMMANDS or command in WEIGHT_COMMANDS:
        example = "炫彩排行" if command in RAINBOW_COMMANDS else "体重榜"
        if argument and (
            len(argument) > 2 or not argument.isascii() or not argument.isdecimal()
        ):
            raise ValueError(f"人数请填 1～50 的整数，例如「{example} 10」")
        limit = int(argument) if argument else RAINBOW_DEFAULT
        if not 1 <= limit <= RAINBOW_MAX:
            raise ValueError(f"排行榜人数须为 1～{RAINBOW_MAX}，例如「{example} 10」")
        action = "rainbow" if command in RAINBOW_COMMANDS else "weight"
        return Command(action, limit=limit)
    if argument and (
        len(argument) > 7 or not argument.isascii() or not argument.isdecimal()
    ):
        raise ValueError("页码请填正整数，例如「鱼库 2」")
    page = int(argument) if argument else 1
    if not 1 <= page <= MAX_PAGE:
        raise ValueError(f"页码须为 1～{MAX_PAGE} 的整数，例如「鱼库 2」")
    return Command("inventory", page)


HELP_TITLE = "阿绫摸鱼 · 玩法"
HELP_QUOTES = (
    "今天也摸到鱼了吗？没摸到也没关系，水里还有的是。",
    "运气这种东西，攒着攒着总会用上的。",
    "别急着把鱼库填满，慢慢来才好玩。",
    "咸鱼也是鱼，躺着也很了不起。",
    "听说红彤彤的鱼最容易被摸到，真的假的？",
    "摸鱼的时候，记得抬头看看天。",
    "每一次空手，都在为下一次好运让路。",
    "阿绫说，认真摸鱼的人运气都不会太差。",
    "鱼库再满，也别忘了跟朋友分享。",
    "今天的海风很温柔，适合摸一竿。",
)


STYLE_SAMPLE_KEYS = ("bass", "grass_carp", "grouper", "carp", "turtle")


def style_examples():
    """Return the author's own lines as few-shot samples for the LLM."""
    samples = []
    for key in STYLE_SAMPLE_KEYS:
        species = SPECIES_BY_KEY.get(key)
        if species is not None and species.custom_reply:
            samples.append(species.reply)
    return tuple(samples)


def help_sections(page_size=PAGE_SIZE):
    """Return the help booklet content, never naming the hidden prizes."""
    return (
        (
            "摸鱼",
            (
                "发送「摸鱼」摸一次：68% 摸到东西，32% 空手。",
                "摸到后会显示原话、实测尺寸和星级，并自动收入鱼库。",
                "每次摸鱼有 1 秒冷却，摸太快会提醒你先歇一下。",
                "也支持 /摸鱼，整句匹配，不用唤醒词。",
            ),
        ),
        (
            "鱼库",
            (
                f"「鱼库」查看自己的逐条收藏，最新在前，每页 {page_size} 条。",
                "「鱼库 2」翻到第 2 页，页码从 1 开始。",
                "同平台账号跨群共享；空手不会进入鱼库。",
            ),
        ),
        (
            "星级与体长",
            (
                "一共约一百种鱼，品质按现实价位从白到炫彩分五档。",
                "同一种里，摸到的越长星级越高；小个头只能拿到低星。",
                "星级上限：白 3、蓝 5、紫 6、金 7、炫彩 8。",
                "星级只代表这条鱼的大小，不改变它的品质。",
            ),
        ),
        (
            "尺寸",
            (
                "按每种的现实大小范围随机，精确到 0.1 cm。",
                "量法随种类不同：有的量体长、叉长，有的量背甲长或直径。",
            ),
        ),
        (
            "炫彩排行",
            (
                "「炫彩排行」查看本平台摸到炫彩最多的人，默认前 10 名。",
                "「炫彩排行 20」指定人数，范围 1～50；也会显示你自己排第几。",
                "条数相同的人名次并列，先摸到的那个人排在前面。",
            ),
        ),
        (
            "体重榜",
            (
                "「体重榜」按每个人最重的一条鱼排名，默认前 10 名。",
                "每人只显示最重的那一条，不会列出多条；同重量按先摸到的靠前。",
            ),
        ),
        (
            "体重",
            (
                "每种鱼按体长估算体重，越长越重。",
                "个别收藏不计体重，或者按固定重量计算。",
            ),
        ),
        (
            "神秘大奖",
            (
                "偶尔会有神秘大奖上钩，摸到就是该品质的最高星级。",
                "至于里面是什么，就等你自己摸出来啦。",
            ),
        ),
        (
            "说明",
            ("收藏只增不减，也不设次数和冷却；发「摸鱼帮助」随时再看。",),
        ),
    )


def help_text(page_size=PAGE_SIZE):
    lines = [HELP_TITLE]
    for heading, rows in help_sections(page_size):
        lines.append(f"{heading}：{rows[0]}")
        lines.extend(rows[1:])
    return "\n".join(lines)
