#!/bin/sh
set -eu
tests_dir=$(dirname "$0")
python3 -B "$tests_dir/smoke_test.py" "$@"
python3 -B "$tests_dir/test_system_visibility.py" "$@"
python3 -B "$tests_dir/test_project_rules.py" "$@"
exec python3 -B "$tests_dir/test_daily_reports.py" "$@"
