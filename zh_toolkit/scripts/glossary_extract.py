import sys,json; sys.path.insert(0,'/home/user/fe_zh_tools')
import fegba
U=fegba.Rom("/home/user/fire_emblem_cheat_codes/FE8U.gba")
J=fegba.Rom("/home/user/fire_emblem_cheat_codes/FE8.gba")
tbl={(l<<8)|t:ch for ch,(l,t) in fegba.load_tbl_file("/home/user/FEBuilderGBA/FEBuilderGBA/bin/Debug/config/translate/zh_tbl/FE8.tbl").items()}
def find_ptr(rom,cands):
    for c in cands:
        v=rom.u32(c)
        if 0x08000000<=v<0x09000000: return v-0x08000000
def name(rom,tid,zh=False):
    b=rom.text_bytes(tid)
    if not b: return ""
    return fegba.bytes_to_str(b,tbl if zh else None,rom.multibyte)
tabs={"unit":(0x34,[0x10108,0x104EC,0x10538,0xA0B40,0xA0BB8,0xBE954],[0x010650,0x010268,0x1069C,0xA3B64,0xA3CE0],0xc0),
      "class":(0x54,[0x017AB8,0x17DBC,0x18DAC,0x19458],[0x017860,0x17ADC,0x18AC0,0x19130],0x80),
      "item":(0x24,[0x177C0,0x16570,0x166D0,0x1671C,0x167E0,0x16A10,0x16B18,0x16BB4],None,0x100)}
out={}
for kind,(sz,uc,jc,n) in tabs.items():
    ub=find_ptr(U,uc)
    jb=find_ptr(J,jc) if jc else None
    print(kind,hex(ub) if ub else None,hex(jb) if jb else None)
    ent=[]
    for i in range(n):
        un=U.u16(ub+i*sz) 
        if un==0 or un>=U.count: ent.append(None); continue
        ent.append((i,un,name(U,un)))
    out[kind]=ent
    if jb:
        for k,e in enumerate(ent):
            if e and k<n:
                jn=J.u16(jb+k*sz)
                if 0<jn<J.count: ent[k]=e+(name(J,jn,True),)
json.dump(out,open("/home/user/fe_zh_tools/work/glossary_raw.json","w"),ensure_ascii=False)
for kind in out:
    print("==",kind,len([e for e in out[kind] if e]))
    for e in [e for e in out[kind] if e][:14]: print(e)
