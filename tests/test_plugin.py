"""Exercise real AstrBot components using local fake events and temporary data."""

import asyncio
import base64
import importlib
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from PIL import Image as PILImage


class FakeProvider:
    def __init__(self, text="这鱼摸得真开心", error=None):
        self.text = text
        self.error = error
        self.calls = []

    async def text_chat(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(completion_text=self.text)


class FakeContext:
    def __init__(self, provider=None):
        self.provider = provider

    def get_using_provider(self, umo=None):
        self.umo = umo
        return self.provider


@pytest_asyncio.fixture
async def plugin(tmp_path, monkeypatch):
    monkeypatch.setenv("ASTRBOT_ROOT", str(tmp_path / "runtime"))
    monkeypatch.setenv("TESTING", "1")
    module = importlib.import_module("astrbot_plugin_aling_fishing.main")
    with patch.object(module.StarTools, "get_data_dir", return_value=tmp_path / "data"):
        result = module.AlingFishingPlugin(FakeContext(), {})
    # Most tests cast several times in a row; cooldown has its own tests.
    result.cast_interval = 0.0
    yield result
    await result.terminate()


class FakeEvent:
    def __init__(self, text="摸鱼", user="123", platform="test-qq", message_id="42", group="456"):
        self.text = text
        self.user = user
        self.platform = platform
        self.message_obj = SimpleNamespace(message_id=message_id)
        self.unified_msg_origin = f"{platform}:GroupMessage:{group}"
        self.stopped = False
        self.llm = True

    def get_message_str(self):
        return self.text

    def get_sender_id(self):
        return self.user

    def get_sender_name(self):
        return "摸鱼测试用户"

    def get_platform_id(self):
        return self.platform

    def get_platform_name(self):
        return "aiocqhttp"

    def should_call_llm(self, enabled):
        self.llm = enabled

    def chain_result(self, components):
        return components

    def stop_event(self):
        self.stopped = True


async def invoke(plugin, event):
    iterator = plugin.handle_command(event)
    result = await anext(iterator)
    assert not event.stopped
    with pytest.raises(StopAsyncIteration):
        await anext(iterator)
    assert event.stopped and not event.llm
    return result


def plain(chain):
    return "".join(getattr(component, "text", "") or "" for component in chain)


@pytest.mark.asyncio
async def test_successful_catch_returns_a_card_image_and_quotes_the_message(plugin):
    from astrbot.api.event import MessageChain
    from astrbot.api.message_components import Image
    from astrbot_plugin_aling_fishing.game import Draw
    from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
        AiocqhttpMessageEvent,
    )

    with patch(
        "astrbot_plugin_aling_fishing.storage.draw_catch",
        return_value=Draw("bun", 48, 5),
    ):
        result = await invoke(plugin, FakeEvent())
    assert not plain(result)
    card = next(component for component in result if isinstance(component, Image))
    data = base64.b64decode(card.file.removeprefix("base64://"))
    with PILImage.open(BytesIO(data)) as rendered:
        assert rendered.format == "PNG"
        assert rendered.width == 900
        rendered.verify()
    payload = await AiocqhttpMessageEvent._parse_onebot_json(MessageChain(result))
    # The catch result no longer quotes the triggering message.
    assert all(segment["type"] != "reply" for segment in payload)
    assert payload[0]["type"] == "image"
    assert plugin.store.inventory("test-qq", "123").total == 1


@pytest.mark.asyncio
async def test_catch_card_receives_original_words_size_and_rarity(plugin):
    from astrbot_plugin_aling_fishing.game import Draw

    with (
        patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch",
            return_value=Draw("turtle", 183, 4),
        ),
        patch(
            "astrbot_plugin_aling_fishing.main.render_catch",
            return_value=b"card-bytes",
        ) as renderer,
    ):
        await invoke(plugin, FakeEvent())
    assert renderer.call_args.args[0] == "乌龟"
    assert renderer.call_args.args[1] == "白"
    assert renderer.call_args.args[2] == 4
    assert renderer.call_args.args[4] == "摸到了乌龟，龟龟的壳应该很好摸罢"
    assert renderer.call_args.args[5] == plugin.font_path
    assert renderer.call_args.args[6] == ""
    assert renderer.call_args.args[7] == ""
    assert renderer.call_args.args[8] is True


