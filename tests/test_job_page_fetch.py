"""Offline coverage for the job board and knowledge channel's shared public-page reader."""

from unittest.mock import MagicMock

import pytest

from gaworld.knowledge import sources


@pytest.fixture
def network(monkeypatch):
    def resolve(host, port, **kwargs):
        if host == "mixed.example":
            return [(None, None, None, None, (ip, port)) for ip in ("8.8.8.8", "10.0.0.1")]
        address = {"tasks.example": "8.8.8.8", "content.example": "1.1.1.1"}.get(host, "10.0.0.1")
        return [(None, None, None, None, (address, port))]

    dns = MagicMock(side_effect=resolve)
    pool = MagicMock()
    monkeypatch.setattr(sources.socket, "getaddrinfo", dns)
    monkeypatch.setattr(sources.urllib3, "HTTPConnectionPool", pool)
    monkeypatch.setattr(sources.urllib3, "HTTPSConnectionPool", pool)
    return dns, pool


def reply(mime="text/html", body=b"example", status=200, **headers):
    response = MagicMock(status=status, headers={"Content-Type": mime, **headers})
    response.read.return_value = body
    response.__enter__.return_value = response
    return response


def test_checked_redirects_keep_markup_and_final_url(network):
    dns, pool = network
    html = '<ul><li><a href="/1">翻译</a></li></ul>'
    final = reply("text/html; charset=gbk", html.encode("gbk"))
    pool.return_value.urlopen.side_effect = [
        reply(status=301, Location="/open"),
        reply(status=302, Location="https://content.example:443/list?q=甲#item"),
        final,
    ]
    assert sources.web_url("  https://tasks.example/a#item  ") == "https://tasks.example/a#item"
    dns.assert_not_called()
    assert sources.fetch_public_text("http://tasks.example/a") == (
        "https://content.example:443/list?q=甲#item",
        html,
        "text/html",
    )
    assert [call.args for call in dns.call_args_list] == [
        ("tasks.example", 80),
        ("tasks.example", 80),
        ("content.example", 443),
    ]
    assert [call.args for call in pool.call_args_list] == [("8.8.8.8", 80), ("8.8.8.8", 80), ("1.1.1.1", 443)]
    tls = pool.call_args.kwargs
    assert tls["server_hostname"] == tls["assert_hostname"] == "content.example"
    assert tls["cert_reqs"] == "CERT_REQUIRED"
    request = pool.return_value.urlopen.call_args
    assert request.args == ("GET", "/list?q=%E7%94%B2")
    assert request.kwargs["headers"]["Host"] == "content.example:443"
    assert not request.kwargs["redirect"] and not request.kwargs["retries"]
    assert request.kwargs["timeout"].connect_timeout == 4 and request.kwargs["timeout"].read_timeout == 8
    final.read.assert_called_once_with(sources.MAX_BYTES + 1, decode_content=False)


@pytest.mark.parametrize(
    "url",
    [
        "file:///tmp/a",
        "javascript:alert(1)",
        "https://user@tasks.example/",
        "https://user:password@tasks.example/",
        "https://tasks.example:8000/",
        "https://tasks.example:0/",
        "http://localhost/",
        "https://127.0.0.1",
        "https://[::1]/",
        "https://[::ffff:127.0.0.1]/",
        "http://169.254.169.254/",
        "http://tasks.example/a\nabc",
        "https://tasks.example/" + "x" * 2048,
    ],
)
def test_invalid_url_is_rejected_before_dns(network, url):
    dns, pool = network
    with pytest.raises(ValueError):
        sources.fetch_public_text(url)
    dns.assert_not_called()
    pool.assert_not_called()


@pytest.mark.parametrize(
    "target", ["//local.example/x", "https://mixed.example/", "https://tasks.example:9000/", "file:///a"]
)
def test_every_redirect_is_checked_again(network, target):
    _, pool = network
    pool.return_value.urlopen.return_value = reply(status=302, Location=target)
    with pytest.raises(ValueError):
        sources.fetch_public_text("http://tasks.example")
    assert pool.call_count == 1


@pytest.mark.parametrize(
    "mime,body",
    [
        ("application/json", b'{"tasks":[]}'),
        ("text/plain", "翻译".encode("gb18030")),
        ("text/markdown", b"- [ ] task"),
        ("application/xhtml+xml", b"<article>task</article>"),
    ],
)
def test_text_formats(network, mime, body):
    _, pool = network
    pool.return_value.urlopen.return_value = reply(mime, body)
    url = "https://tasks.example/"
    expected = "翻译" if mime == "text/plain" else body.decode()
    assert sources.fetch_public_text(url) == (url, expected, mime)


def test_oversize_unsupported_and_unavailable_pages(network, monkeypatch):
    _, pool = network
    monkeypatch.setattr(sources, "MAX_BYTES", 10)
    pool.return_value.urlopen.side_effect = [
        reply(body=b"a" * 11),
        reply("image/jpeg"),
        reply("application/pdf"),
        reply("application/octet-stream"),
        reply(body=b"\x00bad"),
        reply(body=b" "),
        reply("text/html; charset=invalid_encoding"),
        reply(status=403),
        sources.urllib3.exceptions.HTTPError("offline"),
    ]
    for _ in range(9):
        with pytest.raises(ValueError):
            sources.fetch_public_text("https://tasks.example/")


def test_redirect_limit(network):
    _, pool = network
    pool.return_value.urlopen.return_value = reply(status=302, Location="/next")
    with pytest.raises(ValueError, match="跳转"):
        sources.fetch_public_text("https://tasks.example/")
    assert pool.call_count == 5


def test_knowledge_page_still_supports_documents_and_article_cleaning(network, monkeypatch):
    _, pool = network
    pool.return_value.urlopen.side_effect = [
        reply(body=b"<title>Notice</title><main>hello</main>"),
        reply("application/pdf"),
        reply("application/octet-stream"),
    ]
    monkeypatch.setattr(sources, "document", lambda name, data: {"title": name})
    base = "https://tasks.example:8000/"
    assert sources.page(base)["title"] == "Notice"
    assert sources.page(base + "copy") == {"title": "copy.pdf", "source": base + "copy"}
    assert sources.page(base + "copy.docx") == {"title": "copy.docx", "source": base + "copy.docx"}
