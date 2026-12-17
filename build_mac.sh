#!/bin/bash
# Builds the Mac app, on a Mac with Apple Silicon:
#   bash build_mac.sh
# Needs uv and the command line tools of Xcode.
# The result is dist/Kurakani-<version>-mac.dmg.

set -euo pipefail
cd "$(dirname "$0")"

step() { printf '\n=== %s\n' "$1"; }

python=.venv-build/bin/python
app=dist/Kurakani.app
export PYTHONDONTWRITEBYTECODE=1
# Picks libraries that also run on macOS 13, not just on the macOS of this computer.
export MACOSX_DEPLOYMENT_TARGET=13.0

step "Prepare the build environment"
uv venv --quiet --clear --python 3.11 .venv-build
uv pip install --quiet --no-deps --python "$python" \
    --python-platform aarch64-apple-darwin -r requirements-build-mac.txt
version=$("$python" -c "import kurakani; print(kurakani.__version__)")
echo "Version $version"

step "Run the tests"
# The stubs are in place of PyAV, as in the app.
PYTHONPATH=installer/stubs "$python" -W ignore::ResourceWarning \
    -m unittest discover tests

rm -rf build dist
step "Draw the icon"
"$python" installer/make_icon.py build/kurakani.icns
step "Collect the licences"
"$python" installer/make_licenses.py build/THIRD_PARTY_LICENSES.txt

step "Build the app"
"$python" -m PyInstaller installer/kurakani_mac.spec --noconfirm --log-level WARN \
    --distpath dist --workpath build/pyinstaller

step "Sign the app"
# Ad hoc, because there is no Apple Developer account. First what is inside, then the app.
find "$app/Contents" -type f \( -name "*.so" -o -name "*.dylib" -o -name "*.dyld" \) \
    -print0 | xargs -0 codesign --force --sign - 2>/dev/null
codesign --force --deep --sign - "$app"

step "Run the self-test in the built app"
status=0
"$app/Contents/MacOS/Kurakani" --self-test "$PWD/build/self-test.txt" \
    --data-dir "$PWD/build/self-test-data" || status=$?
cat build/self-test.txt
[ "$status" -eq 0 ]

step "Verify the signature and the libraries"
codesign --verify --deep --strict --verbose=1 "$app"
codesign --display --verbose=2 "$app"
"$python" installer/check_mac_app.py "$app"

step "Build the disk image"
dmg="dist/Kurakani-$version-mac.dmg"
mkdir build/dmg
ditto "$app" build/dmg/Kurakani.app
ln -s /Applications build/dmg/Applications
# Creating it sometimes fails with "Resource busy".
for attempt in 1 2 3; do
    hdiutil create -quiet -volname Kurakani -srcfolder build/dmg -fs HFS+ \
        -format UDZO -ov "$dmg" && break
    [ "$attempt" -lt 3 ] && sleep 5
done
hdiutil verify -quiet "$dmg"
(cd dist && shasum -a 256 "$(basename "$dmg")" | tee "$(basename "$dmg").sha256")
ls -lh "$dmg"
