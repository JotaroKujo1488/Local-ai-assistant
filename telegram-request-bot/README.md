# Telegram Request Manager

A Telegram bot built with Python that collects service requests, notifies the owner, and lets both sides follow the request status.

This project demonstrates Telegram Bot API integration, guided conversations, SQLite persistence, access checks for owner commands, environment-based secret handling, and clear user feedback.

## Features

- Guides a user through a request form and shows a preview before submission.
- Saves confirmed requests to a local SQLite database.
- Notifies the configured owner about each new request.
- Lets users review or delete their own requests.
- Lets the owner review request details, update statuses, and reply through the bot.
- Restricts management commands to the Telegram ID configured by the owner.
- Keeps the bot token and local database out of Git.

## Requirements

- Python 3.10 or newer
- A Telegram bot token created by the project owner through Telegram's official bot setup flow

## Setup

Open this folder in Visual Studio Code. In a terminal inside the folder, create and activate a virtual environment, then install the dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` and add the private bot token to `TELEGRAM_BOT_TOKEN`:

```text
TELEGRAM_BOT_TOKEN=your_private_token
ADMIN_USER_ID=
```

Start the bot and send it `/start` from the owner's Telegram account. The reply shows that account's numeric Telegram ID. Stop the bot, put that number in `ADMIN_USER_ID`, save `.env`, and restart the bot. The owner must start the bot before it can send them request notifications.

Never commit or share `.env`, screenshots showing the token, or the token itself. If the token is exposed, revoke it through Telegram's bot management tool and replace it locally. The `.gitignore` excludes `.env` and the SQLite data folder.

## Run

```powershell
python bot.py
```

The bot uses long polling. The computer and this process must stay on while it is in use; no public server is required for local development.

## Commands

| Command | Access | Description |
| --- | --- | --- |
| `/start` | Everyone | Show the menu and the sender's Telegram ID |
| `/new` | Everyone | Start a request |
| `/my_requests` | Everyone | List the sender's latest requests and statuses |
| `/delete ID` | Request owner | Delete one of the sender's requests |
| `/cancel` | Everyone | Cancel the active request form |
| `/requests` | Configured owner | List the latest requests |
| `/request ID` | Configured owner | View one request's details |
| `/status ID new\|in_progress\|closed` | Configured owner | Change a request status and notify its sender |
| `/reply ID message` | Configured owner | Send a reply to the request sender through the bot |
| `/help` | Everyone | Show command help |

## Request flow

1. The user enters a title and description.
2. The bot displays a preview and explains that the request will be stored locally and sent to the configured owner.
3. The user confirms or cancels.
4. The owner receives the request and can update its status or reply.

The bot stores the Telegram numeric user ID, request title, description, status, and creation time in `data/requests.sqlite3`. Users should not send passwords or other sensitive information. This sample is intended for development with test data, not as a production service.

## Project structure

```text
telegram-request-bot/
├── .env.example
├── .gitignore
├── README.md
├── bot.py
└── requirements.txt
```

## Limitations

- Data stays on the computer running the bot; it is not backed up or synchronized.
- The bot stops responding when the computer or process is offline.
- The owner manages requests through Telegram commands; there is no web dashboard.
