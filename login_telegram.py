"""Authorize an account from a trusted terminal on the bot host."""

import argparse
import asyncio
import os
import tempfile
from getpass import getpass

from hydrogram import Client, raw
from hydrogram.errors import RPCError, SessionPasswordNeeded
from hydrogram.types import User

import config
from telegram_links import session_path


async def login(user_id: int):
    if not config.API_ID or not config.API_HASH:
        raise SystemExit("Set API_ID and API_HASH in .env first.")
    path = session_path(user_id)
    if path.exists():
        raise SystemExit("This account is already linked. Use /logout in the bot before reconnecting.")
    path.parent.mkdir(mode=0o700, exist_ok=True)
    client = Client(
        "ff_media_terminal_login", api_id=config.API_ID, api_hash=config.API_HASH,
        in_memory=True, no_updates=True, hide_password=True,
        device_model="FF Media Bot Link Reader",
    )
    authorized = saved = False
    temp_path = None
    try:
        await client.connect()
        phone = input("Telegram phone number (with country code): ").strip()
        try:
            sent = await client.send_code(phone)
            code = getpass("Telegram confirmation code: ").strip()
            me = await client.sign_in(phone, sent.phone_code_hash, code)
        except SessionPasswordNeeded:
            me = await client.check_password(getpass("Telegram Two-Step Verification password: "))
        if not isinstance(me, User):
            raise SystemExit("Use an existing Telegram account.")
        authorized = True
        if me.id != user_id or me.is_bot:
            raise SystemExit("Sign in with the same account that sent /login to the bot.")
        session = await client.export_session_string()
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".session", delete=False) as temp:
            temp_path = temp.name
            temp.write(session.encode("ascii"))
        os.link(temp_path, path)
        saved = True
        print("Telegram account linked. Send the post link to the bot.")
    except FileExistsError:
        raise SystemExit("This account was already linked in another login.") from None
    except RPCError as error:
        raise SystemExit(f"Telegram sign-in failed ({type(error).__name__}).") from None
    finally:
        if temp_path:
            os.unlink(temp_path)
        if client.is_connected:
            try:
                if authorized and not saved:
                    await client.invoke(raw.functions.auth.LogOut())
            finally:
                await client.disconnect()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("user_id", type=int, help="Telegram account ID shown by /login")
    args = parser.parse_args()
    if args.user_id <= 0:
        parser.error("user_id must be positive")
    asyncio.run(login(args.user_id))
