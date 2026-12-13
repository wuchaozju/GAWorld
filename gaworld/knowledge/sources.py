"""Preview public pages, selected search excerpts and uploaded documents."""

from __future__ import annotations

import base64
import binascii
import ipaddress
import re
import socket
import zipfile
from email.message import Message
from io import BytesIO
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit
from xml.etree import ElementTree

import certifi
import requests
import urllib3

from gaworld.infosources.search import web_search
from gaworld.io.web_scrape import extract_news_main_content, extract_title
from gaworld.knowledge.store import material

MAX_BYTES = 5 * 1024 * 1024


def read_document(name: str, data: str | None) -> tuple[dict, bytes]:
    ext = Path(name).suffix.lower()
    if ext not in {".txt", ".md", ".pdf", ".docx"}:
        raise ValueError("支持 TXT、Markdown、PDF 和 Word (.docx)")
    if not isinstance(data, str) or len(data) > (MAX_BYTES + 2) // 3 * 4:
        raise ValueError("文件上限为 5 MiB")
    try:
        blob = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("文件编码无效") from exc
    if len(blob) > MAX_BYTES:
        raise ValueError("文件上限为 5 MiB")
    if ext == ".docx":
        try:
            with zipfile.ZipFile(BytesIO(blob)) as archive:
                info = archive.getinfo("word/document.xml")
                if info.file_size > 4 * MAX_BYTES:
                    raise ValueError("Word 文件解压后过大")
                xml = archive.read(info)
                if b"<!DOCTYPE" in xml:
                    raise ValueError("不支持包含 DTD 的 Word 文件")
                root = ElementTree.fromstring(xml)
            ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            text = "\n".join("".join(t.text or "" for t in p.iter(ns + "t")) for p in root.iter(ns + "p"))
        except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, RuntimeError) as exc:
            raise ValueError("无法读取 Word 文档") from exc
    elif ext == ".pdf":
        from gaworld.research.runtime import extract_text

        text = extract_text({"name": name, "data": data})["text"]
    else:
        try:
            text = blob.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                text = blob.decode("gb18030")
            except UnicodeDecodeError as exc:
                raise ValueError("请使用 UTF-8 或 GB18030 文本文件") from exc
        if "\0" in text:
            raise ValueError("文件没有可读取的文本")
    return material(name, name, text), blob


def document(name: str, data: str | None) -> dict:
    return read_document(name, data)[0]


def _public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and (ip.is_site_local or ip.is_reserved):
        return False
    return ip.is_global and not ip.is_multicast


def web_url(url: str) -> str:
    """Validate a task source without contacting it. A fetch also checks all DNS answers."""
    error = "请输入公开的 HTTP 或 HTTPS 网页链接"
    if not isinstance(url, str):
        raise ValueError(error)
    url = url.strip()
    if len(url) > 2048 or not url.isprintable() or "\\" in url:
        raise ValueError(error)
    try:
        u = urlsplit(url)
        port = u.port
        host = (u.hostname or "").encode("idna").decode().lower().rstrip(".")
    except ValueError as exc:
        raise ValueError(error) from exc
    if (
        u.scheme not in {"http", "https"}
        or not host
        or u.username is not None
        or port not in (None, 443 if u.scheme == "https" else 80)
        or host == "localhost"
        or host.endswith((".localhost", ".local"))
        or "%" in host
    ):
        raise ValueError(error)
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        # Disallow ambiguous numeric hosts and embedded URL delimiters.
        if not re.fullmatch(r"[a-z0-9_.-]+", host) or re.fullmatch(
            r"(?:0x[0-9a-f]+|[0-9]+)(?:\.(?:0x[0-9a-f]+|[0-9]+))*", host
        ):
            raise ValueError(error) from None
    else:
        if not _public_ip(ip):
            raise ValueError("仅支持公开互联网地址")
    return url


def public_address(host: str, port: int) -> str:
    try:
        addresses = [
            ipaddress.ip_address(row[4][0]) for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        ]
    except OSError as exc:
        raise ValueError("无法解析网页域名") from exc
    # A local fake-IP DNS proxy can return the RFC 2544 benchmark block for every
    # public hostname. Resolve the name independently and still pin a public IP.
    benchmark = ipaddress.ip_network("198.18.0.0/15")
    if addresses and all(ip in benchmark for ip in addresses) and any(c.isalpha() for c in host):
        try:
            reply = requests.get(
                "https://1.1.1.1/dns-query",
                params={"name": host, "type": "A"},
                headers={"Accept": "application/dns-json"},
                timeout=4,
                allow_redirects=False,
            )
            reply.raise_for_status()
            addresses = [
                ipaddress.ip_address(row["data"])
                for row in reply.json().get("Answer", [])
                if row.get("type") == 1
            ]
        except (requests.RequestException, ValueError, KeyError) as exc:
            raise ValueError("无法验证网页的公开地址") from exc
    if not addresses or not all(_public_ip(ip) for ip in addresses):
        raise ValueError("仅支持公开互联网地址")
    return str(addresses[0])


