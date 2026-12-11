"""AstrBot commands for Aling fishing and personal image inventories."""

import asyncio
import random
import secrets
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

from astrbot.api import AstrBotConfig, logger
from astrbot.api import message_components as Comp
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, StarTools

from .game import (
    COMMAND_PATTERN,
    HELP_QUOTES,
    HELP_TITLE,
    PAGE_SIZE,
    SPECIES,
    format_size,
    format_weight,
    help_sections,
    parse_command,
    style_examples,
)
from .rendering import (
    render_catch,
    render_help,
    render_inventory,
    render_rainbow_board,
    render_weight_board,
)
from .storage import FishingStore

PLUGIN_NAME = "astrbot_plugin_aling_fishing"
BEIJING = timezone(timedelta(hours=8), name="Asia/Shanghai")
DEFAULT_EGG_IMAGE = (
    r"C:\Users\Administrator\Pictures\94AC98830EBB572337A99BBA1FA9CAE4.jpg"
)
DEFAULT_BUN_IMAGE = r"C:\Users\Administrator\Pictures\xiaolongbao.png"
DEFAULT_RAINBOW_BACKGROUND = (
    r"C:\Users\Administrator\Pictures\D20F9859D8B5A6D9F3A1A78C181C6229.jpg"
)
DEFAULT_BUN_BACKGROUND = "#66ccff"
DEFAULT_CAST_INTERVAL = 1.0
CAST_COOLDOWN_TEXT = "摸太快啦，一秒只能摸一次，喘口气再来~"
LINE_CACHE_PER_KEY = 3
LINE_CACHE_KEYS = 500


def _style_prompt():
    """Build the persona prompt from the author's own sample lines."""
    samples = "\n".join(f"- {line}" for line in style_examples())
    return (
        "你是乐正绫，16 岁的高中生，元气、直率、爱开玩笑，说话像跟朋友聊天。\n"
        "现在你刚从水里摸上来一条鱼，要随口说一句感想。\n"
        "语气照着下面这些你自己的说法来，长短和口气都要像：\n"
        f"{samples}\n"
        "要求：一到两句中文，总长不超过 40 字；可以带 ~ ! 问句或（偷笑）（思索）这类小括号；"
        "不要引号、不要解释、不要复述尺寸和星级、不要提“作为AI”。"
    )


LLM_SYSTEM_PROMPT = _style_prompt()


def _hex_color(value, fallback):
    """Accept "#rgb" or "#rrggbb" and otherwise keep the bundled default."""
    text = str(value or "").strip()
    if len(text) in {4, 7} and text.startswith("#"):
        if all(character in "0123456789abcdefABCDEF" for character in text[1:]):
            return text
    return fallback


class _ReplyById(Comp.Reply):
    """Serialize only the received message ID for OneBot quoted replies."""

    def toDict(self) -> dict:
        return {"type": "reply", "data": {"id": str(self.id)}}


class AlingFishingPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config
        self.page_size = int(config.get("page_size", PAGE_SIZE))
        if not 4 <= self.page_size <= 20:
            raise ValueError("每页收藏数量须为 4～20")
        self.font_path = str(config.get("font_path", ""))
        egg_setting = config.get("egg_image_path", DEFAULT_EGG_IMAGE)
        self.egg_image_path = "" if egg_setting is None else str(egg_setting).strip()
        bun_setting = config.get("bun_image_path", DEFAULT_BUN_IMAGE)
        self.bun_image_path = "" if bun_setting is None else str(bun_setting).strip()
        background = config.get("bun_background", DEFAULT_BUN_BACKGROUND)
        self.bun_background = _hex_color(background, DEFAULT_BUN_BACKGROUND)
        backdrop = config.get("catch_background_path", DEFAULT_EGG_IMAGE)
        self.catch_background = "" if backdrop is None else str(backdrop).strip()
        self.use_llm_description = bool(config.get("use_llm_description", False))
        self.llm_timeout = float(config.get("llm_description_timeout", 4))
        rainbow = config.get("rainbow_background_path", DEFAULT_RAINBOW_BACKGROUND)
        self.rainbow_background = "" if rainbow is None else str(rainbow).strip()
        self.store = FishingStore(
            StarTools.get_data_dir(PLUGIN_NAME) / "fishing.sqlite3"
        )
        self._initialized = False
        self._initialize_lock = asyncio.Lock()
        self._terminated = False
        self._tasks: set[asyncio.Task] = set()
        try:
            self.cast_interval = max(0.0, float(config.get("cast_interval", 1)))
        except (TypeError, ValueError):
            self.cast_interval = DEFAULT_CAST_INTERVAL
        self._last_cast: dict[tuple[str, str], float] = {}
        self._line_cache: dict[tuple[str, int], list[str]] = {}

    async def _run(self, operation, *args, **kwargs):
        if self._terminated:
            raise RuntimeError("摸鱼插件已停止")
        task = asyncio.create_task(
            asyncio.to_thread(operation, *args, **kwargs), name=f"{PLUGIN_NAME}:work"
        )
        self._tasks.add(task)

        def finished(completed):
            self._tasks.discard(completed)
            if not completed.cancelled():
                completed.exception()

        task.add_done_callback(finished)
        # A cancelled event handler cannot stop a SQLite worker thread.
        return await asyncio.shield(task)

    async def initialize(self):
        async with self._initialize_lock:
            if not self._initialized and not self._terminated:
                await self._run(self.store.initialize)
                self._initialized = True

    async def terminate(self):
        self._terminated = True
        async with self._initialize_lock:
            if self._tasks:
                await asyncio.gather(*tuple(self._tasks), return_exceptions=True)
                self._tasks.clear()

    @staticmethod
    def _reply(event: AstrMessageEvent, text="", image=None, quote=True):
        components = []
        message_id = getattr(event.message_obj, "message_id", None)
        if quote and message_id is not None and str(message_id):
            components.append(_ReplyById(id=str(message_id)))
        if text:
            components.append(Comp.Plain(text))
        if image is not None:
            components.append(Comp.Image.fromBytes(image))
        return event.chain_result(components)

    async def _describe_catch(self, event, species, size_text, rarity):
        """Ask the session LLM for one short line; empty string on any failure."""
        if not self.use_llm_description:
            return ""
        cache_key = (species.key, int(rarity.stars or 0))
        cached = self._line_cache.get(cache_key)
        if cached:
            line = random.choice(cached)
            cached.remove(line)
            cached.append(line)
            return line
        try:
            provider = self.context.get_using_provider(umo=event.unified_msg_origin)
        except Exception:
            logger.warning("阿绫摸鱼：当前会话没有可用的对话模型，改用内置文案")
            return ""
        if provider is None:
            return ""
        prompt = (
            f"刚摸上来一条{species.name}，{size_text}，"
            f"等级是{rarity.name}（{'★' * rarity.stars}）。"
            "随口说一句感想吧。"
        )
        try:
            response = await asyncio.wait_for(
                provider.text_chat(prompt=prompt, system_prompt=LLM_SYSTEM_PROMPT),
                timeout=self.llm_timeout,
            )
        except Exception:
            logger.warning("阿绫摸鱼：生成摸鱼文案失败，使用内置文案")
            return ""
        raw = str(getattr(response, "completion_text", "") or "")
        lines = [" ".join(line.split()) for line in raw.splitlines()]
        text = "\n".join(line for line in lines if line)[:80]
        text = text.strip("\"'“”‘’ ")[:80]
        if text:
            bucket = self._line_cache.setdefault(cache_key, [])
            bucket.append(text)
            del bucket[:-LINE_CACHE_PER_KEY]
            if len(self._line_cache) > LINE_CACHE_KEYS:
                self._line_cache.pop(next(iter(self._line_cache)))
        return text

    @staticmethod
    def _sender_names(event):
        """Return (qq_nickname, group_card) from the platform payload."""
        qq_name = str(event.get_sender_name() or "")
        card = ""
        raw = getattr(event.message_obj, "raw_message", None)
        sender = raw.get("sender") if isinstance(raw, dict) else None
        if isinstance(sender, dict):
            qq_name = str(sender.get("nickname") or qq_name)
            card = str(sender.get("card") or "")
        return qq_name, card

    @staticmethod
    def _group_id(event):
        return str(getattr(event.message_obj, "group_id", "") or "")

    def _throttled(self, platform, user_id):
        """True when this user already cast within the cooldown window."""
        if self.cast_interval <= 0:
            return False
        key = (platform, user_id)
        now = time.monotonic()
        last = self._last_cast.get(key)
        if last is not None and now - last < self.cast_interval:
            return True
        self._last_cast[key] = now
        if len(self._last_cast) > 5000:
            cutoff = now - 60
            self._last_cast = {
                key: stamp for key, stamp in self._last_cast.items() if stamp >= cutoff
            }
        return False

    def _log_failure(self):
        """Append the traceback to the first writable location we can find."""
        text = (
            f"[{datetime.now(BEIJING).isoformat(timespec='seconds')}]\n"
            f"{traceback.format_exc()}\n"
        )
        candidates = [self.store.path.with_name("last_error.log")]
        try:
            candidates.append(StarTools.get_data_dir(PLUGIN_NAME) / "last_error.log")
        except Exception:
            pass
        candidates.append(Path(__file__).resolve().parent / "last_error.log")
        for path in candidates:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("a", encoding="utf-8") as handle:
                    handle.write(text)
                return str(path)
            except Exception:
                continue
        return ""

    async def _catch_reply(self, event: AstrMessageEvent, draw):
        """Render a fresh catch as a rarity card; misses stay plain text."""
        species, rarity = draw.species, draw.rarity
        if species is None or rarity is None:
            return self._reply(event, text="什么也没有摸到", quote=False)
        size_text = (
            f"{format_size(species, draw.size_mm)} · {format_weight(draw.weight_g)}"
        )
        line = species.reply
        if not species.custom_reply:
            line = await self._describe_catch(event, species, size_text, rarity) or line
        is_egg = species.key == "egg"
        image = await self._run(
            render_catch,
            species.name,
            rarity.name,
            rarity.stars,
            size_text,
            line,
            self.font_path,
            # Only the egg card uses the personal backdrop, and it keeps no avatar.
            self.catch_background if is_egg else "",
            self.bun_image_path if species.key == "bun" else "",
            not is_egg,
            self.bun_background if species.key == "bun" else "",
            species.key != "bun",
        )
        return self._reply(event, image=image, quote=False)

    @filter.regex(COMMAND_PATTERN, priority=100)
    async def handle_command(self, event: AstrMessageEvent):
        """Handle whole-message fishing commands without requiring a wake prefix."""
        try:
            command = parse_command(event.get_message_str())
        except ValueError as exc:
            event.should_call_llm(False)
            yield self._reply(event, text=str(exc))
            event.stop_event()
            return
        if command is None:
            return
        event.should_call_llm(False)
        try:
            if command.action == "help":
                image = await self._run(
                    render_help,
                    HELP_TITLE,
                    help_sections(self.page_size),
                    self.font_path,
                    random.choice(HELP_QUOTES),
                )
                result = self._reply(event, image=image)
            else:
                await self.initialize()
                platform = str(
                    event.get_platform_id() or event.get_platform_name() or ""
                )
                user_id = str(event.get_sender_id() or "")
                if command.action == "cast":
                    message_id = getattr(event.message_obj, "message_id", None)
                    origin = str(event.unified_msg_origin)
                    event_key = (
                        f"message:{origin}:{message_id}"
                        if message_id is not None and str(message_id)
                        else f"event:{secrets.token_hex(16)}"
                    )
                    qq_name, card = self._sender_names(event)
                    if self._throttled(platform, user_id):
                        result = self._reply(
                            event, text=CAST_COOLDOWN_TEXT, quote=False
                        )
                    else:
                        cast = await self._run(
                            self.store.cast,
                            platform,
                            user_id,
                            event_key,
                            datetime.now(BEIJING),
                            None,
                            qq_name,
                            self._group_id(event),
                            card,
                        )
                        result = await self._catch_reply(event, cast.draw)
                elif command.action == "rainbow":
                    board = await self._run(
                        self.store.rainbow_board,
                        platform,
                        user_id,
                        command.limit,
                        self._group_id(event),
                    )
                    names = {species.key: species.name for species in SPECIES}
                    image = await self._run(
                        render_rainbow_board,
                        event.get_platform_name() or platform,
                        board,
                        str(event.get_sender_name() or user_id),
                        self.font_path,
                        names,
                        self.rainbow_background,
                    )
                    result = self._reply(event, image=image)
                elif command.action == "weight":
                    board = await self._run(
                        self.store.weight_board,
                        platform,
                        user_id,
                        command.limit,
                        self._group_id(event),
                    )
                    names = {species.key: species.name for species in SPECIES}
                    image = await self._run(
                        render_weight_board,
                        event.get_platform_name() or platform,
                        board,
                        str(event.get_sender_name() or user_id),
                        self.font_path,
                        names,
                        self.rainbow_background,
                    )
                    result = self._reply(event, image=image)
                else:
                    inventory = await self._run(
                        self.store.inventory,
                        platform,
                        user_id,
                        command.page,
                        self.page_size,
                    )
                    owner = str(event.get_sender_name() or user_id)
                    image = await self._run(
                        render_inventory,
                        owner,
                        [cast.as_card(BEIJING) for cast in inventory.records],
                        page=inventory.page,
                        total_pages=inventory.total_pages,
                        total=inventory.total,
                        species_count=inventory.species_count,
                        rarity_counts=inventory.rarity_counts,
                        font_path=self.font_path,
                        egg_image_path=self.egg_image_path,
                        bun_image_path=self.bun_image_path,
                        bun_background=self.bun_background,
                    )
                    result = self._reply(event, image=image)
        except ValueError as exc:
            result = self._reply(event, text=str(exc))
        except Exception as exc:
            logger.exception("阿绫摸鱼处理失败")
            self._log_failure()
            result = self._reply(
                event,
                text=(
                    f"鱼篓暂时卡住了（{type(exc).__name__}），稍后再试一次吧；"
                    "已保存的收藏不会丢失"
                ),
            )
        yield result
        # Yield before stopping so the response stage sends the result.
        event.stop_event()
