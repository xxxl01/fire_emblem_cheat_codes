"""Stricter content check on ported rows. A row is 'suspect' if
  (a) zh mentions a character name the English lacks (names looked up on the FULL text), or
  (b) digit multisets differ, or
  (c) length ratio is extreme."""
import json,re,collections,sys
exec(open("validate_port.py").read().split('if __name__')[0])
BLANK=["罗斯顿","依姆村","塞门","波恩"]
zh2en={}
for en_n,zh_n in names.items():
    if len(zh_n)>=2: zh2en.setdefault(zh_n,en_n)
def digits(t): return collections.Counter(re.findall(r"\d+",t))
def suspect(en,zh):
    p=plain(en); z=plain(zh); why=[]
    zz=z
    for b in BLANK: zz=zz.replace(b,"")
    rv=[zn for zn,en_n in zh2en.items() if zn in zz and not re.search(r"\b"+re.escape(en_n)+r"\b",p)]
    if rv: why.append("name:"+",".join(rv))
    dp,dz=digits(re.sub(r"(?<=\d),(?=\d{3})","",p)),digits(z)
    if dp and dz and not (set(dz)<=set(dp)): why.append("digits:%s|%s"%(dict(dp),dict(dz)))
    el=len(re.findall(r"[A-Za-z]",p)); zl=len(re.findall(r"[㐀-鿿]",z))
    if el>=40 and not (0.12<=zl/el<=0.75): why.append("len")
    return why
if __name__=="__main__":
    rows=[json.loads(l) for l in open(sys.argv[1],encoding="utf-8")]
    sus=[]; c=collections.Counter()
    for r in rows:
        w=suspect(r["src"],r["dst"])
        if w: sus.append(r["id"]); c[w[0].split(":")[0]]+=1
    print(len(rows),"rows;",len(sus),"suspect",dict(c))
    json.dump(sus,open("work/suspect_ids.json","w"))
