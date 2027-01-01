import asyncio
import logging
import sys
import os
from datetime import datetime, timedelta

from telethon import TelegramClient, events
from telethon.tl.types import MessageMediaPhoto
from telethon.errors import FloodWaitError, AuthKeyError, UserAlreadyParticipantError
from telethon.tl.functions.messages import ImportChatInviteRequest

import config
from phone_utils import extract_phone_numbers

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("gech-monitor")


def title_matches(title):
    if not title:
        return False
    t = title.lower()
    return any(k in t for k in config.KEYWORDS)


def has_photo(msg):
    return isinstance(msg.media, MessageMediaPhoto)


def message_text(msg):
    parts = []
    if msg.message:
        parts.append(msg.message)
    if msg.media and getattr(msg.media, "webpage", None):
        wp = msg.media.webpage
        if getattr(wp, "title", None):
            parts.append(wp.title)
        if getattr(wp, "description", None):
            parts.append(wp.description)
    return "\n".join(parts)


def extract_dialog_title(dialog):
    ent = dialog.entity
    for attr in ("title", "first_name", "username"):
        v = getattr(ent, attr, None)
        if v:
            return str(v)
    return ""


async def resolve_target(client):
    raw = config.TARGET_CHANNEL
    if isinstance(raw, int):
        ent = await client.get_entity(raw)
        return ent.id, getattr(ent, "title", "target")
    raw_s = str(raw).rstrip("/")
    if "/joinchat/" in raw_s or "t.me/+" in raw_s:
        h = raw_s.split("/")[-1].lstrip("+")
        try:
            await client(ImportChatInviteRequest(h))
        except UserAlreadyParticipantError:
            pass
        except Exception as e:
            log.warning("Join target (may already be member): %s", e)
        dialogs = await client.get_dialogs()
        for d in dialogs:
            if d.is_channel and getattr(d.entity, "title", ""):
                if "vlad" in d.entity.title.lower() or True:
                    return d.entity.id, d.entity.title
        raise RuntimeError("Could not find target channel after joining invite link.")
    try:
        ent = await client.get_entity(raw_s)
        return ent.id, getattr(ent, "title", "target")
    except Exception:
        ent = await client.get_entity(int(raw_s))
        return ent.id, getattr(ent, "title", "target")


async def handle_candidate(client, msg, target_id, source_title):
    if not has_photo(msg):
        return False
    text = message_text(msg)
    phones = extract_phone_numbers(text)
    if not phones:
        return False
    log.info("MATCH [%s] id=%s phones=%s", source_title, msg.id, phones)
    try:
        await client.forward_messages(target_id, msg)
        log.info("Forwarded id=%s", msg.id)
        return True
    except FloodWaitError as e:
        log.warning("FloodWait %ss", e.seconds)
        await asyncio.sleep(e.seconds + 5)
        try:
            await client.forward_messages(target_id, msg)
            return True
        except Exception as e2:
            log.error("Retry failed: %s", e2)
    except Exception as e:
        log.error("Forward failed: %s", e)
    return False


async def backfill(client, dialogs, target_id):
    if config.BACKFILL_MONTHS <= 0:
        return 0
    cutoff = datetime.utcnow() - timedelta(days=30 * config.BACKFILL_MONTHS)
    total = 0
    for d in dialogs:
        title = extract_dialog_title(d)
        if not title_matches(title):
            continue
        log.info("Backfilling [%s]...", title)
        try:
            async for m in client.iter_messages(d.entity, offset_date=datetime.utcnow()):
                if m.date.replace(tzinfo=None) < cutoff:
                    break
                if await handle_candidate(client, m, target_id, title):
                    total += 1
                    await asyncio.sleep(1.5)
        except Exception as e:
            log.error("Backfill [%s]: %s", title, e)
    return total


async def run():
    if not config.API_ID or not config.API_HASH:
        log.error("TG_API_ID / TG_API_HASH missing")
        sys.exit(1)
    if not config.TARGET_CHANNEL:
        log.error("TG_TARGET_CHANNEL missing")
        sys.exit(1)

    log.info("Starting monitor. Keywords=%s", config.KEYWORDS)
    client = TelegramClient(config.SESSION_NAME, config.API_ID, config.API_HASH)

    while True:
        try:
            await client.connect()
            if not await client.is_user_authorized():
                log.error("Not authorized. Session missing or invalid.")
                sys.exit(1)
            me = await client.get_me()
            log.info("Logged in as %s id=%s", me.first_name, me.id)

            target_id, target_title = await resolve_target(client)
            log.info("Target channel: %s (id=%s)", target_title, target_id)

            dialogs = await client.get_dialogs()
            watched = []
            for d in dialogs:
                t = extract_dialog_title(d)
                if title_matches(t):
                    watched.append(t)
                    log.info("Watching: %s", t)
            if not watched:
                log.warning("No matching groups yet — will still react to new messages.")

            if config.BACKFILL_MONTHS > 0:
                n = await backfill(client, dialogs, target_id)
                log.info("Backfill complete: %s forwarded", n)

            @client.on(events.NewMessage())
            async def _on(event):
                try:
                    chat = await event.get_chat()
                    title = getattr(chat, "title", None) or getattr(chat, "first_name", "")
                    if not title_matches(title):
                        return
                    await handle_candidate(client, event.message, target_id, title)
                except Exception as e:
                    log.error("Handler: %s", e)

            @client.on(events.MessageEdited())
            async def _on_edit(event):
                try:
                    chat = await event.get_chat()
                    title = getattr(chat, "title", None) or getattr(chat, "first_name", "")
                    if not title_matches(title):
                        return
                    await handle_candidate(client, event.message, target_id, title)
                except Exception as e:
                    log.error("Edit handler: %s", e)

            log.info("Listening... (Ctrl+C to stop)")
            await client.run_until_disconnected()

        except AuthKeyError:
            log.error("Session invalid.")
            sys.exit(1)
        except (ConnectionError, OSError) as e:
            log.warning("Connection lost (%s). Reconnect in 10s...", e)
            await asyncio.sleep(10)
        except KeyboardInterrupt:
            break
        except Exception as e:
            log.exception("Unexpected: %s", e)
            await asyncio.sleep(10)
        finally:
            try:
                await client.disconnect()
            except Exception:
                pass


if __name__ == "__main__":
    asyncio.run(run())
