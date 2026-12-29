"""Private Cloud Run service. Cloud Run IAM authenticates every request."""
import display
import rescue
import hashlib
import json
import os
import time
from datetime import datetime
from functools import lru_cache

from flask import Flask, request
from google.api_core.exceptions import PreconditionFailed
from google.cloud import storage
from generate import generate, now, validate, UTC

app = Flask(__name__)
CYCLE = 21600
OFFSET = 9600
SAMPLES = 28


@lru_cache(maxsize=1)
def bucket():
    return storage.Client().bucket(os.environ["BUCKET"])


def upload(blob, data, mime, generation=0):
    blob.cache_control = "no-store"
    blob.upload_from_string(data, content_type=mime, if_generation_match=generation, timeout=10)


def current(store):
    epoch, _, generation = display.marker(store)
    return epoch, generation


def bootstrap(timestamp, first, log):
    # Authenticated setup only. A seed is never a trial publication.
    saved, _ = current(bucket())
    log.update(first=first, preview=True, epoch=saved)
    if saved:
        return display.mirror(bucket(), saved, log)
    epoch = (int(timestamp)-OFFSET)//CYCLE*CYCLE
    if epoch >= first:
        epoch = first-CYCLE
    if epoch != first-CYCLE or timestamp-epoch > 23*3600:
        raise ValueError("No recent published chart to seed. Wait for a scheduled release.")
    log["epoch"] = epoch
    data = generate(datetime.fromtimestamp(epoch, UTC), log)
    if data is None:
        raise ValueError("No matching seed chart. Wait for a scheduled release.")
    return display.publish(display.destination(), epoch, data, log)


def deliver(store, epoch, log, data=None):
    if not os.getenv("DISPLAY_BUCKET"):
        return
    try:
        log["delivery"] = display.mirror(store, epoch, log, data)
    except Exception as exc:
        # Keep the successful trial timestamp and resume on the next check.
        log.update(delivery="failed", severity="ERROR", delivery_error=type(exc).__name__)


def publish(store, epoch, version, data, log):
    # Immutable data first. A retry can finish a previously interrupted publication.
    t = datetime.fromtimestamp(epoch, UTC)
    name = f"cycles/{epoch}/kindle_yvr_weather.png"
    obj = store.blob(name)
    try:
        upload(obj, data, "image/png")
    except PreconditionFailed:
        data = store.blob(name).download_as_bytes(timeout=10)
        validate(data, t)
        log["recovered_png"] = True
    digest = hashlib.sha256(data).hexdigest()
    log.update(png=name, sha256=digest, image_bytes=len(data))
    latest = store.blob("version.txt")
    try:
        upload(latest, f"{epoch} {digest}\n", "text/plain", version)
    except PreconditionFailed:
        if current(store)[0] >= epoch:
            return "duplicate"
        raise
    log["published"] = now()
    return "published"


def run(timestamp, first, log, preview=False, backup=False):
    epoch = (int(timestamp)-OFFSET)//CYCLE*CYCLE
    log.update(epoch=epoch, first=first, preview=preview)
    after_trial = epoch >= first + SAMPLES*CYCLE
    if not preview:
        if epoch < first:
            return "before_trial"
        if after_trial and os.getenv("CONTINUE_AFTER_TRIAL") != "yes":
            return "trial_complete"
        if backup and timestamp-epoch < OFFSET+3600:
            return "overlap"
        if after_trial:
            # Explicit opt-in. Keep only the two private display files after the 28 samples.
            if display.ready(display.destination(), epoch):
                return "current"
        else:
            store = bucket()
            saved, generation = current(store)
            if saved >= epoch:
                if saved == epoch:
                    deliver(store, epoch, log)
                return "current"
    t = datetime.fromtimestamp(epoch, UTC)
    data = generate(t, log)
    if data is None:
        return "waiting"
    if preview:
        upload(bucket().blob("preview.png"), data, "image/png", None)
        return "preview"
    if after_trial:
        return display.publish(display.destination(), epoch, data, log)
    result = publish(store, epoch, generation, data, log)
    if result == "published":
        deliver(store, epoch, log, data)
    return result


@app.post("/<mode>")
def tick(mode):
    if mode == "preflight":
        try:
            if os.getenv("YVR_GH_TOKEN"):
                rescue.github()
            display.destination().get_blob("version.txt", timeout=6)
            bucket().get_blob(rescue.KEY, timeout=6)
            return {"ready":True,"dispatch":bool(os.getenv("YVR_GH_TOKEN"))}
        except Exception as exc:
            return {"error":type(exc).__name__}, 503
    if mode not in ("tick", "backup", "preview", "bootstrap"):
        return "Not found", 404
    start = time.time()
    log = dict(component="yvr2", started=now(), scheduled=request.headers.get("X-CloudScheduler-ScheduleTime"),
               job=request.headers.get("X-CloudScheduler-JobName"), mode=mode)
    try:
        first = int(os.environ["FIRST"])
        if mode == "bootstrap":
            log["status"] = bootstrap(start, first, log)
        else:
            log["status"] = run(start, first, log, mode=="preview", mode=="backup")
    except Exception as exc:
        log.update(status="error", severity="ERROR", error=type(exc).__name__)
    # Trial records and administrative previews never dispatch a workflow.
    if (mode in ("tick","backup") and os.getenv("YVR_GH_TOKEN")
            and os.getenv("CONTINUE_AFTER_TRIAL") == "yes"
            and log.get("epoch",0) >= log.get("first",0)+SAMPLES*CYCLE
            and log["status"] in ("error","waiting")):
        try:
            log["dispatch"] = rescue.observe(bucket(), log["epoch"], int(start), log["status"]=="error")
        except Exception as exc:
            log.update(dispatch="failed", dispatch_error=type(exc).__name__, severity="ERROR")
    log.update(finished=now(), elapsed_ms=round(1000*(time.time()-start)))
    print(json.dumps(log), flush=True)
    return log, 503 if log["status"]=="error" or log.get("delivery")=="failed" else 200
