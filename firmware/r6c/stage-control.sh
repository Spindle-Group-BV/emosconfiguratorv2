#!/bin/bash
set -eu
root=$(realpath -e "${1:?Supply an offline root directory}")
[[ "$root" != / && -d "$root" ]] || exit 2
cd "$(dirname "$0")/../.."
bash firmware/r6c/stage-streams.sh "$root"
units="$root/etc/systemd/system"
install -Dm644 app/r6c_control.py "$root/opt/emos/app/r6c_control.py"
install -Dm644 app/templates/r6c.html "$root/opt/emos/app/templates/r6c.html"
install -Dm644 firmware/r6c/firstboot.py "$root/opt/emos/firstboot.py"
echo 'u emos-control - "EMOS control" /nonexistent' > "$root/usr/lib/sysusers.d/emos-control.conf"
install -Dm644 firmware/r6c/admin.py "$root/opt/emos/admin.py"
for unit in emos-admin.service emos-firstboot.service emos-control.service emos-discovery.path; do
    install -m644 "firmware/r6c/$unit" "$units/"
    ln -sfn "../$unit" "$units/multi-user.target.wants/$unit"
done
if [[ ! -e "$units/mediamtx.service" && ! -L "$units/mediamtx.service" ]]; then
    install -m644 firmware/r6c/mediamtx.service "$units/"
    ln -sfn ../mediamtx.service "$units/multi-user.target.wants/mediamtx.service"
fi
if [[ ! -e "$root/etc/emos/mediamtx.yml" ]]; then
    install -m644 firmware/r6c/mediamtx.yml "$root/etc/emos/"
fi
