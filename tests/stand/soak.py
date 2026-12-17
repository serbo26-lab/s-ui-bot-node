"""Optional Linux observation in the same disposable service lifecycle."""

import asyncio
import gc
import json
import os
import resource
import sqlite3
from pathlib import Path

from aiogram.types import Update


def sample(database):
    gc.collect()
    wal = Path(str(database) + "-wal")
    return {
        "tasks": len(asyncio.all_tasks()),
        "fds": len(os.listdir("/proc/self/fd")),
        "max_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "wal_bytes": wal.stat().st_size if wal.exists() else 0,
    }


async def exercise(dispatcher, bot, message, database, generation):
    interval = int(os.environ["SUI_SOAK_SECONDS"])
    if not 1 <= interval <= 1800:
        raise ValueError("Choose 1 to 1800 seconds per service lifetime")
    loop = asyncio.get_running_loop()
    deadline = loop.time() + interval
    count = 0
    commands = ("/subscriptions", "/profile", "/menu")
    while loop.time() < deadline:
        update = generation * 100_000 + count
        msg = message.model_copy(
            update={"message_id": update, "text": commands[count % len(commands)]}
        )
        bot.session.calls.clear()
        await dispatcher.feed_update(bot, Update(update_id=update, message=msg))
        assert any(
            m.__api_method__ in {"sendMessage", "sendRichMessage"} and m.chat_id == message.chat.id
            for m in bot.session.calls
        )
        bot.session.contents.clear()
        bot.session.markups.clear()
        count += 1
        await asyncio.sleep(min(2, max(0, deadline - loop.time())))
        if count == 1 or count % 15 == 0:
            print(
                json.dumps({"lifetime": generation, "requests": count, **sample(database)}),
                flush=True,
            )
    conn = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
    try:
        assert conn.execute("PRAGMA quick_check").fetchone() == ("ok",)
        assert not conn.execute("PRAGMA foreign_key_check").fetchone()
    finally:
        conn.close()
    print(json.dumps({"lifetime": generation, "completed": count, **sample(database)}), flush=True)
