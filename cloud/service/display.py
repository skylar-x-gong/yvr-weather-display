"""Publish a validated copy to an isolated, two-object display bucket."""
from datetime import datetime
import hashlib
import re
import os
from functools import lru_cache

from google.cloud import storage
from generate import now, UTC, validate

PNG = "kindle_yvr_weather.png"
MANIFEST = "version.txt"
DESTINATION = os.environ.get("DISPLAY_BUCKET", "")


@lru_cache(maxsize=1)
def destination():
    if not DESTINATION or os.environ["DISPLAY_BUCKET"] != DESTINATION or os.environ["BUCKET"] == DESTINATION:
        raise ValueError("Unexpected display bucket")
    return storage.Client().bucket(DESTINATION)


def marker(store):
    obj = store.get_blob(MANIFEST, timeout=10)
    if obj is None:
        return 0, "", 0
    text = obj.download_as_bytes(if_generation_match=obj.generation, timeout=10).decode("ascii")
    match = re.fullmatch(r"([1-9][0-9]{9}) ([a-f0-9]{64})\n", text)
    if not match or int(match[1]) % 21600:
        raise ValueError("Invalid version marker")
    return int(match[1]), match[2], obj.generation


def ready(store, epoch, expected=None):
    # One metadata read suffices between updates. An interrupted write is retried.
    item = store.get_blob(MANIFEST, timeout=10)
    if not item:
        return False
    meta = item.metadata or {}
    return meta.get("epoch") == str(epoch) and (expected is None or meta.get("sha256") == expected)


def put(obj, data, mime, generation, epoch, digest):
    obj.cache_control = "no-store, max-age=0"
    obj.metadata = {"epoch": str(epoch), "sha256": digest}
    obj.upload_from_string(data, content_type=mime, if_generation_match=generation, timeout=10)


def publish(store, epoch, data, log):
    if store.name != DESTINATION:
        raise ValueError("Refusing unexpected destination")
    if epoch % 21600 or epoch > datetime.now(UTC).timestamp():
        raise ValueError("Bad display UTC")
    validate(data, datetime.fromtimestamp(epoch, UTC))
    digest = hashlib.sha256(data).hexdigest()
    # Read generations before writes. Reject a competing newer or interrupted release.
    old, previous, generation = marker(store)
    if old > epoch:
        return "newer_present"
    image = store.get_blob(PNG, timeout=10)
    meta = image.metadata or {} if image else {}
    image_epoch = int(meta.get("epoch", 0))
    if image_epoch > epoch:
        return "newer_present"
    if image_epoch != epoch or meta.get("sha256") != digest:
        put(store.blob(PNG), data, "image/png", image.generation if image else 0, epoch, digest)
    elif old == epoch and previous == digest:
        return "unchanged"
    # Any reader racing this update will reject a mismatched pair.
    put(store.blob(MANIFEST), f"{epoch} {digest}\n", "text/plain", generation, epoch, digest)
    log.update(display_published=now(), display_epoch=epoch, display_sha256=digest)
    return "released"


def mirror(private, epoch, log, data=None):
    dest = destination()
    if ready(dest, epoch):
        return "unchanged"
    saved, expected, _ = marker(private)
    if saved != epoch:
        raise ValueError("Private version changed")
    if data is None or hashlib.sha256(data).hexdigest() != expected:
        data = private.blob(f"cycles/{epoch}/{PNG}").download_as_bytes(timeout=10)
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Private PNG failed its checksum")
    return publish(dest, epoch, data, log)
