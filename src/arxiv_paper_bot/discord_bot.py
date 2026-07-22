"""Discord bot utilities for sending paper notifications."""

import asyncio
import datetime
import logging
import os
import discord
from discord.ext import commands, tasks

from .arxiv_api import (
    create_message,
    filter_papers_by_paper_list,
    filter_papers_by_score,
    format_message,
    get_quant_ph_papers,
    get_specific_paper,
    get_paper_score,
    remove_entries_older_than_days,
    sort_papers_by_score,
    write_last_published,
)
from .utils import (
    load_my_criteria,
    load_environment_variables,
    get_last_published_json_path,
)

# Load the local variables
load_environment_variables()
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", default="")
PAPERS_CHANNEL_ID = int(os.getenv("PAPERS_CHANNEL_ID", default=""))
DISCORD_PUBLISH_HOUR = int(os.getenv("PUBLISH_HOUR", default=""))
TRIGGER_COMMAND = os.getenv("TRIGGER_COMMAND", default="")
THRESHOLD_SCORE = int(os.getenv("THRESHOLD_SCORE", default=""))
THRESHOLD_STAR = int(os.getenv("THRESHOLD_STAR", default=""))
MAX_CHARACTERS = int(os.getenv("MAX_CHARACTERS", default=""))
my_criteria = load_my_criteria("my_criteria.json")

intents = discord.Intents.default()
intents.messages = True
intents.message_content = True

logger = logging.getLogger(__name__)

bot = commands.Bot(command_prefix="!", intents=intents)


@bot.event
async def on_ready():
    print(f"We have logged in as {bot.user}")

    # Sync all slash commands globally
    synced = await bot.tree.sync()
    print(f"Synced {len(synced)} command(s)")

    send_papers_daily.start()


def prepare_papers_message() -> tuple[str, list, str | None]:
    current_date = datetime.datetime.today()
    papers, error_message = get_quant_ph_papers(current_date, days_back=7)

    # Handle case where fetch failed (empty list)
    if not papers:
        message = (
            f"**Failed to fetch papers from arXiv for {current_date.strftime('%a, %d %b %Y')}.**"
            + "\n"
            + f"**Error: {error_message}**"
        )
        return message, [], error_message

    new_flag = True
    if new_flag:
        papers, titles = filter_papers_by_paper_list(
            papers=papers, json_file=get_last_published_json_path()
        )

    relevant_papers, scores = filter_papers_by_score(
        papers=papers,
        criteria=my_criteria,
        threshold_score=THRESHOLD_SCORE,
    )

    if not relevant_papers:
        message = f"**No relevant new papers found for {current_date.strftime('%a, %d %b %Y')}**"
    else:
        sorted_relevant_papers, sorted_scores = sort_papers_by_score(
            relevant_papers, scores
        )
        message = create_message(
            sorted_relevant_papers, sorted_scores, current_date, THRESHOLD_STAR
        )

    return message, relevant_papers, None


@bot.hybrid_command(description="Reply with papers that match the criteria")
async def get_papers(ctx):
    await ctx.defer()
    message, _, _ = prepare_papers_message()
    message_parts = format_message(message, max_characters=MAX_CHARACTERS)

    for part in message_parts:
        await ctx.send(part)


@bot.hybrid_command(description="Send papers that match the criteria in papers channel")
async def send_papers_in_channel(ctx):
    await ctx.defer()
    message, relevant_papers, error_message = prepare_papers_message()
    # If fetch failed, inform the command invoker only and do not post the error in channel
    if error_message:
        await ctx.reply(f"Failed to fetch papers from arXiv: {error_message}")
        return
    message_parts = format_message(message, max_characters=MAX_CHARACTERS)

    channel = bot.get_channel(PAPERS_CHANNEL_ID)
    if not channel:
        await ctx.reply("Invalid discord channel.")
        return

    try:
        if relevant_papers:  # Only send a message if there are relevant papers to avoid spamming the channel with "no papers" messages
            for part in message_parts:
                await channel.send(part)
    except Exception as e:
        # Log locally and inform the command invoker only; do not post the error in the channel
        logger.error(f"Failed to send papers to channel {PAPERS_CHANNEL_ID}: {e}")
        await ctx.reply(f"Failed to send papers to channel: {e}")
        return

    write_last_published(relevant_papers)
    remove_entries_older_than_days(days_ago=21)


