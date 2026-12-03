#!/bin/bash
# story.sh ROM [COUNT] -> New Game, then mash A with screenshots every 2 presses: /tmp/claude-0/shots/s###.png
PRE="wait 500; press START 4; wait 300; press START 4; wait 200; press START 4; wait 120; press A 4; wait 120; press A 4; wait 120; press A 4; wait 200"
OUT=/tmp/claude-0/shots; mkdir -p $OUT; rm -f $OUT/s*.ppm $OUT/s*.png
"$(dirname "$0")/gbashot" "$1" $OUT "$PRE; mash A ${2:-120} 2 s"
