"""
FF Media Bot - Automatic Dump Channel Setup Script
Creates a private storage channel for files > 2 GB, adds the bot as admin,
and automatically updates your .env file with DUMP_CHANNEL_ID.
"""

import asyncio
import os
import re
import sys
from dotenv import load_dotenv

load_dotenv()

import config
from hydrogram import Client
from hydrogram.types import ChatPrivileges


async def setup_dump_channel():
    print("=" * 60)
    print("🚀 FF Media Bot - Dump Channel Setup (4 GB Support)")
    print("=" * 60)

    if not config.USER_SESSION_STRING:
        print("❌ ERROR: USER_SESSION_STRING is missing in .env!")
        print("Please generate and add your Telegram Premium session string first.")
        return

    if not config.BOT_TOKEN:
        print("❌ ERROR: BOT_TOKEN is missing in .env!")
        return

    user_app = Client(
        "dump_setup_user",
        api_id=config.API_ID,
        api_hash=config.API_HASH,
        session_string=config.USER_SESSION_STRING,
        in_memory=True,
    )

    bot_app = Client(
        "dump_setup_bot",
        api_id=config.API_ID,
        api_hash=config.API_HASH,
        bot_token=config.BOT_TOKEN,
        in_memory=True,
    )

    try:
        print("\n1. Connecting Userbot session...")
        await user_app.start()
        user_me = await user_app.get_me()
        is_prem = getattr(user_me, "is_premium", False)
        print(f"   ✅ Userbot connected: {user_me.first_name} (ID: {user_me.id}) | Premium: {is_prem}")

        if not is_prem:
            print("   ⚠️ WARNING: This account does not have Telegram Premium!")
            print("   Telegram requires Premium for uploading files between 2 GB and 4 GB.")

        print("\n2. Connecting Bot session...")
        await bot_app.start()
        bot_me = await bot_app.get_me()
        print(f"   ✅ Bot connected: @{bot_me.username} (ID: {bot_me.id})")

        # Check existing DUMP_CHANNEL_ID
        if config.DUMP_CHANNEL_ID:
            print(f"\nExisting DUMP_CHANNEL_ID found in .env: {config.DUMP_CHANNEL_ID}")
            try:
                chat = await user_app.get_chat(config.DUMP_CHANNEL_ID)
                print(f"   ✅ Channel verified: '{chat.title}' (ID: {chat.id})")
                try:
                    await bot_app.get_chat(config.DUMP_CHANNEL_ID)
                    print("   ✅ Bot also has access to this channel!")
                    print("\n🎉 Your Dump Channel is already configured and working perfectly!")
                    return
                except Exception:
                    print("   ⚠️ Bot is not in this channel yet. Promoting bot...")
                    try:
                        await user_app.add_chat_members(chat.id, bot_me.id)
                    except Exception:
                        pass
                    await user_app.promote_chat_member(
                        chat.id,
                        bot_me.id,
                        privileges=ChatPrivileges(
                            can_post_messages=True,
                            can_edit_messages=True,
                            can_delete_messages=True,
                            can_invite_users=True,
                        ),
                    )
                    print("   ✅ Bot promoted to channel administrator!")
                    return
            except Exception as e:
                print(f"   ⚠️ Existing channel not accessible ({e}). Creating a new one...")

        print("\n3. Creating private storage channel 'FF Media Storage (4GB)'...")
        channel = await user_app.create_channel(
            title="FF Media Storage (4GB)",
            description="Private dump channel for FF Media Bot large files (>2GB up to 4GB)",
        )
        print(f"   ✅ Channel created: '{channel.title}' (ID: {channel.id})")

        print("\n4. Adding bot @{} as administrator...".format(bot_me.username))
        bot_peer = await user_app.get_users(bot_me.username)
        try:
            await user_app.add_chat_members(channel.id, bot_peer.id)
        except Exception as e:
            print(f"   Note on adding member: {e}")

        await user_app.promote_chat_member(
            channel.id,
            bot_peer.id,
            privileges=ChatPrivileges(
                can_post_messages=True,
                can_edit_messages=True,
                can_delete_messages=True,
                can_invite_users=True,
            ),
        )
        print("   ✅ Bot promoted to administrator with post/invite rights!")

        # Update .env file
        env_path = os.path.join(os.path.dirname(__file__), ".env")
        if os.path.exists(env_path):
            with open(env_path, "r", encoding="utf-8") as f:
                content = f.read()

            if re.search(r"^DUMP_CHANNEL_ID=.*$", content, flags=re.MULTILINE):
                content = re.sub(
                    r"^DUMP_CHANNEL_ID=.*$",
                    f"DUMP_CHANNEL_ID={channel.id}",
                    content,
                    flags=re.MULTILINE,
                )
            else:
                content += f"\nDUMP_CHANNEL_ID={channel.id}\n"

            with open(env_path, "w", encoding="utf-8") as f:
                f.write(content)

            print(f"\n5. ✅ Saved DUMP_CHANNEL_ID={channel.id} to .env file!")
        else:
            print(f"\n5. Please add to your .env:\nDUMP_CHANNEL_ID={channel.id}")

        print("\n🎉 SETUP COMPLETE! 2 GB - 4 GB uploads are now fully enabled.")

    except Exception as e:
        print(f"\n❌ Setup failed: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
    finally:
        try:
            await user_app.stop()
        except Exception:
            pass
        try:
            await bot_app.stop()
        except Exception:
            pass


if __name__ == "__main__":
    asyncio.run(setup_dump_channel())
