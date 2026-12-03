"""Tier-2 port: align by speaker blocks (position/face/clear/move codes), take zh block text verbatim."""
import sys,json,re,collections
exec(open("/home/user/fe_zh_tools/port_zh.py").read().split("out=[];stat")[0])
INLINE80={"0005","0016","0018","0019","001B","001C","001D","001E","001F","0020","0021","0022","0024","0025"}
FREEC={"0001","001F","0016","0017","0093","0094","0003","0004","0005","0006","0007"}
TOK=re.compile(r"(@0080@[0-9A-F]{4}|@0010@[0-9A-F]{4}|@[0-9A-F]{4})")
def split_blocks(s):
    """-> (texts, codes) where texts has len(codes)+1; block codes only"""
    texts=[""]; codes=[]
    for t in TOK.split(s):
        if not t: continue
        if t.startswith("@") and TOK.fullmatch(t):
            c=t[1:]
            if t.startswith("@0080@"):
                if t[6:] in INLINE80: texts[-1]+=t; continue
                codes.append(t); texts.append(""); continue
            if t.startswith("@0010@"):
                codes.append(t); texts.append(""); continue
            if c in FREEC: texts[-1]+=t; continue
            codes.append(t); texts.append(""); continue
        texts[-1]+=t
    return texts,codes
def norm(codes): return tuple("@0010" if c.startswith("@0010@") else c for c in codes)
def port_one(zh,s):
    zt,zc=split_blocks(zh); st,sc=split_blocks(s)
    if norm(zc)!=norm(sc): return None
    out=[zt[0]]
    for i,c in enumerate(sc): out.append(c); out.append(zt[i+1])
    return "".join(out)
if __name__=="__main__":
    done={json.loads(l)["id"]:json.loads(l) for l in open("work/ported.jsonl")}
    new=[];st=collections.Counter()
    for b,s in sorted(src.items()):
        if b in done: continue
        cands=pairs.get(b,[])
        if not cands: continue
        hit=None
        for a in cands:
            jb=J.text_bytes(a)
            if not jb: continue
            zh=fegba.bytes_to_str(jb,tbl,True)
            d=port_one(zh,s)
            if d is not None: hit=d; break
        if hit is None: st["still differs"]+=1; continue
        new.append({"id":b,"src":s,"dst":hit}); st["tier2 ported"]+=1
    print(dict(st))
    open("work/ported2.jsonl","w",encoding="utf-8").write("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in new))
