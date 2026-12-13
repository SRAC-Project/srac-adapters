import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from srac_github_dependency.auth import GitHubAuthError, resolve_token


class FakeResponse:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps({"token": "installation-token"}).encode("utf-8")


class AuthTests(unittest.TestCase):
    @patch.dict("os.environ", {}, clear=True)
    def test_app_auth_refuses_http_api_url(self):
        with self.assertRaisesRegex(GitHubAuthError, "HTTPS"):
            resolve_token("http://api.github.com")

    @patch.dict("os.environ", {"GITHUB_TOKEN": "user-token"}, clear=True)
    def test_explicit_token_takes_precedence(self):
        self.assertEqual(resolve_token("https://api.github.com"), "user-token")

    @patch.dict("os.environ", {"GITHUB_APP_ID": "123"}, clear=True)
    def test_partial_app_configuration_fails_closed(self):
        with self.assertRaisesRegex(GitHubAuthError, "incomplete"):
            resolve_token("https://api.github.com")

    def test_app_installation_token_is_minted_without_exposing_private_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            key_path = Path(tmp) / "app.pem"
            key_path.write_text("PRIVATE-KEY-MATERIAL", encoding="utf-8")
            env = {
                "GITHUB_APP_ID": "123",
                "GITHUB_APP_INSTALLATION_ID": "456",
                "GITHUB_APP_PRIVATE_KEY_PATH": str(key_path),
            }
            fake_jwt = types.SimpleNamespace(encode=lambda claims, key, algorithm: "signed-app-jwt")
            with patch.dict("os.environ", env, clear=True), \
                 patch.dict(sys.modules, {"jwt": fake_jwt}), \
                 patch("srac_github_dependency.auth.safe_urlopen", return_value=FakeResponse()) as mocked:
                self.assertEqual(resolve_token("https://api.github.com"), "installation-token")
            request = mocked.call_args.args[0]
            self.assertEqual(request.method, "POST")
            self.assertEqual(request.get_header("Authorization"), "Bearer signed-app-jwt")
            self.assertIn("/app/installations/456/access_tokens", request.full_url)
            self.assertNotIn("PRIVATE-KEY-MATERIAL", request.data.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
