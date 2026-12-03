#!/usr/bin/env python3
"""trk.py - batch coordination for translating a GBA FE text export with any model/session.

All state lives in files, so any session/model can pick up where another stopped:
  SRC  : jsonl from `fegba.py export`   ({"id","src","dst"})
  DIR  : translations dir; every accepted reply is stored here as acc_*.txt (lines `#id run ¶ run ...`)

  trk.py status SRC DIR                      -> how many texts are done / remaining
  trk.py batch  SRC DIR OUT [--size 25] [--count 1] [--glossary G.tsv] [--min-id N] [--max-id N] [--seed]
                                             -> writes OUT/batch_XXXX.prompt.md (instructions+glossary+items)
  trk.py check  SRC REPLY.txt                -> validate a worker reply, print every problem, change nothing
  trk.py accept SRC DIR REPLY.txt            -> validate; good lines go to DIR/acc_*.txt, bad lines to REPLY.txt.rej
  trk.py merge  SRC DIR OUT.jsonl            -> assemble all accepted translations (control codes + line wrap)

A text is "translatable" if its visible runs contain Latin letters. Untranslated texts keep dst="".
"""
import sys, os, re, json, glob, argparse, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tr_tool as T

HERE = os.path.dirname(os.path.abspath(__file__))
INSTR = os.path.join(HERE, "..", "TRANSLATE.md")
INLINE_TOK = re.compile(r"@0080@[0-9A-F]{4}|@0040")

def load(src):
    return [json.loads(l) for l in open(src, encoding="utf-8")]

def runs_of(src):
    """-> (kind, list of source runs as the worker sees them)"""
    items = T.parse(src); k = T.kind_of(items)
    if k == "P":
        lines = [re.sub(r"@(001F|0016|0017)", "", l).strip() for l in src.split("@0001")]
        return k, lines
    return k, [v for t, v in items if t == "r"]

def translatable(r):
    k, rs = runs_of(r["src"])
    txt = INLINE_TOK.sub("", " ".join(rs))
    return bool(re.search(r"[A-Za-z]{2}", txt))

def parse_reply(path):
    out = collections.OrderedDict(); bad = []
    for ln in open(path, encoding="utf-8"):
        ln = ln.rstrip("\n")
        if not ln.startswith("#"): continue
        head, _, body = ln.partition(" ")
        try: tid = int(head[1:], 16)
        except ValueError: bad.append((ln, "bad id")); continue
        out[tid] = (ln, [x.strip() for x in body.split(" ¶ ")])
    return out, bad

def validate(row, runs):
    """-> list of problems (empty = ok)"""
    k, srcruns = runs_of(row["src"]); p = []
    if len(runs) != len(srcruns):
        return ["需要 %d 个片段，实际 %d 个（片段之间用 ' ¶ ' 分隔）" % (len(srcruns), len(runs))]
    for i, (a, b) in enumerate(zip(srcruns, runs)):
        if not b: p.append("第%d个片段为空" % (i + 1)); continue
        ta = sorted(INLINE_TOK.findall(a)); tb = sorted(INLINE_TOK.findall(b))
        if ta != tb: p.append("第%d个片段的内嵌控制码不一致：原文 %s，译文 %s" % (i + 1, ta, tb))
        if re.search(r"@[0-9A-F]{4}", INLINE_TOK.sub("", b)) or "⟨" in b or "⟩" in b:
            p.append("第%d个片段出现了不该有的控制码/⟨⟩" % (i + 1))
        if INLINE_TOK.sub("", a).strip() and re.search(r"[A-Za-z]{4,}", INLINE_TOK.sub("", b)) and b == a:
            p.append("第%d个片段与原文相同（未翻译）" % (i + 1))
    if not p:
        dst, err = T.assemble(row["src"], runs)
        if err: p.append(err)
    return p

def accepted_ids(d):
    ids = {}
    for f in sorted(glob.glob(os.path.join(d, "*.txt"))):
        r, _ = parse_reply(f)
        for tid, (ln, rs) in r.items(): ids[tid] = rs
    return ids

def cmd_status(a):
    rows = load(a.src); tr = [r for r in rows if translatable(r)]
    done = accepted_ids(a.dir) if os.path.isdir(a.dir) else {}
    rem = [r for r in tr if r["id"] not in done]
    print("total texts      :", len(rows)); print("need translation :", len(tr))
    print("accepted         :", sum(1 for r in tr if r["id"] in done)); print("remaining        :", len(rem))
    if rem: print("next ids         :", " ".join("%04x" % r["id"] for r in rem[:10]))

def load_glossary(path):
    if not path or not os.path.exists(path): return ""
    return "".join(l for l in open(path, encoding="utf-8") if l.strip() and not l.startswith("#"))

