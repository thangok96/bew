"""
Automatic Hugging Face Dataset media persistence helper.

Whenever an Admin uploads, imports from URL, crops/resizes/rotates, restores,
or replaces an image via `/admin` (on Vercel or locally), this module pushes
the image bytes directly to the Hugging Face Dataset repository over pure HTTP
so changes survive serverless restarts and are immediately available on CDN.
"""

from __future__ import annotations

import base64
import json
import os
import pathlib
import re

import requests

from cms.db import IS_VERCEL, MEDIA_CDN_BASE_URL, ROOT_DIR, STORAGE_DIR


def _get_hf_config() -> tuple[str, str]:
    token = os.environ.get("HF_TOKEN", "").strip()
    repo = os.environ.get("HF_DATASET_REPO", "").strip()
    if not repo and MEDIA_CDN_BASE_URL:
        m = re.search(r"huggingface\.co/datasets/([^/]+/[^/]+)/resolve/", MEDIA_CDN_BASE_URL)
        if m:
            repo = m.group(1)
    return token, repo


def to_hf_rel_path(url_or_rel: str) -> str:
    s = (url_or_rel or "").strip().lstrip("/")
    if s.startswith("media/"):
        s = s[len("media/"):]
    return s.lstrip("/")


def safe_media_rel_path(abs_path: pathlib.Path, fallback_rel: str) -> str:
    """Return path relative to ROOT_DIR locally, or canonical `media/...` rel path on Vercel."""
    try:
        return abs_path.relative_to(ROOT_DIR).as_posix()
    except ValueError:
        return fallback_rel.lstrip("/")


def resolve_media_disk_path(stored_rel_path: str) -> pathlib.Path:
    """Locate a stored `file_path` either under ROOT_DIR or under IS_VERCEL `/tmp/pmb_storage`."""
    rel = (stored_rel_path or "").strip().lstrip("/")
    if IS_VERCEL and rel.startswith(("media/uploads/", "media/originals/")):
        return STORAGE_DIR / rel[len("media/"):]
    if IS_VERCEL and rel.startswith(("uploads/", "originals/")):
        return STORAGE_DIR / rel
    return ROOT_DIR / rel


def upload_bytes_to_hf(url_or_rel: str, raw: bytes, commit_message: str = "CMS media sync") -> bool:
    """Commit binary file directly to Hugging Face Dataset repo via Hub NDJSON endpoint."""
    token, repo = _get_hf_config()
    rel = to_hf_rel_path(url_or_rel)
    if not token or not repo or not rel or not raw:
        return False
    if len(raw) > 10 * 1024 * 1024:
        return False
    endpoint = f"https://huggingface.co/api/datasets/{repo}/commit/main"
    ndjson = "\n".join(
        [
            json.dumps({"key": "header", "value": {"summary": commit_message}}),
            json.dumps(
                {
                    "key": "file",
                    "value": {
                        "content": base64.b64encode(raw).decode("ascii"),
                        "path": rel,
                        "encoding": "base64",
                    },
                }
            ),
        ]
    )
    try:
        resp = requests.post(
            endpoint,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/x-ndjson",
            },
            data=ndjson.encode("utf-8"),
            timeout=25,
        )
        return 200 <= resp.status_code < 300
    except Exception:
        return False


def download_from_hf(url_or_rel: str) -> bytes | None:
    """Download file bytes from Hugging Face CDN when absent on ephemeral /tmp disk."""
    rel = to_hf_rel_path(url_or_rel)
    base = MEDIA_CDN_BASE_URL
    if not base or not rel:
        return None
    try:
        resp = requests.get(f"{base}/{rel}", timeout=20)
        if resp.status_code == 200 and resp.content:
            return resp.content
    except Exception:
        pass
    return None
