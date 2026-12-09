from srac_jira.client import JiraClient


class FakeResponse:
    ok = True

    def __init__(self, payload):
        self.payload = payload
        self.text = ""

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.headers = {}
        self.auth = None
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params, timeout))
        return FakeResponse(self.responses.pop(0))


def test_jql_search_follows_next_page_token():
    session = FakeSession([
        {"issues": [{"id": "1", "key": "A-1"}], "nextPageToken": "cursor-2"},
        {"issues": [{"id": "2", "key": "A-2"}], "isLast": True},
    ])
    client = JiraClient("https://example.atlassian.net", "user@example.com", "token", session=session)
    issues = list(client.search_issues("project = A", ["summary"], page_size=1))
    assert [item["key"] for item in issues] == ["A-1", "A-2"]
    assert session.calls[0][0].endswith("/rest/api/3/search/jql")
    assert session.calls[1][1]["nextPageToken"] == "cursor-2"


def test_changelog_uses_start_at_pagination():
    session = FakeSession([
        {"values": [{"id": "10"}], "startAt": 0, "total": 2, "isLast": False},
        {"values": [{"id": "11"}], "startAt": 1, "total": 2, "isLast": True},
    ])
    client = JiraClient("https://example.atlassian.net", "user@example.com", "token", session=session)
    items = client.get_changelog("A-1", page_size=1)
    assert [item["id"] for item in items] == ["10", "11"]
    assert session.calls[1][1]["startAt"] == 1
