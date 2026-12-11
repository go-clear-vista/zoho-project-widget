#!/usr/bin/env python3
"""Deploy Deluge functions from this repo to Zoho CRM, and check for drift.

The repo is the source of truth. zoho/functions.json maps each .dg file to its
Zoho CRM function API name. Two commands:

  check   Download the live code of every mapped function and compare it with
          the repo. Exit 1 if any differ. With --write-deployed, the live code
          is written over the repo file, so a PR can save edits that were made
          directly in the Zoho editor.

  deploy  Upload the given .dg files to Zoho CRM. Deluge code is published as
          soon as Zoho accepts it. Before uploading, the live code is compared
          with the file as it was at --base-ref: if they differ, someone edited
          the function in Zoho since the last deploy, and the file is skipped
          (unless --force) so that edit is not silently overwritten. After
          uploading, the live code is downloaded again and must match.

Comparison ignores line endings, trailing spaces and trailing blank lines (the
Zoho editor adds a space after "try" and drops the final newline).

Credentials come from the environment: ZOHO_CLIENT_ID, ZOHO_CLIENT_SECRET,
ZOHO_REFRESH_TOKEN (a Zoho API Console "Self Client" refresh token with scope
ZohoCRM.settings.functions.ALL). Optional: ZOHO_ACCOUNTS_URL (default
https://accounts.zoho.com), ZOHO_API_DOMAIN (default https://www.zohoapis.com).
"""
import argparse
import json
import os
import pathlib
import re
import subprocess
import sys

import requests

REPO = pathlib.Path(__file__).resolve().parents[2]
MAP_FILE = REPO / "zoho" / "functions.json"
API_VERSION = "v8"


def norm(code: str) -> str:
    lines = code.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(l.rstrip() for l in lines).rstrip("\n") + "\n"


def load_map() -> dict:
    return json.loads(MAP_FILE.read_text(encoding="utf-8"))["functions"]


class Zoho:
    def __init__(self):
        missing = [k for k in ("ZOHO_CLIENT_ID", "ZOHO_CLIENT_SECRET", "ZOHO_REFRESH_TOKEN") if not os.environ.get(k)]
        if missing:
            sys.exit(f"Missing environment variable(s): {', '.join(missing)}")
        accounts = os.environ.get("ZOHO_ACCOUNTS_URL", "https://accounts.zoho.com").rstrip("/")
        r = requests.post(
            f"{accounts}/oauth/v2/token",
            data={
                "client_id": os.environ["ZOHO_CLIENT_ID"],
                "client_secret": os.environ["ZOHO_CLIENT_SECRET"],
                "refresh_token": os.environ["ZOHO_REFRESH_TOKEN"],
                "grant_type": "refresh_token",
            },
            timeout=30,
        )
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code != 200 or "access_token" not in body:
            sys.exit(f"Zoho token refresh failed (HTTP {r.status_code}): {r.text[:500]}")
        api_domain = os.environ.get("ZOHO_API_DOMAIN") or body.get("api_domain") or "https://www.zohoapis.com"
        self.base = f"{api_domain.rstrip('/')}/crm/{API_VERSION}/settings/functions"
        self.s = requests.Session()
        self.s.headers["Authorization"] = f"Zoho-oauthtoken {body['access_token']}"

    def get_code(self, api_name: str) -> str:
        r = self.s.get(f"{self.base}/{api_name}/code", timeout=60)
        if r.status_code != 200:
            raise RuntimeError(f"download {api_name} failed (HTTP {r.status_code}): {r.text[:500]}")
        r.encoding = "utf-8"
        return r.text

    def update_code(self, api_name: str, code: str, changelog: str) -> None:
        metadata = {"functions": [{"_code": code}], "publish": {"changelog": changelog[:250]}}
        r = self.s.put(
            f"{self.base}/{api_name}",
            files={"metadata": (None, json.dumps(metadata), "application/json")},
            timeout=120,
        )
        if r.status_code not in (200, 201):
            # 207 = saved but not published (compilation error); 400 = COMPILATION_ERROR etc.
            raise RuntimeError(f"upload {api_name} failed (HTTP {r.status_code}): {r.text[:2000]}")


def git_show(ref: str, path: str):
    try:
        return subprocess.run(
            ["git", "show", f"{ref}:{path}"], cwd=REPO, capture_output=True, check=True
        ).stdout.decode("utf-8")
    except subprocess.CalledProcessError:
        return None


def is_empty_stub(code: str) -> bool:
    """Zoho's default body for a newly created function: `<type> <category>.<name>(...) { return ""; }`."""
    return re.fullmatch(r'\s*\w+\s+[\w.]+\([^)]*\)\s*\{\s*return\s+"";?\s*\}\s*', code) is not None


def committed_versions(ref: str, path: str) -> set:
    """Normalised contents of `path` in every commit up to `ref` that touched it."""
    try:
        shas = subprocess.run(
            ["git", "rev-list", ref, "--", path], cwd=REPO, capture_output=True, check=True
        ).stdout.decode("utf-8").split()
    except subprocess.CalledProcessError:
        return set()
    versions = set()
    for sha in shas:
        code = git_show(sha, path)
        if code is not None:
            versions.add(norm(code))
    return versions


