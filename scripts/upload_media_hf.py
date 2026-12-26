"""
Upload all 21,431 cleaned files in E:/web/media/ to a free public Hugging Face Dataset repo
using `upload_large_folder` (resumable, multi-threaded, 0 credit card required),
and save MEDIA_CDN_BASE_URL into E:/web/.env.local.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
MEDIA_DIR = ROOT / "media"
ENV_LOCAL = ROOT / ".env.local"


def upsert_env_local(updates: dict[str, str]) -> None:
    lines: list[str] = []
    seen: set[str] = set()
    if ENV_LOCAL.exists():
        for raw in ENV_LOCAL.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = raw.strip()
            if "=" in s and not s.startswith("#"):
                k = s.split("=", 1)[0].strip()
                if k in updates:
                    lines.append(f"{k}={updates[k]}")
                    seen.add(k)
                    continue
            lines.append(raw)
    for k, v in updates.items():
        if k not in seen:
            lines.append(f"{k}={v}")
    ENV_LOCAL.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hf-token", default=os.environ.get("HF_TOKEN", ""))
    ap.add_argument("--repo-name", default="piano-mien-bac-media")
    args = ap.parse_args()

    tok = args.hf_token.strip()
    if not tok:
        print("ERROR: Missing --hf-token", file=sys.stderr)
        sys.exit(2)

    from huggingface_hub import HfApi

    api = HfApi(token=tok)
    me = api.whoami()
    username = me["name"]
    repo_id = f"{username}/{args.repo_name}"
    print(f"[1/2] Ensuring public Dataset repo: {repo_id}", flush=True)
    api.create_repo(repo_id=repo_id, repo_type="dataset", private=False, exist_ok=True)

    print(f"[2/2] Uploading {MEDIA_DIR} via upload_large_folder (resumable)...", flush=True)
    api.upload_large_folder(
        repo_id=repo_id,
        repo_type="dataset",
        folder_path=str(MEDIA_DIR),
        num_workers=4,
        ignore_patterns=["*.tmp", "*.part", "Thumbs.db", ".DS_Store"],
    )

    cdn_url = f"https://huggingface.co/datasets/{repo_id}/resolve/main"
    upsert_env_local({"MEDIA_CDN_BASE_URL": cdn_url, "HF_DATASET_REPO": repo_id, "HF_TOKEN": tok})
    print(f"SUCCESS! Saved MEDIA_CDN_BASE_URL={cdn_url} to {ENV_LOCAL}", flush=True)


if __name__ == "__main__":
    main()
