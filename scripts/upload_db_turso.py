"""
Upload E:/web/storage/pmb_cms.db (clean WAL-checkpointed copy) directly to Turso Cloud
using the Turso Platform API (/v1/organizations -> /v1/databases -> /v1/upload),
and write TURSO_DATABASE_URL + TURSO_AUTH_TOKEN into E:/web/.env.local.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import sqlite3
import sys
import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC_DB = ROOT / "storage" / "pmb_cms.db"
PREP_DB = ROOT / "storage" / "pmb_cms_turso_upload.db"
ENV_LOCAL = ROOT / ".env.local"


def prepare_sqlite_copy() -> pathlib.Path:
    if not SRC_DB.exists():
        raise FileNotFoundError(f"Source DB not found: {SRC_DB}")
    print(f"[1/4] Preparing clean WAL-checkpointed copy from {SRC_DB}...", flush=True)
    if PREP_DB.exists():
        PREP_DB.unlink()
    # Use SQLite online backup API so running server.py never causes lock issues
    src = sqlite3.connect(str(SRC_DB), timeout=30.0)
    dst = sqlite3.connect(str(PREP_DB))
    src.backup(dst)
    src.close()

    # Ensure storefront_carts table exists for serverless Turso sessions
    dst.execute(
        """
        CREATE TABLE IF NOT EXISTS storefront_carts (
            sid TEXT PRIMARY KEY,
            items_json TEXT NOT NULL DEFAULT '{}',
            promo_code TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        )
        """
    )
    dst.commit()

    # Turso upload requirements: page_size=4096, auto_vacuum=0, WAL checkpoint TRUNCATE
    dst.execute("PRAGMA page_size = 4096;")
    dst.execute("PRAGMA auto_vacuum = 0;")
    dst.execute("PRAGMA journal_mode = WAL;")
    dst.execute("PRAGMA wal_checkpoint(TRUNCATE);")
    dst.commit()
    dst.close()

    # Remove sidecar -wal / -shm if created so single .db file is uploaded cleanly
    for suf in ("-wal", "-shm"):
        p = pathlib.Path(str(PREP_DB) + suf)
        if p.exists():
            p.unlink()

    sz_mb = PREP_DB.stat().st_size / (1024 * 1024)
    print(f"      Prepared {PREP_DB.name}: {sz_mb:.2f} MB", flush=True)
    return PREP_DB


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
    ap.add_argument("--api-token", default=os.environ.get("TURSO_API_TOKEN", ""))
    ap.add_argument("--db-name", default="piano-mien-bac")
    ap.add_argument("--group", default="")
    args = ap.parse_args()

    api_token = args.api_token.strip()
    if not api_token:
        print("ERROR: Missing --api-token (Turso Platform API token)", file=sys.stderr)
        sys.exit(2)

    headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
    orgs = requests.get("https://api.turso.tech/v1/organizations", headers=headers, timeout=30)
    orgs.raise_for_status()
    orgs_json = orgs.json()
    org_list = orgs_json.get("organizations") if isinstance(orgs_json, dict) else orgs_json
    if not org_list:
        raise RuntimeError(f"No Turso organizations found: {orgs.text}")
    org_slug = org_list[0]["slug"]
    print(f"[2/4] Using Turso org: {org_slug}", flush=True)

    grp_name = args.group.strip()
    if not grp_name:
        grps = requests.get(f"https://api.turso.tech/v1/organizations/{org_slug}/groups", headers=headers, timeout=30)
        grps.raise_for_status()
        grps_json = grps.json()
        glist = grps_json.get("groups") if isinstance(grps_json, dict) else grps_json
        if not glist:
            locs_r = requests.get("https://api.turso.tech/v1/locations", headers=headers, timeout=20)
            locs = list((locs_r.json().get("locations") or {}).keys()) if locs_r.ok else []
            loc_pick = "aws-ap-southeast-1" if "aws-ap-southeast-1" in locs else (locs[0] if locs else "aws-us-east-1")
            print(f"[2b] Creating group 'default' at {loc_pick}...", flush=True)
            cg = requests.post(
                f"https://api.turso.tech/v1/organizations/{org_slug}/groups",
                headers=headers,
                json={"name": "default", "location": loc_pick},
                timeout=30,
            )
            if cg.status_code >= 400:
                raise RuntimeError(f"Group create failed {cg.status_code}: {cg.text}")
            grp_name = "default"
        else:
            grp_name = glist[0]["name"]

    prep_path = prepare_sqlite_copy()

    # Check if database already exists; if so reuse hostname else create with database_upload seed
    existing_dbs = requests.get(f"https://api.turso.tech/v1/organizations/{org_slug}/databases", headers=headers, timeout=30)
    existing_dbs.raise_for_status()
    dbs_json = existing_dbs.json()
    dlist = dbs_json.get("databases") if isinstance(dbs_json, dict) else dbs_json
    db_info = next((d for d in (dlist or []) if d.get("Name") == args.db_name), None)
    if db_info:
        # Delete old empty/stale DB before re-seeding clean database_upload
        print(f"      Database '{args.db_name}' already exists; recreating cleanly for full upload...", flush=True)
        dr = requests.delete(
            f"https://api.turso.tech/v1/organizations/{org_slug}/databases/{args.db_name}",
            headers=headers,
            timeout=30,
        )
        dr.raise_for_status()

    print(f"[3/4] Creating Turso database '{args.db_name}' in group '{grp_name}'...", flush=True)
    cr = requests.post(
        f"https://api.turso.tech/v1/organizations/{org_slug}/databases",
        headers=headers,
        json={"name": args.db_name, "group": grp_name, "seed": {"type": "database_upload"}},
        timeout=60,
    )
    if cr.status_code >= 400:
        raise RuntimeError(f"Create DB failed {cr.status_code}: {cr.text}")
    db_obj = cr.json()["database"]
    hostname = db_obj["Hostname"]
    db_url = f"https://{hostname}"

    # Create full-access database auth token
    tr = requests.post(
        f"https://api.turso.tech/v1/organizations/{org_slug}/databases/{args.db_name}/auth/tokens",
        headers=headers,
        json={"expiration": "never", "authorization": "full-access"},
        timeout=30,
    )
    tr.raise_for_status()
    db_token = tr.json()["jwt"]

    print(f"[4/4] Uploading {prep_path.name} to {db_url}/v1/upload ...", flush=True)
    size_bytes = prep_path.stat().st_size
    with prep_path.open("rb") as fh:
        up = requests.post(
            f"{db_url}/v1/upload",
            headers={
                "Authorization": f"Bearer {db_token}",
                "Content-Length": str(size_bytes),
            },
            data=fh,
            timeout=600,
        )
    if up.status_code >= 400:
        raise RuntimeError(f"Upload failed {up.status_code}: {up.text}")

    try:
        prep_path.unlink()
    except Exception:
        pass

    upsert_env_local({"TURSO_DATABASE_URL": db_url, "TURSO_AUTH_TOKEN": db_token})
    # Verify remote query
    sys.path.insert(0, str(ROOT))
    from cms.turso_driver import TursoConnection

    tc = TursoConnection(db_url, db_token)
    cnt_p = tc.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    cnt_a = tc.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    cnt_m = tc.execute("SELECT COUNT(*) FROM global_media_items").fetchone()[0]
    tc.close()
    print(f"SUCCESS! Turso live check -> products={cnt_p}, articles={cnt_a}, global_media={cnt_m}", flush=True)
    print(f"Saved TURSO_DATABASE_URL & TURSO_AUTH_TOKEN to {ENV_LOCAL}", flush=True)


if __name__ == "__main__":
    main()
