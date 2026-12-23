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

## Optional streaming prototype

Run `bash firmware/r6c/stage-streams.sh /path/to/offline-root` to include
discovery plus four workers. Existing profiles are preserved. For a clean
factory image check /etc/emos/streams.json and keep enabled=false until
board testing. Provide a native MediaMTX configured for local TCP RTSP
publish and read on /slot1 through /slot4 at 127.0.0.1:8554. This experiment
publishes directly. Do not configure those paths to pull from the old bridge.
Keep the management app on a trusted interface.

On the booted board check the GStreamer installation and MPP device access
of the emos-stream account. The image needs ffprobe for checks, GStreamer
tools, UDP/RTP and RTSP plugins including rtspclientsink, and the vendor MPP
plugin for transcoding. Run these checks from the target system.

    sudo -u emos-stream /opt/emos/preflight.sh mjpeg
    sudo -u emos-stream /opt/emos/preflight.sh h264 mppjpegdec
    sudo journalctl -u emos-stream@1.service -n 40 --no-pager

If the MPP JPEG decoder is absent, try jpegdec and measure CPU usage.
Start with just slot 1 enabled and codec mjpeg in /etc/emos/streams.json.
Use atomic file replacement. Workers reread profiles automatically.
Then test h264 and h265 individually. fps limits the frame rate, kbps is a
target per camera. Measure actual bitrate including peaks. Raw MJPEG bypasses
both limits. Validate four concurrent channels with motion before release.

Workers stop on a missed scan or a snapshot older than 45 seconds. Each
monitors two video packets over RTSP. Three consecutive failures trigger
a service restart. Packet receipt cannot establish image quality or identity.
The worker binds by destination, so isolate camera traffic and avoid port
reuse during a scan. Hardware throughput, MPP permissions and plugin
negotiation still require a board test.

Open /r6c on the updated FastAPI server for a read-only dashboard. The legacy
Pi configuration page remains independent. GET /api/r6c/status distinguishes
scan freshness from delivery. Run unit tests from the project root with
`python3 -m unittest discover -s tests -p 'test_r6c*.py'`.
