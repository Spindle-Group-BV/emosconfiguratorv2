# NanoPi R6C • EMOS discovery

Run from the repository root with Python 3.10+ and systemd.

    python3 -m unittest discover -s tests -p test_r6c_discovery.py
    bash firmware/r6c/stage-discovery.sh /path/to/offline-root

Use a trusted writable Linux staging directory. The script installs only the
scanner, sysusers entry and timer. Supply an Ubuntu root filesystem with
Python 3 and systemd-sysusers. Deploy the updated configurator separately.
Bootloader, OS provisioning, video pipelines and eFlasher packaging are pending.
Do not run the Raspberry Pi installer on the R6C.

Check the physical camera NIC with ip link. To override eth0 put
EMOS_CAMERA_IFACE=end0 (substitute the actual name) in /etc/emos/r6c.conf.
Use a dedicated camera LAN. The scanner observes packets already reaching
this port. It does not join multicast groups or alter network settings.

After boot check the timer with systemctl status emos-discovery.timer.
For an immediate sample run sudo systemctl start emos-discovery.service.
Read /var/lib/emos-r6c/discovery.json or GET /api/r6c/slots on the updated
configurator. Check scanned_at before relying on detected. Capture errors
leave the previous snapshot intact. See journalctl -u emos-discovery.service.
An empty successful scan keeps prior assignments and marks them absent.

Only DC:36:43 cameras with RTP/JPEG PT 26, EMOS SSRC and destination ports
50004/6/8/10 are matched. The first assignment prefers the port's slot.
MAC wins on subsequent scans. Unseen cameras reserve their slots. Overflow
is reported separately. This state is independent of the legacy configurator.
Exclude /var/lib/emos-r6c from factory images to avoid cloning assignments.

On hardware validate both cameras, disconnect one, swap ports, reboot and
verify slot continuity. Test stream health separately with decoded frames.
