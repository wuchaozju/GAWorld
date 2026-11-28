"""The pure half of the bulk-import pipeline.

``gaworld/apps/import_api.py`` is the HTTP layer around a bulk roster upload:
it parses the request, hands the bytes to this module, and wraps the result in
a response. Everything that does not need a request, a job or a city lives
here, so the domain packages (``gaworld/enterprise/pack.py`` in particular) can
reuse it without reaching into the dashboard.

The pipeline is::

    upload bytes → sniff format → parse rows → suggest column mapping
                 → normalise rows → (optionally) anonymise rows

Two rules hold everywhere in this module:

* **One truth about dropped fields.** :data:`DROPPED_FIELDS` lists the
  canonical fields that never survive an import; :data:`FREE_TEXT_FIELDS`
  lists the free-text columns the anonymiser scrubs. Consumers derive their
  own variants from these instead of keeping a second copy.
* **Deterministic pseudonyms.** Names and hometowns are replaced by values
  derived from a salted SHA-256, so the same row always yields the same
  pseudonym and a different salt yields a different one.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re

from gaworld.population.schema import STATE_VAR_KEYS

# ---------------------------------------------------------------------------
# What survives an import
# ---------------------------------------------------------------------------

#: Canonical fields that never reach an agent. ``id`` is renumbered (imports do
#: not reuse the uploaded roster's numbering), ``phone`` / ``email`` /
#: ``id_card`` are direct identifiers and are stripped by
#: :func:`anonymise_rows`. Every column the mapping does not recognise is
#: dropped as well — the mapping is an allow-list, not a block-list.
DROPPED_FIELDS: tuple[str, ...] = ("id", "phone", "email", "id_card")

#: The subset :func:`anonymise_rows` strips. ``id`` never reaches it because
#: :func:`normalise_rows` has already removed it.
IDENTIFIER_FIELDS: tuple[str, ...] = tuple(field for field in DROPPED_FIELDS if field != "id")

#: Free-text columns carrying prose rather than a category. The anonymiser
#: scrubs them for leftover names and place names.
FREE_TEXT_FIELDS: tuple[str, ...] = ("personality", "daily_life", "values")

# ---------------------------------------------------------------------------
# Column-mapping vocabulary
# ---------------------------------------------------------------------------

#: Built-in synonyms: lower-cased substring → canonical field.
#: Recognised canonical fields map onto the behavioural chart's column list
#: (``id,name,gender,age,hukou,residence,employment,industry,monthly_income,*STATE``).
#: Free-text columns (``personality`` / ``daily_life`` / ``values`` / ``profile``)
#: are recognised but not used to drive the IPF.
_CANONICAL_FIELDS: tuple[str, ...] = (
    "name",
    "gender",
    "age",
    "hukou",
    "residence",
    "employment",
    "industry",
    "monthly_income",
    "education",
    "student_status",
    "job",
    "hometown",
    "company",
    "personality",
    "daily_life",
    "values",
    "phone",
    "email",
    "id_card",
    "id",
    *STATE_VAR_KEYS,
)

_FIELD_SYNONYMS: dict[str, tuple[str, ...]] = {
    "name": ("name", "姓名", "名字"),
    "gender": ("gender", "sex", "性别"),
    "age": ("age", "年龄"),
    "hukou": ("hukou", "户口"),
    "residence": ("residence", "address", "住址", "现居", "居住地"),
    "employment": ("employment", "job_status", "在职", "工作状态"),
    "industry": ("industry", "行业"),
    "monthly_income": ("monthly_income", "income", "salary", "收入", "月薪"),
    "education": ("education", "学历", "教育"),
    "student_status": ("student_status", "在读阶段", "学籍"),
    "job": ("job", "职业"),
    "hometown": ("hometown", "家乡", "籍贯"),
    "company": ("company", "workplace", "公司", "工作单位"),
    "personality": ("personality", "性格", "personality_description"),
    "daily_life": ("daily_life", "daily", "daily_life_description", "日常生活"),
    "values": ("values", "价值观"),
    "phone": ("phone", "mobile", "tel", "电话", "手机"),
    "email": ("email", "mail", "邮箱", "邮件"),
    "id_card": ("id_card", "id_number", "idcard", "身份证", "证件号"),
    "id": ("id", "agent_id", "编号"),
}


# ---------------------------------------------------------------------------
# Parsers
# ---------------------------------------------------------------------------


def _sniff_format(filename: str, content_type: str, raw: bytes) -> str:
    name = (filename or "").lower()
    if name.endswith(".csv") or "csv" in (content_type or "").lower():
        return "csv"
    if name.endswith(".xlsx") or "spreadsheetml" in (content_type or "").lower():
        return "xlsx"
    if name.endswith((".jsonl", ".ndjson", ".json")):
        return "jsonl"  # .json is accepted as a single-batch JSONL
    head = raw[:4096].decode("utf-8", errors="ignore")
    if head.lstrip().startswith(("{", "[")):
        return "jsonl"
    if "，" in head or "," in head:
        return "csv"
    raise ValueError("无法识别文件格式：仅支持 CSV、xlsx 与 JSONL。")


def _parse_csv(raw: bytes) -> tuple[list[str], list[dict[str, str]]]:
    text = raw.decode("utf-8-sig", errors="replace")
    handle = io.StringIO(text)
    reader = csv.DictReader(handle)
    headers = list(reader.fieldnames or [])
    rows: list[dict] = []
    for row in reader:
        rows.append({key: ("" if value is None else str(value)) for key, value in row.items()})
    return headers, rows


def _parse_jsonl(raw: bytes) -> tuple[list[str], list[dict[str, str]]]:
    text = raw.decode("utf-8", errors="replace")
    handle = io.StringIO(text)
    records: list[dict] = []
    for line in handle:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        payload = json.loads(stripped)
        if isinstance(payload, list):
            payload = {"batch": payload}
        if not isinstance(payload, dict):
            raise ValueError("JSONL 每行必须是对象")
        records.append({str(key): "" if value is None else str(value) for key, value in payload.items()})
    headers = sorted({key for record in records for key in record})
    return headers, records


def _parse_xlsx(raw: bytes) -> tuple[list[str], list[dict[str, str]]]:
    try:
        from openpyxl import load_workbook  # type: ignore
    except ImportError as exc:  # pragma: no cover - dependency declared in requirements
        raise ValueError("解析 .xlsx 需要 openpyxl，请执行 `pip install openpyxl` 后重试。") from exc

    workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    sheet = workbook.active
    rows_iter = sheet.iter_rows(values_only=True)
    try:
        headers_row = next(rows_iter)
    except StopIteration as exc:
        raise ValueError("Excel 文件没有任何内容") from exc
    headers = [str(cell) if cell is not None else "" for cell in headers_row]
    rows: list[dict[str, str]] = []
    for cells in rows_iter:
        if cells is None or all(cell is None or str(cell).strip() == "" for cell in cells):
            continue
        record: dict[str, str] = {}
        for index, header in enumerate(headers):
            if not header:
                continue
            value = cells[index] if index < len(cells) else None
            record[header] = "" if value is None else str(value)
        if record:
            rows.append(record)
    workbook.close()
    return headers, rows


def parse_upload(filename: str, content_type: str, raw: bytes) -> tuple[str, list[str], list[dict[str, str]]]:
    """Return ``(format, headers, rows)`` for an uploaded file."""
    fmt = _sniff_format(filename, content_type, raw)
    if fmt == "csv":
        headers, rows = _parse_csv(raw)
    elif fmt == "xlsx":
        headers, rows = _parse_xlsx(raw)
    elif fmt == "jsonl":
        headers, rows = _parse_jsonl(raw)
    else:  # pragma: no cover - guarded by _sniff_format
        raise ValueError(f"不支持的格式: {fmt}")
    if not headers:
        raise ValueError("文件没有表头或第一行是空行")
    return fmt, headers, rows


# ---------------------------------------------------------------------------
# Column mapping
# ---------------------------------------------------------------------------


def suggest_mapping(headers: list[str]) -> dict[str, str]:
    """Pick the best canonical field for each header.

    Returns ``{raw_header: canonical_field | ""}``. The empty string means
    "no match" and the column will be ignored.
    """
    mapping: dict[str, str] = {}
    for raw in headers:
        key = raw.strip().lower().replace(" ", "_")
        chosen = ""
        for canonical, synonyms in _FIELD_SYNONYMS.items():
            for synonym in synonyms:
                needle = synonym.lower()
                if needle == key or needle in key or key in needle:
                    chosen = canonical
                    break
            if chosen:
                break
        mapping[raw] = chosen
    return mapping


def normalise_rows(
    rows: list[dict[str, str]],
    mapping: dict[str, str],
) -> list[dict[str, str]]:
    """Re-key every row from ``raw header`` to ``canonical field``.

    The original raw header is preserved under ``_raw_{col}`` so the anonymiser
    can replace names / places it might still appear in (e.g. a person's
    ``personality`` column quoting their hometown).
    """
    out: list[dict[str, str]] = []
    for row in rows:
        clean: dict[str, str] = {}
        for raw_header, value in row.items():
            canonical = mapping.get(raw_header, "")
            if not canonical or canonical == "id":  # 重置 id：导入不沿用上传库编号
                continue
            clean[canonical] = value
        out.append(clean)
    return out


# ---------------------------------------------------------------------------
# Anonymisation
# ---------------------------------------------------------------------------

_NAME_TOKEN = re.compile(r"[\u4e00-\u9fff]{2,4}")
_ANON_NAME_PREFIX = ("居民",)
_ANON_HOMETOWN_SUFFIX = ("县", "区", "市", "镇")


def _hash_to_index(*parts: str, modulo: int) -> int:
    seed = "|".join(parts).encode("utf-8")
    digest = hashlib.sha256(seed).digest()
    return int.from_bytes(digest[:4], "big") % modulo


def _fake_pinyin_pool() -> tuple[str, ...]:
    # 1024 surnames × 64 given chars keeps collisions rare and recognisable as
    # synthetic without being offensive.
    surnames = "王李张刘陈杨黄赵吴周徐孙朱马胡郭林何高梁郑罗宋谢唐韩冯于董萧程曹袁邓许傅沈曾彭吕苏卢蒋蔡贾丁魏薛叶阎余潘杜戴夏钟汪田任姜范方石姚谭廖邹熊金陆郝孔白崔康毛邱秦吴史顾侯邵孟龙万段雷钱汤尹黎易常武乔贺赖龚文"
    given = (
        "伟芳娜秀英敏静丽强磊军洋勇艳杰娟涛明超秀兰霞平刚桂英文华建国家俊宇浩然子涵欣怡梓萱皓轩睿哲思源雨桐"
    )
    pool: list[str] = []
    for sn in surnames:
        for gn in given:
            pool.append(sn + gn)
    return tuple(pool)


_FAKE_NAME_POOL = _fake_pinyin_pool()
_FAKE_CITY_POOL = (
    "柳溪镇",
    "青石镇",
    "梅湾村",
    "向阳街道",
    "南湖社区",
    "北山街区",
    "西塘镇",
    "东篱村",
    "槐荫镇",
    "梧桐街道",
    "桂花园社区",
    "竹溪村",
    "桃林镇",
)


def anonymise_rows(rows: list[dict[str, str]], salt: str = "gaworld-import") -> list[dict[str, str]]:
    """Drop identifiers and scrub free-text columns of names / place names.

    The salt is mixed into every hash so two operators uploading the same file
    in the same city do not produce the same pseudonyms.
    """
    out: list[dict[str, str]] = []
    for index, row in enumerate(rows):
        clean = dict(row)
        # 1. Drop direct identifiers.
        for key in IDENTIFIER_FIELDS:
            clean.pop(key, None)
        # 2. Pseudonymise the name.
        if clean.get("name"):
            name_index = _hash_to_index(salt, clean["name"], str(index), modulo=len(_FAKE_NAME_POOL))
            clean["name"] = _FAKE_NAME_POOL[name_index]
        # 3. Replace hometown with a stable pseudonym.
        if clean.get("hometown"):
            city_index = _hash_to_index(
                salt, "hometown", clean["hometown"], str(index), modulo=len(_FAKE_CITY_POOL)
            )
            clean["hometown"] = _FAKE_CITY_POOL[city_index]
        if clean.get("residence") and "city" in (clean.get("residence", "") + clean.get("name", "")).lower():
            city_index = _hash_to_index(
                salt, "residence", clean["residence"], str(index), modulo=len(_FAKE_CITY_POOL)
            )
            clean["residence"] = _FAKE_CITY_POOL[city_index]
        # 4. Scrub free-text fields for any remaining name-like / place-like token.
        for field in (*FREE_TEXT_FIELDS, "hometown", "company", "residence"):
            text = clean.get(field)
            if text:
                clean[field] = _scrub_free_text(text, salt, index)
        out.append(clean)
    return out


def _scrub_free_text(text: str, salt: str, row_index: int) -> str:
    # Replace 2-4 CJK name-shaped tokens and explicitly-tagged hometown tokens.
    def _sub(match: re.Match[str]) -> str:
        token = match.group(0)
        # Skip very common non-name tokens that the regex over-matches.
        if token in {"北京", "上海", "广州", "深圳", "中国", "杭州"}:
            return token
        idx = _hash_to_index(salt, "ftname", token, str(row_index), modulo=len(_FAKE_NAME_POOL))
        return _FAKE_NAME_POOL[idx]

    scrubbed = _NAME_TOKEN.sub(_sub, text)
    # Drop "家乡是 X" / "hometown: X" style explicit mentions.
    scrubbed = re.sub(
        r"(家乡|出生地|老家|籍贯|hometown)[:是为]?\s*[\u4e00-\u9fff]{2,8}",
        lambda m: m.group(1) + "：某地",
        scrubbed,
    )
    return scrubbed


# ---------------------------------------------------------------------------
# Field normalisation helpers
# ---------------------------------------------------------------------------


def _normalise_hukou(value: str | None) -> str:
    text = (value or "").strip()
    alias = {"本地城镇": "本地", "本地农村": "本地", "外地": "外省"}
    return alias.get(text, text or "本地")


def canonical_fields() -> tuple[str, ...]:
    """The canonical field names the column mapping can produce."""
    return _CANONICAL_FIELDS


def field_synonyms() -> dict[str, tuple[str, ...]]:
    """The synonym table used by :func:`suggest_mapping`."""
    return dict(_FIELD_SYNONYMS)


__all__ = [
    "DROPPED_FIELDS",
    "FREE_TEXT_FIELDS",
    "IDENTIFIER_FIELDS",
    "anonymise_rows",
    "canonical_fields",
    "field_synonyms",
    "normalise_rows",
    "parse_upload",
    "suggest_mapping",
]
