"""Check the private pair before spending time on a backup render."""
import hashlib
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
import subprocess

def storage_base():
    bucket = os.environ.get("DISPLAY_BUCKET", "")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket):
        raise ValueError("Set DISPLAY_BUCKET to your own bucket name")
    return f"https://storage.googleapis.com/{bucket}/"


PNG = "kindle_yvr_weather.png"
MANIFEST = "version.txt"
PREFIX = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000430000005a80800")


def fetch(name):
    limit = 100 if name == MANIFEST else 2097152
    key = os.environ.get("YVR_GCS_READER","").strip()
    if not re.fullmatch(r"[A-Za-z0-9]+:[A-Za-z0-9+/=_-]+",key):
        raise ValueError("Missing or invalid reader secret")
    data = subprocess.run(["curl","-q","-fsS","--max-time","15","--max-filesize",str(limit),
                           "--aws-sigv4","aws:amz:us-west1:s3","--config","-",storage_base()+name],
                          input=('user = "' + key + '"\n').encode(), stdout=subprocess.PIPE,
                          check=True).stdout
    if len(data) > limit:
        raise ValueError("Oversized object")
    return data


def valid(data, epoch, digest):
    stamp = datetime.fromtimestamp(epoch, timezone.utc).isoformat().encode()
    return (data.startswith(PREFIX) and len(data) <= 2097152
            and hashlib.sha256(data).hexdigest() == digest
            and all(key+b"\0"+stamp in data for key in (b"AnalysisUTC", b"ObservationUTC")))


def check(read, target, now):
    text = read(MANIFEST)
    match = re.fullmatch(rb"([1-9][0-9]{9}) ([0-9a-f]{64})\n?", text)
    if not match:
        return "invalid"
    epoch = int(match[1])
    if epoch % 21600 or epoch > now:
        return "invalid"
    if epoch < target:
        return "late"
    if valid(read(PNG), epoch, match[2].decode()):
        return "ready"
    return "invalid"


def primary(target, now):
    for attempt in range(2):
        try:
            state = check(fetch, target, now)
        except Exception as exc:
            print("Primary read failed:", type(exc).__name__)
            state = "unavailable"
        if state in ("ready", "late"):
            break
        if not attempt:
            time.sleep(3)
    return state


def gate(now):
    # Match the Cloud Run cycle, including late charts across midnight.
    target = (now - 9600) // 21600 * 21600
    state = primary(target, now)
    print("Target:", target, "Cloud:", state)
    if state == "ready":
        return False
    try:
        local = check(lambda name: Path(name).read_bytes(), target, now)
    except OSError:
        local = "missing"
    print("Backup:", local)
    return local != "ready"


def render():
    import weather as w
    from PIL import Image
    now = int(time.time())
    target = (now - 9600) // 21600 * 21600
    cycle = datetime.fromtimestamp(target, timezone.utc).strftime("%H")
    stamp, image = w.fetch_chart((cycle, w.chart_links(w.get(w.INDEX))[cycle]))
    if int(stamp.timestamp()) < target:
        print("Waiting for ECCC. Keeping the previous backup.")
        return False
    if int(stamp.timestamp()) != target:
        raise ValueError("Unexpected chart time")
    # Do not replace a newer committed version, even if its PNG needs repair.
    for path in (Path(MANIFEST), Path(PNG)):
        if not path.exists():
            continue
        try:
            if path.name == MANIFEST:
                previous = int(path.read_text().split()[0])
            else:
                with Image.open(path) as im:
                    previous = datetime.fromisoformat(im.info["AnalysisUTC"]).timestamp()
        except (KeyError, OSError, IndexError, ValueError):
            continue
        if previous > target:
            raise ValueError("Refusing to roll back a newer backup")
    if primary(target, int(time.time())) == "ready":
        print("Primary recovered before rendering.")
        return False
    w.publish(stamp.astimezone(w.PT), w.crop_map(image))
    if check(lambda n: Path(n).read_bytes(), target, now) != "ready":
        raise ValueError("Invalid backup pair")
    with Image.open(PNG) as im:
        if im.info.get("AnalysisUTC") != stamp.isoformat() or im.info.get("ObservationUTC") != stamp.isoformat():
            raise ValueError("Wrong analysis or observation time")
        im.verify()
    if primary(target, int(time.time())) == "ready":
        print("Primary recovered before commit.")
        return False
    return True


if __name__ == "__main__":
    action, = sys.argv[1:]
    if action == "verify":
        os.environ["YVR_GCS_READER"] = sys.stdin.readline().strip()
        if check(fetch,0,int(time.time())) != "ready":
            sys.exit("Invalid pair")
        print("Private pair verified")
        sys.exit(0)
    if action == "gate":
        result = gate(int(time.time()))
    elif action == "render":
        result = render()
    else:
        sys.exit("Unknown action")
    print(action, result)
    if os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            print("run=" + ("yes" if result else "no"), file=out)
