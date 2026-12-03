#!/usr/bin/env python3
"""fegba - headless localization toolkit for the GBA Fire Emblem trilogy (FE6/FE7/FE8) and their hacks.

Works from the target ROM alone (no reference translation needed):

  fegba.py info    ROM                              detect game / text engine state / free space
  fegba.py export  ROM OUT.jsonl                    dump every text (id, source) for translation
  fegba.py build   ROM TEXT.jsonl OUT.gba [opts]    patch + import translation + generate fonts
  fegba.py check   ROM OUT.gba TEXT.jsonl           lint translation (width/overflow/codes)

Ported logic: FEBuilderGBA (GPL3) - FETextDecode/FETextEncode/PatchForm/FontForm.
"""
import argparse, json, os, re, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
# bundled copies of the few FEBuilderGBA BIN patches we need (GPL3, see patches/README)
DEFAULT_CONFIG = os.environ.get("FEBUILDER_CONFIG", os.path.join(HERE, "patches"))

# --------------------------------------------------------------------------- games
# constants copied from FEBuilderGBA ROMFE*.cs
GAMES = {
    "AFEJ": dict(name="FE6",  patchdir="FE6",  multibyte=True,  mask_base=0x6DC, mask=0x6E0,
                 text_ptr=0x13B10, recover=0xF635C,  font_item=0x59027C, font_serif=0x5A82B0),
    "AE7J": dict(name="FE7J", patchdir="FE7J", multibyte=True,  mask_base=0x6DC, mask=0x6E0,
                 text_ptr=0x13370, recover=0xBBB370, font_item=0xBC1FEC, font_serif=0xBDC1E0),
    "AE7E": dict(name="FE7U", patchdir="FE7U", multibyte=False, mask_base=0x6B8, mask=0x6BC,
                 text_ptr=0x12CB8, recover=0xB808AC, font_item=0xB896B0, font_serif=0xB8B5B0),
    "BE8J": dict(name="FE8J", patchdir="FE8J", multibyte=True,  mask_base=0x6DC, mask=0x6E0,
                 text_ptr=0xA000,  recover=0x14D08C, font_item=0x57994C, font_serif=0x593F74),
    "BE8E": dict(name="FE8U", patchdir="FE8U", multibyte=False, mask_base=0x6DC, mask=0x6E0,
                 text_ptr=0xA2A0,  recover=0x15D48C, font_item=0x58C7EC, font_serif=0x58F6F4),
}
# markers used by FEBuilderGBA to detect already-applied patches (PatchUtil.cs)
ANTI_HUFFMAN_MARK = {"FE6": (0x384C, "03B502B0"), "FE7J": (0x13324, "0249281C"),
                     "FE7U": (0x12C6C, "0249281C"), "FE8J": (0x2AF4, "00B5C20F"),
                     "FE8U": (0x2BA4, "00B5C20F")}
DRAWMB_MARK = {"FE7U": (0x44D2 - 0x44D2, None), "FE8U": (0x44D2, "000000498F46")}
DRAWUTF8_MARK = {"FE8U": (0x44D2, "0000004B1847")}


def die(msg):
    sys.exit("error: " + msg)


