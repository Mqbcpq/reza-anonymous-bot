import unittest

from services.ai_features import AITask, build_task_prompt, classify_message


class AIFeatureTests(unittest.TestCase):
    def test_prompt_is_bounded_and_includes_task(self):
        prompt = build_task_prompt(AITask.TRANSLATE, "سلام", "German")
        self.assertIn("German", prompt)
        self.assertIn("سلام", prompt)

    def test_empty_and_oversized_input_rejected(self):
        with self.assertRaises(ValueError):
            build_task_prompt(AITask.REPLY, "   ")
        with self.assertRaises(ValueError):
            build_task_prompt(AITask.REPLY, "x" * 5001)

    def test_unknown_task_rejected(self):
        with self.assertRaises(ValueError):
            build_task_prompt("delete_everything", "hello")

    def test_classifies_basic_intents(self):
        self.assertEqual(classify_message("سلام").intent, "greeting")
        self.assertEqual(classify_message("چطور کار می‌کند؟").intent, "question")
        self.assertEqual(classify_message("ممنون").intent, "gratitude")

    def test_urgent_signal_is_flag_only(self):
        result = classify_message("کمک فوری لازم دارم")
        self.assertTrue(result.needs_careful_review)
        self.assertEqual(result.intent, "urgent_help")


if __name__ == "__main__":
    unittest.main()