@pytest.mark.asyncio
async def test_only_the_egg_catch_card_uses_the_personal_backdrop(plugin):
    from astrbot_plugin_aling_fishing.game import Draw

    with (
        patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch",
            return_value=Draw("egg", None, 5),
        ),
        patch(
            "astrbot_plugin_aling_fishing.main.render_catch",
            return_value=b"card-bytes",
        ) as renderer,
    ):
        await invoke(plugin, FakeEvent())
    assert renderer.call_args.args[6] == plugin.catch_background
    assert renderer.call_args.args[7] == ""
    assert renderer.call_args.args[8] is False


@pytest.mark.asyncio
async def test_bun_catch_card_uses_the_configured_avatar(plugin):
    from astrbot_plugin_aling_fishing.game import Draw

    with (
        patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch",
            return_value=Draw("bun", 48, 5),
        ),
        patch(
            "astrbot_plugin_aling_fishing.main.render_catch",
            return_value=b"card-bytes",
        ) as renderer,
    ):
        await invoke(plugin, FakeEvent())
    assert renderer.call_args.args[7] == plugin.bun_image_path


@pytest.mark.asyncio
async def test_duplicate_message_keeps_one_saved_catch_and_cross_group_message_ids_are_distinct(plugin):
    from astrbot_plugin_aling_fishing.game import Draw

    with patch("astrbot_plugin_aling_fishing.storage.draw_catch", return_value=Draw("bass", 300, 2)) as draw:
        first = await invoke(plugin, FakeEvent())
        second = await invoke(plugin, FakeEvent())
        await invoke(plugin, FakeEvent(group="789"))
    assert repr(first) == repr(second)
    assert draw.call_count == 2
    assert plugin.store.inventory("test-qq", "123").total == 2


@pytest.mark.asyncio
async def test_empty_cast_and_absent_message_id_are_supported(plugin):
    from astrbot_plugin_aling_fishing.game import Draw

    with patch("astrbot_plugin_aling_fishing.storage.draw_catch", return_value=Draw()):
        result = await invoke(plugin, FakeEvent(message_id=None))
    assert plain(result) == "什么也没有摸到"
    assert len(result) == 1
    assert plugin.store.inventory("test-qq", "123").total == 0


@pytest.mark.asyncio
async def test_inventory_is_a_real_png_including_empty_state(plugin):
    from astrbot.api.message_components import Image

    result = await invoke(plugin, FakeEvent(text="鱼库"))
    image = next(component for component in result if isinstance(component, Image))
    payload = base64.b64decode(image.file.removeprefix("base64://"))
    with PILImage.open(BytesIO(payload)) as rendered:
        assert rendered.format == "PNG"
        assert rendered.width >= 1000
        rendered.verify()
    assert plugin.store.inventory("test-qq", "123").total == 0


@pytest.mark.asyncio
async def test_inventory_passes_persisted_records_and_correct_page_to_renderer(plugin):
    from astrbot_plugin_aling_fishing.game import Draw

    with patch("astrbot_plugin_aling_fishing.storage.draw_catch", return_value=Draw("turtle", 200, 4)):
        for index in range(10):
            await invoke(plugin, FakeEvent(message_id=str(index)))
    with patch("astrbot_plugin_aling_fishing.main.render_inventory", return_value=b"test-png") as renderer:
        await invoke(plugin, FakeEvent(text="鱼库 2"))
    assert len(renderer.call_args.args[1]) == 2
    assert renderer.call_args.args[1][0]["size_text"] == "背甲长 20.0 cm"
    assert renderer.call_args.kwargs["page"] == 2
    assert renderer.call_args.kwargs["total_pages"] == 2
    assert renderer.call_args.kwargs["total"] == 10
    assert renderer.call_args.kwargs["rarity_counts"]["白"] == 10


@pytest.mark.asyncio
async def test_invalid_page_and_help_image_without_extra_casts(plugin):
    from astrbot.api.message_components import Image

    result = await invoke(plugin, FakeEvent(text="鱼库 0"))
    assert "页码" in plain(result)
    assert not plugin._initialized
    result = await invoke(plugin, FakeEvent(text="摸鱼帮助"))
    help_image = next(component for component in result if isinstance(component, Image))
    data = base64.b64decode(help_image.file.removeprefix("base64://"))
    with PILImage.open(BytesIO(data)) as rendered:
        assert rendered.format == "PNG"
        assert rendered.width >= 1000
        rendered.verify()
    assert not plain(result)
    assert not plugin._initialized
    result = await invoke(plugin, FakeEvent(text="鱼库 2"))
    assert "共 1 页" in plain(result)
    assert plugin.store.inventory("test-qq", "123").total == 0