def cmd_batch(a):
    rows = load(a.src); done = accepted_ids(a.dir) if os.path.isdir(a.dir) else {}
    os.makedirs(a.out, exist_ok=True)
    pend = set()
    for f in glob.glob(os.path.join(a.out, "batch_*.prompt.md")):
        for m in re.finditer(r"^#([0-9a-f]{4}) ", open(f, encoding="utf-8").read(), re.M): pend.add(int(m.group(1), 16))
    todo = [r for r in rows if translatable(r) and r["id"] not in done and r["id"] not in pend
            and a.min_id <= r["id"] <= a.max_id]
    todo.sort(key=lambda r: (-(r["id"] >= 0x800), r["id"]))   # story/dialogue first, UI strings after
    instr = open(INSTR, encoding="utf-8").read()
    gl = load_glossary(a.glossary)
    n0 = len(glob.glob(os.path.join(a.out, "batch_*.prompt.md")))
    made = 0
    for b in range(a.count):
        chunk = todo[b * a.size:(b + 1) * a.size]
        if not chunk: break
        lines = []
        for r in chunk:
            k, rs = runs_of(r["src"])
            import io, contextlib
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf): T.show([r], {r["id"]})
            ln = buf.getvalue().rstrip("\n").replace("@0093", "“").replace("@0094", "”")
            head, _, body = ln.partition(" ")
            lines.append("%s [%d段] %s" % (head, len(rs), body))
        name = os.path.join(a.out, "batch_%04d.prompt.md" % (n0 + b + 1))
        with open(name, "w", encoding="utf-8") as f:
            f.write(instr.rstrip() + "\n\n## 术语表（必须遵守）\n\n```\n" + gl + "```\n\n## 待翻译条目（共 %d 条）\n\n" % len(chunk))
            f.write("\n".join(lines) + "\n")
        made += 1; print(name, len(chunk), "条")
    print("remaining after these batches:", max(0, len(todo) - made * a.size))

def cmd_check(a):
    byid = {r["id"]: r for r in load(a.src)}
    rep, bad = parse_reply(a.reply); nbad = 0
    for ln, why in bad: print("!", why, ln[:60]); nbad += 1
    for tid, (ln, runs) in rep.items():
        if tid not in byid: print("! #%04x 不在原文表中" % tid); nbad += 1; continue
        p = validate(byid[tid], runs)
        for x in p: print("! #%04x %s" % (tid, x))
        nbad += bool(p)
    print("entries %d, with problems %d" % (len(rep), nbad))
    return nbad

def cmd_accept(a):
    byid = {r["id"]: r for r in load(a.src)}
    rep, bad = parse_reply(a.reply); good = []; rej = []
    for tid, (ln, runs) in rep.items():
        if tid not in byid: rej.append(ln); continue
        p = validate(byid[tid], runs)
        if p: print("! #%04x %s" % (tid, "; ".join(p))); rej.append(ln)
        else: good.append(ln)
    os.makedirs(a.dir, exist_ok=True)
    if good:
        n = len(glob.glob(os.path.join(a.dir, "acc_*.txt"))) + 1
        open(os.path.join(a.dir, "acc_%04d.txt" % n), "w", encoding="utf-8").write("\n".join(good) + "\n")
    if rej: open(a.reply + ".rej", "w", encoding="utf-8").write("\n".join(rej) + "\n")
    print("accepted %d, rejected %d%s" % (len(good), len(rej), " -> " + a.reply + ".rej (请让模型只重翻这些)" if rej else ""))

def cmd_merge(a):
    rows = load(a.src); done = accepted_ids(a.dir); n = 0
    with open(a.out, "w", encoding="utf-8") as f:
        for r in rows:
            dst = ""
            if r["id"] in done:
                d, err = T.assemble(r["src"], done[r["id"]])
                if d is not None: dst = d; n += 1
            f.write(json.dumps({"id": r["id"], "src": r["src"], "dst": dst}, ensure_ascii=False) + "\n")
    print("merged", n, "translated of", len(rows), "->", a.out)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("status"); s.add_argument("src"); s.add_argument("dir"); s.set_defaults(f=cmd_status)
    s = sp.add_parser("batch"); s.add_argument("src"); s.add_argument("dir"); s.add_argument("out")
    s.add_argument("--size", type=int, default=25); s.add_argument("--count", type=int, default=1)
    s.add_argument("--glossary", default=os.path.join(HERE, "..", "glossary", "fe8u.tsv"))
    s.add_argument("--min-id", type=lambda x: int(x, 0), default=0); s.add_argument("--max-id", type=lambda x: int(x, 0), default=1 << 30)
    s.set_defaults(f=cmd_batch)
    s = sp.add_parser("check"); s.add_argument("src"); s.add_argument("reply"); s.set_defaults(f=cmd_check)
    s = sp.add_parser("accept"); s.add_argument("src"); s.add_argument("dir"); s.add_argument("reply"); s.set_defaults(f=cmd_accept)
    s = sp.add_parser("merge"); s.add_argument("src"); s.add_argument("dir"); s.add_argument("out"); s.set_defaults(f=cmd_merge)
    a = ap.parse_args(); sys.exit(1 if a.f(a) else 0)
