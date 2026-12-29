"""Bounded, best-effort dispatch. The independent GitHub schedule stays enabled."""
import json
import re
import os
from urllib.request import Request, build_opener, HTTPRedirectHandler

def workflow_api():
    repo = os.environ.get("BACKUP_REPOSITORY", "")
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_][A-Za-z0-9._-]*", repo):
        raise ValueError("Set BACKUP_REPOSITORY to owner/repository")
    return f"https://api.github.com/repos/{repo}/actions/workflows/weather.yml"


KEY = "health/dispatch.json"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def github(send=False):
    # Only the fixed workflow on main is ever called. Never log response bodies or headers.
    req = Request(workflow_api() + ("/dispatches" if send else ""),
                  data=b'{"ref":"main"}' if send else None,
                  headers={"Authorization":"Bearer "+os.environ["YVR_GH_TOKEN"],
                           "Accept":"application/vnd.github+json",
                           "Content-Type":"application/json", "User-Agent":"YVR-Cloud-2.2"})
    with build_opener(NoRedirect).open(req, timeout=7) as response:
        if send:
            if response.status not in (200, 201, 202, 204):
                raise RuntimeError("Dispatch rejected")
        elif json.load(response).get("state") != "active":
            raise RuntimeError("Backup workflow is not active")


def observe(store, epoch, ts, failed):
    # One private state object across cold starts. Ignore retries in the same minute.
    old = store.get_blob(KEY, timeout=4, retry=None)
    generation = old.generation if old else 0
    state = json.loads(old.download_as_bytes(if_generation_match=generation, timeout=4, retry=None)) if old else {}
    if state.get("epoch", 0) > epoch:
        return "obsolete"
    if state.get("epoch") != epoch:
        state = {"epoch":epoch}
    if state.get("sent"):
        return "already_requested"
    if not failed and not state.get("count"):
        return "idle"
    if ts <= state.get("last", 0):
        return "stale"
    if failed and ts//60 == state.get("last",0)//60:
        return "duplicate"
    count = state.get("count",0)+1 if failed else 0
    due = count >= 2 and ts >= state.get("next",0) and state.get("tries",0)<3
    state.update(count=count,last=ts)
    if due:
        state.update(next=ts+900,tries=state.get("tries",0)+1)
    def save(version):
        item = store.blob(KEY)
        item.upload_from_string(json.dumps(state),content_type="application/json",
                                if_generation_match=version,timeout=4,retry=None)
        return item.generation
    version = save(generation)
    if not due:
        return "reset" if not failed else "deferred"
    github(True)
    state["sent"] = ts
    save(version)
    return "requested"
