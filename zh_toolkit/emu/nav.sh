#!/bin/bash
# nav.sh ROM -> screenshots of the prologue world-map narration (text 0x8db) as /tmp/claude-0/shots/n*.png + montage
PRE="wait 500; press START 4; wait 300; press START 4; wait 200; press START 4; wait 120; press A 4; wait 120; press A 4; wait 120; press A 4; wait 200; press A 4; wait 700; press A 4; wait 700; press A 4; wait 400; press A 4; wait 400; press A 4; wait 400; press A 4; wait 400; press A 4; wait 300"
SH=""; for i in 1 2 3 4 5 6 7 8; do SH="$SH; shot n$i; wait 90"; done
"$(dirname "$0")/shot.sh" "$1" "$PRE$SH" >/dev/null
python3 -I - <<'P'
from PIL import Image
import glob
fs=sorted(glob.glob("/tmp/claude-0/shots/n*.ppm"))
ims=[Image.open(f).crop((0,112,240,160)).resize((480,96),0) for f in fs]
W=Image.new("RGB",(480*2,96*((len(ims)+1)//2)))
for i,im in enumerate(ims): W.paste(im,((i%2)*480,(i//2)*96))
W.save("/tmp/claude-0/shots/nav_montage.png")
P
