"""Ask Google Play whether this account may release to production, publishing nothing.

Puts the newest uploaded build on the production track inside a draft edit, asks Play to
validate it, then deletes the edit. An edit changes nothing until it is committed, and this
script never commits. Needs PLAY_JSON (the service account key).
"""
import json
import os
import sys

import requests
from google.auth.transport.requests import Request
from google.oauth2 import service_account

BASE = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications/fun.luminaiq.app/edits"


def main() -> int:
    creds = service_account.Credentials.from_service_account_info(
        json.loads(os.environ["PLAY_JSON"]),
        scopes=["https://www.googleapis.com/auth/androidpublisher"])
    creds.refresh(Request())
    http = requests.Session()
    http.headers["Authorization"] = f"Bearer {creds.token}"

    r = http.post(BASE)
    r.raise_for_status()
    edit = f"{BASE}/{r.json()['id']}"
    try:
        r = http.get(f"{edit}/tracks")
        r.raise_for_status()
        codes = []
        for track in r.json().get("tracks", []):
            for release in track.get("releases", []):
                versions = release.get("versionCodes", [])
                codes += [int(v) for v in versions]
                print(f"{track['track']}: {release.get('status')} {versions}")
        if not codes:
            print("::error::No build has been uploaded to Google Play yet.")
            return 1

        newest = str(max(codes))
        r = http.put(f"{edit}/tracks/production", json={
            "track": "production",
            "releases": [{"status": "completed", "versionCodes": [newest]}]})
        if r.ok:
            r = http.post(f"{edit}:validate")
        if not r.ok:
            print(f"::error::Play would refuse a production release of build {newest}: {r.status_code} {r.text}")
            return 1
        print(f"Play accepts a production release of build {newest}. Nothing was published.")
        return 0
    finally:
        http.delete(edit)


if __name__ == "__main__":
    sys.exit(main())
