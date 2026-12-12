#!/bin/sh
set -eu
tests_dir=$(dirname "$0")
python3 -B "$tests_dir/smoke_test.py" "$@"
exec python3 -B "$tests_dir/test_daily_reports.py" "$@"
