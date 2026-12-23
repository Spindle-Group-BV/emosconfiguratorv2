#!/bin/bash
# Run on the R6C as the streaming user before enabling any slots.
set -eu
codec=${1:-h264}
decoder=${2:-mppjpegdec}
elements=(udpsrc rtpjitterbuffer rtpjpegdepay queue rtspclientsink)
case "$codec" in
  mjpeg) elements+=(rtpjpegpay) ;;
  h264|h265)
    [[ "$decoder" == mppjpegdec || "$decoder" == jpegdec ]] || exit 2
    elements+=("$decoder" videorate videoconvert "mpp${codec}enc" "${codec}parse" "rtp${codec}pay") ;;
  *) echo "Use mjpeg, h264 or h265"; exit 2 ;;
esac
failed=0
for tool in gst-inspect-1.0 gst-launch-1.0 ffprobe; do
    command -v "$tool" || { echo "Missing tool $tool"; failed=1; }
done
for element in "${elements[@]}"; do
    if ! gst-inspect-1.0 "$element" >/dev/null; then
        echo "Missing element $element"; failed=1
    fi
done
if [[ "$codec" != mjpeg ]]; then
    for prop in bps gop rc-mode; do
        if ! gst-inspect-1.0 "mpp${codec}enc" | grep -Eq "^[[:space:]]+$prop[[:space:]]*:"; then
            echo "Missing encoder property $prop"; failed=1
        fi
    done
fi
exit "$failed"
