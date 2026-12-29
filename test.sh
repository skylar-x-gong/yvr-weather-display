#!/bin/sh
set -eu
cd "$(dirname "$0")"
sh -n kindle/weather.sh
unset YVR_GH_TOKEN YVR_GCS_READER CONTINUE_AFTER_TRIAL GITHUB_OUTPUT
export DISPLAY_BUCKET=example-display BUCKET=example-archive
export TEST_SHELL=sh
python3 -B -m unittest discover -s tests
(cd cloud/service && python3 -B -m unittest discover -s ../tests)
