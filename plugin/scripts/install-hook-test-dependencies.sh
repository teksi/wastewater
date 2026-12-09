#!/bin/sh
set -eu

apt-get update

apt-get install -y \
  --no-install-recommends \
  git \
  python3-venv

rm -rf /var/lib/apt/lists/*

if [ ! -d /tmp/teksi-hooks-venv ]; then
  python3 -m venv \
    --system-site-packages \
    /tmp/teksi-hooks-venv
fi

. /tmp/teksi-hooks-venv/bin/activate

python -m pip install --upgrade pip
python -m pip install -e "/usr/src[dev]"
