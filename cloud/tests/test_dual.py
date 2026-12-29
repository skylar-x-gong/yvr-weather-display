"""Isolated storage, trial and Kindle tests, no network or Kindle required."""
import hashlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from PIL.PngImagePlugin import PngInfo
from google.api_core.exceptions import PreconditionFailed

import app
import display
from test_weather import T, E, S, png


class Object:
    def __init__(self, store, key):
        self.store = store
        self.key = key
        self.metadata = None

    def download_as_bytes(self, **kw):
        return self.data

    def upload_from_string(self, data, if_generation_match, **kw):
        current = self.store.items.get(self.key)
        if if_generation_match != (current.generation if current else 0):
            raise PreconditionFailed("stale")
        if self.store.failure == self.key:
            raise OSError("interrupted")
        self.generation = if_generation_match+1
        self.data = data.encode() if isinstance(data,str) else data
        self.store.items[self.key] = self
        self.store.writes.append(self.key)


class Store:
    def __init__(self, name=display.DESTINATION):
        self.items = {}
        self.name = name
        self.writes = []
        self.failure = None

    def blob(self, key):
        if key in self.items:
            obj=Object(self,key)
            obj.data=self.items[key].data
            return obj
        return Object(self,key)

    def get_blob(self, key, **kw):
        return self.items.get(key)


class Publication(unittest.TestCase):
    def setUp(self):
        self.public=Store()
        self.private=Store("private")
        self.payload=png()

    def test_display_pair_and_no_extra_objects(self):
        self.assertEqual(display.publish(self.public,E,self.payload,{}),"released")
        self.assertEqual(self.public.writes,[display.PNG,display.MANIFEST])
        self.assertEqual(display.marker(self.public)[:2],(E,hashlib.sha256(self.payload).hexdigest()))
        self.assertEqual(display.publish(self.public,E,self.payload,{}),"unchanged")
        self.assertEqual(len(self.public.writes),2)
        for item in self.public.items.values():
            self.assertIn("no-store",item.cache_control)

    def test_wrong_bucket_or_time(self):
        with self.assertRaises(ValueError):display.publish(self.private,E,self.payload,{})
        with self.assertRaises(ValueError):display.publish(self.public,E-21600,self.payload,{})
        self.assertFalse(self.private.items or self.public.items)

    def test_race_does_not_roll_back(self):
        display.publish(self.public,E,self.payload,{})
        self.public.items[display.MANIFEST].data=self.public.items[display.MANIFEST].data.replace(str(E).encode(),str(E+21600).encode())
        self.assertEqual(display.publish(self.public,E,self.payload,{}),"newer_present")
        self.assertEqual(len(self.public.writes),2)

    def test_seed_excluded(self):
        info={}
        with patch.object(app,"bucket",return_value=self.private),patch.object(display,"destination",return_value=self.public),patch.object(app,"generate",return_value=self.payload):
            app.bootstrap(S+60,E+21600,info)
        self.assertTrue(info["preview"])
        self.assertFalse(self.private.items)
        self.assertEqual(len(self.public.items),2)

    def test_recover_interrupted_release(self):
        log={}
        with patch.dict(os.environ,DISPLAY_BUCKET=display.DESTINATION),patch.object(app,"bucket",return_value=self.private),patch.object(display,"destination",return_value=self.public),patch.object(app,"generate",return_value=self.payload) as fn:
            self.public.failure=display.MANIFEST
            self.assertEqual(app.run(S,E,log),"published")
            self.assertEqual(log["delivery"],"failed")
            self.assertNotIn(display.MANIFEST,self.public.items)
            self.public.failure=None
            self.assertEqual(app.run(S+60,E,log),"current")
            self.assertEqual(log["delivery"],"released")
            self.assertEqual(self.public.writes,[display.PNG,display.MANIFEST])
            self.assertEqual(fn.call_count,1)

    def test_after_end_no_archive(self):
        with patch.dict(os.environ,CONTINUE_AFTER_TRIAL="yes"),patch.object(app,"bucket") as priv,patch.object(display,"destination",return_value=self.public),patch.object(app,"generate",return_value=self.payload):
            self.assertEqual(app.run(S,E-28*21600,{}),"released")
            priv.assert_not_called()


