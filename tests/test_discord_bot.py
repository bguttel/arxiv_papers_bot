import asyncio
import datetime
import threading
from unittest.mock import AsyncMock, Mock, patch

import pytest


@pytest.fixture
def app(monkeypatch):
    for key, value in {
        "PAPERS_CHANNEL_ID": "123",
        "PUBLISH_HOUR": "10",
        "THRESHOLD_SCORE": "5",
        "THRESHOLD_STAR": "15",
        "MAX_CHARACTERS": "2000",
    }.items():
        monkeypatch.setenv(key, value)

    with (
        patch("arxiv_paper_bot.utils.load_environment_variables"),
        patch("arxiv_paper_bot.utils.load_my_criteria"),
    ):
        from arxiv_paper_bot import discord_bot

    monkeypatch.setattr(discord_bot, "publication_lock", asyncio.Lock())
    return discord_bot


def test_reconnect_does_not_repeat_setup(app, monkeypatch):
    sync = AsyncMock(return_value=[])
    start = Mock()
    monkeypatch.setattr(app.bot.tree, "sync", sync)
    monkeypatch.setattr(app.send_papers_daily, "start", start)

    async def reconnect():
        await app.bot.setup_hook()
        await app.bot.on_ready()
        await app.bot.on_ready()

    asyncio.run(reconnect())
    sync.assert_awaited_once()
    start.assert_called_once()


@pytest.mark.parametrize(
    "command", ["get_papers", "get_score", "send_papers_in_channel"]
)
def test_ping_works_during_slow_fetch(app, monkeypatch, command):
    started = threading.Event()
    release = threading.Event()
    ctx = AsyncMock()
    ping_ctx = AsyncMock()

    def slow_fetch(*args):
        started.set()
        assert release.wait(timeout=3), "Discord event loop blocked by fetch"
        return None if command == "get_score" else ("empty", [], None)

    monkeypatch.setattr(app, "prepare_papers_message", slow_fetch)
    monkeypatch.setattr(app, "get_specific_paper", slow_fetch)
    monkeypatch.setattr(app.bot, "get_channel", Mock(return_value=AsyncMock()))
    monkeypatch.setattr(app, "remove_entries_older_than_days", Mock())

    async def run():
        args = ("2112.03923",) if command == "get_score" else ()
        task = asyncio.create_task(getattr(app, command).callback(ctx, *args))
        try:
            assert await asyncio.to_thread(started.wait, 2)
            await app.ping.callback(ping_ctx)
            ping_ctx.reply.assert_awaited_once_with("Pong!")
            assert not task.done()
        finally:
            release.set()
            await task

    asyncio.run(run())


def test_scheduler_recovers_after_send_failure(app, monkeypatch):
    channel = AsyncMock()
    channel.send.side_effect = [OSError("offline"), None]
    papers = [object()]
    record = Mock()
    monkeypatch.setattr(app.bot, "wait_until_ready", AsyncMock())
    monkeypatch.setattr(app.bot, "get_channel", Mock(return_value=channel))
    monkeypatch.setattr(
        app, "prepare_papers_message", Mock(return_value=("post", papers, None))
    )
    monkeypatch.setattr(app, "write_last_published", record)
    monkeypatch.setattr(app, "remove_entries_older_than_days", Mock())
    clock = Mock()
    clock.datetime.now.return_value = datetime.datetime(2026, 1, 5)
    monkeypatch.setattr(app, "datetime", clock)

    async def run():
        await app.send_papers_daily()
        record.assert_not_called()
        await app.send_papers_daily()
        record.assert_called_once_with(papers)

    asyncio.run(run())


def test_overlapping_publications_send_each_paper_once(app, monkeypatch):
    channel = AsyncMock()
    history = []
    paper = object()

    def prepare():
        return "post", [] if history else [paper], None

    monkeypatch.setattr(app.bot, "get_channel", Mock(return_value=channel))
    monkeypatch.setattr(app, "prepare_papers_message", prepare)
    monkeypatch.setattr(app, "write_last_published", history.extend)
    monkeypatch.setattr(app, "remove_entries_older_than_days", Mock())

    async def run():
        await asyncio.gather(app.publish_papers(), app.publish_papers())

    asyncio.run(run())
    channel.send.assert_awaited_once_with("post")
    assert history == [paper]
