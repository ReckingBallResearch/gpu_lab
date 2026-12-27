#!/bin/bash
# Installs what build.py made, opens it, uses it and closes it. For a computer that is thrown away afterwards, as GitHub's
# are: it uses the real Applications folder, and the real place GPU Lab keeps its data.
set -euo pipefail
mkdir -p looks
app="/Applications/GPU Lab.app"
check() { if "${@:2}"; then echo "ok: $1"; else echo "No: $1"; screencapture -x looks/failed.png || true; exit 1; fi; }
sealed() { codesign --verify --deep --strict --verbose=4 "$app" 2> looks/seal.txt || { grep -v "^--" looks/seal.txt | head -20; }; check "$1" codesign --verify --deep --strict "$app"; }

open dist/GPU-Lab-Mac-*.dmg
for i in $(seq 30); do [ -d "/Volumes/GPU Lab/GPU Lab.app" ] && break; sleep 1; done
sleep 4
screencapture -x looks/image.png || true
check "the disk image has the app and the way to Applications" test -d "/Volumes/GPU Lab/GPU Lab.app" -a -L "/Volumes/GPU Lab/Applications"
cp -R "/Volumes/GPU Lab/GPU Lab.app" /Applications/
hdiutil detach -quiet "/Volumes/GPU Lab" || true
sealed "its seal is whole"
echo "What a Mac says of it, which is no until it's signed with a Developer ID:"
spctl --assess --type execute -vv "$app" || true

SECONDS=0
open "$app"
check "the lab answers" curl --silent --fail --retry 60 --retry-delay 1 --retry-connrefused --output /dev/null http://127.0.0.1:8710/api/state
echo "after $SECONDS s"
tools=$(curl --silent -X POST -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:8710/api/mcp/practice/look)
check "its practice shop starts" grep -q find_products <<< "$tools"
sleep 5
screencapture -x looks/open.png || true
pid=$(pgrep -f "$app/Contents/MacOS/GPU Lab")
echo "To the Mac it's: $(lsappinfo info -only name,bundleid "$pid" | tr '\n' ' ')"
check "it runs for this Mac's own chip" test "$(lipo -archs "$app/Contents/MacOS/GPU Lab")" = "$(uname -m)"
sealed "using it left its seal whole"
osascript -e 'tell application "GPU Lab" to quit' || kill "$pid"
for i in $(seq 30); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
check "it closes" test -z "$(pgrep -f "$app/Contents/MacOS/GPU Lab" || true)"
