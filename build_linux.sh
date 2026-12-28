#!/bin/bash
# Builds the Debian package, on any Linux with Docker:
#   bash build_linux.sh
# The result is dist/kurakani_<version>_amd64.deb. It runs on Ubuntu 22.04, Debian 12 and
# later. All the work is done in a container, see installer/linux/Dockerfile.

set -euo pipefail
cd "$(dirname "$0")"

if [ "${1:-}" != "--in-container" ]; then
    docker build --tag kurakani-build --file installer/linux/Dockerfile .
    mkdir -p build dist
    # The source is read-only there. Only these two folders are written, by the user who
    # runs this. dbus-daemon needs to know that user.
    exec docker run --rm --init --user "$(id -u):$(id -g)" --env HOME=/tmp/home \
        --volume /etc/passwd:/etc/passwd:ro \
        --volume "$PWD:/source:ro" --volume "$PWD/build:/source/build" \
        --volume "$PWD/dist:/source/dist" --workdir /source \
        kurakani-build bash build_linux.sh --in-container
fi

step() { printf '\n=== %s\n' "$1"; }

python=/opt/build/bin/python
work=build/linux
app=$work/dist/kurakani
export PYTHONDONTWRITEBYTECODE=1 PYINSTALLER_CONFIG_DIR=/tmp/pyinstaller
mkdir -p "$HOME"
version=$("$python" -c "import kurakani; print(kurakani.__version__)")
echo "Version $version"

step "Run the tests"
# The stubs are in place of PyAV, as in the app.
# Each file in a process of its own, a few at a time.
export PYTHONPATH=installer/stubs
find tests -name 'test_*.py' -printf '%f\n' | sort | xargs -P 4 -I {} \
    xvfb-run --auto-servernum bash -c '
        output=$("$0" -W ignore::ResourceWarning -m unittest discover tests -p "$1" 2>&1) &&
            echo "$1: $(tail -n 1 <<< "$output")" || { echo "$1 FAILED: $output"; exit 1; }
    ' "$python" {}
unset PYTHONPATH

rm -rf "$work"
step "Build the app"
"$python" -m PyInstaller installer/kurakani_linux.spec --noconfirm --log-level WARN \
    --distpath "$work/dist" --workpath "$work/pyinstaller"
step "Collect the licences"
"$python" installer/make_licenses.py "$app/THIRD_PARTY_LICENSES.txt" "$app"

step "Check which systems it runs on"
needs=$(find "$app" -type f \( -name '*.so*' -o -name kurakani \) -exec objdump -T {} + \
    2>/dev/null | grep -o 'GLIBC_2\.[0-9]*' | sort -uV | tail -1)
echo "Needs $needs"
[ "$(printf '%s\nGLIBC_2.35\n' "$needs" | sort -V | tail -1)" = GLIBC_2.35 ]

step "Run the self-test in the built app"
status=0
installer/linux/with_desktop.sh "$app/kurakani" --self-test "$PWD/$work/self-test.txt" \
    --data-dir "$PWD/$work/self-test-data" || status=$?
cat "$work/self-test.txt"
[ "$status" -eq 0 ]

step "Build the package"
root=$work/package
mkdir -p "$root"/{DEBIAN,usr/bin,usr/lib,usr/share/{applications,doc/kurakani}} \
    "$root/usr/share/icons/hicolor/256x256/apps"
cp -r "$app" "$root/usr/lib/kurakani"
ln -s ../lib/kurakani/kurakani "$root/usr/bin/kurakani"
cp installer/linux/kurakani.desktop "$root/usr/share/applications/"
"$python" installer/make_icon.py "$root/usr/share/icons/hicolor/256x256/apps/kurakani.png"
cat > "$root/usr/share/doc/kurakani/copyright" <<'END'
Kurakani is by diwashleo and contributors: https://github.com/diwashleo/kurakani
The project has not published a licence for its own code.

The licences of all other software in this package are in
/usr/lib/kurakani/THIRD_PARTY_LICENSES.txt
END
size=$(du -sk "$root/usr" | cut -f1)
# In Debian versions, "~" sorts a beta before the final version.
sed -e "s/@VERSION@/${version/-/\~}/" -e "s/@SIZE@/$size/" installer/linux/control \
    > "$root/DEBIAN/control"
chmod -R u=rwX,go=rX "$root"
deb=kurakani_${version}_amd64.deb
dpkg-deb --root-owner-group -Zxz --build "$root" "dist/$deb"
(cd dist && sha256sum "$deb" | tee "$deb.sha256")
ls -lh "dist/$deb"