# --------------------------------------------------------------------------- ROM
class Rom:
    def __init__(self, path_or_bytes):
        self.d = bytearray(open(path_or_bytes, "rb").read()
                           if isinstance(path_or_bytes, str) else path_or_bytes)
        self.code = bytes(self.d[0xAC:0xB0]).decode("ascii", "replace")
        g = GAMES.get(self.code)
        if not g:
            die("unsupported game code %r (supported: %s)" % (self.code, ", ".join(GAMES)))
        self.g = g
        self.name = g["name"]
        self.multibyte = g["multibyte"]
        self.tree_base = self.p32(g["mask"])
        self.root = self.p32(self.p32(g["mask_base"]))  # indirected twice
        tb = self.p32(g["text_ptr"])
        self.text_base = tb if 0 < tb < len(self.d) else g["recover"]
        self.count = self._count()
        self.antihuff = self.has(*ANTI_HUFFMAN_MARK[self.name]) if self.name in ANTI_HUFFMAN_MARK else False
        self.drawmb = bool(self.name in DRAWMB_MARK and DRAWMB_MARK[self.name][1]
                           and self.has(*DRAWMB_MARK[self.name]))
        self.drawutf8 = bool(self.name in DRAWUTF8_MARK and self.has(*DRAWUTF8_MARK[self.name]))

    # raw access
    def u8(self, a): return self.d[a]
    def u16(self, a): return struct.unpack_from("<H", self.d, a)[0]
    def u32(self, a): return struct.unpack_from("<I", self.d, a)[0]
    def w32(self, a, v): struct.pack_into("<I", self.d, a, v & 0xFFFFFFFF)
    def p32(self, a):
        v = self.u32(a)
        return v - 0x08000000 if 0x08000000 <= v < 0x0A000000 else v
    def has(self, addr, hexstr):
        b = bytes.fromhex(hexstr)
        return bytes(self.d[addr:addr + len(b)]) == b

    def _count(self):
        n = 0
        while True:
            v = self.u32(self.text_base + n * 4)
            if not (0x08000000 <= v < 0x0A000000 or 0x88000000 <= v < 0x8A000000):
                return n
            n += 1

    # ---- text decode (Huffman or anti-huffman raw)
    def text_ptr(self, tid):
        return self.u32(self.text_base + tid * 4)

    def codes(self, tid):
        """list of decoded 16-bit codes (huffman) / ('raw', bytes) for un-huffman. None if invalid."""
        pv = self.text_ptr(tid)
        if 0x88000000 <= pv < 0x8A000000:
            a = pv - 0x88000000
            e = a
            while self.d[e] != 0:
                e += 1
            return ("raw", bytes(self.d[a:e]))
        if not (0x08000000 <= pv < 0x0A000000):
            return None
        return ("huff", self._huff(pv - 0x08000000))

    def _huff(self, addr):
        d, tb, root, n = self.d, self.tree_base, self.root, len(self.d)
        out, node = [], root
        while addr + 8 <= n:
            b = struct.unpack_from("<I", d, addr)[0]
            if b == 0 and struct.unpack_from("<I", d, addr + 4)[0] == 0:
                return out
            addr += 1
            for _ in range(8):
                idx = struct.unpack_from("<H", d, node + (b & 1) * 2)[0]
                node = tb + idx * 4
                b >>= 1
                data = struct.unpack_from("<I", d, node)[0]
                if not (data & 0x80000000):
                    continue
                node = root
                code = data & 0xFFFF
                if code == 0 or (code & 0xFF) == 0:
                    return out
                out.append(code)
        return out

    def text_bytes(self, tid):
        """Normalise to a byte string of the engine's un-huffman form (control codes as raw bytes)."""
        r = self.codes(tid)
        if r is None:
            return None
        kind, v = r
        if kind == "raw":
            return v
        out, prev = bytearray(), 0
        for c in v:
            unit = (self.multibyte or prev in (0x10, 0x80) or (c & 0xFF00) >= 0x8100
                    or (c & 0xFF00) == 0 or (c & 0xFF00) == 0x1F00)
            for p in ([c] if unit else [c & 0xFF, c >> 8]):
                if p == 0:
                    continue
                if p <= 0xFF:
                    out.append(p)
                else:
                    out += bytes([p & 0xFF, p >> 8])
                prev = p
        return bytes(out)


