#!/bin/bash
# build the FE8U zh ROM from a merged translation file
cd "$(dirname "$0")"
python3 -I fegba.py build /home/user/fire_emblem_cheat_codes/FE8U.gba "$1" "${2:-work/fe8u_zh_full.gba}" --tbl work/full.tbl \
  --font /usr/share/fonts/truetype/wqy/wqy-zenhei.ttc --font-index 1 --size 12 --width 12 --dy 1
