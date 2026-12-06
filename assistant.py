"""A local command-line AI assistant with persistent memory and model settings."""

from __future__ import annotations

import json
import math
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


OLLAMA_BASE_URL = "http://127.0.0.1:11434"
OLLAMA_CHAT_URL = f"{OLLAMA_BASE_URL}/api/chat"
OLLAMA_MODELS_URL = f"{OLLAMA_BASE_URL}/api/tags"
DATA_DIRECTORY = Path.home() / ".local_ai_assistant"
DATABASE_PATH = DATA_DIRECTORY / "history.sqlite3"
SETTINGS_PATH = DATA_DIRECTORY / "settings.json"
DEFAULT_SETTINGS = {
    "model": "gemma3:1b",
    "temperature": 0.8,
    "context": 4096,
    "max_tokens": 512,
}
SYSTEM_PROMPT = (
    "You are a helpful assistant. Answer clearly and honestly. "
    "Use the same language as the user's latest message. If you are unsure, say so."
)
MAX_MESSAGE_LENGTH = 8_000
MAX_CONTEXT_MESSAGES = 12
HISTORY_DISPLAY_MESSAGES = 20
REQUEST_TIMEOUT_SECONDS = 120


class AssistantError(Exception):
    """An error that can be explained without exposing private data."""


class SettingsStore:
    """Load and persist validated model settings as a local JSON file."""

    def __init__(self, settings_path: Path = SETTINGS_PATH) -> None:
        self.settings_path = settings_path
        self.values = dict(DEFAULT_SETTINGS)
        if self.settings_path.exists():
            try:
                saved = json.loads(self.settings_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                raise AssistantError(
                    "Could not read settings.json. Fix or remove the invalid settings file."
                ) from None
            if not isinstance(saved, dict):
                raise AssistantError("Settings file must contain a JSON object.")
            for key, value in saved.items():
                if key in DEFAULT_SETTINGS:
                    self.values[key] = self._validate(key, str(value))

    @staticmethod
    def _validate(key: str, value: str) -> str | float | int:
        if key == "model":
            model = value.strip()
            if not model or any(char.isspace() for char in model):
                raise AssistantError("Model name must be non-empty and contain no spaces.")
            return model

        if key == "temperature":
            try:
                temperature = float(value)
            except ValueError:
                raise AssistantError("Temperature must be a number from 0 to 2.") from None
            if not math.isfinite(temperature) or not 0 <= temperature <= 2:
                raise AssistantError("Temperature must be from 0 to 2.")
            return temperature

        if key in {"context", "max_tokens"}:
            try:
                number = int(value)
            except ValueError:
                raise AssistantError(f"{key} must be a whole number.") from None
            limits = {"context": (512, 32768), "max_tokens": (32, 4096)}
            minimum, maximum = limits[key]
            if not minimum <= number <= maximum:
                raise AssistantError(f"{key} must be from {minimum} to {maximum}.")
            return number

        raise AssistantError("Unknown setting. Use model, temperature, context, or max_tokens.")

    def set_value(self, key: str, value: str) -> None:
        if key not in DEFAULT_SETTINGS:
            raise AssistantError("Unknown setting. Use model, temperature, context, or max_tokens.")
        parsed = self._validate(key, value)
        old_value = self.values[key]
        self.values[key] = parsed
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            temporary_path = self.settings_path.with_suffix(".tmp")
            temporary_path.write_text(
                json.dumps(self.values, indent=2) + "\n",
                encoding="utf-8",
            )
            temporary_path.replace(self.settings_path)
        except OSError:
            self.values[key] = old_value
            raise AssistantError("Could not save settings to the local settings file.") from None


class ConversationMemory:
    """Store chat messages in a local SQLite database."""

    def __init__(self, database_path: Path = DATABASE_PATH) -> None:
        self.database_path = database_path
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path)
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

    def add_message(self, role: str, content: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO messages (role, content) VALUES (?, ?)",
                (role, content),
            )

    def recent_messages(self, limit: int) -> list[dict[str, str]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT role, content FROM messages ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        rows.reverse()
        return [{"role": role, "content": content} for role, content in rows]

    def clear(self) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM messages")


def list_local_models() -> list[str]:
    """Return model names already available in the local Ollama service."""
    request = Request(OLLAMA_MODELS_URL, headers={"Accept": "application/json"})
    try:
        with urlopen(request, timeout=10) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError):
        raise AssistantError("Could not reach Ollama. Start the Ollama app and try again.") from None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise AssistantError("Ollama returned a response in an unexpected format.") from None

    if not isinstance(result, dict) or not isinstance(result.get("models"), list):
        raise AssistantError("Ollama returned a response in an unexpected format.")
    return sorted(
        model["name"]
        for model in result["models"]
        if isinstance(model, dict) and isinstance(model.get("name"), str)
    )