# --------------------------------------------------------------------------- text <-> string
def bytes_to_str(b, tbl=None, multibyte=False):
    """engine bytes -> editable string. Control codes become @XXXX, literal '@' becomes @0040."""
    s, i, n = [], 0, len(b)
    while i < n:
        c = b[i]
        if c == 0x80 and i + 1 < n:                       # @0080@00xx
            s.append("@0080@%04X" % b[i + 1]); i += 2; continue
        if c == 0x10 and i + 2 < n:                       # @0010@xxxx (little endian pair)
            s.append("@0010@%04X" % (b[i + 1] | (b[i + 2] << 8))); i += 3; continue
        if c < 0x20 or c == 0x40:
            s.append("@%04X" % c); i += 1; continue
        if c >= 0x81 and i + 1 < n and b[i + 1] >= 0x40 and (multibyte or tbl):
            key = (c << 8) | b[i + 1]
            if tbl and key in tbl:
                s.append(tbl[key]); i += 2; continue
            if multibyte:
                try:
                    s.append(bytes(b[i:i + 2]).decode("shift_jis")); i += 2; continue
                except UnicodeDecodeError:
                    pass
        if c >= 0x7F:
            s.append("@%04X" % c); i += 1; continue
        s.append(chr(c)); i += 1
    return "".join(s)


_AT = re.compile(r"@([0-9A-Fa-f]{4})")


def str_to_bytes(s, enc):
    """editable string -> engine bytes. enc: dict char->(lead,trail) for non-ASCII chars."""
    out, i, n = bytearray(), 0, len(s)
    while i < n:
        ch = s[i]
        if ch == "@":
            m = _AT.match(s, i)
            if not m:
                raise ValueError("bad @ escape near %r" % s[i:i + 8])
            code = int(m.group(1), 16); i += 5
            if code == 0x80:
                m2 = _AT.match(s, i)
                c2 = 0x1C
                if m2:
                    c2 = int(m2.group(1), 16); i += 5
                out += bytes([0x80, c2 & 0xFF])
            elif code == 0x10:
                m2 = _AT.match(s, i)
                c2 = 0x0101
                if m2:
                    c2 = int(m2.group(1), 16); i += 5
                    if c2 < 0x100:
                        c2 += 0x100
                out += bytes([0x10, c2 & 0xFF, (c2 >> 8) & 0xFF])
            else:
                out.append(code & 0xFF)
            continue
        if ch == "\n":
            out.append(0x01); i += 1; continue
        o = ord(ch)
        if 0x20 <= o < 0x7F:
            out.append(o)
        elif ch in enc:
            lead, trail = enc[ch]
            out += bytes([lead, trail])
        else:
            raise KeyError(ch)
        i += 1
    return bytes(out)


# --------------------------------------------------------------------------- charset
def sjis_code_space():
    """(lead, trail) pairs the multibyte draw patches accept: lead>=0x81, trail>=0x40.
    Use real-SJIS-shaped ranges so FEBuilderGBA's tbl format stays compatible."""
    # lead 0x81-0x87 is the SJIS symbol block: 0x8140 (full-width space) is special-cased by the
    # engine and renders blank (verified in emulator), so start at the kanji block 0x88.
    leads = list(range(0x88, 0xA0)) + list(range(0xE0, 0xEB))
    trails = list(range(0x40, 0x7F)) + list(range(0x80, 0xFD))
    for l in leads:
        for t in trails:
            yield (l, t)


def load_tbl_file(path):
    enc = {}
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\r\n")
        if not line or line.startswith(("#", ";", "//")) or "\t" not in line:
            continue
        k, v = line.split("\t", 1)
        if "-" in k:
            continue
        k = int(k, 16)
        enc[v] = (k >> 8, k & 0xFF)
    return enc


def save_tbl_file(path, enc):
    with open(path, "w", encoding="utf-8") as f:
        for ch, (l, t) in sorted(enc.items(), key=lambda kv: kv[1]):
            f.write("%02x%02x\t%s\n" % (l, t, ch))


def is_cjk_needed(ch):
    return not (0x20 <= ord(ch) < 0x7F) and ch not in "\n"


