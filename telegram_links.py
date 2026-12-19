"""Resolve Telegram post links and open explicitly provisioned account sessions."""

import asyncio
import logging
import os
import re
import tempfile
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from urllib.parse import parse_qs, urlsplit

from hydrogram import Client, StopTransmission, raw, utils
from hydrogram.errors import (
    BotMethodInvalid,
    ChannelInvalid,
    ChannelPrivate,
    ChatAdminRequired,
    FloodWait,
    MessageIdInvalid,
    PeerIdInvalid,
    Unauthorized,
    UserNotParticipant,
    UsernameInvalid,
    UsernameNotOccupied,
)

import config

logger = logging.getLogger("FFMediaBot.TelegramLinks")
SESSION_DIR = Path(__file__).resolve().parent / "telegram_sessions"
TELEGRAM_URL = re.compile(
    r"(?<![\w./@-])(?:https?://)?(?:t\.me|telegram\.me|telegram\.dog)/[^\s<>\"']*",
    re.IGNORECASE,
)
ACCESS_ERRORS = (
    BotMethodInvalid, ChannelInvalid, ChannelPrivate, ChatAdminRequired, MessageIdInvalid, PeerIdInvalid,
    UserNotParticipant, UsernameInvalid, UsernameNotOccupied, KeyError,
)


class TelegramLinkError(Exception):
    """A message that can be shown to the requester."""


@dataclass(frozen=True)
class TelegramPost:
    peer: int | str
    message_id: int


def parse_telegram_post(url: str) -> TelegramPost:
    if "://" not in url:
        url = "https://" + url
    parts = urlsplit(url.rstrip(".,);!?]"))
    if parts.scheme not in {"http", "https"} or parts.netloc.lower() not in {
        "t.me", "telegram.me", "telegram.dog",
    }:
        raise TelegramLinkError("Send a Telegram link to a specific post.")
    if {"comment", "direct"} & parse_qs(parts.query, keep_blank_values=True).keys():
        raise TelegramLinkError("Send a direct link to the media post.")

    path = parts.path.strip("/")
    private = re.fullmatch(r"c/([1-9][0-9]{0,12})/(?:[1-9][0-9]{0,9}/)?([1-9][0-9]{0,9})", path)
    public = re.fullmatch(r"(?:s/)?([a-zA-Z][a-zA-Z0-9_]{0,31})/(?:[1-9][0-9]{0,9}/)?([1-9][0-9]{0,9})", path)
    match = private or public
    if not match or int(match[2]) > 2**31 - 1 or match[1].lower() in {"login", "joinchat"}:
        raise TelegramLinkError("Send a Telegram link to a specific post, such as t.me/channel/123.")
    peer = utils.get_channel_id(int(match[1])) if private else match[1].lower()
    if private and peer < utils.MIN_CHANNEL_ID:
        raise TelegramLinkError("This Telegram chat ID is invalid.")
    return TelegramPost(peer, int(match[2]))


def session_path(user_id: int) -> Path:
    return SESSION_DIR / f"{user_id}.session"


async def save_account_session(account: Client, user_id: int):
    """Write a verified account session without replacing an existing login."""
    path = session_path(user_id)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    session = await account.export_session_string()
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".session", delete=False) as temp:
            temp_path = temp.name
            temp.write(session.encode("ascii"))
        os.link(temp_path, path)
    finally:
        if temp_path:
            os.unlink(temp_path)


@asynccontextmanager
async def linked_account(user_id: int):
    path = session_path(user_id)
    try:
        session = path.read_text(encoding="ascii").strip()
    except FileNotFoundError:
        raise TelegramLinkError("Use /login to connect your Telegram account, then resend the link.") from None

    account = Client(
        name=f"ff_media_reader_{user_id}", api_id=config.API_ID, api_hash=config.API_HASH,
        session_string=session, no_updates=True, sleep_threshold=0,
    )
    try:
        if not await account.connect():
            raise Unauthorized
        me = await account.get_me()
        if me.id != user_id or me.is_bot:
            raise TelegramLinkError("This session does not belong to your Telegram account.")
        account.me = me
        await account.initialize()
        yield account
    except Unauthorized:
        path.unlink(missing_ok=True)
        raise TelegramLinkError("Your Telegram session has expired. Use /login to reconnect.") from None
    finally:
        if account.is_initialized:
            await account.stop()
        elif account.is_connected:
            await account.disconnect()


