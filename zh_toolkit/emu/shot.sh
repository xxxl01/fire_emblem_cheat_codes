#!/bin/bash
# shot.sh ROM "script" -> prints png paths in /tmp/claude-0/shots
OUT=/tmp/claude-0/shots; mkdir -p $OUT; rm -f $OUT/*.ppm
"$(dirname "$0")/gbashot" "$1" $OUT "$2" && python3 -I -c "
import glob
from PIL import Image
for p in sorted(glob.glob('$OUT/*.ppm')):
    Image.open(p).resize((480,320),0).save(p[:-4]+'.png'); print(p[:-4]+'.png')"