# --------------------------------------------------------------------------- free space
class Alloc:
    """First-fit bump allocator over long runs of 0xFF (vanilla free space)."""

    def __init__(self, rom, min_run=0x1000, floor=0x100000):
        d = bytes(rom.d)
        self.regions = []  # [cur, end]
        for m in re.finditer(b"\xff{%d,}" % min_run, d):
            if m.start() >= floor:
                self.regions.append([(m.start() + 3) & ~3, m.end()])
        if not self.regions:
            die("no free space (0xFF runs) found in ROM")
        self.used = 0

    def alloc(self, size, align=4):
        for r in self.regions:
            cur = (r[0] + align - 1) & ~(align - 1)
            if cur + size <= r[1]:
                r[0] = cur + size
                self.used += size
                return cur
        die("out of free space allocating %d bytes" % size)

    def free_bytes(self):
        return sum(max(0, e - c) for c, e in self.regions)


# --------------------------------------------------------------------------- patcher (FEBuilderGBA TYPE=BIN)
def _to_off(v):
    return v & 0x01FFFFFF if v >= 0x08000000 else v


def thumb_inject_jump(inject_addr, target, reg):
    asm = bytearray()
    if inject_addr % 4:
        asm += b"\x00\x00"
    asm += struct.pack("<H", (0x9 << 11) | ((reg & 7) << 8))        # ldr rN,[pc,#0]
    asm += struct.pack("<H", 0x4000 | 0x0687 | ((reg & 7) << 3))   # mov pc,rN
    asm += struct.pack("<I", 0x08000000 + target)
    return bytes(asm)


def find_patch_dir(config, game, names):
    root = os.path.join(config, "patch2", game["patchdir"])
    for n in names:
        for dp, dn, fn in os.walk(root):
            if os.path.basename(dp).lower() == n.lower() and any(f.startswith("PATCH_") for f in fn):
                return dp
    return None


def apply_bin_patch(rom, pdir, alloc, log):
    pf = [f for f in os.listdir(pdir) if f.startswith("PATCH_") and f.endswith(".txt")]
    if not pf:
        die("no PATCH_*.txt in " + pdir)
    entries = []
    for line in open(os.path.join(pdir, pf[0]), encoding="utf-8", errors="replace"):
        line = line.strip()
        if not line or line.startswith("//") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        entries.append((k.strip(), v.strip()))
    kv = dict(entries)
    if kv.get("TYPE") != "BIN":
        die("%s: only TYPE=BIN patches supported (got %s)" % (pdir, kv.get("TYPE")))

    def hexbytes(v):
        return bytes(int(x, 0) for x in v.split())

    for k, v in entries:
        if k.startswith("PATCHED_IF:") and rom.d[_to_off(int(k.split(":")[1], 0)):][:len(hexbytes(v))] == hexbytes(v):
            log("  already applied: " + os.path.basename(pdir)); return False
    for k, v in entries:
        if k.startswith("CONFLICT_IF:") and rom.d[_to_off(int(k.split(":")[1], 0)):][:len(hexbytes(v))] == hexbytes(v):
            die("patch %s conflicts with an installed patch (%s)" % (os.path.basename(pdir), kv.get("CONFLICT_MESSAGE", "?")))

    blocks = {}
    for k, v in entries:
        p = k.split(":")
        if p[0] not in ("BIN",):
            if p[0] in ("BINP", "BINAP", "BINF", "COPY", "SLIDE", "TEXT", "EXTENDS", "CLEAR"):
                die("unsupported patch command " + p[0])
            continue
        data = open(os.path.join(pdir, v), "rb").read()
        if p[1] == "$FREEAREA":
            addr = alloc.alloc(len(data), 4)
        else:
            addr = _to_off(int(p[1], 0))
        rom.d[addr:addr + len(data)] = data
        blocks[v] = addr
        log("  BIN  %-28s -> 0x%06X (%d bytes)" % (v, addr, len(data)))
    for k, v in entries:
        p = k.split(":")
        if p[0] != "JUMP":
            continue
        inj = _to_off(int(p[1], 0))
        reg = int(p[2][2:]) if len(p) > 2 else 0
        add = 0
        if len(p) > 3 and p[3]:
            add = int(p[3].replace("+", ""), 0)
        target = blocks[v] + add if v in blocks else _to_off(int(v, 0))
        code = thumb_inject_jump(inj, target, reg)
        rom.d[inj:inj + len(code)] = code
        log("  JUMP 0x%06X ($r%d) -> 0x%06X" % (inj, reg, target))
    return True


