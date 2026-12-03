"""Translate-from-scratch helper (used for texts that could not be ported).
 show  : print untranslated texts as   #id kind  <codes> run ¶ run ¶ ...   (codes in ⟨⟩ for context only)
 apply : read my translations  #id run ¶ run ¶ ...   -> dst with the SOURCE's own control codes + auto line wrap
"""
import sys,json,re,collections
FREEC={"0001","001F","0016","0017","0093","0094"}
INLINE80={"0005","0016","0018","0019","001B","001C","001D","001E","001F","0020","0021","0022","0024","0025"}
TOK=re.compile(r"(@0080@[0-9A-F]{4}|@0010@[0-9A-F]{4}|@[0-9A-F]{4})")
PAGE={"0003","0004","0005","0006","0007"}
POS={"0008","0009","000A","000B","000C","000D","000E","000F"}
def parse(s):
    """-> list of ('c',code) structural / ('r',text) runs. @0001 right after a code is structural; otherwise it is a free line break"""
    items=[]; cur=""
    def flush():
        nonlocal cur
        if cur.strip(): items.append(("r",cur.strip()))
        cur=""
    for t in TOK.split(s):
        if not t: continue
        if TOK.fullmatch(t):
            c=t[1:]
            if t.startswith("@0080@") and t[6:] in INLINE80: cur+=t; continue
            if c in ("001F","0016","0017","0093","0094"): continue
            if c=="0001":
                if cur.strip(): cur+=" "          # free line break inside a run
                else: flush(); items.append(("c",t))
                continue
            flush(); items.append(("c",t)); continue
        cur+=t
    flush(); return items
def kind_of(items):
    codes=[v[1:5] for k,v in items if k=="c"]
    if any(c in POS or v.startswith("@0010@") for (k,v),c in zip([i for i in items if i[0]=="c"],codes)): return "D"
    if any(c in PAGE or c=="0002" for c in codes): return "N"
    return "P"
def show(src_rows, ids):
    for r in src_rows:
        if r["id"] not in ids: continue
        items=parse(r["src"]); k=kind_of(items)
        if k=="P":
            lines=[re.sub(r"@(001F|0016|0017)","",l).strip() for l in r["src"].split("@0001")]
            print("#%04x P %s"%(r["id"]," ¶ ".join(lines))); continue
        out=[]; pend=[]; first=True
        for it in items:
            if it[0]=="c":
                if it[1] not in ("@0003","@0001"): pend.append(it[1][1:])
                continue
            mark=("⟨"+"".join(pend)+"⟩ ") if pend else ""
            out.append(("" if first else "¶ ")+mark+it[1]); first=False; pend=[]
        print("#%04x %s %s"%(r["id"],k," ".join(out)))
def cw(ch,inline=False):
    return 1.0 if ord(ch)>0x7F else 0.5
def width(txt):
    w=0; i=0
    while i<len(txt):
        m=re.match(r"@0080@0020|@0080@0024",txt[i:])
        if m: w+=4; i+=len(m.group()); continue
        m=re.match(r"@0080@[0-9A-F]{4}|@[0-9A-F]{4}",txt[i:])
        if m: i+=len(m.group()); continue
        w+=cw(txt[i]); i+=1
    return w
NOHEAD=set("，。、！？；：）」』”’…—～·%")
NOTAIL=set("（「『“‘")
def wrap(txt,maxw):
    toks=[]; i=0
    while i<len(txt):
        m=re.match(r"@0080@[0-9A-F]{4}|@[0-9A-F]{4}",txt[i:])
        toks.append(m.group() if m else txt[i]); i+=len(toks[-1])
    lines=[]; cur=[]; w=0
    for t in toks:
        tw=width(t)
        if w+tw>maxw and cur:
            # kinsoku: closing punct must not start a line -> pull previous char down
            if t in NOHEAD and len(cur)>1 and not cur[-1].startswith("@"):
                prev=cur.pop(); lines.append("".join(cur)); cur=[prev]; w=width(prev)
            else:
                lines.append("".join(cur)); cur=[]; w=0
            if cur and cur[-1] in NOTAIL: pass
        if cur==[] and w==0 and t==" ": continue
        cur.append(t); w+=tw
    if cur: lines.append("".join(cur))
    # opening punct must not end a line
    for i in range(len(lines)-1):
        if lines[i] and lines[i][-1] in NOTAIL: lines[i+1]=lines[i][-1]+lines[i+1]; lines[i]=lines[i][:-1]
    return lines
def assemble(src,runs,limits=None):
    items=parse(src); k=kind_of(items)
    if k=="P":
        lines=[l for l in re.split(r"@0001",src)]
        if len(runs)!=len(lines): return None,"P: need %d runs, got %d"%(len(lines),len(runs))
        tail="@001F" if False else ""
        return "@0001".join(runs),None
    nrun=sum(1 for i in items if i[0]=="r")
    if len(runs)!=nrun: return None,"need %d runs, got %d"%(nrun,len(runs))
    W=14 if k=="D" else 16
    maxl=2
    out=[]; ri=iter(runs); prev_code=None
    for it in items:
        if it[0]=="c": out.append(it[1]); prev_code=it[1]; continue
        txt=next(ri)
        lines=wrap(txt,W)
        ml=maxl if k=="D" else 3
        pages=[lines[i:i+ml] for i in range(0,len(lines),ml)] or [[]]
        body=""
        for pi,pg in enumerate(pages):
            if pi>0: body+="@0003@0001"
            body+="@0001".join(pg)
        out.append(body)
    return "".join(out),None
if __name__=="__main__":
    cmd=sys.argv[1]
    rows=[json.loads(l) for l in open("/home/user/fe_zh_tools/work/fe8u_src.jsonl")]
    if cmd=="apply":
        byid={r["id"]:r for r in rows}; res=[]; errs=0
        for fn in sys.argv[2:]:
            for ln in open(fn,encoding="utf-8"):
                ln=ln.rstrip("\n")
                if not ln.startswith("#"): continue
                head,_,body=ln.partition(" ")
                tid=int(head[1:],16); runs=[x.strip() for x in body.split(" ¶ ")]
                if tid not in byid: print("unknown id",head); errs+=1; continue
                dst,err=assemble(byid[tid]["src"],runs)
                if err: print("!",head,err); errs+=1; continue
                res.append({"id":tid,"src":byid[tid]["src"],"dst":dst})
        out="/home/user/fe_zh_tools/work/translated.jsonl"
        open(out,"w",encoding="utf-8").write("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in res))
        print("applied",len(res),"errors",errs,"->",out)
    if cmd=="show":
        order=json.load(open(sys.argv[2]))
        lo,hi=int(sys.argv[3]),int(sys.argv[4])
        byid={r["id"]:r for r in rows}
        sel=[byid[i] for i in order[lo:hi]]
        show(sel,{r["id"] for r in sel})
