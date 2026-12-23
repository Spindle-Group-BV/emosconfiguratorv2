#!/bin/bash
set -eu
root=$(realpath -e "${1:?Supply an offline root directory}")
[[ "$root" != / && -d "$root" ]] || exit 2
cd "$(dirname "$0")/../.."
bash firmware/r6c/stage-discovery.sh "$root"
install -Dm644 app/r6c_stream.py "$root/opt/emos/app/r6c_stream.py"
install -Dm755 firmware/r6c/preflight.sh "$root/opt/emos/preflight.sh"
units="$root/etc/systemd/system"
install -m644 firmware/r6c/emos-stream@.service "$units/"
echo 'u emos-stream - "EMOS streaming" /nonexistent' > "$root/usr/lib/sysusers.d/emos-stream.conf"
install -d "$root/etc/emos" "$units/multi-user.target.wants"
if [[ ! -e "$root/etc/emos/streams.json" ]]; then
    install -m644 firmware/r6c/streams.json "$root/etc/emos/streams.json"
fi
for i in 1 2 3 4; do
    ln -sfn ../emos-stream@.service "$units/multi-user.target.wants/emos-stream@$i.service"
done
