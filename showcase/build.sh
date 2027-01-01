#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
python=${PYTHON:-python3.13}
export PYTHONPATH="$PWD/.tmp/packages${PYTHONPATH:+:$PYTHONPATH}" PYTHONDONTWRITEBYTECODE=1
if [ -z "${RAYLIB_DIR:-}" ] && [ -f showcase/rust/raylib-5.5/libraylib.a ]; then
  export RAYLIB_DIR="$PWD/showcase/rust/raylib-5.5"
fi
"$python" -m ob export showcase/EmberBay showcase/EmberBay.sb3
for lang in python cpp js rust java; do
    "$python" oneblock-cc showcase/EmberBay.sb3 -t "$lang" -o "showcase/$lang"
done
make -C showcase/cpp gui
