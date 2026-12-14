"""Invite codes and bearer tokens binding a phone to exactly one agent.

Both invite codes and tokens are random opaque strings; only their SHA-256
hashes are stored. Reading the bindings file therefore does not let anyone
authenticate as a user.

The agent id is resolved from the token and never read from a request body.
That is the whole point of this module: if agent identity travelled in the
payload, any holder of a valid token could edit another user's agent by
changing one field.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import tempfile
import threading
import time


DEFAULT_PATH = "data/twin_bindings.json"

_LOCK = threading.RLock()


def _hash(value):
    return hashlib.sha256(str(value).encode("utf-8")).hexdigest()


def _load(path):
    if not os.path.exists(path):
        return {"codes": [], "tokens": []}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {"codes": [], "tokens": []}
    data.setdefault("codes", [])
    data.setdefault("tokens", [])
    return data


def _save(data, path):
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=directory or ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _find_code(data, code_hash):
    for record in data["codes"]:
        if record.get("code_hash") == code_hash:
            return record
    return None


def issue_code(agent_id=None, label="", path=DEFAULT_PATH):
    """Create an invite code. Returns the plaintext code.

    ``agent_id=None`` issues an *unbound* code: whoever redeems it picks which
    agent to twin from the phone. Passing an id pre-binds it, which is still
    the right choice when handing a specific agent to a specific person.
    """
    code = secrets.token_urlsafe(9)
    with _LOCK:
        data = _load(path)
        data["codes"].append(
            {
                "code_hash": _hash(code),
                "agent_id": None if agent_id is None else int(agent_id),
                "label": str(label),
                "revoked": False,
            }
        )
        _save(data, path)
    return code


def redeem_code(code, path=DEFAULT_PATH):
    """Exchange an invite code for a token, or ``None`` if unknown or revoked."""
    with _LOCK:
        data = _load(path)
        record = _find_code(data, _hash(code))
        if record is None or record.get("revoked"):
            return None
        token = secrets.token_urlsafe(32)
        agent_id = record.get("agent_id")
        data["tokens"].append(
            {
                "connected_at": int(time.time()),
                "token_hash": _hash(token),
                "code_hash": record["code_hash"],
                "agent_id": None if agent_id is None else int(agent_id),
            }
        )
        _save(data, path)
        return token


def _owner(record):
    # Never return the credential hash as a browser-visible identifier.
    return record.get("personal_owner") or _hash("notebook:" + record["token_hash"])


def personal_owner(token, path=DEFAULT_PATH):
    with _LOCK:
        data = _load(path)
        record = _token_record(data, token)
        code = _find_code(data, record["code_hash"]) if record else None
        return _owner(record) if code and not code.get("revoked") else None


def issue_pair(token, path=DEFAULT_PATH):
    with _LOCK:
        data = _load(path)
        record = _token_record(data, token)
        code = _find_code(data, record["code_hash"]) if record else None
        if not code or code.get("revoked"):
            return None
        secret = "pair-" + secrets.token_urlsafe(16)
        record["pair_hash"] = _hash(secret)
        record["pair_until"] = int(time.time()) + 600
        _save(data, path)
        return secret


def redeem_pair(secret, path=DEFAULT_PATH):
    digest = _hash(secret)
    with _LOCK:
        data = _load(path)
        source = next((item for item in data["tokens"] if item.get("pair_hash") == digest), None)
        if not source or source.get("pair_until", 0) <= time.time():
            return None
        code = _find_code(data, source["code_hash"])
        if not code or code.get("revoked"):
            return None
        token = secrets.token_urlsafe(32)
        data["tokens"].append(
            {
                "token_hash": _hash(token),
                "connected_at": int(time.time()),
                "code_hash": source["code_hash"],
                "agent_id": source["agent_id"],
                "personal_owner": _owner(source),
            }
        )
        del source["pair_hash"], source["pair_until"]
        _save(data, path)
        return token


def _device_id(record):
    return _hash("paired-device:" + record["token_hash"])


def devices(token, path=DEFAULT_PATH):
    with _LOCK:
        owner = personal_owner(token, path)
        if owner is None:
            return None
        return [
            {
                "id": _device_id(item),
                "current": _hash(token) == item["token_hash"],
                "connected_at": item.get("connected_at"),
            }
            for item in _load(path)["tokens"]
            if _owner(item) == owner
        ]


def disconnect(token, device_id, path=DEFAULT_PATH):
    with _LOCK:
        owner = personal_owner(token, path)
        if owner is None:
            return 401
        data = _load(path)
        for index, item in enumerate(data["tokens"]):
            if _owner(item) == owner and _device_id(item) == device_id:
                if item["token_hash"] == _hash(token):
                    return 400
                del data["tokens"][index]
                _save(data, path)
                return 200
        return 404


def forget_device(token, path=DEFAULT_PATH):
    """Retire only this credential, including any outstanding pair code."""
    with _LOCK:
        data = _load(path)
        record = _token_record(data, token)
        if record is None:
            return False
        data["tokens"].remove(record)
        _save(data, path)
        return True


def claimed_agent_ids(path=DEFAULT_PATH, exclude_token=None):
    """Agent ids already twinned by some live token.

    Two phones writing reports into one agent would interleave two people's
    days into a single record, so the picker hides agents already taken.
    """
    with _LOCK:
        data = _load(path)
        caller = _token_record(data, exclude_token) if exclude_token else None
        claimed = set()
        for record in data["tokens"]:
            if record.get("agent_id") is None:
                continue
            if caller and _owner(record) == _owner(caller):
                continue
            code = _find_code(data, record.get("code_hash"))
            if code is None or code.get("revoked"):
                continue
            claimed.add(int(record["agent_id"]))
        return claimed


def unique_owner(agent_id, path=DEFAULT_PATH):
    """Paired devices count once. Ambiguous or revoked bindings share nothing."""
    with _LOCK:
        data = _load(path)
        active = {code["code_hash"] for code in data["codes"] if not code.get("revoked")}
        owners = {
            _owner(record)
            for record in data["tokens"]
            if record.get("agent_id") == int(agent_id) and record.get("code_hash") in active
        }
        return owners.pop() if len(owners) == 1 else None


def bind_token(token, agent_id, path=DEFAULT_PATH):
    """Point a token at an agent. Returns True on success.

    This is the ONLY place an agent id is accepted from a client, and it is
    written into the token record — so every data operation still resolves the
    agent from the token rather than trusting a request body.
    """
    with _LOCK:
        data = _load(path)
        record = _token_record(data, token)
        if record is None:
            return False
        code = _find_code(data, record.get("code_hash"))
        if code is None or code.get("revoked"):
            return False
        record["agent_id"] = int(agent_id)
        _save(data, path)
        return True


def token_status(token, path=DEFAULT_PATH):
    """``{"valid": bool, "agent_id": int | None}``.

    Separates "this token is not real" from "this token has not picked an
    agent yet" — the caller needs to tell a 401 from a prompt-to-choose.
    """
    if not token:
        return {"valid": False, "agent_id": None}
    with _LOCK:
        data = _load(path)
        record = _token_record(data, token)
        if record is None:
            return {"valid": False, "agent_id": None}
        code = _find_code(data, record.get("code_hash"))
        if code is None or code.get("revoked"):
            return {"valid": False, "agent_id": None}
        agent_id = record.get("agent_id")
        return {
            "valid": True,
            "agent_id": None if agent_id is None else int(agent_id),
        }


def _token_record(data, token):
    token_hash = _hash(token)
    for record in data["tokens"]:
        if record.get("token_hash") == token_hash:
            return record
    return None


def resolve_token(token, path=DEFAULT_PATH):
    """Return the bound ``agent_id``, or ``None``.

    ``None`` covers both "invalid/revoked" and "valid but has not picked an
    agent yet"; call :func:`token_status` when those must be told apart.
    """
    if not token:
        return None
    with _LOCK:
        data = _load(path)
        record = _token_record(data, token)
        if record is None:
            return None
        code = _find_code(data, record.get("code_hash"))
        # Revoking the code must kill every token minted from it, otherwise
        # revocation would not actually cut off access.
        if code is None or code.get("revoked"):
            return None
        agent_id = record.get("agent_id")
        return None if agent_id is None else int(agent_id)


def label_for_token(token, path=DEFAULT_PATH):
    """Return the display label bound to a token, or ``""``."""
    with _LOCK:
        data = _load(path)
        record = _token_record(data, token)
        if record is None:
            return ""
        code = _find_code(data, record.get("code_hash"))
        if code is None or code.get("revoked"):
            return ""
        return str(code.get("label", ""))


def revoke_code(code, path=DEFAULT_PATH):
    """Revoke an invite code and every token issued from it."""
    with _LOCK:
        data = _load(path)
        record = _find_code(data, _hash(code))
        if record is None:
            return False
        record["revoked"] = True
        _save(data, path)
        return True
