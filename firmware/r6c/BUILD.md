# R6C installer development

This branch targets a FriendlyElec Ubuntu 24.04 minimal ARM64 base. It is
pre-production. No R6C has booted this installer yet. Build on a dedicated
Linux host with loop device support, ample disk space and the prerequisites in
[the R6C packaging guide](https://wiki.friendlyelec.com/wiki/index.php/NanoPi_R6C).
Never pass a running system, an SD device or a mounted production root.

## Inputs

1. Use a clean [sd-fuse_rk3588 checkout](https://github.com/friendlyarm/sd-fuse_rk3588/tree/kernel-6.1.y).
   Extract matching ubuntu-noble-minimal-arm64-images.tgz and emmc-eflasher-images.tgz
   there. Both OS directories must have parameter.txt. Record the vendor commit and
   checksums for repeat builds. Use a trusted disposable builder since vendor scripts
   run as root. No vendor images are shipped in this repository.
2. Prepare a clean, unpacked matching Ubuntu root filesystem with numeric owners,
   capabilities and symlinks preserved. It must include the board kernel modules,
   MPP drivers, GStreamer vendor plugin and the following Ubuntu packages.
   Install these inside the target filesystem during base preparation.

       apt-get install python3 python3-fastapi python3-uvicorn openssh-server ffmpeg \
         gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good \
         gstreamer1.0-plugins-bad gstreamer1.0-rtsp

   Supply a verified native ARM64 MediaMTX v1 binary at /usr/local/bin/mediamtx.
   The builder supplies its service and [configuration](mediamtx.yml).
   Confirm compatibility against the specific version before production.
   Remove default logins, cloud-init instance state, private keys, old leases,
   customer data and persistent network identities. Provide a trusted operator
   public key and SSH access or a serial console. Preserve management DHCP.
   The builder resets machine-id, random seed and SSH host keys on its private
   copy. It does not audit the base for other credentials.
3. Check all inputs manually. The automated checks cover selected prerequisites
   and cannot verify MPP drivers, device permissions or board compatibility.

## Build

Run from the repository root. The third path must be new for each actual build.

    bash firmware/r6c/build-emmc.sh /srv/sd-fuse /srv/noble-root /srv/build01 check
    sudo bash firmware/r6c/build-emmc.sh /srv/sd-fuse /srv/noble-root /srv/build01 build

The default check mode creates no output. Build runs build-rootfs-img.sh
and mk-emmc-image.sh on private copies. Expect an eFlasher microSD installer
in /srv/build01/out/ as .img.gz with a .sha256 file. Verify with sha256sum -c
in that directory. Use the manual installer on a sacrificial R6C first.

**Destructive mode** — only after validation use auto-flash as the fourth
argument with a fresh work directory. This passes autostart=yes. Label the
resulting card clearly. Booting it can overwrite the entire eMMC without a
prompt. Remove the card after successful flashing with power disconnected.
The builder itself does not write a physical SD card or eMMC.

## Commissioning

First boot assigns a hostname from the newly generated machine ID, generates
SSH host keys and writes a per-unit management key. Check these differ across
two boards. Access the portal through an SSH tunnel to the management address.

    ssh -L 8080:127.0.0.1:8080 operator@BOX_ADDRESS

On the device use sudo cat /etc/emos/admin-token privately. Open
http://127.0.0.1:8080/r6c locally. Writes require that key. The standalone
service omits legacy Pi network and OCC routes. Keep it on loopback.
Choose the camera NIC before scanning. This changes capture and multicast
selection only. It never rewrites Linux addresses or routes.

All four profiles start disabled. Settings persist in /var/lib/emos-control.
Run /opt/emos/preflight.sh as emos-stream with the intended codec and decoder.
Review access to the board's MPP devices. Enable one MJPEG slot, then H.264.
Check the dashboard and MediaMTX journal. The RTSP read rule defaults to
localhost. Add only the intended VMS IP or subnet to the read rule under
/etc/emos/mediamtx.yml and restart mediamtx.service for LAN testing.
Verify actual motion, latency, throughput and thermal stability on four feeds.
Also test cold boot, camera replacement, interface loss and restoration.
Automatic discovery needs packets to already reach the camera port.

## Development verification

Install requirements.txt and httpx for tests. Run from repository root.

    python3 -m unittest discover -s tests -p 'test_r6c*.py'
    PYTHONPATH=. python3 tests/r6c_fixture.py

With the temporary fixture running, use node tests/r6c_ui.mjs in another
terminal (Node 20+). This exercises the UI logic with a simulated DOM and a
real loopback HTTP server. The fixture has no access to live camera controls.
The normal systemd services must never use this fixture.