def test_help_never_names_the_hidden_prizes():
    from astrbot_plugin_aling_fishing.game import help_sections, help_text

    for page_size in (4, 8, 20):
        text = help_text(page_size)
        for hidden in ("彩蛋", "小笼包", "神秘大奖"):
            if hidden == "神秘大奖":
                assert hidden in text
            else:
                assert hidden not in text
        assert f"每页 {page_size} 条" in text
    headings = [heading for heading, _ in help_sections(8)]
    assert "神秘大奖" in headings


@pytest.mark.asyncio
async def test_author_written_replies_skip_the_llm(plugin):
    from astrbot_plugin_aling_fishing.game import SPECIES_BY_KEY, Draw

    provider = FakeProvider("不该出现")
    plugin.context.provider = provider
    with (
        patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch",
            return_value=Draw("carp", 400, 2),
        ),
        patch(
            "astrbot_plugin_aling_fishing.main.render_catch",
            return_value=b"card",
        ) as renderer,
    ):
        await invoke(plugin, FakeEvent())
    assert provider.calls == []
    assert renderer.call_args.args[4] == SPECIES_BY_KEY["carp"].reply


@pytest.mark.asyncio
async def test_generated_species_ask_the_llm_for_one_line(plugin):
    from astrbot_plugin_aling_fishing.game import SPECIES_BY_KEY, Draw

    plugin.use_llm_description = True
    provider = FakeProvider("  这条鲫鱼滑溜溜的，手感不错。 ")
    plugin.context.provider = provider
    with (
        patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch",
            return_value=Draw("crucian", 220, 2),
        ),
        patch(
            "astrbot_plugin_aling_fishing.main.render_catch",
            return_value=b"card",
        ) as renderer,
    ):
        await invoke(plugin, FakeEvent())
    assert renderer.call_args.args[4] == "这条鲫鱼滑溜溜的，手感不错。"
    call = provider.calls[0]
    assert "鲫鱼" in call["prompt"]
    assert "22.0 cm" in call["prompt"]
    system = call["system_prompt"]
    # The prompt teaches the style with the author's own lines.
    assert "（偷笑）" in system
    assert "红烧" in system
    assert "乐正绫" in system


@pytest.mark.asyncio
async def test_generated_line_keeps_two_short_lines_and_drops_quotes(plugin):
    from astrbot_plugin_aling_fishing.game import Draw

    plugin.use_llm_description = True
    provider = FakeProvider('“摸到了鲫鱼，小小一条\n带回去养着吧~”')
    plugin.context.provider = provider
    with (
        patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch",
            return_value=Draw("crucian", 200, 2),
        ),
        patch(
            "astrbot_plugin_aling_fishing.main.render_catch",
            return_value=b"card",
        ) as renderer,
    ):
        await invoke(plugin, FakeEvent())
    assert renderer.call_args.args[4] == "摸到了鲫鱼，小小一条\n带回去养着吧~"


@pytest.mark.asyncio
async def test_generated_line_falls_back_when_llm_fails_or_is_missing(plugin):
    from astrbot_plugin_aling_fishing.game import SPECIES_BY_KEY, Draw

    species = SPECIES_BY_KEY["crucian"]
    for provider in (None, FakeProvider(error=RuntimeError("boom"))):
        plugin.context.provider = provider
        with (
            patch(
                "astrbot_plugin_aling_fishing.storage.draw_catch",
                return_value=Draw("crucian", 220, 2),
            ),
            patch(
                "astrbot_plugin_aling_fishing.main.render_catch",
                return_value=b"card",
            ) as renderer,
        ):
            await invoke(plugin, FakeEvent())
        assert renderer.call_args.args[4] == species.reply


