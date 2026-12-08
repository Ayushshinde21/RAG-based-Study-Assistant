import contextlib
import io
import unittest
from types import SimpleNamespace
from unittest import mock

from scripts import check_groq


class TestGroqKeyCheck(unittest.TestCase):
    def test_unauthorized_key_is_reported_without_printing_it(self):
        secret = "gsk_test_secret_value_do_not_print"
        response = SimpleNamespace(status_code=401, ok=False)
        output = io.StringIO()
        with mock.patch.dict("os.environ", {"GROQ_API_KEY": secret, "GROQ_MODEL": "openai/gpt-oss-20b"}, clear=True):
            with mock.patch.object(check_groq, "load_dotenv"):
                with mock.patch.object(check_groq.requests, "get", return_value=response) as get_request:
                    with contextlib.redirect_stdout(output):
                        result = check_groq.main()
        self.assertEqual(result, 4)
        self.assertNotIn(secret, output.getvalue())
        self.assertEqual(get_request.call_args.kwargs["headers"]["Authorization"], f"Bearer {secret}")

    def test_success_requires_configured_model_to_be_available(self):
        secret = "gsk_test_secret_value_do_not_print"
        response = SimpleNamespace(
            status_code=200,
            ok=True,
            json=lambda: {"data": [
                {"id": "openai/gpt-oss-20b"},
                {"id": "openai/gpt-oss-120b"},
            ]},
        )
        output = io.StringIO()
        with mock.patch.dict("os.environ", {"GROQ_API_KEY": secret, "GROQ_MODEL": "openai/gpt-oss-20b"}, clear=True):
            with mock.patch.object(check_groq, "load_dotenv"):
                with mock.patch.object(check_groq.requests, "get", return_value=response):
                    with contextlib.redirect_stdout(output):
                        result = check_groq.main()
        self.assertEqual(result, 0)
        self.assertIn("Groq accepted", output.getvalue())
        self.assertIn("openai/gpt-oss-20b", output.getvalue())
        self.assertIn("openai/gpt-oss-120b", output.getvalue())
        self.assertNotIn(secret, output.getvalue())


if __name__ == "__main__":
    unittest.main()
