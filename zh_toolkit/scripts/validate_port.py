"""Content sanity check for ported pairs: (1) length ratio, (2) proper names must agree."""
import sys,json,re,collections
g=json.load(open("work/glossary_raw.json"))
def clean(s): return re.sub(r"@[0-9A-F]{4}","",s).strip()
names={}
for kind in ("unit","class"):
    for e in g[kind]:
        if e and len(e)>3:
            en,zh=clean(e[2]),clean(e[3])
            if len(en)>=3 and re.fullmatch(r"[A-Za-z' ]+",en) and zh and "@" not in zh and len(zh)<=8: names.setdefault(en,zh)
# only distinctive proper names (units), skip generic class words
for k in list(names):
    if k in ("Enemy","Soldier","Monster","Summon","Hunter","Bandit","Remnant","Phantom","Bone","Knight","General","Hero","Mage","Archer","Priest","Monk","Bard","Fighter","Thief","Pirate","Recruit","Civilian","Queen","Warrior","Troubadour","Cleric","Soldier","Journeyman","Pupil","Fleet","Wight","Sage","Lord","Great Lord","Cavalier","Paladin","Mercenary","Myrmidon","Swordmaster","Assassin","Sniper","Ranger","Bishop","Shaman","Druid","Summoner","Rogue","Berserker","Valkyrie","Dancer","Brigand","Pegasus Kn.","Falcoknight","Great Knight","Wyvern Rider","Wyvern Lord","Wyvern Kn.","Mage Knight","Revenant","Entombed","Bonewalker","Bael","Elder Bael","Cyclops","Mauthe Doog","Gwyllgi","Tarvos","Maelduin","Mogall","Arch Mogall","Gorgon","Gargoyle","Deathgoyle","Draco Zombie","Demon King","Pontifex","Manakete","Gorgon Egg","Necromancer","Cutthroat","Mercenary","Sellsword","Frelian","Summonern"): names.pop(k,None)
def plain(s): return re.sub(r"@[0-9A-F]{4}","",s)
def check(en,zh):
    p=plain(en); z=plain(zh)
    issues=[]
    el=len(re.findall(r"[A-Za-z]",p)); zl=len(re.findall(r"[㐀-鿿]",z))
    if el>=40:
        ratio=zl/el
        if ratio<0.12 or ratio>0.75: issues.append("len %.2f"%ratio)
    for en_n,zh_n in names.items():
        if re.search(r"\b"+re.escape(en_n)+r"\b",p) and zh_n not in z: issues.append("name %s!=%s"%(en_n,zh_n)); break
    return issues
if __name__=="__main__":
    fn=sys.argv[1]; bad=[]; tot=0
    for l in open(fn,encoding="utf-8"):
        r=json.loads(l); tot+=1
        iss=check(r["src"],r["dst"])
        if iss: bad.append((r["id"],iss))
    print(tot,"rows,",len(bad),"flagged")
    c=collections.Counter(i.split()[0] for _,iss in bad for i in iss); print(c)
    json.dump([i for i,_ in bad],open("work/flagged_ids.json","w"))
    for i,iss in bad[:12]: print(hex(i),iss)