def ask_local_model(
    message: str,
    conversation: list[dict[str, str]],
    settings: dict[str, str | float | int],
) -> str:
    """Ask the local Ollama service for a response."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, *conversation]
    messages.append({"role": "user", "content": message})
    payload = {
        "model": settings["model"],
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": settings["temperature"],
            "num_ctx": settings["context"],
            "num_predict": settings["max_tokens"],
        },
    }
    request = Request(
        OLLAMA_CHAT_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        if error.code == 404:
            raise AssistantError(
                f"Model '{settings['model']}' is not available. Download it with: "
                f"ollama pull {settings['model']}"
            ) from None
        if error.code >= 500:
            raise AssistantError("Ollama returned a server error. Try again in a moment.") from None
        raise AssistantError(f"Ollama rejected the request (HTTP {error.code}).") from None
    except URLError:
        raise AssistantError(
            "Ollama is not responding. Start the Ollama app, then send the message again."
        ) from None
    except TimeoutError:
        raise AssistantError(
            "The local model took too long to respond. Try again or use a smaller model."
        ) from None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise AssistantError("Ollama returned a response in an unexpected format.") from None

    if not isinstance(result, dict):
        raise AssistantError("Ollama returned a response in an unexpected format.")
    model_message = result.get("message")
    if not isinstance(model_message, dict):
        raise AssistantError("Ollama returned a response in an unexpected format.")
    reply = model_message.get("content", "")
    if not isinstance(reply, str) or not reply.strip():
        raise AssistantError("The local model returned an empty reply. Try another message.")
    return reply.strip()


def show_settings(settings: SettingsStore) -> None:
    values = settings.values
    print("Current model settings:")
    print(f"  model       : {values['model']}")
    print(f"  temperature : {values['temperature']} (lower = more predictable)")
    print(f"  context     : {values['context']} tokens (larger uses more memory)")
    print(f"  max_tokens  : {values['max_tokens']} (maximum reply length)\n")


def show_history(memory: ConversationMemory) -> None:
    """Print the most recent locally saved messages."""
    messages = memory.recent_messages(HISTORY_DISPLAY_MESSAGES)
    if not messages:
        print("No saved messages yet.\n")
        return

    print("Recent conversation:")
    for item in messages:
        speaker = "You" if item["role"] == "user" else "Assistant"
        print(f"{speaker}: {item['content']}\n")


def print_help() -> None:
    print(
        "Commands:\n"
        "  /models                   List models installed in Ollama\n"
        "  /settings                 Show current model settings\n"
        "  /set <name> <value>       Change and save a setting\n"
        "  /history                  Show recent saved messages\n"
        "  /clear                    Delete saved conversation history\n"
        "  /help                     Show this help\n"
        "  /exit                     Quit the assistant\n\n"
        "Settings: model, temperature (0-2), context (512-32768), max_tokens (32-4096).\n"
        "Example: /set temperature 0.5\n"
    )


def handle_set_command(settings: SettingsStore, message: str) -> None:
    parts = message.split(maxsplit=2)
    if len(parts) != 3:
        print("Usage: /set <model|temperature|context|max_tokens> <value>\n")
        return
    key, value = parts[1], parts[2]
    try:
        settings.set_value(key, value)
    except AssistantError as error:
        print(f"Could not update setting: {error}\n", file=sys.stderr)
        return
    print(f"Saved {key} = {settings.values[key]}\n")


def main() -> int:
    """Run the interactive assistant."""
    try:
        settings = SettingsStore()
        memory = ConversationMemory()
    except AssistantError as error:
        print(f"Could not load settings: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"Could not open local data: {error}", file=sys.stderr)
        return 1
    except sqlite3.Error as error:
        print(f"Could not initialize local memory: {error}", file=sys.stderr)
        return 1

    print(f"Local AI Assistant | model: {settings.values['model']}")
    print("Type /help for commands. Settings and chat history are saved on this computer.\n")

    try:
        while True:
            try:
                message = input("You > ").strip()
            except EOFError:
                print("\nSession ended.")
                return 0

            command = message.lower()
            if command in {"/exit", "/quit"}:
                print("Goodbye.")
                return 0
            if command == "/help":
                print_help()
                continue
            if command == "/settings":
                show_settings(settings)
                continue
            if command == "/set" or command.startswith("/set "):
                handle_set_command(settings, message)
                continue
            if command == "/models":
                try:
                    models = list_local_models()
                except AssistantError as error:
                    print(f"Error: {error}\n", file=sys.stderr)
                    continue
                if models:
                    print("Installed models:")
                    print("\n".join(f"  {model}" for model in models), "\n")
                else:
                    print("No models are installed. Download one with: ollama pull gemma3:1b\n")
                continue
            if command == "/history":
                try:
                    show_history(memory)
                except sqlite3.Error as error:
                    print(f"Could not read saved history: {error}", file=sys.stderr)
                continue
            if command == "/clear":
                try:
                    confirmation = input("Delete all saved messages? Type 'yes' to confirm: ")
                except EOFError:
                    print("\nSession ended.")
                    return 0
                if confirmation.strip().lower() == "yes":
                    try:
                        memory.clear()
                        print("Saved conversation history cleared.\n")
                    except sqlite3.Error as error:
                        print(f"Could not clear saved history: {error}", file=sys.stderr)
                else:
                    print("History kept.\n")
                continue
            if not message:
                continue
            if len(message) > MAX_MESSAGE_LENGTH:
                print(f"Message is too long. Limit: {MAX_MESSAGE_LENGTH} characters.\n")
                continue

            try:
                context = memory.recent_messages(MAX_CONTEXT_MESSAGES)
            except sqlite3.Error as error:
                print(f"Could not read saved history: {error}", file=sys.stderr)
                continue
            try:
                reply = ask_local_model(message, context, settings.values)
            except AssistantError as error:
                print(f"Error: {error}\n", file=sys.stderr)
                continue

            try:
                memory.add_message("user", message)
                memory.add_message("assistant", reply)
            except sqlite3.Error as error:
                print(f"Could not save this conversation: {error}", file=sys.stderr)

            print(f"\nAssistant > {reply}\n")
    except KeyboardInterrupt:
        print("\nSession ended.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
