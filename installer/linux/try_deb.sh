#!/bin/bash
# Installs the package on a new system, tries the app there, and removes it again:
#   bash installer/linux/try_deb.sh debian:12
# Without a system, it tries all of these, one after the other.

set -euo pipefail
cd "$(dirname "$0")/../.."

if [ "${1:-}" != "--in-container" ]; then
    [ "$#" -gt 0 ] || set -- ubuntu:22.04 debian:12 ubuntu:24.04 debian:13
    for system in "$@"; do
        printf '\n=== %s\n' "$system"
        docker run --rm --init --volume "$PWD/dist:/dist:ro" \
            --volume "$PWD/installer/linux:/try:ro" \
            "$system" bash /try/try_deb.sh --in-container
    done
    exit
fi

export DEBIAN_FRONTEND=noninteractive
quietly() { "$@" > /tmp/output 2>&1 || { cat /tmp/output; return 1; }; }

quietly apt-get update
# What a desktop has in any case. What Kurakani needs must come with its package.
quietly apt-get install -y --no-install-recommends \
    dbus fonts-dejavu-core gnome-keyring xauth xvfb
quietly apt-get install -y --no-install-recommends /dist/kurakani_*_amd64.deb
echo "Installed: $(kurakani --version), $(du -sh /usr/lib/kurakani | cut -f1)"

useradd --create-home tester
cat > /tmp/try.sh <<'END'
set -euo pipefail
cd ~
kurakani --self-test result.txt || { cat result.txt; exit 1; }
tail -n 1 result.txt
grep -E '^(version|windows|key storage)' result.txt

# Start it like the app menu does, without a terminal.
$(sed -n 's/^Exec=//p' /usr/share/applications/kurakani.desktop | head -n 1) \
    --data-dir data > printed.txt 2>&1 &
for _ in $(seq 50); do grep -qs "Config:" data/Logs/kurakani.log && break; sleep 0.2; done
sleep 2
kurakani --data-dir data | grep "already running"
sleep 2
[ "$(pgrep -cf 'kurakani --run settings_process')" = 1 ]
echo "Settings opened"
kurakani --data-dir data --quit
wait $!
! pgrep -f 'usr/lib/kurakani' > /dev/null
[ ! -s printed.txt ]
echo "Quit, and nothing was printed"
# A container has no microphone. Nothing else may go wrong.
errors=$(grep ' ERROR ' data/Logs/kurakani.log | grep -v 'No microphone$' || true)
[ -z "$errors" ] || { cat data/Logs/kurakani.log; exit 1; }
END
su tester -c "/try/with_desktop.sh bash /tmp/try.sh"

quietly apt-get purge -y kurakani
! find /usr /etc -iname '*kurakani*' | grep .
echo "Removed completely"
