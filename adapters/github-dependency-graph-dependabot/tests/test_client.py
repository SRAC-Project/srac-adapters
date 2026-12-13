import unittest
from unittest.mock import patch

from srac_github_dependency.client import GitHubClient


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
    @patch("srac_github_dependency.client.urllib.request.urlopen")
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

    @patch("srac_github_dependency.client.urllib.request.urlopen")
    def test_alerts_state_filter_is_explicit(self, mocked_open):
        mocked_open.return_value = FakeResponse(
            [{"number": 3}], {"Content-Type": "application/json"}
        )
        GitHubClient(token="test-token").dependabot_alerts("acme", "widget", "open")
        request = mocked_open.call_args.args[0]
        self.assertIn("state=open", request.full_url)


if __name__ == "__main__":
    unittest.main()
