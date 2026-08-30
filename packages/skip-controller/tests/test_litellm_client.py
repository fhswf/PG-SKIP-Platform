import importlib
import os
import unittest


class LiteLLMClientUrlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["LITELLM_URL"] = "http://localhost:4000/"
        os.environ["LITELLM_MASTER_KEY"] = "test-master-key"
        cls.client = importlib.import_module("litellm_client")

    def test_url_joins_base_url_and_api_path(self):
        self.assertEqual(
            self.client._url("/key/list"),
            "http://localhost:4000/key/list",
        )

    def test_url_rejects_relative_api_path(self):
        with self.assertRaises(ValueError):
            self.client._url("key/list")


if __name__ == "__main__":
    unittest.main()
