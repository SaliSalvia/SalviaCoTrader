"""Unit tests for multi-key free provider configuration and search parsers."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings, _env_keys  # noqa: E402


class TestMultiKeyConfig(unittest.TestCase):
    def test_env_keys_supports_multiple_comma_separated_values_and_dedupes(self) -> None:
        with patch.dict(
            os.environ,
            {"MY_KEYS": " key1 , key2,key1 ,, key3 "},
            clear=False,
        ):
            self.assertEqual(_env_keys("MY_KEYS"), ["key1", "key2", "key3"])

    def test_env_keys_merges_primary_and_legacy_variables(self) -> None:
        with patch.dict(
            os.environ,
            {"NEW_KEYS": "new1,new2", "LEGACY_KEY": "old1,new2"},
            clear=False,
        ):
            self.assertEqual(_env_keys("NEW_KEYS", "LEGACY_KEY"), ["new1", "new2", "old1"])

    def test_settings_loads_multiple_search_and_analysis_keys(self) -> None:
        env = {
            "GEMINI_API_KEYS": "g1,g2",
            "TAVILY_API_KEYS": "t1,t2",
            "BRAVE_SEARCH_API_KEYS": "b1",
            "GROQ_API_KEYS": "q1,q2",
            "DOMESTIC_AI_API_KEYS": "d1,d2",
        }
        with patch.dict(os.environ, env, clear=False):
            settings = Settings()
        self.assertEqual(settings.gemini_api_keys, ["g1", "g2"])
        self.assertEqual(settings.tavily_api_keys, ["t1", "t2"])
        self.assertEqual(settings.brave_search_api_keys, ["b1"])
        self.assertEqual(settings.groq_api_keys, ["q1", "q2"])
        self.assertEqual(settings.domestic_ai_api_keys, ["d1", "d2"])
        self.assertEqual(settings.tavily_api_key, "t1")
        self.assertEqual(settings.domestic_ai_api_key, "d1")

    def test_legacy_single_key_variables_still_work(self) -> None:
        env = {
            "GEMINI_API_KEYS": "",
            "GEMINI_API_KEY": "single-gemini",
            "TAVILY_API_KEYS": "",
            "TAVILY_API_KEY": "single-tavily",
            "GROQ_API_KEYS": "",
            "GROQ_API_KEY": "",
        }
        with patch.dict(os.environ, env, clear=False):
            settings = Settings()
        self.assertEqual(settings.gemini_api_keys, ["single-gemini"])
        self.assertEqual(settings.tavily_api_keys, ["single-tavily"])


class TestGeminiSearchParsing(unittest.TestCase):
    def test_parses_json_array_and_strips_code_fence(self) -> None:
        from app.adapters.news import NewsAdapter

        text = (
            "```json\n"
            '[{"title": "رشد فروش ماهانه فولاد در کدال", "url": "https://codal.ir/1"},'
            ' {"title": "خبر تست", "url": "https://example.com/x"}]\n'
            "```"
        )
        items = NewsAdapter._parse_gemini_search_items(text, {})
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].title, "رشد فروش ماهانه فولاد در کدال")
        self.assertTrue(items[0].is_credible)
        self.assertFalse(items[1].is_credible)

    def test_falls_back_to_grounding_chunks_when_text_is_not_json(self) -> None:
        from app.adapters.news import NewsAdapter

        candidate = {
            "groundingMetadata": {
                "groundingChunks": [
                    {"web": {"title": "خبر از سنا", "uri": "https://www.sena.ir/news/1"}},
                    {"web": {"title": "خبر دیگر", "uri": "https://boursenews.ir/2"}},
                ]
            }
        }
        items = NewsAdapter._parse_gemini_search_items("متن آزاد بدون آرایه", candidate)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].url, "https://www.sena.ir/news/1")
        self.assertTrue(all(item.is_credible for item in items))


if __name__ == "__main__":
    unittest.main()
