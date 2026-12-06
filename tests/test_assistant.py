"""Unit tests for settings and local conversation storage."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from assistant import AssistantError, ConversationMemory, DEFAULT_SETTINGS, SettingsStore


class SettingsStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.settings_path = Path(self.temp_dir.name) / "settings.json"
        self.settings = SettingsStore(self.settings_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_defaults_are_available_without_a_file(self) -> None:
        self.assertEqual(self.settings.values, DEFAULT_SETTINGS)

    def test_valid_setting_is_saved_and_loaded(self) -> None:
        self.settings.set_value("temperature", "0.4")

        loaded = SettingsStore(self.settings_path)
        self.assertEqual(loaded.values["temperature"], 0.4)

    def test_invalid_values_are_rejected(self) -> None:
        invalid_values = [
            ("temperature", "nan"),
            ("temperature", "2.1"),
            ("context", "511"),
            ("max_tokens", "4097"),
            ("model", "model with spaces"),
            ("unknown", "1"),
        ]
        for key, value in invalid_values:
            with self.subTest(key=key, value=value):
                with self.assertRaises(AssistantError):
                    self.settings.set_value(key, value)

    def test_corrupt_settings_file_has_a_clear_error(self) -> None:
        self.settings_path.write_text("not json", encoding="utf-8")

        with self.assertRaises(AssistantError):
            SettingsStore(self.settings_path)


class ConversationMemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.memory = ConversationMemory(Path(self.temp_dir.name) / "history.sqlite3")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_recent_messages_are_returned_in_conversation_order(self) -> None:
        self.memory.add_message("user", "first")
        self.memory.add_message("assistant", "second")
        self.memory.add_message("user", "third")

        self.assertEqual(
            self.memory.recent_messages(2),
            [
                {"role": "assistant", "content": "second"},
                {"role": "user", "content": "third"},
            ],
        )

    def test_clear_removes_saved_messages(self) -> None:
        self.memory.add_message("user", "hello")

        self.memory.clear()

        self.assertEqual(self.memory.recent_messages(10), [])

    def test_database_rejects_unknown_message_roles(self) -> None:
        with self.assertRaises(sqlite3.IntegrityError):
            self.memory.add_message("system", "not a stored conversation role")


if __name__ == "__main__":
    unittest.main()
