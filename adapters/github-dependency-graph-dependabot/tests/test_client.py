import unittest
from unittest.mock import patch

from srac_github_dependency.client import GitHubClient
from srac_github_dependency.transport import SafeRedirectHandler
from urllib.request import Request


class FakeResponse:
    def __init__(self, payload, headers=None, status=200):
        self.payload = payload
        self.headers = headers or {}
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        import json
        return json.dumps(self.payload).encode("utf-8")


class ClientTests(unittest.TestCase):
    @patch("srac_github_dependency.client.safe_urlopen")
    def test_api_version_header_is_configurable(self, mocked_open):
        mocked_open.return_value = FakeResponse({"ok": True}, {"Content-Type": "application/json"})
        client = GitHubClient(token="test-token", api_version="2022-11-28")
        client.get_json("/repos/acme/widget")
        request = mocked_open.call_args.args[0]
        self.assertEqual(request.get_header("X-github-api-version"), "2022-11-28")

    def test_client_rejects_non_https_or_credentialed_api_urls(self):
        with self.assertRaises(ValueError):
            GitHubClient(api_url="http://api.github.com")
        with self.assertRaises(ValueError):
            GitHubClient(api_url="https://user:secret@api.github.com")

    def test_cross_origin_redirect_strips_credentials(self):
        request = Request(
            "https://api.github.com/repos/acme/widget",
            headers={"Authorization": "Bearer secret", "Cookie": "session=secret"},
        )
        redirected = SafeRedirectHandler().redirect_request(
            request, None, 302, "Found", {}, "https://downloads.example/report.json"
        )
        self.assertIsNone(redirected.get_header("Authorization"))
        self.assertIsNone(redirected.get_header("Cookie"))

    def test_http_downgrade_redirect_is_rejected(self):
        request = Request(
            "https://api.github.com/repos/acme/widget",
            headers={"Authorization": "Bearer secret"},
        )
        from urllib.error import HTTPError
        with self.assertRaises(HTTPError):
            SafeRedirectHandler().redirect_request(
                request, None, 302, "Found", {}, "http://downloads.example/report.json"
            )

    def test_same_origin_redirect_preserves_authorization(self):
        request = Request(
            "https://api.github.com/repos/acme/widget",
            headers={"Authorization": "Bearer secret"},
        )
        redirected = SafeRedirectHandler().redirect_request(
            request, None, 302, "Found", {}, "https://api.github.com/repos/acme/widget/report"
        )
        self.assertEqual(redirected.get_header("Authorization"), "Bearer secret")

    @patch("srac_github_dependency.client.safe_urlopen")
    def test_alerts_follow_link_header(self, mocked_open):
        first = FakeResponse(
            [{"number": 1}],
            {"Content-Type": "application/json",
             "Link": '<https://api.github.com/repos/acme/widget/dependabot/alerts?per_page=100&after=cursor>; rel="next"'}
        )
        second = FakeResponse([{"number": 2}], {"Content-Type": "application/json"})
        mocked_open.side_effect = [first, second]
        client = GitHubClient(token="test-token")
        alerts = client.dependabot_alerts("acme", "widget")
        self.assertEqual([a["number"] for a in alerts], [1, 2])
        self.assertEqual(mocked_open.call_count, 2)
        first_url = mocked_open.call_args_list[0].args[0].full_url
        self.assertNotIn("state=", first_url)

    @patch("srac_github_dependency.client.safe_urlopen")
    def test_alerts_state_filter_is_explicit(self, mocked_open):
        mocked_open.return_value = FakeResponse(
            [{"number": 3}], {"Content-Type": "application/json"}
        )
        GitHubClient(token="test-token").dependabot_alerts("acme", "widget", "open")
        request = mocked_open.call_args.args[0]
        self.assertIn("state=open", request.full_url)

    def test_sbom_rejects_report_url_on_an_untrusted_origin(self):
        client = GitHubClient(token="sensitive-token")
        client._request = unittest.mock.Mock(return_value=(
            201, {"sbom_url": "https://attacker.example/collect"}, {}
        ))
        with self.assertRaisesRegex(Exception, "not on the configured GitHub API origin"):
            client.sbom("acme", "widget")
        self.assertEqual(client._request.call_count, 1)

    @patch("srac_github_dependency.client.safe_urlopen")
    def test_bearer_token_is_not_sent_to_a_different_origin(self, mocked_open):
        mocked_open.return_value = FakeResponse({"ok": True}, {"Content-Type": "application/json"})
        client = GitHubClient(token="sensitive-token")
        client._request("https://downloads.example/report.json")
        request = mocked_open.call_args.args[0]
        self.assertIsNone(request.get_header("Authorization"))

    @patch("srac_github_dependency.client.time.sleep")
    def test_sbom_accepts_201_and_polls_202(self, mocked_sleep):
        client = GitHubClient(token="test-token", poll_interval=0, max_polls=2)
        client._request = unittest.mock.Mock(side_effect=[
            (201, {"sbom_url": "https://api.github.com/report/uuid"}, {}),
            (202, None, {}),
            (200, {"sbom": {"spdxVersion": "SPDX-2.3", "packages": []}}, {}),
        ])
        self.assertEqual(client.sbom("acme", "widget"), {"spdxVersion": "SPDX-2.3", "packages": []})
        self.assertEqual(client._request.call_count, 3)
        mocked_sleep.assert_called_once_with(0)


if __name__ == "__main__":
    unittest.main()
