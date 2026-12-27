"""
Upload all 21,431 cleaned files in E:/web/media/ to a free public Hugging Face Dataset repo
in resumable batches of 400 files via HfApi.create_commit (compatible with huggingface_hub 2.x),
and save MEDIA_CDN_BASE_URL into E:/web/.env.local.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
MEDIA_DIR = ROOT / "media"
ENV_LOCAL = ROOT / ".env.local"
SHARD_MAP_FILE = ROOT / "data" / "media_hf_sharded.json"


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
    ap.add_argument("--batch-size", type=int, default=350)
    args = ap.parse_args()

    tok = args.hf_token.strip()
    if not tok:
        print("ERROR: Missing --hf-token", file=sys.stderr)
        sys.exit(2)

    from huggingface_hub import CommitOperationAdd, HfApi

    api = HfApi(token=tok)
    me = api.whoami()
    username = me["name"]
    repo_id = f"{username}/{args.repo_name}"
    print(f"[1/4] Ensuring public Dataset repo: {repo_id}", flush=True)
    api.create_repo(repo_id=repo_id, repo_type="dataset", private=False, exist_ok=True)

    cdn_url = f"https://huggingface.co/datasets/{repo_id}/resolve/main"
    upsert_env_local({"MEDIA_CDN_BASE_URL": cdn_url, "HF_DATASET_REPO": repo_id, "HF_TOKEN": tok})

    print("[2/4] Listing existing remote files for resume...", flush=True)
    try:
        remote_files = set(api.list_repo_files(repo_id=repo_id, repo_type="dataset"))
    except Exception:
        remote_files = set()
    print(f"      Remote already has {len(remote_files)} files.", flush=True)

    print("[3/4] Collecting local media files (sharding dirs > 9500 files)...", flush=True)
    todo: list[tuple[str, pathlib.Path]] = []
    shard_map: dict[str, str] = {}
    if SHARD_MAP_FILE.exists():
        try:
            shard_map = json.loads(SHARD_MAP_FILE.read_text(encoding="utf-8"))
        except Exception:
            shard_map = {}

    dir_counts: collections.Counter[str] = collections.Counter()
    for rf in remote_files:
        if "/" in rf:
            dir_counts[rf.rsplit("/", 1)[0]] += 1

    skip_suffixes = {".tmp", ".part", ".db"}
    for p in sorted(MEDIA_DIR.rglob("*")):
        if not p.is_file() or p.suffix.lower() in skip_suffixes or p.name in ("Thumbs.db", ".DS_Store"):
            continue
        rel = p.relative_to(MEDIA_DIR).as_posix()
        if rel in remote_files:
            continue
        # If previously sharded and already uploaded, record and skip
        prev_shard = shard_map.get(rel)
        if prev_shard and prev_shard in remote_files:
            continue

        top_dir = rel.rsplit("/", 1)[0] if "/" in rel else ""
        if top_dir == "desc":
            # Keep desc/ <= 9800 files; spill excess into desc2/, desc3/, ...
            bucket_idx = 2
            if dir_counts["desc"] < 9800:
                hf_rel = rel
                dir_counts["desc"] += 1
            else:
                while dir_counts[f"desc{bucket_idx}"] >= 9500:
                    bucket_idx += 1
                hf_rel = f"desc{bucket_idx}/{p.name}"
                dir_counts[f"desc{bucket_idx}"] += 1
                shard_map[rel] = hf_rel
        else:
            hf_rel = rel

        if hf_rel not in remote_files:
            todo.append((hf_rel, p))

    SHARD_MAP_FILE.write_text(json.dumps(shard_map, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"      Saved {len(shard_map)} sharded mappings -> {SHARD_MAP_FILE}", flush=True)

    total = len(todo)
    print(f"[4/4] Pending upload: {total} files (batch size={args.batch_size})", flush=True)

    bs = max(50, args.batch_size)
    for idx in range(0, total, bs):
        chunk = todo[idx : idx + bs]
        ops = [
            CommitOperationAdd(path_in_repo=rel, path_or_fileobj=str(fp))
            for rel, fp in chunk
        ]
        for attempt in range(1, 5):
            try:
                api.create_commit(
                    repo_id=repo_id,
                    repo_type="dataset",
                    operations=ops,
                    commit_message=f"Upload media batch {idx // bs + 1} ({len(chunk)} files)",
                )
                done = min(total, idx + len(chunk))
                print(f"      Uploaded {done}/{total} ({done * 100 // max(1, total)}%)", flush=True)
                break
            except Exception as exc:
                print(f"      Retry {attempt}/4 on batch {idx // bs + 1}: {exc}", flush=True)
                if attempt == 4:
                    raise
                time.sleep(5 * attempt)

    print(f"SUCCESS! All media uploaded to {cdn_url}", flush=True)


if __name__ == "__main__":
    main()
