#!/bin/sh
# Run the S0-06 kill matrix inside the owned WSL distro (real SIGKILL / kill -9):
#   wsl -d hexgenie -u hexgenie -- sh /mnt/d/<candidate>/scaffold/durable/run_matrix_wsl.sh [out.json]
# From PowerShell (Git Bash rewrites /mnt paths). Environment:
#   HIVE_LINUX_VENV  hash-verified venv built by linux_wheel_install.py (default /home/hexgenie/s0-06/venv-r2)
# Every run gets its own NEW mktemp work directory on the distro's ext4 filesystem (never /mnt/d, never reused,
# never deleted here), so earlier matrix state and evidence stay intact and verifiers can use distinct clean dirs.
# By default the create-only report stays with its unique ext4 state directory.
set -eu
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
# the owner repo is read-only through the Windows mount; the bridge pins its sha256 and import closure
export HIVE_EXECUTOR_SRC=${HIVE_EXECUTOR_SRC:-/mnt/d/Repos/hive-ai/scripts/project_run.py}
V=${HIVE_LINUX_VENV:-/home/hexgenie/s0-06/venv-r2}/bin/python
mkdir -p /home/hexgenie/s0-06
W=$(mktemp -d /home/hexgenie/s0-06/work-XXXXXXXX)
OUT=${1:-"$W/matrix-linux-wsl.json"}
echo "work dir: $W"
echo "output: $OUT"
"$V" -I -B -c "import dbos, sqlalchemy, yaml, psycopg; print('imports ok')"
exec "$V" -I -B "$HERE/crash_matrix.py" --python "$V" --workdir "$W" --out "$OUT"
