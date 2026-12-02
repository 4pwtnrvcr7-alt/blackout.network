#!/usr/bin/env bash
# BLACKOUT.NETWORK Comms firmware 1.0.0: build all targets and write merged single-file images (flash at 0x0)
# into app/comms_static/firmware/ (as .bin.b64 text masters) plus manifest.json. Build tools live in /tmp.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"
export PLATFORMIO_CORE_DIR="${PLATFORMIO_CORE_DIR:-/tmp/pio-home}"
VENV="${BN_FW_VENV:-/tmp/pioenv}"
[ -x "$VENV/bin/pio" ] || { python3 -m venv "$VENV"; "$VENV/bin/pip" install -q platformio esptool pyserial; }
WORK="${BN_FW_WORK:-/tmp/bn-comms-fw}"; mkdir -p "$WORK/src" "$WORK/out"
cp "$HERE/platformio.ini" "$WORK/"; cp "$HERE/src/main.cpp" "$WORK/src/"
cd "$WORK" && "$VENV/bin/pio" run
B0="$(find "$PLATFORMIO_CORE_DIR/packages" -name boot_app0.bin | head -1)"
for e in xiao_esp32s3:esp32s3:0x0 heltec_v3:esp32s3:0x0 esp32_generic:esp32:0x1000; do
  IFS=: read -r env chip bl <<<"$e"; d=".pio/build/$env"
  "$VENV/bin/esptool" --chip "$chip" merge-bin -o "out/bn-comms-1.0.0-$env.bin" --flash-mode dio --flash-freq 80m --flash-size 4MB \
    "$bl" "$d/bootloader.bin" 0x8000 "$d/partitions.bin" 0xe000 "$B0" 0x10000 "$d/firmware.bin"
done
python3 "$HERE/manifest.py" "$WORK/out" "$REPO/app/comms_static/firmware"