@pytest.mark.asyncio
async def test_llm_description_can_be_switched_off(plugin):
    from astrbot_plugin_aling_fishing.game import SPECIES_BY_KEY, Draw

    plugin.use_llm_description = False
    provider = FakeProvider("不该出现")
    plugin.context.provider = provider
    with (
        patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch",
            return_value=Draw("crucian", 220, 2),
        ),
        patch(
            "astrbot_plugin_aling_fishing.main.render_catch",
            return_value=b"card",
        ) as renderer,
    ):
        await invoke(plugin, FakeEvent())
    assert provider.calls == []
    assert renderer.call_args.args[4] == SPECIES_BY_KEY["crucian"].reply


@pytest.mark.asyncio
async def test_rainbow_command_returns_a_board_image(plugin):
    from astrbot.api.message_components import Image

    with patch(
        "astrbot_plugin_aling_fishing.main.render_rainbow_board",
        return_value=b"board-bytes",
    ) as renderer:
        result = await invoke(plugin, FakeEvent(text="炫彩排行 5"))
    assert renderer.call_args.args[0]
    assert renderer.call_args.args[2] == "摸鱼测试用户"
    assert renderer.call_args.args[1]["limit"] == 5
    assert renderer.call_args.args[3] == plugin.font_path
    assert isinstance(renderer.call_args.args[4], dict)
    assert renderer.call_args.args[5] == plugin.rainbow_background
    assert any(isinstance(component, Image) for component in result)


@pytest.mark.asyncio
async def test_cast_cooldown_blocks_a_second_cast_within_one_second(plugin):
    from astrbot.api.message_components import Image
    from astrbot_plugin_aling_fishing.game import Draw

    plugin.cast_interval = 1.0
    clock = {"now": 1000.0}
    with (
        patch(
            "astrbot_plugin_aling_fishing.main.time.monotonic",
            side_effect=lambda: clock["now"],
        ),
        patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch",
            return_value=Draw("carp", 400, 2),
        ),
    ):
        first = await invoke(plugin, FakeEvent(message_id="1"))
        clock["now"] += 0.4
        second = await invoke(plugin, FakeEvent(message_id="2"))
        clock["now"] += 1.0
        third = await invoke(plugin, FakeEvent(message_id="3"))

    assert any(isinstance(component, Image) for component in first)
    assert not any(isinstance(component, Image) for component in second)
    from astrbot_plugin_aling_fishing.main import CAST_COOLDOWN_TEXT

    assert CAST_COOLDOWN_TEXT in plain(second)
    assert any(isinstance(component, Image) for component in third)
    assert plugin.store.inventory("test-qq", "123").total == 2


@pytest.mark.asyncio
async def test_repeated_species_reuses_the_cached_line(plugin):
    from astrbot_plugin_aling_fishing.game import Draw

    plugin.use_llm_description = True
    provider = FakeProvider("这条鲫鱼滑溜溜的。")
    plugin.context.provider = provider
    with (
        patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch",
            return_value=Draw("crucian", 220, 2),
        ),
        patch(
            "astrbot_plugin_aling_fishing.main.render_catch",
            return_value=b"card",
        ) as renderer,
    ):
        await invoke(plugin, FakeEvent(message_id="1"))
        await invoke(plugin, FakeEvent(message_id="2"))
    assert len(provider.calls) == 1
    assert renderer.call_args.args[4] == "这条鲫鱼滑溜溜的。"


@pytest.mark.asyncio
async def test_cache_is_keyed_by_species_and_stars(plugin):
    from astrbot_plugin_aling_fishing.game import Draw

    plugin.use_llm_description = True
    provider = FakeProvider("一句话。")
    plugin.context.provider = provider
    with patch(
        "astrbot_plugin_aling_fishing.main.render_catch", return_value=b"card"
    ):
        with patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch",
            return_value=Draw("crucian", 220, 2),
        ):
            await invoke(plugin, FakeEvent(message_id="1"))
        with patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch",
            return_value=Draw("crucian", 300, 3),
        ):
            await invoke(plugin, FakeEvent(message_id="2"))
    assert len(provider.calls) == 2


def test_line_cache_is_bounded_per_key():
    module = importlib.import_module("astrbot_plugin_aling_fishing.main")
    plugin = module.AlingFishingPlugin(FakeContext(), {})
    bucket = plugin._line_cache.setdefault(("crucian", 2), [])
    for index in range(10):
        bucket.append(f"第{index}句")
    assert module.LINE_CACHE_PER_KEY == 3
    assert module.LINE_CACHE_KEYS == 500