# --------------------------------------------------------------------------- fonts
FONT_NODE = 72  # next(4) code(1) width(1) 0 0 + 64 bytes 16x16 @2bpp


def glyph_to_bytes(px):
    """px: 16x16 values 0..3 -> 64 bytes (row-major, 4 px per byte, px0 in low bits)"""
    out = bytearray()
    for y in range(16):
        for bx in range(4):
            b = 0
            for n in range(4):
                b |= (px[y][bx * 4 + n] & 3) << (n * 2)
            out.append(b)
    return bytes(out)


def bytes_to_glyph(b):
    return [[(b[y * 4 + x // 4] >> ((x % 4) * 2)) & 3 for x in range(16)] for y in range(16)]


class GlyphRenderer:
    def __init__(self, path, size=16, index=0, dx=0, dy=0, ink=3, threshold=128, width=16):
        from PIL import ImageFont
        self.font = ImageFont.truetype(path, size, index=index)
        self.dx, self.dy, self.ink, self.th, self.width = dx, dy, ink, threshold, width

    def render(self, ch):
        from PIL import Image, ImageDraw
        im = Image.new("L", (16, 16), 0)
        ImageDraw.Draw(im).text((self.dx, self.dy), ch, font=self.font, fill=255)
        px = [[self.ink if im.getpixel((x, y)) >= self.th else 0 for x in range(16)] for y in range(16)]
        return px, self.width


def font_table_slot(top, trail):
    return top + trail * 4 - 0x100


def insert_glyph(rom, top, lead, trail, width, pix_bytes, alloc):
    """append a SJIS-style node to the hash chain (slot = trail byte, compare = lead byte)"""
    node = alloc.alloc(FONT_NODE, 4)
    blob = bytearray(FONT_NODE)
    blob[4], blob[5] = lead, width
    blob[8:72] = pix_bytes
    rom.d[node:node + FONT_NODE] = blob
    slot = font_table_slot(top, trail)
    p = rom.u32(slot)
    if p == 0:
        rom.w32(slot, 0x08000000 + node)
        return node
    seen = 0
    cur = p - 0x08000000
    while True:
        if rom.d[cur + 4] == lead and cur != node:
            raise ValueError("duplicate glyph %02X%02X" % (lead, trail))
        nxt = rom.u32(cur)
        if nxt == 0:
            rom.w32(cur, 0x08000000 + node)
            return node
        cur = nxt - 0x08000000
        seen += 1
        if seen > 4096:
            raise ValueError("font chain loop")


def find_glyph(rom, top, lead, trail):
    slot = font_table_slot(top, trail)
    p = rom.u32(slot)
    n = 0
    while p and n < 4096:
        a = p - 0x08000000
        if rom.d[a + 4] == lead and a != 0:
            # ASCII nodes have code byte 0 so they never match lead>=0x81
            return a
        p = rom.u32(a); n += 1
    return None


# --------------------------------------------------------------------------- commands
def cmd_info(a):
    rom = Rom(a.rom)
    print("game      : %s  (header %s, %s)" % (rom.name, rom.code, "multibyte/J" if rom.multibyte else "single-byte/U"))
    print("text table: 0x%06X, %d entries" % (rom.text_base, rom.count))
    huff = raw = bad = 0
    for i in range(rom.count):
        pv = rom.text_ptr(i)
        if 0x88000000 <= pv < 0x8A000000: raw += 1
        elif 0x08000000 <= pv < 0x0A000000: huff += 1
        else: bad += 1
    print("  huffman %d | un-huffman %d | empty %d" % (huff, raw, bad))
    print("anti-huffman patch : %s" % ("yes" if rom.antihuff else "NO"))
    if not rom.multibyte:
        print("draw multibyte     : %s" % ("yes" if rom.drawmb else "NO"))
        print("draw utf-8         : %s" % ("yes" if rom.drawutf8 else "no"))
    al = Alloc(rom)
    print("free space (0xFF runs >=4KB, >=0x100000): %d KB in %d region(s)" % (al.free_bytes() // 1024, len(al.regions)))
    for c, e in al.regions:
        print("    0x%06X - 0x%06X  (%d KB)" % (c, e, (e - c) // 1024))
    route = ("J route: replace font table, map hanzi to SJIS slots" if rom.multibyte else
             "U route: apply anti-huffman + draw-multibyte, then add hanzi glyph nodes")
    print("suggested route    : " + route)


def load_jsonl(path):
    rows = []
    for ln, line in enumerate(open(path, encoding="utf-8"), 1):
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def cmd_export(a):
    rom = Rom(a.rom)
    tbl = None
    if a.tbl:
        tbl = {(l << 8) | t: ch for ch, (l, t) in load_tbl_file(a.tbl).items()}
    n = 0
    with open(a.out, "w", encoding="utf-8") as f:
        for tid in range(rom.count):
            b = rom.text_bytes(tid)
            if b is None or len(b) == 0:
                continue
            f.write(json.dumps({"id": tid, "src": bytes_to_str(b, tbl, rom.multibyte), "dst": ""},
                               ensure_ascii=False) + "\n")
            n += 1
    print("exported %d texts -> %s" % (n, a.out))


def build_rom(rom_path, rows, out_path, config, tbl_path=None, font_cfg=None, log=print):
    rom = Rom(rom_path)
    alloc = Alloc(rom)
    log("[1/5] engine patches")
    if not rom.antihuff:
        pd = find_patch_dir(config, rom.g, ["Anti-Huffman"])
        if not pd:
            die("Anti-Huffman patch dir not found under " + config)
        apply_bin_patch(rom, pd, alloc, log)
    else:
        log("  anti-huffman already present")
    if not rom.multibyte and not rom.drawmb:
        if rom.drawutf8:
            die("ROM already uses the UTF-8 draw patch; this tool targets DrawMultiByte")
        pd = find_patch_dir(config, rom.g, ["DrawMultiByte"])
        if not pd:
            die("DrawMultiByte patch dir not found")
        apply_bin_patch(rom, pd, alloc, log)
    log("[2/5] charset")
    enc = load_tbl_file(tbl_path) if tbl_path and os.path.exists(tbl_path) else {}
    taken = set(enc.values())
    chars = []
    for r in rows:
        if r.get("dst"):
            for ch in r["dst"]:
                if is_cjk_needed(ch) and ch not in enc and ch not in chars:
                    chars.append(ch)
    space = (c for c in sjis_code_space() if c not in taken)
    for ch in chars:
        enc[ch] = next(space)
    log("  %d characters (%d new)" % (len(enc), len(chars)))
    log("[3/5] texts")
    done, errors = 0, []
    for r in rows:
        dst = r.get("dst")
        if not dst:
            continue
        tid = r["id"]
        if tid >= rom.count:
            errors.append((tid, "id out of range")); continue
        try:
            b = str_to_bytes(dst, enc)
        except (ValueError, KeyError) as e:
            errors.append((tid, "encode error: %r" % (e,))); continue
        blob = b + b"\x00\x00"
        addr = alloc.alloc(len(blob), 2)
        rom.d[addr:addr + len(blob)] = blob
        rom.w32(rom.text_base + tid * 4, 0x88000000 + addr)   # bit31 set = un-huffman pointer
        done += 1
    log("  wrote %d texts%s" % (done, ", %d errors" % len(errors) if errors else ""))
    log("[4/5] fonts")
    if enc:
        fc = font_cfg or {}
        rend = GlyphRenderer(fc.get("path"), fc.get("size", 16), fc.get("index", 0), fc.get("dx", 0), fc.get("dy", 0),
                             width=fc.get("width", 16))
        need = sorted(enc.items(), key=lambda kv: kv[1])
        for name, top in (("serif", rom.g["font_serif"]), ("item", rom.g["font_item"])):
            added = skipped = 0
            for ch, (lead, trail) in need:
                if find_glyph(rom, top, lead, trail) is not None:
                    skipped += 1; continue
                px, w = rend.render(ch)
                insert_glyph(rom, top, lead, trail, w, glyph_to_bytes(px), alloc)
                added += 1
            log("  %-5s font: +%d glyphs (%d already there)" % (name, added, skipped))
    log("[5/5] write")
    open(out_path, "wb").write(rom.d)
    if tbl_path:
        save_tbl_file(tbl_path, enc)
    log("  %s (%d KB free space remaining)" % (out_path, alloc.free_bytes() // 1024))
    return rom, enc, errors


def cmd_build(a):
    rows = load_jsonl(a.text)
    fc = dict(path=a.font, size=a.size, index=a.font_index, dx=a.dx, dy=a.dy, width=a.width)
    rom, enc, errors = build_rom(a.rom, rows, a.out, a.config, a.tbl, fc)
    for tid, msg in errors:
        print("  ! text 0x%04X: %s" % (tid, msg))
    return 1 if errors else 0


def glyph_width(rom, top, ch, enc):
    if 0x20 <= ord(ch) < 0x7F:
        p = rom.u32(top + ord(ch) * 4)
        return rom.d[p - 0x08000000 + 5] if p else 0
    if ch in enc:
        lead, trail = enc[ch]
        g = find_glyph(rom, top, lead, trail)
        return rom.d[g + 5] if g else 0
    return 0


def cmd_check(a):
    rom = Rom(a.rom_out)
    enc = load_tbl_file(a.tbl)
    rows = load_jsonl(a.text)
    top = rom.g["font_serif"]
    bad = 0
    for r in rows:
        dst = r.get("dst")
        if not dst:
            continue
        parts = re.split(r"@0001|@0003|@0005|@0002|@0004", dst)
        w_max = 0
        for seg in parts:
            seg = _AT.sub("", seg)
            w_max = max(w_max, sum(glyph_width(rom, top, ch, enc) for ch in seg))
        miss = [ch for ch in dst if is_cjk_needed(ch) and ch not in enc]
        if w_max > a.max_width or miss:
            bad += 1
            print("0x%04X  line width %d px (>%d)%s" % (r["id"], w_max, a.max_width,
                  "  missing glyph: " + "".join(miss) if miss else ""))
    print("%d/%d texts flagged" % (bad, sum(1 for r in rows if r.get("dst"))))
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=DEFAULT_CONFIG, help="FEBuilderGBA config dir (patch2/...)")
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("info"); p.add_argument("rom"); p.set_defaults(f=cmd_info)
    p = sp.add_parser("export"); p.add_argument("rom"); p.add_argument("out")
    p.add_argument("--tbl", help="charset table to decode already-translated text"); p.set_defaults(f=cmd_export)
    p = sp.add_parser("build"); p.add_argument("rom"); p.add_argument("text"); p.add_argument("out")
    p.add_argument("--tbl", required=True, help="charset table (created/extended; keep it with your project)")
    p.add_argument("--font", default="/usr/share/fonts/opentype/unifont/unifont.otf")
    p.add_argument("--size", type=int, default=16); p.add_argument("--font-index", type=int, default=0)
    p.add_argument("--dx", type=int, default=0); p.add_argument("--dy", type=int, default=0)
    p.add_argument("--width", type=int, default=16, help="glyph advance in px (12 suits 12px fonts; text lines are laid out in this width)")
    p.set_defaults(f=cmd_build)
    p = sp.add_parser("check"); p.add_argument("rom_out"); p.add_argument("text")
    p.add_argument("--tbl", required=True); p.add_argument("--max-width", type=int, default=200)
    p.set_defaults(f=cmd_check)
    a = ap.parse_args()
    sys.exit(a.f(a) or 0)


if __name__ == "__main__":
    main()
