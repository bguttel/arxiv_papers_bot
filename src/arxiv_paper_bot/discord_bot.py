"""Discord bot utilities for sending paper notifications."""

import asyncio
import datetime
import os
import discord
from discord.ext import commands, tasks

from .arxiv_api import (
    create_message,
    filter_papers_by_paper_list,
    filter_papers_by_score,
    format_message,
    get_quant_ph_papers,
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
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
PAPERS_CHANNEL_ID = int(os.getenv("PAPERS_CHANNEL_ID"))
DISCORD_PUBLISH_HOUR = int(os.getenv("PUBLISH_HOUR"))
TRIGGER_COMMAND = os.getenv("TRIGGER_COMMAND")
THRESHOLD_SCORE = int(os.getenv("THRESHOLD_SCORE"))
THRESHOLD_STAR = int(os.getenv("THRESHOLD_STAR"))
MAX_CHARACTERS = int(os.getenv("MAX_CHARACTERS"))
my_criteria = load_my_criteria("my_criteria.json")

intents = discord.Intents.default()
intents.messages = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)


@bot.event
async def on_ready():
    print(f"We have logged in as {bot.user}")

    # Sync all slash commands globally
    synced = await bot.tree.sync()
    print(f"Synced {len(synced)} command(s)")

    send_papers_daily.start()


def prepare_papers_message() -> tuple[str, list]:
    current_date = datetime.datetime.today()
    papers = get_quant_ph_papers(current_date, days_back=7)

    # Handle case where fetch failed (empty list)
    if not papers:
        message = f"**Failed to fetch papers from arXiv for {current_date.strftime('%a, %d %b %Y')}**"
        return message, []

    new_flag = True
    if new_flag:
        papers, titles = filter_papers_by_paper_list(
            papers=papers, json_file=get_last_published_json_path()
        )

    relevant_papers, scores = filter_papers_by_score(
        papers,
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

    return message, relevant_papers


@bot.hybrid_command(description="Reply with papers that match the criteria")
async def get_papers(ctx):
    await ctx.defer()
    message, _ = prepare_papers_message()
    message_parts = format_message(message, max_characters=MAX_CHARACTERS)

    for part in message_parts:
        await ctx.send(part)


@bot.hybrid_command(description="Send papers that match the criteria in papers channel")
async def send_papers_in_channel(ctx):
    await ctx.defer()
    message, relevant_papers = prepare_papers_message()
    message_parts = format_message(message, max_characters=MAX_CHARACTERS)

    channel = bot.get_channel(PAPERS_CHANNEL_ID)
    if not channel:
        raise Exception("Invalid discord channel.")
    for part in message_parts:
        await channel.send(part)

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

        message, relevant_papers = prepare_papers_message()
        message_parts = format_message(message, max_characters=MAX_CHARACTERS)

        for part in message_parts:
            await channel.send(part)

        write_last_published(relevant_papers)
        remove_entries_older_than_days(days_ago=21)
    else:
        print(f"invalid weekday ({weekday}).")


@send_papers_daily.before_loop
async def before_send_papers_daily():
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


if __name__ == "__main__":
    bot.run(token=DISCORD_TOKEN)