class Device(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root=Path(self.folder.name)
        client=Path(__file__).resolve().parents[2]/'kindle/weather.sh'
        (self.root/'bucket.txt').write_text('example-display')
        (self.root/'repository.txt').write_text('example/weather')
        script=client.read_text().replace('cd /mnt/us/extensions/yvr || exit 1','')
        self.script=script.split('\ncase "$1" in\n    stop)')[0]+'''
clock() { echo "$simtime"; }
put() { echo "$2 $3" >>wifi; }
getprop() {
    case "$2" in
        battLevel) echo 91 ;;
        isCharging) echo 0 ;;
        cmState) echo CONNECTED ;;
    esac
}
state() { echo "${lockstate:-screensaver}"; }
draw() { echo draw >>draws; }
fetch() {
    case "$1" in
       https://storage.googleapis.com/*) f="cloud-${1##*/}" ;;
       https://api.github.com/*) f="github-${1##*/}" ;;
       *) exit 21 ;;
    esac
    echo "$f" >>fetches
    [ -f "$f" ] && cp "$f" "$2"
}
last_target=; misses=0; gap=0; painted=0
simtime='''+str(E+11700)+'''
'''
    def data(self,name,epoch=E,custom=b""):
        b=png()+custom
        version=f"{epoch} {hashlib.sha256(b).hexdigest()}\n"
        is_cache=name=="cache"
        (self.root/("current.png" if is_cache else name+"-kindle_yvr_weather.png")).write_bytes(b)
        (self.root/("current.txt" if is_cache else name+"-version.txt")).write_text(version)

    def check(self, extra='', assertion=':'):
        cmd=os.environ.get("TEST_SHELL","dash").split()
        result=subprocess.run(cmd,input=self.script+extra+'\ncheck_online timer || exit 22\n'+assertion+'\n',cwd=self.root,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        self.assertFalse((self.root/'pending.png').exists())
        self.assertEqual((self.root/'wifi').read_text().strip().splitlines()[-1],"wirelessEnable 0")
        return (self.root/'checks.csv').read_text().splitlines()[-1].split(',')

    def test_cloud_only(self):
        self.data("cloud")
        row=self.check()
        self.assertEqual(row[10:12],["displayed","cloud"])
        self.assertEqual(int(row[-1]),E+11700+21600)
        self.assertNotIn("github",(self.root/'fetches').read_text())

    def test_unreachable(self):
        self.data("github")
        self.assertEqual(self.check()[11],"github")

    def test_late_primary(self):
        self.data("cloud",E-21600)
        self.data("github")
        self.assertEqual(self.check()[11],"github")

    def test_bad_png(self):
        self.data("cloud")
        (self.root/'cloud-kindle_yvr_weather.png').write_bytes(b'broken')
        self.data("github")
        row=self.check()
        self.assertEqual(row[8],"bad_png")
        self.assertEqual(row[11],"github")

    def test_future(self):
        self.data("cloud",E+21600)
        self.data("github")
        self.assertEqual(self.check()[11],"github")

    def test_both_stale(self):
        self.data("cache",E-21600)
        self.data("github",E-43200)
        self.data("cloud",E-43200)
        row=self.check()
        self.assertEqual(row[10],"kept_cache")
        self.assertEqual(int(row[-1]),E+11700+900)
        self.assertFalse((self.root/'draws').exists())

    def test_no_png_when_unchanged(self):
        self.data("cache")
        self.data("cloud")
        self.assertEqual(self.check()[10],"unchanged")
        self.assertEqual((self.root/'fetches').read_text(),"cloud-version.txt\n")

    def test_no_downgrade(self):
        self.data("cache")
        self.data("github",custom=b"other")
        self.assertEqual(self.check()[10],"unchanged")
        self.assertFalse((self.root/'draws').exists())

    def test_same_cycle_upgrade(self):
        self.data("cache",custom=b"previous")
        self.data("cloud")
        self.assertEqual(self.check()[11],"cloud")
        self.assertEqual(self.check()[10],"unchanged")

    def test_no_draw_when_unlocked(self):
        self.data("cloud")
        self.data("github")
        self.assertEqual(self.check("lockstate=active")[8],"unlocked")
        self.assertFalse((self.root/'draws').exists())

    def test_retry_intervals(self):
        row=self.check('''check_online startup
[ $((due-simtime)) = 900 ] || exit 31
simtime=$due
check_online timer
[ $((due-simtime)) = 1800 ] || exit 32
simtime=$due''')
        self.assertEqual(int(row[-1])-int(row[0]),3600)

    def test_never_skip_next_cycle(self):
        self.assertEqual(int(self.check('simtime=$((simtime+21400))')[-1]),E+11700+21600)

    def test_power_cycle(self):
        self.data("cloud")
        self.script += '''
clock() { cat sim; }
sleep() {
    case "$1" in
        2) echo $(( $(clock)+2 )) >sim ;;
        *) echo $(( $(clock)+$1 )) >sim ;;
    esac
}
echo "$simtime" >sim
getprop() {
    case "$2" in
      battLevel) echo 91 ;;
      isCharging) echo 0 ;;
      flIntensity) echo 5 ;;
      wirelessEnable) echo 1 ;;
      cmState) echo CONNECTED ;;
    esac
}
listen(){ :; }
state() {
    if [ -f done ]; then echo active
    elif [ -f alarm ]; then echo screensaver
    elif [ -f draws ]; then echo readytosuspend
    else echo screensaver; fi
}
put() {
    echo "$2 $3" >>saved_wifi
    if [ "$2" = rtcWakeup ]; then
        echo "$3" >alarm
        echo $(( $(clock)+$3-9 )) >sim
    elif [ "$2" = wirelessEnable ] && [ "$3" = 0 ] && [ -f alarm ]; then touch done
    fi
}
run start
'''
        proc=subprocess.run(os.environ.get("TEST_SHELL","dash").split(),input=self.script,cwd=self.root,text=True,capture_output=True,timeout=4)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertFalse((self.root/'running').exists())
        self.assertEqual((self.root/'draws').read_text(),'draw\n')
        self.assertEqual(len((self.root/'checks.csv').read_text().splitlines()),3)
        self.assertIn('timer,',(self.root/'checks.csv').read_text())
        self.assertEqual((self.root/'saved_wifi').read_text().splitlines()[-2:],["wirelessEnable 1","flIntensity 5"])
