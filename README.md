# ArXiv Papers Bot

A Discord bot that fetches quantum physics papers from ArXiv and posts them to your Discord server based on customizable criteria.

Shout-out to [Sergey Hazanov](https://github.com/SergeyHazanov) who wrote the base for the code!

## Features

- 🔍 **Automatic Paper Fetching**: Retrieves papers from ArXiv's quantum physics category
- 🎯 **Smart Filtering**: Filter papers by:
  - Author names with scoring
  - Keywords (both positive and negative filters)
  - Minimum quality thresholds
- 📤 **Discord Integration**: Posts paper notifications directly to a Discord channel
- ⏰ **Scheduled Publishing**: Automatically publishes papers at a specified time each day
- 🔧 **Highly Configurable**: Use JSON to define your filtering criteria

## Requirements

- Python 3.12+
- [uv](https://github.com/astral-sh/uv) package manager

## Installation

1. Clone the repository:
```bash
git clone https://github.com/bguttel/arxiv_papers_bot.git
cd arxiv_papers_bot
```

2. Install dependencies using uv:
```bash
uv sync
```

3. Set up environment variables by copying the example:
```bash
cp local_settings_example.env local_settings.env
```

4. Configure your criteria by copying the example:
```bash
cp my_criteria_example.json my_criteria.json
```

5. Edit `local_settings.env` with your Discord token and settings
6. Edit `my_criteria.json` to customize your paper filtering preferences

### Run the bot

Enable the Message Content intent for the bot in Discord's Developer Portal. From the repository root, run

```bash
uv run python -m src.arxiv_paper_bot.discord_bot
```

The bot posts on weekdays using the host machine's local time. Use `/ping` to check responsiveness during a fetch and `/time_until_papers` to check the schedule.

## Configuration

### Environment Variables (`local_settings.env`)
- `DISCORD_TOKEN`: Your Discord bot token
- `PAPERS_CHANNEL_ID`: The Discord channel ID where papers will be posted
- `PUBLISH_HOUR`: Local hour to publish papers (0–23). The example uses `DISCORD_PUBLISH_HOUR`, which is also accepted. `PUBLISH_HOUR` takes priority.
- `TRIGGER_COMMAND`: Command to manually trigger paper fetching
- `THRESHOLD_SCORE`: Minimum score for papers to be included
- `THRESHOLD_STAR`: Minimum star rating threshold
- `MAX_CHARACTERS`: Maximum character length for Discord messages

### Filtering Criteria (`my_criteria.json`)
```json
{
  "authors": [["Author Name", weight], ...],
  "good_keywords": [["keyword", weight], ...],
  "bad_keywords": [["keyword", weight], ...]
}
```

## Development

### Run Tests
```bash
uv run pytest
```

### Lint Code
```bash
uv run ruff check .
```

### Format Code
```bash
uv run ruff format .
```

## License

MIT
