# FF Media Bot 🚀

A high-performance Telegram Media Bot designed for handling videos, audios, and documents, with support for up to **4 GB** file uploads (via Telegram Premium MTProto API).

---

## 📋 Features
- **Welcome & Profile Information:** Interactive `/start` menu in English.
- **Media Engine Ready:** Architecture built on **Hydrogram MTProto** (modern Pyrogram fork with full Python 3.12 - 3.14 compatibility).
- **4 GB Support:** Ready for Telegram Premium MTProto sessions.
- **Inline Navigation:** Interactive menu buttons (Help, About, Status).

---

## 🛠️ Setup Instructions

### 1. Requirements
Python 3.14+ (required by the project configuration and supported runtime).

### 2. Install Dependencies
```bash
py -m pip install -r requirements.txt
```

### 3. Get Your Telegram Credentials
1. **API_ID & API_HASH:**
   - Go to [my.telegram.org](https://my.telegram.org)
   - Log in with your Telegram account.
   - Go to **API development tools** and create an application to obtain `api_id` and `api_hash`.
2. **BOT_TOKEN:**
   - Open Telegram and message [@BotFather](https://t.me/BotFather).
   - Send `/newbot`, choose a name and username.
   - Copy the generated `HTTP API Token`.

### 4. Configure Environment Variables
Copy `.env.example` to `.env`:
```bash
copy .env.example .env
```
Open `.env` and fill in your actual credentials:
```env
API_ID=12345678
API_HASH=abcdef1234567890abcdef1234567890
BOT_TOKEN=1234567890:ABCdefGHIjklMNOpqrsTUVwxyz
```

### 5. Enable 4 GB Large Uploads (Dump Channel)
Telegram limits all bot accounts to 2 GB maximum. To upload files between **2 GB and 4 GB**, the bot uses your Telegram Premium userbot session and a private Dump Channel:

1. **Automatic Setup (Recommended):**
   Run the setup script:
   ```bash
   py create_dump_channel.py
   ```
   This will automatically create a private storage channel, add the bot as administrator, and update `DUMP_CHANNEL_ID` in your `.env`.

2. **Manual Setup:**
   Create a private Telegram channel, add both your Premium account and the bot as administrators, get the channel ID (e.g., `-1001234567890`), and set `DUMP_CHANNEL_ID` in `.env`:
   ```env
   DUMP_CHANNEL_ID=-1001234567890
   ```

### 6. Run the Bot
```bash
py main.py
```
---

## 💡 Note on 4 GB Uploads:
Standard Telegram Bot API limits uploads to 50 MB (or 2 GB with custom Bot API server). 
Because this bot is built on **Hydrogram (MTProto)**, it can natively communicate with Telegram's client protocol. In subsequent steps, we will attach your Telegram Premium session to unlock the full **4 GB** upload capability.

---

## 📜 Project Rules
All core rules, UX principles, and guidelines established for this bot are documented in [PROJECT_RULES.md](PROJECT_RULES.md).

## Telegram post links

- Send a specific post link such as `https://t.me/channel/123` or `https://t.me/c/1234567890/123` in the bot's private chat. Use **Upload Now** to send the original file, or choose an operation from its video, audio, or file menu. For an album link the bot opens the item identified by the post ID. The bot currently attempts to download any post the connected account can read, including posts marked as protected.
- Public links are tried with the bot account first. For public posts the bot account cannot read, run `py generate_string_session.py` with a dedicated account and save the resulting session string as `PUBLIC_READER_SESSION_STRING` in `.env`. Use a reader account without restricted chat memberships and keep it separate from the Premium upload account.
- For private posts, send `/login` in the bot's private chat. Reply with your phone number, then enter the Telegram confirmation code with spaces between digits (for example, `1 2 3 4 5`). Enter your Two-Step Verification password if prompted. The bot deletes each input message after reading it and accepts only the same Telegram account that started `/login`. Login expires after five minutes; use `/cancel_login` to stop sooner. Only enter credentials if you trust the bot operator and the machine running it.
- Use `/logout` to revoke the linked Telegram session and clear private downloads still cached for your account. Protect the `telegram_sessions/` directory and its backups as account credentials.
- Telegram link downloads are checked against the source file size before they are offered for processing. Interrupted downloads resume from the last complete chunk. Files above the bot's 2 GB limit use the connected Premium account and storage channel up to 4 GB; larger results are split into parts. If Telegram cannot copy a storage post into the user's chat, the bot provides a storage channel link.