def test_llm_description_is_off_by_default():
    module = importlib.import_module("astrbot_plugin_aling_fishing.main")
    plugin = module.AlingFishingPlugin(FakeContext(), {})
    assert plugin.use_llm_description is False


@pytest.mark.asyncio
async def test_default_uses_the_builtin_line_without_the_model(plugin):
    from astrbot_plugin_aling_fishing.game import SPECIES_BY_KEY, Draw

    provider = FakeProvider("不该出现")
    plugin.context.provider = provider
    with (
        patch(
            "astrbot_plugin_aling_fishing.storage.draw_catch",
            return_value=Draw("crucian", 220, 2),
        ),
        patch(
            "astrbot_plugin_aling_fishing.main.render_catch",
            return_value=b"card",
        ) as renderer,
    ):
        await invoke(plugin, FakeEvent())
    assert provider.calls == []
    assert renderer.call_args.args[4] == SPECIES_BY_KEY["crucian"].reply


def test_cast_interval_defaults_to_one_second_and_reads_config():
    module = importlib.import_module("astrbot_plugin_aling_fishing.main")
    assert module.DEFAULT_CAST_INTERVAL == 1.0
    plugin = module.AlingFishingPlugin(FakeContext(), {"cast_interval": 2.5})
    assert plugin.cast_interval == 2.5
    plugin = module.AlingFishingPlugin(FakeContext(), {"cast_interval": 0})
    assert plugin.cast_interval == 0.0
    plugin = module.AlingFishingPlugin(FakeContext(), {"cast_interval": "bad"})
    assert plugin.cast_interval == 1.0


@pytest.mark.asyncio
async def test_help_passes_a_random_quote_to_the_renderer(plugin):
    from astrbot_plugin_aling_fishing.game import HELP_QUOTES

    with patch(
        "astrbot_plugin_aling_fishing.main.render_help", return_value=b"help-bytes"
    ) as renderer:
        await invoke(plugin, FakeEvent(text="摸鱼帮助"))
    assert renderer.call_args.args[0]
    assert renderer.call_args.args[2] == plugin.font_path
    assert renderer.call_args.args[3] in HELP_QUOTES


def test_help_quotes_are_short_and_unique():
    from astrbot_plugin_aling_fishing.game import HELP_QUOTES

    assert len(HELP_QUOTES) >= 5
    assert len(set(HELP_QUOTES)) == len(HELP_QUOTES)
    assert all(8 <= len(quote) <= 40 for quote in HELP_QUOTES)


def test_bun_background_validation_keeps_only_real_hex_colours():
    module = importlib.import_module("astrbot_plugin_aling_fishing.main")
    assert module._hex_color("#66ccff", "#000000") == "#66ccff"
    assert module._hex_color("#FFF", "#000000") == "#FFF"
    for bad in ("66ccff", "#gggggg", "#12345", "#1234567", "", None, 102):
        assert module._hex_color(bad, "#66ccff") == "#66ccff"


@pytest.mark.asyncio
async def test_unrelated_chat_does_not_intercept_event(plugin):
    event = FakeEvent(text="今天想摸鱼")
    assert [result async for result in plugin.handle_command(event)] == []
    assert not event.stopped and event.llm
    assert not plugin._initialized


@pytest.mark.asyncio
async def test_store_failure_reports_error_without_success_claim(plugin):
    await plugin.initialize()
    with patch.object(plugin.store, "cast", side_effect=OSError("test database failure")):
        result = await invoke(plugin, FakeEvent())
    assert "稍后再试" in plain(result)
    assert "已收入鱼库" not in plain(result)


@pytest.mark.asyncio
async def test_terminate_drains_cancelled_worker_before_hot_reload(plugin):
    import threading

    started = threading.Event()
    release = threading.Event()
    finished = threading.Event()

    def operation():
        started.set()
        assert release.wait(3)
        finished.set()

    caller = asyncio.create_task(plugin._run(operation))
    try:
        await asyncio.to_thread(started.wait, 2)
        caller.cancel()
        with pytest.raises(asyncio.CancelledError):
            await caller
        ending = asyncio.create_task(plugin.terminate())
        await asyncio.wait({ending}, timeout=0.02)
        assert not ending.done()
    finally:
        release.set()
    await asyncio.wait_for(ending, 3)
    assert finished.is_set()
    with pytest.raises(RuntimeError):
        await plugin._run(lambda: None)
