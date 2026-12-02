#!/usr/bin/env bash
# Checks the firmware on a PC, without a robot or the ESP32 toolchain:
#  1. unit tests of the motion system and JSON reader (motion.h, sesame-json.h)
#  2. type-checks the whole sketch against stand-in Arduino headers (host-stubs/)
#     under the C++ standards used by ESP32 Arduino core 2.x and 3.x.
# Usage: firmware/tests/run-host-tests.sh
set -euo pipefail
cd "$(dirname "$0")/.."
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT

echo "== Motion and JSON unit tests"
g++ -std=gnu++11 -Wall -Wextra -Werror -o "$out/test_motion" tests/test_motion.cpp
"$out/test_motion"

for std in gnu++11 gnu++17 gnu++2b; do
  echo "== Type-check sketch ($std)"
  g++ -std="$std" -fsyntax-only -Wall -Wextra -Wno-unused-parameter -Werror \
      -Itests/host-stubs -I. -include Arduino.h -x c++ sesame-firmware-main.ino
done
echo "All firmware checks passed."
