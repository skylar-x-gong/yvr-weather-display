#!/bin/sh
# YVR scriptlet launcher. Use powerd's ordinary sleep cycle, never force kernel suspend.
cd /mnt/us/extensions/yvr || exit 1
P=com.lab126.powerd
C=com.lab126.cmd
log() {
    if [ -f weather.log ] && [ "$(wc -c <weather.log)" -ge 65536 ]; then
        mv -f weather.log weather.old
    fi
    echo "$(date -u '+%Y-%m-%d %H:%M:%S') UTC $*" >>weather.log
}
draw() { eips -f -g "$PWD/$1" >>weather.log 2>&1; }
getprop() { lipc-get-prop "$1" "$2" 2>/dev/null; }
put() { lipc-set-prop -i "$1" "$2" "$3" >>weather.log 2>&1; }
clock() { date +%s; }
state() { getprop "$P" state | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]'; }
hash() { sha256sum "$1" | cut -d ' ' -f 1; }
# Read deployment names as data. Both HTTPS hosts stay fixed.
if [ "$1" != stop ]; then
    bucket=$(tr -d '\r\n' <bucket.txt) || exit 1
    repository=$(tr -d '\r\n' <repository.txt) || exit 1
    printf '%s\n' "$bucket" | grep -Eq '^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$' || exit 1
    printf '%s\n' "$repository" | grep -Eq '^[A-Za-z0-9-]+/[A-Za-z0-9_][A-Za-z0-9._-]*$' || exit 1
    cloud_base="https://storage.googleapis.com/$bucket"
    github_base="https://api.github.com/repos/$repository/contents"