def cmd_check(args) -> int:
    """Exit 0 = all match, 1 = some differ, 2 = errors (could not check)."""
    fmap = load_map()
    files = args.files or list(fmap)
    z = Zoho()
    rows, differ, errors = [], 0, 0
    for path in files:
        api = fmap.get(path)
        if not api:
            rows.append((path, "-", "ERROR: not in zoho/functions.json"))
            errors += 1
            continue
        try:
            live = z.get_code(api)
        except RuntimeError as e:
            rows.append((path, api, f"ERROR: {e}"))
            errors += 1
            continue
        repo_file = REPO / path
        repo = repo_file.read_text(encoding="utf-8") if repo_file.exists() else ""
        if norm(live) == norm(repo):
            rows.append((path, api, "matches"))
        else:
            differ += 1
            rows.append((path, api, "DIFFERS from CRM"))
            if args.write_deployed:
                nl = "\r\n" if "\r\n" in repo else "\n"
                repo_file.write_bytes(norm(live).replace("\n", nl).encode("utf-8"))
    lines = ["| File | Zoho function | Result |", "|---|---|---|"] + [f"| `{p}` | `{a}` | {s} |" for p, a, s in rows]
    print("\n".join(lines))
    if args.summary:
        pathlib.Path(args.summary).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 2 if errors else (1 if differ else 0)


def cmd_deploy(args) -> int:
    fmap = load_map()
    z = Zoho()
    failed = 0
    for path in args.files:
        api = fmap.get(path)
        if not api:
            print(f"SKIP {path}: not listed in zoho/functions.json")
            continue
        repo_file = REPO / path
        if not repo_file.exists():
            print(f"SKIP {path}: file deleted (functions are never deleted in Zoho automatically)")
            continue
        new = norm(repo_file.read_text(encoding="utf-8"))
        try:
            live = norm(z.get_code(api))
            if live == new:
                print(f"OK   {path} -> {api}: already live, nothing to do")
                continue
            if args.base_ref and not args.force:
                # "Edited in Zoho" = the live code matches no version of this file ever committed
                # up to base-ref. Comparing with base-ref alone wrongly blocked every deploy after
                # one that Zoho rejected (that commit was never live), and every manual run.
                known = committed_versions(args.base_ref, path)
                if known and live not in known and not is_empty_stub(live):
                    print(
                        f"::error file={path}::{api} was edited directly in Zoho since the last deploy. "
                        "Not overwriting it. Run the 'Zoho functions drift check' workflow to save the Zoho "
                        "version into the repo, merge your change on top, and push again (or re-run this "
                        "workflow with force)."
                    )
                    failed += 1
                    continue
            if args.dry_run:
                print(f"DRY  {path} -> {api}: would upload")
                continue
            z.update_code(api, new, args.changelog)
            after = norm(z.get_code(api))
            if after == new:
                print(f"DONE {path} -> {api}: deployed and published")
            elif args.write_back:
                # Zoho reformats code when it saves it (e.g. drops brackets in
                # "a || (b && c)"). Keep the repo identical to what Zoho stores,
                # so the next deploy doesn't mistake that for an edit in Zoho.
                raw = repo_file.read_bytes().decode("utf-8")
                nl = "\r\n" if "\r\n" in raw else "\n"
                repo_file.write_bytes(after.replace("\n", nl).encode("utf-8"))
                print(f"DONE {path} -> {api}: deployed and published; Zoho reformatted it, saved Zoho's formatting to the repo")
            else:
                raise RuntimeError("uploaded, but the live code does not match the repo afterwards (Zoho may have reformatted it)")
        except RuntimeError as e:
            print(f"::error file={path}::{e}")
            failed += 1
    return 1 if failed else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="compare live CRM code with the repo")
    c.add_argument("files", nargs="*", help="repo paths (default: every mapped file)")
    c.add_argument("--write-deployed", action="store_true", help="overwrite differing repo files with the live code")
    c.add_argument("--summary", help="also write the result table (markdown) to this file")
    d = sub.add_parser("deploy", help="upload repo files to CRM")
    d.add_argument("files", nargs="+", help="repo paths, e.g. zoho/deluge/create-almo-product.dg")
    d.add_argument("--base-ref", help="git ref the live code is expected to match (the commit before this change)")
    d.add_argument("--force", action="store_true", help="overwrite even if the function was edited in Zoho")
    d.add_argument("--dry-run", action="store_true", help="check everything but do not upload")
    d.add_argument("--changelog", default="Deployed from GitHub", help="Zoho revision changelog text")
    d.add_argument("--write-back", action="store_true", help="if Zoho reformats the uploaded code, save its version over the repo file")
    args = ap.parse_args()
    return cmd_check(args) if args.cmd == "check" else cmd_deploy(args)


if __name__ == "__main__":
    sys.exit(main())
