"""Unit tests for DocuBot retrieval, confidence scoring and guardrails.

Run from the project root:  python -m unittest -v
No API key or network needed.
"""

import os
import tempfile
import unittest

from docubot import DocuBot, tokenize, confidence_label, REFUSAL


class TestTokenize(unittest.TestCase):
    def test_drops_stopwords_and_lowercases(self):
        self.assertEqual(tokenize("Where IS the Token"), ["toke"])

    def test_plural_matches_singular(self):
        self.assertEqual(tokenize("tokens"), tokenize("token"))

    def test_handles_none_and_empty(self):
        self.assertEqual(tokenize(None), [])
        self.assertEqual(tokenize(""), [])


class TestRetrieval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bot = DocuBot("docs")

    def test_chunks_are_smaller_than_documents(self):
        self.assertGreater(len(self.bot.chunks), len(self.bot.documents))

    def test_auth_token_question_finds_generation_paragraph(self):
        top_file, top_text = self.bot.retrieve("Where is the auth token generated?")[0]
        self.assertEqual(top_file, "AUTH.md")
        self.assertIn("generate_access_token", top_text)

    def test_users_endpoint_ranks_first(self):
        top_file, top_text = self.bot.retrieve("Which endpoint lists all users?")[0]
        self.assertEqual(top_file, "API_REFERENCE.md")
        self.assertIn("GET /api/users", top_text)

    def test_database_question(self):
        files = [f for f, _ in self.bot.retrieve("How do I connect to the database?")]
        self.assertIn("DATABASE.md", files)

    def test_top_k_is_respected(self):
        self.assertLessEqual(len(self.bot.retrieve("token", top_k=1)), 1)


class TestGuardrails(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bot = DocuBot("docs")

    def test_off_topic_questions_are_refused(self):
        for query in ["How do I deploy to AWS?",
                      "Is there any mention of payment processing in these docs?",
                      "what is the weather today"]:
            self.assertEqual(self.bot.answer_retrieval_only(query), REFUSAL, query)

    def test_empty_and_stopword_only_queries_are_refused(self):
        for query in ["", "   ", None, "the of and"]:
            self.assertEqual(self.bot.answer_retrieval_only(query), REFUSAL, repr(query))

    def test_rag_refuses_without_calling_llm(self):
        class ExplodingClient:
            def answer_from_snippets(self, *args, **kwargs):
                raise AssertionError("LLM must not be called without evidence")

        bot = DocuBot("docs", llm_client=ExplodingClient())
        self.assertEqual(bot.answer_rag("How do I deploy to AWS?"), REFUSAL)

    def test_rag_survives_llm_failure(self):
        class BrokenClient:
            def answer_from_snippets(self, *args, **kwargs):
                raise ConnectionError("offline")

        bot = DocuBot("docs", llm_client=BrokenClient())
        answer = bot.answer_rag("Where is the auth token generated?")
        self.assertIn("unavailable", answer)

    def test_rag_passes_only_retrieved_snippets(self):
        seen = {}

        class SpyClient:
            def answer_from_snippets(self, query, snippets):
                seen["snippets"] = snippets
                return "ok"

        bot = DocuBot("docs", llm_client=SpyClient())
        bot.answer_rag("Where is the auth token generated?")
        self.assertTrue(0 < len(seen["snippets"]) <= 3)


class TestConfidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bot = DocuBot("docs")

    def test_confidence_in_range_and_labelled(self):
        result = self.bot.retrieve_with_confidence("Where is the auth token generated?")
        self.assertGreaterEqual(result["confidence"], 0.0)
        self.assertLessEqual(result["confidence"], 1.0)
        self.assertIn(result["label"], {"high", "medium", "low"})

    def test_refusal_has_no_label_and_a_reason(self):
        result = self.bot.retrieve_with_confidence("How do I deploy to AWS?")
        self.assertEqual(result["snippets"], [])
        self.assertEqual(result["label"], "none")
        self.assertTrue(result["reason"])

    def test_answerable_beats_unanswerable(self):
        good = self.bot.retrieve_with_confidence("Which endpoint lists all users?")
        bad = self.bot.retrieve_with_confidence("How do I deploy to AWS?")
        self.assertGreater(good["confidence"], bad["confidence"])

    def test_label_thresholds(self):
        self.assertEqual(confidence_label(1.0), "high")
        self.assertEqual(confidence_label(0.5), "medium")
        self.assertEqual(confidence_label(0.2), "low")


class TestErrorHandling(unittest.TestCase):
    def test_missing_docs_folder_uses_fallback_corpus(self):
        bot = DocuBot("this_folder_does_not_exist")
        self.assertGreater(len(bot.documents), 0)
        self.assertTrue(bot.retrieve("Where is the auth token generated?"))

    def test_empty_docs_folder_uses_fallback_corpus(self):
        with tempfile.TemporaryDirectory() as empty:
            bot = DocuBot(empty)
            self.assertGreater(len(bot.documents), 0)

    def test_unreadable_file_is_skipped(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "bad.md"), "wb") as f:
                f.write(b"\xff\xfe\x00bad bytes \x80\x81")
            with open(os.path.join(folder, "good.md"), "w", encoding="utf8") as f:
                f.write("# Good\n\nThe widget service restarts nightly.")
            bot = DocuBot(folder)
            self.assertEqual([name for name, _ in bot.documents], ["good.md"])


if __name__ == "__main__":
    unittest.main()
