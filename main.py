"""Compatibility entry point for the maintained privacy-first Telegram bot.

This module intentionally contains no separate in-memory user store or
alternate webhook implementation.
"""
import asyncio

from apps.bot.main import run


if __name__ == "__main__":
    asyncio.run(run())
