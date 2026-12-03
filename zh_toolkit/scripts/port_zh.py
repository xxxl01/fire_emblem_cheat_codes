"""Port an existing zh translation of the J ROM onto the U ROM via FEBuilderGBA's JP->EN text-id map.
Only used where the structural control-code skeleton is identical (so layout is known-good).
Face ids (@0010@xxxx) differ between versions, so they are taken from the U text."""
import sys,json,re,collections
sys.path.insert(0,'/home/user/fe_zh_tools')
import fegba
CFG="/home/user/FEBuilderGBA/FEBuilderGBA/bin/Debug/config"
U=fegba.Rom("/home/user/fire_emblem_cheat_codes/FE8U.gba"); J=fegba.Rom("/home/user/fire_emblem_cheat_codes/FE8.gba")
tbl={(l<<8)|t:ch for ch,(l,t) in fegba.load_tbl_file(CFG+"/translate/zh_tbl/FE8.tbl").items()}
pairs=collections.defaultdict(list)
for l in open(CFG+"/data/translate_textid_FE8.txt",encoding="utf-8"):
    if l.startswith("//") or not l.strip(): continue
    r=l.rstrip("\n").split("\t")
    if len(r)>=2 and r[1]:
        try: a,b=int(r[0],16),int(r[1],16)
        except ValueError: continue
        if a<J.count and b<U.count: pairs[b].append(a)
FREE=re.compile(r"@(0001|001F|0016|0017|0093|0094)")
FACE=re.compile(r"@0010@[0-9A-F]{4}")
def shape(s): return tuple(re.findall(r"@[0-9A-F]{4}",FACE.sub("@0010",FREE.sub("",s))))
src={json.loads(l)["id"]:json.loads(l)["src"] for l in open("/home/user/fe_zh_tools/work/fe8u_src.jsonl")}
out=[];stat=collections.Counter()
for b,s in sorted(src.items()):
    cands=pairs.get(b,[])
    if not cands: stat["no J partner"]+=1; continue
    best=None
    for a in cands:
        jb=J.text_bytes(a)
        if not jb: continue
        zh=fegba.bytes_to_str(jb,tbl,True)
        if shape(zh)==shape(s): best=zh; break
    if best is None: stat["shape differs"]+=1; continue
    faces=iter(FACE.findall(s))
    dst=FACE.sub(lambda m: next(faces),best)
    out.append({"id":b,"src":s,"dst":dst}); stat["ported"]+=1
open("/home/user/fe_zh_tools/work/ported.jsonl","w",encoding="utf-8").write("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in out))
print(dict(stat))
