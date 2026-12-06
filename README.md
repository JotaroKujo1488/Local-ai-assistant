# Local AI Assistant

A command-line AI assistant built with Python, Ollama, and SQLite. It runs a local language model, keeps a short conversation context between messages, and saves chat history on the computer.

This portfolio project demonstrates HTTP requests to a local service, persistent storage with SQLite, command-line interaction, and user-facing error handling.

## Features

- Runs a model through the local Ollama service; no cloud API key is required.
- Stores conversation history in a local SQLite database.
- Sends the 12 most recent messages as context for each new reply.
- Lets users change the model and generation settings from the chat prompt.
- Provides `/models`, `/settings`, `/set`, `/history`, `/clear`, `/help`, and `/exit` commands.
- Handles a stopped Ollama service, a missing model, network timeouts, and unexpected responses.
- Uses only Python's standard library; no `pip` packages are required.

## Requirements

- Python 3.10 or newer
- [Ollama](https://ollama.com/download) installed and running
- A model available in Ollama

The default model is `gemma3:1b`. Ollama lists this model at about 806 MB. The model is downloaded separately from the source code and can be changed with `/set model <name>`. [Model details](https://ollama.com/library/gemma3:1b)

## Setup

1. Install Ollama and start the Ollama app.
2. Download the default model in a terminal:

   ```sh
   ollama pull gemma3:1b
   ```

3. Open this project folder in a terminal and start the assistant:

   ```sh
   python assistant.py
   ```

   On systems where Python is named `python3`, use `python3 assistant.py`.

## Usage

Enter a message at the `You >` prompt. The assistant replies using the local model.

| Command | Action |
| --- | --- |
| `/models` | List models already installed in Ollama |
| `/settings` | Show the current model settings |
| `/set <name> <value>` | Change and save a setting |
| `/history` | Show recent saved messages |
| `/clear` | Clear saved messages after typing `yes` to confirm |
| `/help` | Show available commands |
| `/exit` | End the session |

Available settings:

- `model`: the model name used by Ollama;
- `temperature`: response variation from `0` (more predictable) to `2` (more varied);
- `context`: context window from `512` to `32768` tokens;
- `max_tokens`: maximum reply length from `32` to `4096` tokens.

For example, `/set temperature 0.5` saves a more predictable temperature. To switch to a larger model, download it once with `ollama pull gemma3:4b`, then enter `/set model gemma3:4b`. The 4B model is about 3.4 GB; larger models need more disk space and memory. The setting changes are stored in `~/.local_ai_assistant/settings.json` and persist across launches.

## How memory works

The full conversation history is stored in `~/.local_ai_assistant/history.sqlite3` (the home folder on the current operating system). The assistant uses up to 12 recent messages—about six exchanges—as context for a new reply. `/history` displays the 20 most recent messages. `/clear` removes all stored messages after confirmation. Model settings are saved separately in `~/.local_ai_assistant/settings.json`.

## Privacy

The application sends chat requests to Ollama at `127.0.0.1` on the same computer. It does not use a cloud API or require an API key. The model must be downloaded separately. Chat history is stored locally and is not encrypted, so avoid entering passwords, financial details, or other sensitive information.

## Project structure

```text
.
├── assistant.py   # CLI, local model client, SQLite memory, and settings
├── README.md      # Project overview and setup guide
└── .gitignore     # Excludes local development and database files
```

## Current limitations

- The assistant needs Ollama and a downloaded model to generate replies.
- The model's speed and answer quality depend on the computer and model size.
- Memory is a rolling chat history, not a searchable knowledge base or long-term profile.
- The assistant has no web access or tools that act on the computer.

## Development checks

Run the automated checks with Python's built-in test runner:

```sh
python -m unittest discover -s tests -v
```

The checks cover settings validation and persistence, plus SQLite conversation history. They do not call Ollama or require a downloaded model.