fi
# The original two launcher files and current.txt format remain compatible.
# HMAC-SHA256 using the device's sha256sum. Binary bytes only travel in pipes.
hexbytes() {
    awk 'BEGIN{d="0123456789abcdef"} {for(i=1;i<=length($0);i+=2)
      printf "%c",16*(index(d,substr($0,i,1))-1)+index(d,substr($0,i+1,1))-1}'
}
padkey() {
    printf '%s\n' "$keyhex" | awk -v pad="$1" '
      BEGIN {d="0123456789abcdef"}
      {for(i=1;i<=128;i+=2){
        n=i>length($0)?0:16*(index(d,substr($0,i,1))-1)+index(d,substr($0,i+1,1))-1
        v=0; p=pad
        for(j=1;j<=128;j*=2){if(n%2!=p%2)v+=j;n=int(n/2);p=int(p/2)}
        printf "%c",v
      }}'
}
digest256() { sha256sum | cut -d ' ' -f1; }
mac256() {
    keyhex=$1
    { padkey 92; { padkey 54; printf '%s' "$2"; } | digest256 | hexbytes; } | digest256
}
sign_get() {
    export LC_ALL=C
    if [ -z "$mac_ready" ]; then
        if [ "$(mac256 6b6579 test)" != "02afb56304902c656fcb737cdd03de6205bb6d401da2812efd9b2d36a08af159" ]; then
            log "Signing self-test failed"
            return 1
        fi
        mac_ready=yes
    fi
    stamp=$(date -u +%Y%m%dT%H%M%SZ)
    day=${stamp%T*}
    scope="$day/us-west1/s3/aws4_request"
    empty=e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
    names='host;x-amz-content-sha256;x-amz-date'
    canon=$(printf 'GET\n%s\n\nhost:storage.googleapis.com\nx-amz-content-sha256:%s\nx-amz-date:%s\n\n%s\n%s' "${1#https://storage.googleapis.com}" "$empty" "$stamp" "$names" "$empty" | digest256)
    string=$(printf 'AWS4-HMAC-SHA256\n%s\n%s\n%s' "$stamp" "$scope" "$canon")
    k=$(printf 'AWS4%s' "${auth#*:}" | od -An -v -tx1 | tr -d ' \n')
    k=$(mac256 "$k" "$day")
    k=$(mac256 "$k" us-west1)
    k=$(mac256 "$k" s3)
    k=$(mac256 "$k" aws4_request)
    sig=$(mac256 "$k" "$string")
    unset k
    cfg="header = \"x-amz-date: $stamp\"
header = \"x-amz-content-sha256: $empty\"
header = \"Authorization: AWS4-HMAC-SHA256 Credential=${auth%%:*}/$scope, SignedHeaders=$names, Signature=$sig\""
    unset sig
}
fetch() {
    case "$1" in
      "$cloud_base/"*) signed_fetch "$@" explicit ;;
      *) signed_fetch "$@" github ;;
    esac
}
signed_fetch() {
    http=000
    scheme=$5
    case "$1" in
      "$cloud_base/"*)
        auth=$(tr -d '\r\n' <kindle.txt) || return 1
        case "$auth" in ''|*[!a-zA-Z0-9:/+=_-]*) return 1;; esac
        signing=yes
        sign_get "$1" || return 1
        endpoint="$1" ;;
      "$github_base/"*)
        auth=$(tr -d '\r\n' <github.txt) || return 1
        case "$auth" in ''|*[!a-zA-Z0-9_-]*) return 1;; esac
        cfg="header = \"Authorization: Bearer $auth\""
        signing=''
        endpoint="$1?ref=main" ;;
      *) return 1 ;;
    esac
    dest=$2; max=$3; limit=$4
    if [ "$limit" -gt 1024 ]; then max=35; fi
    set -- -q -sS --proto '=https' --config - --connect-timeout 6 --max-time "$max" --max-filesize "$limit"
    if [ -n "$signing" ]; then
        set -- "$@" --http1.1
    else
        set -- "$@" -H 'Accept: application/vnd.github.raw+json'
    fi
    # Never log raw server responses, signatures or credential identifiers.
    if [ -n "$signing" ]; then
        set -- "$@" -D - 
    fi
    rm -f "$dest"
    report=$({ printf '%s\n' "$cfg" | curl "$@" "$endpoint" -o "$dest" -w '\n%{http_code}\n' 2>/dev/null; printf 'rc %s\n' "$?"; } |
        tr -d '\r' | awk '$1=="rc" {exitcode=$2} tolower($1)=="date:" && $6 ~ /^[0-9:]+$/ {d=$6} /^[0-9][0-9][0-9]$/ {code=$1} END {if(exitcode!=0) code=0; print code+0, exitcode, d}')
    http=${report%% *}
    server=${report#* }
    transfer_rc=${server%% *}
    server=${server#* }
    if [ "$http" = 200 ] && [ -s "$dest" ]; then
        if [ -f test-once ]; then log "Download OK mode=$scheme"; fi
        unset auth cfg
        return 0
    fi
    unset auth cfg

    reason=unknown
    if [ -n "$signing" ] && [ "$http" = 403 ] && [ -s "$dest" ]; then
        for kind in SignatureDoesNotMatch InvalidAccessKeyId AccessDenied RequestTimeTooSkewed InvalidSecurity ExpiredToken AccountProblem; do
            if grep -q "<Code>$kind</Code>" "$dest"; then reason=$kind; break; fi
        done
    fi
    if [ "$http" = 403 ] && [ -s "$dest" ]; then
        if grep -qi 'anonymous caller' "$dest"; then reason=anonymous
        elif grep -qi 'time skew\|request time\|expired' "$dest"; then reason=clock
        elif grep -qi 'storage.objects.get' "$dest"; then reason=permission
        fi
    fi
    rm -f "$dest"
    log "Fetch failed mode=$scheme HTTP=$http curl=$transfer_rc serverUTC=$server reason=$reason"
    return 1
}
battery() {
    percent=$(getprop "$P" battLevel)
    case "$percent" in ''|*[!0-9]*) percent=$(gasgauge-info -c 2>/dev/null | tr -cd '0-9') ;; esac
    case "$percent" in ''|*[!0-9]*) echo NA ;; *)
        if [ "$percent" -le 100 ]; then echo "$percent"; else echo NA; fi ;;
    esac
}
# Manifest contents are data, never shell commands. Reject corrupt or future versions.
parse_manifest() {
    [ -s "$1" ] && [ "$(wc -c <"$1")" -le 80 ] || return 1
    IFS=' ' read -r stamp digest extra <"$1" || return 1
    case "$stamp" in ''|*[!0-9]*|0*) return 1 ;; esac
    case "$digest" in ''|*[!a-f0-9]*) return 1 ;; esac
    [ "${#stamp}" = 10 ] && [ "${#digest}" = 64 ] && [ -z "$extra" ] &&
        [ "$stamp" -le "$started" ] && [ $((stamp % 21600)) = 0 ] &&
        [ "$(cat "$1")" = "$stamp $digest" ]
}
valid_png() {
    [ -s "$1" ] && [ "$(wc -c <"$1")" -le 2097152 ] &&
        [ "$(od -An -tx1 -N26 "$1" | tr -d '[:space:]')" = 89504e470d0a1a0a0000000d4948445200000430000005a80800 ] &&
        [ "$(hash "$1")" = "$2" ]
}
read_cache() {
    saved=0
    previous=
    cache_ok=0
    if parse_manifest current.txt; then
        saved=$stamp
        previous=$digest
        if valid_png current.png "$previous"; then cache_ok=1; fi
    fi
}
probe() {
    result=network_error
    stamp=0
    digest=
    if ! fetch "$1/version.txt" manifest.tmp 9 1024; then return 1; fi
    if ! parse_manifest manifest.tmp; then
        stamp=0; digest=; result=invalid; return 1
    fi
    if [ "$stamp" -lt "$saved" ]; then result=older; return 1; fi
    if [ "$stamp" -lt "$target" ]; then result=late; else result=ready; fi
}
# A same-cycle switch to Google is allowed once if the GitHub rendering differs.
# Never replace a healthy same-cycle Google image with the GitHub rendering.
apply_candidate() {
    origin=$1
    base=$2
    candidate=$3
    wanted=$4
    if [ "$candidate" -lt "$saved" ] || [ "$candidate" -eq 0 ]; then result=older; return 1; fi
    if [ "$candidate" = "$saved" ] && [ "$cache_ok" = 1 ]; then
        if [ "$wanted" = "$previous" ] || [ "$origin" = github ]; then
            result=unchanged
            outcome=unchanged
            return 0
        fi
    fi
    if ! fetch "$base/kindle_yvr_weather.png" pending.png 18 2097152; then
        result=image_error; return 1
    fi
    if ! valid_png pending.png "$wanted"; then result=bad_png; return 1; fi
    case "$(state)" in screensaver|readytosuspend|suspended) ;; *)
        result=unlocked; return 2 ;;
    esac
    printf '%s %s\n' "$candidate" "$wanted" > manifest.tmp || { result=storage_error; return 2; }
    draw pending.png || { result=display_error; return 2; }
    painted=1
    shown=$(clock)
    source_name=$origin
    outcome=displayed
    mv -f pending.png current.png && mv -f manifest.tmp current.txt || { result=storage_error; return 2; }
    saved=$candidate
    previous=$wanted
    cache_ok=1
    result=displayed
    log "Displayed $saved from $origin"
}
sync_image() {
    g=0; h=0; gd=; hd=
    if probe "$cloud_base"; then g=$stamp; gd=$digest; fi
    cloud_seen=$stamp
    cloud_result=$result
    # Skip GitHub completely when the primary supplies the due version.
    if [ "$g" -ge "$target" ] && [ "$g" -gt 0 ]; then
        apply_candidate cloud "$cloud_base" "$g" "$gd"
        rc=$?; cloud_result=$result
        [ "$rc" = 1 ] || return "$rc"
        g=0
    fi
    if probe "$github_base"; then h=$stamp; hd=$digest; fi
    github_seen=$stamp
    github_result=$result
    if [ "$h" -gt "$g" ]; then
        apply_candidate github "$github_base" "$h" "$hd"
        rc=$?; github_result=$result
        [ "$rc" = 1 ] || return "$rc"
        h=0
    fi
    if [ "$g" -gt 0 ]; then
        apply_candidate cloud "$cloud_base" "$g" "$gd"
        rc=$?; cloud_result=$result
        [ "$rc" = 1 ] || return "$rc"
    fi
    if [ "$h" -gt 0 ]; then
        apply_candidate github "$github_base" "$h" "$hd"
        rc=$?; github_result=$result
        return "$rc"
    fi
    return 1
}
# First check at +03:15 UTC cycle age. Back off 15, 30, then 60 minutes.
# Always honor the next absolute cycle even after a failed or delayed check.
schedule() {
    finished=$1
    next=$((target+21600+11700))
    if [ "$cache_ok" = 1 ] && [ "$saved" -ge "$target" ]; then
        misses=0
        due=$((saved+21600+11700))
    else
        misses=$((misses+1))
        case "$misses" in 1) delay=900 ;; 2) delay=1800 ;; *) delay=3600 ;; esac
        due=$((finished+delay))
        if [ "$due" -gt "$next" ]; then due=$next; fi
    fi
    if [ "$due" -le "$finished" ]; then due=$((finished+60)); fi
}
record_check() {
    if [ -f checks.csv ] && [ "$(wc -c <checks.csv)" -ge 65536 ]; then
        mv -f checks.csv checks.old.csv
    fi
    if [ ! -s checks.csv ]; then
        echo "start_epoch,trigger,gap_s,battery_start_pct,battery_end_pct,charging,duration_s,target_epoch,cloud,github,result,drawn_from,draw_epoch,cached_epoch,cloud_epoch,github_epoch,next_epoch" >checks.csv
    fi
    echo "$started,$trigger,$gap,$before,$after,$charging,$((finished-started)),$target,$cloud_result,$github_result,$outcome,$source_name,$shown,$saved,$cloud_seen,$github_seen,$due" >>checks.csv
    log "Check $trigger battery=$before/$after cloud=$cloud_result github=$github_result result=$outcome cache=$saved next=$due"
}
restore() {
    if [ -f wifi.saved ]; then
        value=$(cat wifi.saved)
        case "$value" in 0|1) put "$C" wirelessEnable "$value" && rm -f wifi.saved && log "Restored wirelessEnable=$value" ;; esac
    fi
    if [ -f light.saved ]; then
        value=$(cat light.saved)
        case "$value" in ''|*[!0-9]*) ;; *) put "$P" flIntensity "$value" && rm -f light.saved ;; esac
    fi
}
listen() {
    evfile="/tmp/yvr-power-$$.events"
    umask 077
    : >"$evfile" || return 1
    if command -v lipc-wait-event >/dev/null 2>&1; then
        lipc-wait-event -m "$P" readyToSuspend,wakeupFromSuspend,outOfScreenSaver >>"$evfile" 2>>weather.log &
        watcher=$!
    else
        log "Power event listener unavailable. Using state polling."
    fi
}
read_events() {
    [ -n "$watcher" ] || return 0
    if ! kill -0 "$watcher" 2>/dev/null; then
        log "Power event listener exited. Using state polling."
        wait "$watcher" 2>/dev/null
        watcher=
    fi
    [ -s "$evfile" ] || return 0
    total=$(wc -l <"$evfile")
    [ "$total" -gt "$seen" ] || return 0
    batch=$(sed -n "$((seen+1)),${total}p" "$evfile")
    seen=$total
    # Keep the temporary event file small during long runs.
    if [ "$seen" -ge 256 ] && [ "$total" = "$(wc -l <"$evfile")" ]; then
        : >"$evfile"
        seen=0
    fi
    log "Power event(s): $batch"
    case "$batch" in *readyToSuspend*) armed=0 ;; esac
    case "$batch" in *wakeupFromSuspend*) log "Resume event seen at epoch $now" ;; esac
}
cleanup() {
    if [ -n "$watcher" ]; then
        kill "$watcher" 2>/dev/null
        wait "$watcher" 2>/dev/null
    fi
    [ -z "$evfile" ] || rm -f "$evfile"
    rm -f pending.png manifest.tmp
    restore
    rm -f running
    log "Stopped"
}
save_wifi() {
    wifi=$(getprop "$C" wirelessEnable)
    case "$wifi" in
        0|1) echo "$wifi" >wifi.saved || return 1 ;;
        *) log "Cannot read wirelessEnable"; return 1 ;;
    esac
}
check_online() {
    started=$(clock)
    target=$(((started-11700)/21600*21600))
    if [ "$last_target" != "$target" ]; then last_target=$target; misses=0; fi
    trigger=$1
    before=$(battery)
    charging=$(getprop "$P" isCharging)
    case "$charging" in 0|1) ;; *) charging=NA ;; esac
    cloud_seen=; github_seen=
    cloud_result=skipped; github_result=skipped; source_name=none; shown=
    outcome=offline
    read_cache
    if put "$C" wirelessEnable 1; then
        count=0
        while [ "$(getprop com.lab126.wifid cmState)" != CONNECTED ] && [ "$count" -lt 15 ]; do
            sleep 2
            count=$((count+1))
        done
        if [ "$(getprop com.lab126.wifid cmState)" = CONNECTED ]; then
            if [ "$trigger" = startup ] && [ -f test-once ]; then
                for base in "$cloud_base" "$github_base"; do
                    label=cloud
                    [ "$base" = "$github_base" ] && label=github
                    if fetch "$base/version.txt" manifest.tmp 12 1024 &&
                       parse_manifest manifest.tmp &&
                       fetch "$base/kindle_yvr_weather.png" pending.png 20 2097152 &&
                       valid_png pending.png "$digest"; then
                        log "Private test $label OK"
                    else
                        log "Private test $label failed"
                    fi
                done
                rm -f test-once
            fi
            outcome=kept_cache
            sync_image || log "No usable replacement. Retaining previous chart."
        fi
    fi
    rm -f pending.png manifest.tmp
    put "$C" wirelessEnable 0 || { log "Could not switch off Wi-Fi. Stopping."; return 1; }
    after=$(battery)
    schedule "$(clock)"
    record_check
    gap=0
    return 0
}
run() {
    seen=0
    watcher=
    evfile=
    last_arm=0
    attempts=0
    due=""
    trap 'exit 0' INT TERM HUP
    trap cleanup EXIT
    echo "$$" >running || return 1
    sleep 3
    painted=0
    last_target=
    misses=0
    gap=0
    log "RTC v2.3.3. Press power briefly to lock within 120 seconds."
    listen || return 1
    deadline=$(( $(clock)+120 ))
    while [ "$(state)" = active ]; do
        [ "$(clock)" -lt "$deadline" ] || { log "Lock timeout"; return 1; }
        sleep 2
    done
    case "$(state)" in screensaver|readytosuspend) ;; *) log "Unsupported powerd state"; return 1 ;; esac
    sleep 3
    save_wifi || return 1
    level=$(getprop "$P" flIntensity)
    case "$level" in ''|*[!0-9]*) log "Set frontlight to zero manually" ;;
        *) echo "$level" >light.saved && put "$P" flIntensity 0 || return 1 ;; esac
    log "Private client: $(curl -V | head -1)"
    check_online startup || return 1
    if [ "$painted" = 0 ] && [ "$cache_ok" = 1 ]; then
        case "$(state)" in screensaver|readytosuspend|suspended) draw current.png || return 1 ;; *) return ;; esac
    fi
    armed=0
    last=$(clock)
    gap=0
    resumed_at=0
    prev_phase=
    empty_count=0
    while [ -f running ]; do
        now=$(clock)
        if [ $((now-last)) -gt 20 ]; then
            gap=$((now-last))
            resumed_at=$now
            if [ -n "$due" ]; then log "Resume offset from target: $((now-due)) seconds"; fi
            log "Observed clock gap: $gap seconds"
            armed=0
        fi
        last=$now
        read_events
        phase=$(state)
        # A powerd query may briefly fail while the system resumes.
        if [ -z "$phase" ]; then
            empty_count=$((empty_count+1))
            if [ "$empty_count" -le 5 ]; then sleep 2; continue; fi
            log "No response from powerd after five retries"
            return 1
        fi
        empty_count=0
        if [ "$phase" != "$prev_phase" ]; then
            log "Power state: $phase"
            prev_phase=$phase
            case "$phase" in
                readytosuspend) attempts=0; armed=0 ;;
            esac
        fi
        case "$phase" in
            active) log "Active state. Leaving RTC mode without drawing."; return ;;
            screensaver) armed=0 ;;
            readytosuspend) ;;
            suspended)
                # Some devices still report suspended after the worker resumes.
                # Only accept it after a recent clock gap near the target.
                if [ "$resumed_at" -eq 0 ] || [ -z "$due" ] ||
                   [ "$resumed_at" -lt $((due-45)) ] || [ "$now" -lt "$due" ]; then
                    sleep 2
                    continue
                fi ;;
            suspend|suspending|resuming|wakeupfromsuspend)
                # Keep the pending deadline. Do not draw or enable Wi-Fi mid-transition.
                sleep 4
                continue ;;

            *) log "Unknown powerd state: $phase"; return 1 ;;
        esac
        if [ "$now" -ge "$due" ]; then
            if [ "$phase" = suspended ]; then
                sleep 3
                phase=$(state)
                case "$phase" in
                    active) log "Unlocked after resume"; return ;;
                    screensaver|readytosuspend|suspended) ;;
                    *) continue ;;
                esac
            fi
            if [ "$phase" = readytosuspend ]; then put "$P" abortSuspend 1 || return 1; fi
            check_online timer || return 1
            last=$(clock)
            armed=0
            continue
        fi
        if [ "$phase" = readytosuspend ]; then
            # Some firmware sends several ready notifications in a single cycle.
            # Re-submit a decreasing delay without moving the original deadline.
            if [ "$armed" = 0 ] || { [ "$attempts" -lt 9 ] && [ $((now-last_arm)) -ge 6 ]; }; then
                last_arm=$(clock)
                waitfor=$((due-last_arm))
                if [ "$waitfor" -lt 60 ] && [ "$armed" = 1 ]; then sleep 2; continue; fi
                [ "$waitfor" -ge 60 ] || waitfor=60
                attempts=$((attempts+1))
                if put "$P" rtcWakeup "$waitfor"; then
                    log "RTC request #$attempts returned OK, delay=${waitfor}s target=$due"
                    armed=1
                else
                    log "RTC request #$attempts rejected"
                    if [ "$armed" = 0 ] && [ "$attempts" -ge 4 ]; then return 1; fi
                fi
            fi
            sleep 2
        else
            sleep 4
        fi
    done
}
case "$1" in
    stop)
        pid=$(cat running 2>/dev/null)
        case "$pid" in ''|*[!0-9]*) ;; *)
            if grep -q 'weather.sh' "/proc/$pid/cmdline" 2>/dev/null; then
                kill "$pid"; exit
            fi ;;
        esac
        cleanup ;;
    start)
        if ! (set -C; : >running) 2>/dev/null; then log "Already running. Use Stop first."; exit 1; fi
        nohup sh "$PWD/weather.sh" worker "$1" </dev/null >/dev/null 2>&1 &
        ;;
    worker) [ -f running ] && run "$2" ;;
esac