async def revoke_account(user_id: int):
    async with linked_account(user_id) as account:
        await account.invoke(raw.functions.auth.LogOut())
        session_path(user_id).unlink(missing_ok=True)


async def get_telegram_post(reader: Client, post: TelegramPost):
    """Return a post that the reader can access."""
    try:
        if isinstance(post.peer, str):
            resolved = await reader.invoke(raw.functions.contacts.ResolveUsername(username=post.peer))
            if not isinstance(resolved.peer, raw.types.PeerChannel):
                raise TelegramLinkError("Send a post link from a Telegram channel or group.")
            chat = await reader.get_chat(utils.get_peer_id(resolved.peer))
        else:
            # A fresh user session may need to load the account's channel access hash.
            async with aclosing(reader.get_dialogs()) as dialogs:
                async for dialog in dialogs:
                    if dialog.chat.id == post.peer:
                        break
            chat = await reader.get_chat(post.peer)
        source = await reader.get_messages(chat.id, post.message_id, replies=0)
    except ACCESS_ERRORS:
        return None
    if source is None or source.empty:
        return None
    return source


def safe_download_name(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f`]', "_", name).strip(" .")
    stem, extension = os.path.splitext(name)
    name = stem[:150] + extension[:25]
    if PureWindowsPath(name).is_reserved():
        name = "_" + name
    return name or "media"


async def download_complete_media(
    reader: Client,
    source,
    file_path: str,
    expected_size: int,
    progress,
    is_cancelled,
    max_attempts: int = 5,
) -> str:
    """Resume Telegram media at 1 MiB boundaries and accept only the full file."""
    if expected_size <= 0:
        raise TelegramLinkError("Telegram did not provide this file's size; download cannot be verified.")

    partial_path = file_path + ".partial"
    chunk_size = 1024 * 1024  # Hydrogram stream_media offsets are measured in 1 MiB chunks.

    for attempt in range(1, max_attempts + 1):
        if is_cancelled():
            raise StopTransmission

        current = os.path.getsize(partial_path) if os.path.exists(partial_path) else 0
        if current > expected_size:
            raise TelegramLinkError("Downloaded file exceeded the size reported by Telegram.")
        if current == expected_size:
            os.replace(partial_path, file_path)
            return file_path

        aligned = current - current % chunk_size
        with open(partial_path, "ab") as output:
            if aligned != current:
                output.truncate(aligned)
                current = aligned
            try:
                async for chunk in reader.stream_media(source, offset=aligned // chunk_size):
                    if is_cancelled():
                        raise StopTransmission
                    if not chunk:
                        break
                    if current + len(chunk) > expected_size:
                        raise TelegramLinkError("Downloaded file exceeded the size reported by Telegram.")
                    output.write(chunk)
                    current += len(chunk)
                    await progress(current, expected_size)
                    if current == expected_size:
                        break
            except (StopTransmission, FloodWait, TelegramLinkError):
                raise
            except Exception as error:
                logger.warning("Telegram download attempt %s/%s failed: %s", attempt, max_attempts, error)

        if current == expected_size:
            os.replace(partial_path, file_path)
            return file_path

        logger.warning(
            "Telegram download ended early on attempt %s/%s: %s/%s bytes",
            attempt, max_attempts, current, expected_size,
        )
        if attempt < max_attempts:
            delay = min(10 * 2 ** (attempt - 1), 60)
            for _ in range(delay):
                if is_cancelled():
                    raise StopTransmission
                await asyncio.sleep(1)

    raise TelegramLinkError("Telegram stopped sending this file before completion. Please try the link again later.")
