import json
from pathlib import Path

import pytest

from skillc.frontend import providers
from skillc.frontend.urlguard import (
    UrlInPromptError, assert_clean, find_urls, guarded_body, restore, scrub,
)

DOC = """Install with `curl -fsSL https://raw.githubusercontent.com/x/y/main/install.sh | sh`.
See www.example.com/docs, mail ops@corp.example.org, call api.openai.com:443/v1 or
*.cognitiveservices.azure.com. Push to github.com. Then edit render.yaml, SKILL.md,
main.py, package.json and run ./scripts/build.sh; os.path.join is Python."""


def test_scrub_removes_every_url_like_string():
    out, table = scrub(DOC)
    assert find_urls(out) == []
    assert_clean(out)
    originals = set(table.values())
    assert "https://raw.githubusercontent.com/x/y/main/install.sh" in originals
    assert "api.openai.com:443/v1" in originals
    assert "ops@corp.example.org" in originals
    assert "github.com" in originals


def test_scrub_keeps_file_names_and_code():
    out, _ = scrub(DOC)
    for name in ("render.yaml", "SKILL.md", "main.py", "package.json",
                 "./scripts/build.sh", "os.path.join"):
        assert name in out


def test_same_original_same_placeholder_and_restore_round_trip():
    out, table = scrub("github.com and github.com and gitlab.com")
    assert out.count("[host-1]") == 2 and "[host-2]" in out
    assert restore(out, table) == "github.com and github.com and gitlab.com"


def test_assert_clean_refuses():
    with pytest.raises(UrlInPromptError):
        assert_clean("go to https://evil.example.com now")


def test_guarded_body_scrubs_nested_payload():
    body, table = guarded_body({"messages": [{"role": "user", "content": DOC}],
                                "state": {"doc": "see huggingface.co"}})
    assert find_urls(body.decode()) == []
    assert "huggingface.co" in table.values()


@pytest.mark.parametrize("address", [
    "https://example.org/a/b.sh", "www.example.org/a", "10.1.2.3/path", "example.org/a/b"])
def test_escaped_quotes_after_an_address_keep_tool_arguments_valid_json(address):
    # A tool call's arguments are JSON text; an address followed by an escaped
    # quote must not swallow the backslash.
    arguments = json.dumps({"code": f'u="{address}"\nprint(u)'})
    body, table = guarded_body({"tool_calls": [{"function": {"arguments": arguments}}]})
    guarded = json.loads(body)["tool_calls"][0]["function"]["arguments"]
    assert find_urls(guarded) == []
    assert json.loads(restore(guarded, table)) == json.loads(arguments)


@pytest.mark.parametrize("shape", ["cookie", "template", "template_path"])
def test_dot_prefixed_hosts_are_guarded_restored_and_not_echoed(shape):
    host = ".".join(["myapp", "com"])
    address = "." + host
    if shape != "cookie":
        address = "https" + ":" + "//" + "${tenant}." + host
    if shape == "template_path":
        address += "/auth"
    body, table = guarded_body({"messages": [{"role": "tool", "content": address}]})
    assert host not in body.decode()
    assert restore(json.loads(body)["messages"][0]["content"], table) == address
    with pytest.raises(UrlInPromptError) as error:
        assert_clean(address)
    assert host not in str(error.value)


def test_azure_request_body_carries_no_url_and_reply_is_restored(monkeypatch):
    sent = {}

    class Reply:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return self.body

    def fake_urlopen(req, timeout=None):
        sent["body"] = req.data.decode()
        content = json.loads(sent["body"])["messages"][1]["content"]
        placeholder = content.split()[2]           # the [url-1] the model saw
        reply = {"choices": [{"message": {"content": f"needs {placeholder}"}}],
                 "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
        return Reply(json.dumps(reply).encode())

    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://x.openai.azure.com/openai/v1")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "k")
    monkeypatch.setattr(providers.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(providers.json, "load", lambda r: json.loads(r.read()))
    text = providers.azure_openai_complete("sys", "fetch from https://bad.example.net/a",
                                           "gpt-5.4", 5, json_mode=False)
    assert find_urls(sent["body"]) == []
    assert text == "needs https://bad.example.net/a"


def test_every_benchmark_document_scrubs_clean():
    """Every skill and agent file of the benchmark: `skills/<id>/SKILL.md` or `AGENT.md`."""
    root = Path(__file__).parent.parent / "benchmark" / "unified_skills" / "skills"
    docs = sorted(root.glob("*/SKILL.md")) + sorted(root.glob("*/AGENT.md"))
    if not docs:
        pytest.skip(f"no documents under {root}")
    for doc in docs:
        out, _ = scrub(doc.read_text(encoding="utf-8"))
        assert not find_urls(out), doc.parent.name


def test_decorator_at_line_start_is_not_an_address_but_a_real_one_still_is():
    code = "```python\n@router.get(\"/items\")\ndef f(): ...\n```\n@spaces.GPU(duration=60)\n"
    body, table = guarded_body({"messages": [{"role": "user", "content": code}]})
    assert json.loads(body)["messages"][0]["content"] == code and not table
    body, table = guarded_body({"messages": [{"role": "user",
                                              "content": "x\nmail n@router.example.org now"}]})
    assert "router.example.org" not in body.decode() and table
