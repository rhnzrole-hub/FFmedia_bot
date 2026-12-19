"""Resolve Telegram post links and open explicitly provisioned account sessions."""

import os
import re
import tempfile
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from hydrogram import Client, enums, raw, utils
from hydrogram.errors import (
    BotMethodInvalid,
    ChannelInvalid,
    ChannelPrivate,
    ChatAdminRequired,
    MessageIdInvalid,
    PeerIdInvalid,
    Unauthorized,
    UserNotParticipant,
    UsernameInvalid,
    UsernameNotOccupied,
)

import config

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
    """Return a visible, unprotected post and skip private peers on shared readers."""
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
                else:
                    return None
            chat = await reader.get_chat(post.peer)
            member = await reader.get_chat_member(chat.id, "me")
            if member.status in {enums.ChatMemberStatus.LEFT, enums.ChatMemberStatus.BANNED} or (
                member.status == enums.ChatMemberStatus.RESTRICTED and not member.is_member
            ):
                return None
        if chat.has_protected_content:
            raise TelegramLinkError("This chat has content protection enabled.")
        source = await reader.get_messages(chat.id, post.message_id, replies=0)
    except ACCESS_ERRORS:
        return None
    if source is None or source.empty:
        return None
    if source.has_protected_content:
        raise TelegramLinkError("This post has content protection enabled.")
    return source


def safe_download_name(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f`]', "_", name).strip(" .")
    stem, extension = os.path.splitext(name)
    name = stem[:150] + extension[:25]
    if os.path.isreserved(name):
        name = "_" + name
    return name or "media"
