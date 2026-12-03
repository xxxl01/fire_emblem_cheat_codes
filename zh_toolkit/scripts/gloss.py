import sys,json,re
rows={}
for fn in ("work/ported_all.jsonl",):
    for l in open(fn,encoding="utf-8"):
        r=json.loads(l); rows[r["id"]]=r
def plain(s): return re.sub(r"@0080@0021|@[0-9A-F]{4}","",s)
for term in sys.argv[1:]:
    n=0
    print("==",term)
    for i,r in sorted(rows.items()):
        s=plain(r["src"])
        if term.lower() in s.lower() and len(s)<260:
            print("  EN:",s[:150].replace("\n"," ")); print("  ZH:",plain(r["dst"])[:100]); n+=1
            if n>=2: break
