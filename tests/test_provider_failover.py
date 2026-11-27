import os
import unittest
from unittest.mock import AsyncMock, call, patch

import rag_pipe_line
from evaluation import evaluate_ragas


class GeminiKeyRotationTests(unittest.TestCase):
    @patch.dict(
        os.environ,
        {
            "GEMINI_API_KEY": "primary-test-key",
            "GEMINI_API_KEY_2": "secondary-test-key",
            "GENERATOR": "auto",
        },
    )
    @patch.object(rag_pipe_line, "generate_with_groq")
    @patch.object(rag_pipe_line, "generate_with_gemini")
    def test_rag_tries_second_gemini_key_before_groq(
        self,
        generate_with_gemini,
        generate_with_groq,
    ):
        generate_with_gemini.side_effect = [
            RuntimeError("primary key rejected"),
            ("answer", "gemini-3.5-flash-lite"),
        ]

        result = rag_pipe_line.generate_answer("test question")

        self.assertEqual(result, ("answer", "gemini-3.5-flash-lite"))
        self.assertEqual(
            generate_with_gemini.call_args_list,
            [
                call("test question", api_key="primary-test-key"),
                call("test question", api_key="secondary-test-key"),
            ],
        )
        generate_with_groq.assert_not_called()

    @patch.dict(
        os.environ,
        {
            "GEMINI_API_KEY": "primary-test-key",
            "GEMINI_API_KEY_2": "secondary-test-key",
            "GENERATOR": "auto",
        },
    )
    @patch.object(
        rag_pipe_line,
        "generate_with_groq",
        return_value=("fallback answer", "openai/gpt-oss-20b"),
    )
    @patch.object(rag_pipe_line, "generate_with_gemini")
    def test_rag_uses_groq_after_both_gemini_keys_fail(
        self,
        generate_with_gemini,
        generate_with_groq,
    ):
        generate_with_gemini.side_effect = [
            RuntimeError("primary key rejected"),
            RuntimeError("secondary key rejected"),
        ]

        result = rag_pipe_line.generate_answer("test question")

        self.assertEqual(
            result,
            ("fallback answer", "openai/gpt-oss-20b"),
        )
        self.assertEqual(generate_with_gemini.call_count, 2)
        generate_with_groq.assert_called_once_with("test question")


class EvaluationKeyRotationTests(unittest.IsolatedAsyncioTestCase):
    async def test_evaluator_uses_groq_after_both_gemini_keys_fail(self):
        record = {
            "id": "q-test",
            "user_input": "question",
            "model": "source-model",
            "response": "answer",
        }
        groq_result = {"id": "q-test", "provider": "openai/gpt-oss-20b"}
        evaluate_provider = AsyncMock(
            side_effect=[
                (None, RuntimeError("primary key rejected")),
                (None, RuntimeError("secondary key rejected")),
                (groq_result, None),
            ]
        )

        with patch.object(
            evaluate_ragas,
            "evaluate_record_with_provider",
            evaluate_provider,
        ):
            result = await evaluate_ragas.evaluate_record(
                record,
                {},
                object(),
                object(),
                primary_model=evaluate_ragas.GEMINI_MODEL,
                secondary_metrics=object(),
                primary_key_name="GEMINI_API_KEY",
                secondary_key_name="GEMINI_API_KEY_2",
            )

        self.assertIs(result, groq_result)
        self.assertEqual(evaluate_provider.await_count, 3)
        self.assertEqual(
            [entry.args[2] for entry in evaluate_provider.await_args_list],
            [
                evaluate_ragas.GEMINI_MODEL,
                evaluate_ragas.GEMINI_MODEL,
                evaluate_ragas.GROQ_MODEL,
            ],
        )


if __name__ == "__main__":
    unittest.main()
