"""The public teaching materials work without a running simulation or model."""

import json
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[1]
TEACHING = ROOT / "site/home/teaching"


@pytest.fixture(scope="module")
def lessons():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    script = 'import { lessons } from "./curriculum.js"; console.log(JSON.stringify(lessons))'
    output = subprocess.check_output([node, "--input-type=module", "-e", script], cwd=TEACHING, timeout=10)
    return json.loads(output)


def test_bilingual_lesson_materials(lessons):
    assert [lesson["id"] for lesson in lessons] == ["interview", "rumor", "worlds", "negotiation"]
    fields = ("subject", "title", "intro", "tool", "scenario", "question", "sampleTitle", "debrief")
    for lesson in lessons:
        zh, en = lesson["zh"], lesson["en"]
        assert zh["title"] != en["title"]
        assert len(zh["sample"]) == len(en["sample"]) >= 4
        for content in (zh, en):
            for key in fields:
                assert content[key].strip(), (lesson["id"], key)
            assert content["prep"] and all(item.strip() for item in content["prep"])
            assert len(content["steps"]) == 5
            for step in content["steps"]:
                assert all(step[key].strip() for key in ("title", "instruction", "prompt"))
            assert len(content["rubric"]) == 4 and all(item.strip() for item in content["rubric"])
            for label, evidence in content["sample"]:
                assert label.strip() and evidence.strip()


def test_lesson_tool_links_resolve(lessons):
    console = (ROOT / "site/console/console.js").read_text(encoding="utf-8")
    assert 'id: "survey", src: "/site/dashboard/survey.html"' in console
    assert [item["toolUrl"] for item in lessons] == [
        "/console#survey",
        "/site/dashboard/rumor.html",
        "/site/dashboard/research.html?tab=worlds",
        "/site/dashboard/research.html?tab=game",
    ]
    for lesson in lessons:
        url = urlsplit(lesson["toolUrl"])
        path = "/site/dashboard/survey.html" if url.path == "/console" else url.path
        target = ROOT / path.lstrip("/")
        assert target.is_file(), lesson["toolUrl"]
        for tab in parse_qs(url.query).get("tab", []):
            assert f'data-tab="{tab}"' in target.read_text(encoding="utf-8")


def test_interview_downloads():
    html = (TEACHING / "index.html").read_text(encoding="utf-8")
    deck = TEACHING / "gaworld-interview-lesson.pptx"
    video = TEACHING / "gaworld-interview-lesson.mp4"
    assert deck.name in html and video.name in html
    with ZipFile(deck) as slides:
        assert slides.testzip() is None
        assert "ppt/slides/slide1.xml" in slides.namelist()
    with video.open("rb") as stream:
        assert stream.read(8)[4:] == b"ftyp"