def _public_response(url: str, *, standard_ports: bool) -> tuple[str, bytes, Message]:
    # Connect to a checked address, preserving Host, TLS SNI and certificate hostname.
    # Every redirect gets a new check, including relative redirects.
    for _ in range(5):
        if standard_ports:
            url = web_url(url)
        u = urlsplit(url)
        if u.scheme not in {"http", "https"} or not u.hostname or u.username is not None or len(url) > 2048:
            raise ValueError("请输入公开的 HTTP 或 HTTPS 网页链接")
        host = u.hostname.encode("idna").decode()
        secure = u.scheme == "https"
        port = u.port or (443 if secure else 80)
        address = public_address(host, port)
        pool = (
            urllib3.HTTPSConnectionPool(
                address,
                port,
                server_hostname=host,
                assert_hostname=host,
                cert_reqs="CERT_REQUIRED",
                ca_certs=certifi.where(),
            )
            if secure
            else urllib3.HTTPConnectionPool(address, port)
        )
        authority = f"[{host}]" if ":" in host else host
        if u.port is not None:
            authority += f":{port}"
        target = quote(u.path or "/", safe="/%:@-._~!$&'()*+,;=")
        if u.query:
            target += "?" + quote(u.query, safe="=&?/:;+,%@-._~!$'()*")
        try:
            with (
                pool,
                pool.urlopen(
                    "GET",
                    target,
                    headers={
                        "Host": authority,
                        "Accept-Encoding": "identity",
                        "User-Agent": "GAWorld/1.0",
                    },
                    timeout=urllib3.Timeout(connect=4, read=8),
                    preload_content=False,
                    redirect=False,
                    retries=False,
                ) as response,
            ):
                if response.status in {301, 302, 303, 307, 308} and response.headers.get("Location"):
                    url = urljoin(url, response.headers["Location"])
                    continue
                if response.status != 200:
                    raise ValueError(f"网页返回 HTTP {response.status}")
                mime = Message()
                mime["Content-Type"] = response.headers.get("Content-Type", "text/html")
                raw = response.read(MAX_BYTES + 1, decode_content=False)
                if len(raw) > MAX_BYTES or response.headers.get("Content-Encoding", "identity") != "identity":
                    raise ValueError("网页过大或编码不受支持")
                return url, raw, mime
        except (urllib3.exceptions.HTTPError, OSError, UnicodeError, LookupError) as exc:
            raise ValueError("网页读取失败，请检查地址或上传文档") from exc
    raise ValueError("网页跳转次数过多")


_TEXT_TYPES = {"text/html", "application/xhtml+xml", "text/plain", "text/markdown"}


def _decode_text(raw: bytes, mime: Message) -> str:
    charset = mime.get_content_charset() or "utf-8-sig"
    try:
        try:
            return raw.decode(charset)
        except UnicodeDecodeError:
            return raw.decode("gb18030")
    except (UnicodeError, LookupError) as exc:
        raise ValueError("网页读取失败，请检查地址或上传文档") from exc


def fetch_public_text(url: str) -> tuple[str, str, str]:
    """Return final URL, original markup or text, and MIME type for task discovery."""
    final, raw, mime = _public_response(url, standard_ports=True)
    kind = mime.get_content_type()
    if kind.startswith("application/") and kind.endswith("+json"):
        kind = "application/json"
    if kind not in _TEXT_TYPES and kind != "application/json":
        raise ValueError("请提供公开网页、纯文本、Markdown 或 JSON 链接")
    text = _decode_text(raw, mime).removeprefix("\ufeff")
    if "\0" in text or not text.strip():
        raise ValueError("网页没有可读取的文本")
    return final, text, kind


def page(url: str) -> dict:
    url, raw, mime = _public_response(url, standard_ports=False)
    u = urlsplit(url)
    host = (u.hostname or "").encode("idna").decode()
    kind = mime.get_content_type()
    suffix = {
        "application/pdf": ".pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    }.get(kind)
    filename = Path(unquote(u.path)).name
    if kind == "application/octet-stream" and Path(filename).suffix.lower() in {".pdf", ".docx"}:
        suffix = Path(filename).suffix.lower()
    if suffix:
        if not filename.lower().endswith(suffix):
            filename = (filename or host) + suffix
        item = document(filename, base64.b64encode(raw).decode("ascii"))
        return {**item, "source": url}
    if kind not in _TEXT_TYPES:
        raise ValueError("链接需要指向网页、文本、PDF 或 DOCX")
    html = _decode_text(raw, mime)
    if kind in {"text/html", "application/xhtml+xml"}:
        return material(extract_title(html) or host, url, extract_news_main_content(html))
    return material(host, url, html)


def preview(payload: dict, config: dict) -> dict:
    kind = payload.get("kind")
    if kind == "search":
        query = payload.get("query")
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 300:
            raise ValueError("请输入 1 至 300 字的关键词")
        info_seek = (config.get("news") or {}).get("info_seek") or {}
        x_mcp = info_seek.get("x_mcp") or {}
        search_config = {
            **info_seek,
            "max_results": max(20, int(info_seek.get("max_results", 0))),
            "x_mcp": {**x_mcp, "max_results": max(20, int(x_mcp.get("max_results", 0)))},
        }
        engine, results = web_search(query.strip(), search_config)
        # Only a result with actual knowledge can be delivered as an excerpt.
        items = [
            material(r["title"], r["url"], r["snippet"])
            for r in results
            if r.get("title") and r.get("url") and r.get("snippet")
        ]
        return {"materials": items, "engine": engine}
    if kind == "file":
        name = payload.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("缺少文件名")
        item = document(name, payload.get("data"))
    elif kind == "url" and isinstance(payload.get("url"), str):
        item = page(payload["url"].strip())
    else:
        raise ValueError("请选择关键词、文件或链接")
    return {"materials": [item]}