@tasks.loop(hours=24)
async def send_papers_daily():
    print("Got into the send_papers_daily function")
    now = datetime.datetime.now()
    weekday = now.weekday()

    if weekday < 5:
        print(f"valid weekday ({weekday}).")
        channel = bot.get_channel(PAPERS_CHANNEL_ID)
        if not channel:
            raise Exception("Invalid discord channel.")

        message, relevant_papers, error_message = prepare_papers_message()
        if error_message:
            logger.error(f"Skipping scheduled send due to fetch error: {error_message}")
            return
        message_parts = format_message(message, max_characters=MAX_CHARACTERS)

        if relevant_papers:  # Only send a message if there are relevant papers to avoid spamming the channel with "no papers" messages
            for part in message_parts:
                await channel.send(part)

        write_last_published(relevant_papers)
        remove_entries_older_than_days(days_ago=21)
    else:
        print(f"invalid weekday ({weekday}).")


@send_papers_daily.before_loop
async def before_send_papers_daily():
    # Ensure the bot is fully ready and caches populated before scheduling
    await bot.wait_until_ready()

    now = datetime.datetime.now()
    next_send = now.replace(
        hour=DISCORD_PUBLISH_HOUR, minute=0, second=0, microsecond=0
    )

    if now.hour >= DISCORD_PUBLISH_HOUR:
        next_send += datetime.timedelta(days=1)

    while next_send.weekday() >= 5:
        next_send += datetime.timedelta(days=1)

    time_until_next_send = (next_send - now).total_seconds()
    print(
        f"Next paper sending in {time_until_next_send / 60:.0f} mins ({time_until_next_send / 60 / 60:.1f} hours)."
    )
    await asyncio.sleep(time_until_next_send)


@bot.hybrid_command(description="ping-pong")
async def ping(ctx):
    await ctx.reply("Pong!")


def calculate_next_send_time() -> datetime.datetime:
    """Calculate the next time papers will be sent."""
    now = datetime.datetime.now()
    next_send = now.replace(
        hour=DISCORD_PUBLISH_HOUR, minute=0, second=0, microsecond=0
    )

    if now.hour >= DISCORD_PUBLISH_HOUR:
        next_send += datetime.timedelta(days=1)

    # Skip to next weekday if it's a weekend
    while next_send.weekday() >= 5:
        next_send += datetime.timedelta(days=1)

    return next_send


def format_time_delta(total_seconds: float) -> str:
    """Format a time delta into a human-readable string."""
    hours = int(total_seconds // 3600)
    minutes = int((total_seconds % 3600) // 60)
    seconds = int(total_seconds % 60)

    parts = []
    if hours > 0:
        parts.append(f"{hours}h")
    if minutes > 0:
        parts.append(f"{minutes}m")
    if seconds > 0 and not parts:  # Only show seconds if no hours/minutes
        parts.append(f"{seconds}s")

    return " ".join(parts) if parts else "now"


@bot.hybrid_command(description="Get the time until the next daily papers sending")
async def time_until_papers(ctx):
    """Reply with the time until the next daily papers sending."""
    now = datetime.datetime.now()
    next_send = calculate_next_send_time()
    time_until_next_send = (next_send - now).total_seconds()
    formatted_time = format_time_delta(time_until_next_send)
    day_name = next_send.strftime("%A")

    await ctx.reply(
        f"Next papers sending in **{formatted_time}** on **{day_name}** at **{next_send.strftime('%H:%M')}**"
    )


@bot.hybrid_command(
    name="get_score", description="Get score for an arXiv ID (format e.g. 2112.03923)"
)
async def get_score(ctx, arxiv_id: str):
    """Reply with the score for a given arXiv id."""
    await ctx.defer()
    try:
        paper = get_specific_paper(arxiv_id)
    except Exception as e:
        logger.error(f"Error fetching arXiv id {arxiv_id}: {e}")
        await ctx.reply(f"Error fetching arXiv id {arxiv_id}: {e}")
        return

    if not paper:
        await ctx.reply(f"Could not fetch arXiv id {arxiv_id}.")
        return

    total, author_score, keyword_score = get_paper_score(paper, my_criteria)
    await ctx.reply(
        f"Score for {arxiv_id}: {total} (author: {author_score}, keywords: {keyword_score})"
    )


if __name__ == "__main__":
    bot.run(token=DISCORD_TOKEN)
