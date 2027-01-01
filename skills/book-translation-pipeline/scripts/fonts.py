#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""본문 글꼴(Noto Serif CJK KR, 곧 본명조)에 없는 로마자 기울임과 음역 부호, 강세 붙은 그리스어를 만들어 글꼴/에 둔다. 합본을 짜기 전에 책 폴더에서 한 번 돌린다.

  python3 fonts.py              npm에서 Source Serif 3.1.0과 Noto Serif를 받아 만든다
  python3 fonts.py <푼 폴더>     이미 받아 풀어 둔 꾸러미(source-serif-pro, @fontsource-variable/noto-serif)로 만든다

본명조의 로마자는 Source Serif를 키운 것인데 기울임이 없고 ḥ, ṣ, ĕ, ʿ 같은 글자도 없다. 굵기 축이 있는 Source Serif에서
본명조와 농도와 x높이가 같아지는 값을 골라 두 가지를 만든다. 숫자와 문장부호는 본명조의 것을 쓴다.
  글꼴/BmExt-<굵기>.ttf    바로 선 글자. 본명조에 없는 것과 빈칸만 넣는다
  글꼴/BmLatin-<굵기>.ttf  기울임. 로마자를 모두 넣는다
본명조에는 그리스어도 강세가 없는 것(α, ω)만 있고 ἀ, ῦ, ό는 없다. 없는 글자만 다른 글꼴에서 가져오면 한 낱말이 두 글꼴로 얼룩진다.
Source Serif에도 없어서, 그리스어는 강세가 없는 글자까지 모두 Noto Serif로 찍는다. 굵기와 배율은 위와 같은 방법으로 쟀다.
  글꼴/BmGreek-<굵기>.ttf  그리스어와 빈칸만 넣는다
만들지 못해도 typeset.py는 다른 세리프 글꼴로 짠다. 필요한 것: npm, pip install fonttools(weasyprint와 함께 깔린다).
"""
import glob
import os
import subprocess
import sys
import tarfile
import tempfile

try:
    from fontTools import subset
    from fontTools.merge import Merger
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import TTCollection, TTFont
    from fontTools.ttLib.scaleUpem import scale_upem
    from fontTools.varLib import instancer
except ImportError:
    sys.exit("fonttools가 없다. pip install weasyprint==70.0을 먼저 한다.")

PACKAGE, GREEK = "source-serif-pro@3.1.0", "@fontsource-variable/noto-serif@6.0.2"
# 본명조의 굵기: (Source Serif의 wght, 키우는 배율). 같은 글을 찍었을 때 잉크의 양과 x높이가 같아지게 잰 값이다.
FIT = {400: (350, 1.089), 600: (425, 1.105), 700: (525, 1.118)}
FIT_GREEK = {400: (340, 0.974, 256), 600: (430, 0.995, 253), 700: (540, 1.009, 250)}      # Noto Serif의 wght와 배율(본명조에 있는 그리스 글자 스물다섯을 찍어 쟀다), 그 굵기의 본명조 빈칸 너비
SPACE = 256      # 본명조의 빈칸 너비
LET = ([0x20, 0xA0] + list(range(0x41, 0x5B)) + list(range(0x61, 0x7B)) + [c for c in range(0xC0, 0x250) if c not in (0xD7, 0xF7)]
       + [0x2BE, 0x2BF] + list(range(0x1E00, 0x1F00)))
BELOW = {0x1E07: "b", 0x1E0F: "d", 0x1E35: "k", 0x1E6F: "t"}      # ḇ ḏ ḵ ṯ: 없으면 글자 아래에 줄을 그어 만든다


def scale_kern(t, k):
    for lk in t.LookupList.Lookup:
        for sub in lk.SubTable:
            sub = getattr(sub, "ExtSubTable", sub)
            if sub.LookupType != 2:
                continue
            recs = [r for ps in sub.PairSet for r in ps.PairValueRecord] if sub.Format == 1 else [c2 for c1 in sub.Class1Record for c2 in c1.Class2Record]
            for r in recs:
                for v in (r.Value1, r.Value2):
                    for a in ("XAdvance", "XPlacement"):
                        if v and hasattr(v, a):
                            setattr(v, a, round(getattr(v, a) * k))


def body_font():
    """본명조 보통 굵기에 들어 있는 글자들과, 줄 높이를 정하는 값, 기준선 표"""
    p = subprocess.run(["fc-match", "-f", "%{file}", "Noto Serif CJK KR:style=Regular"], capture_output=True, text=True).stdout
    if "NotoSerifCJK" not in p:
        sys.exit("본명조(Noto Serif CJK KR)가 없다. apt-get install -y fonts-noto-cjk fonts-noto-cjk-extra")
    fs = TTCollection(p).fonts if p.endswith(".ttc") else [TTFont(p)]
    f = next((f for f in fs if "KR" in (f["name"].getDebugName(1) or "")), fs[0])
    h, o, e = f["hhea"], f["OS/2"], f["head"].unitsPerEm / 1000
    return set(f.getBestCmap()), [round(v / e) for v in (h.ascent, h.descent, h.lineGap, o.sTypoAscender, o.sTypoDescender, o.sTypoLineGap, o.usWinAscent, o.usWinDescent)], f["BASE"] if "BASE" in f else None


def make(path, wght, k, out, have, box):
    f = instancer.instantiateVariableFont(TTFont(path), {"wght": wght})
    cm, gs = f.getBestCmap(), f.getGlyphSet()
    under = {}
    for u, base in BELOW.items():
        if u in cm:
            continue
        low = 0x331 if 0x331 in cm else 0xAF
        b, m = BoundsPen(gs), BoundsPen(gs)
        gs[cm[ord(base)]].draw(b)
        gs[cm[low]].draw(m)
        under[u] = (cm[ord(base)], (b.bounds[0] + b.bounds[2] - m.bounds[0] - m.bounds[2]) / 2, 0 if low == 0x331 else -110 - m.bounds[3])
    mark = cm.get(0x331) or cm[0xAF]
    opt = subset.Options()
    opt.layout_features, opt.name_IDs, opt.notdef_outline, opt.hinting, opt.glyph_names = ["kern", "liga", "ccmp"], ["*"], True, False, True
    s = subset.Subsetter(opt)
    s.populate(unicodes=[u for u in LET if u not in have or u in (0x20, 0xA0)], glyphs=[mark] + [v[0] for v in under.values()])
    s.subset(f)
    gs, order, new, adv = f.getGlyphSet(), list(f.getGlyphOrder()), {}, {}

    def draw(pen, g, dx=0.0, dy=0.0):
        rec = DecomposingRecordingPen(gs)          # 합성 글리프는 풀어서 그린다
        gs[g].draw(rec)
        rec.replay(TransformPen(pen, (k, 0, 0, k, dx * k, dy * k)))

    for g in order:
        pen = TTGlyphPen(None)
        draw(pen, g)
        new[g], adv[g] = pen.glyph(), round(f["hmtx"][g][0] * k)
    for u, (base, dx, dy) in under.items():
        pen, g = TTGlyphPen(None), f"uni{u:04X}.made"
        draw(pen, base)
        draw(pen, mark, dx, dy)
        new[g], adv[g] = pen.glyph(), adv[base]
        order.append(g)
        for t in f["cmap"].tables:
            if t.isUnicode():
                t.cmap[u] = g
    for u in (0x20, 0xA0):
        if u in f.getBestCmap():
            adv[f.getBestCmap()[u]] = SPACE        # 빈칸 너비를 본명조와 같게 해 양끝 맞춤이 고르게 한다
    f.setGlyphOrder(order)
    f["glyf"].glyphOrder, f["glyf"].glyphs = order, new
    for g in order:
        x = new[g]
        if x.numberOfContours:
            x.recalcBounds(f["glyf"])
        f["hmtx"][g] = (adv[g], getattr(x, "xMin", 0) or 0)
    if "GPOS" in f:
        scale_kern(f["GPOS"].table, k)
    for t in ("GDEF", "STAT", "MVAR", "HVAR", "avar", "gasp", "DSIG"):
        if t in f:
            del f[t]
    finish(f, out, box)


def finish(f, out, box):
    """이름과 굵기를 적고, 줄 높이를 정하는 값을 본명조와 같게 해 기울임이나 그리스어가 든 줄만 벌어지지 않게 한다."""
    for r in f["name"].names:
        if r.nameID in (1, 4, 16):
            r.string = os.path.basename(out).split("-")[0]
        if r.nameID == 6:
            r.string = os.path.basename(out)[:-4]
    h, o = f["hhea"], f["OS/2"]
    h.ascent, h.descent, h.lineGap, o.sTypoAscender, o.sTypoDescender, o.sTypoLineGap, o.usWinAscent, o.usWinDescent = box
    o.usWeightClass = int("".join(c for c in os.path.basename(out) if c.isdigit()))
    f.save(out)


def greek(parts, wght, k, space, out, box, base):
    """그리스어만 든 글꼴. 꾸러미에는 기본 글자와 강세 붙은 글자가 두 파일로 나뉘어 있다. 나뉜 채로 쓰면 PDF에서 두 파일의 글자가 뒤섞이므로 하나로 합친다."""
    with tempfile.TemporaryDirectory() as d:
        for i, p in enumerate(parts):
            f = instancer.instantiateVariableFont(TTFont(p), {"wght": wght})
            f.flavor = None
            opt = subset.Options()
            opt.layout_features, opt.name_IDs, opt.notdef_outline, opt.hinting = [], ["*"], True, False
            s = subset.Subsetter(opt)
            s.populate(unicodes=[u for u in f.getBestCmap() if 0x370 <= u < 0x400 or 0x1F00 <= u < 0x2000])
            s.subset(f)
            for t in ("GDEF", "GSUB", "GPOS", "STAT", "MVAR", "HVAR", "avar", "gasp", "DSIG"):
                if t in f:
                    del f[t]
            f.save(os.path.join(d, f"{i}.ttf"))
        f = Merger().merge([os.path.join(d, f"{i}.ttf") for i in range(len(parts))])
    e = f["head"].unitsPerEm
    scale_upem(f, round(e * k))
    f["head"].unitsPerEm = e                   # 글자만 k배가 된다
    f.setGlyphOrder(f.getGlyphOrder() + ["space"])          # 맨 앞에 두는 글꼴이라 빈칸은 모두 여기서 찾는다. 없으면 그리스어가 든 줄의 양끝이 맞지 않고, 너비가 다르면 책 전체가 달라진다
    f["glyf"].glyphs["space"], f["hmtx"]["space"] = TTGlyphPen(None).glyph(), (round(space * e / 1000), 0)
    for t in f["cmap"].tables:
        t.cmap.update({0x20: "space", 0xA0: "space"})
    # 아래 둘이 본명조와 다르면 그리스어가 든 줄의 간격만 벌어진다: 줄 높이를 다른 칸에서 읽으라는 표시와, 한글 뒤에 올 때 쓰는 기준선 표
    f["OS/2"].fsSelection &= ~(1 << 7)
    if base:
        f["BASE"] = base
    finish(f, out, [round(v * e / 1000) for v in box])


def fetch(d, package, want):
    """npm 꾸러미를 받아 글꼴 파일만 d에 푼다. 꾸러미 안의 스크립트는 돌리지 않는다. 받지 못하면 까닭을 돌려준다."""
    with tempfile.TemporaryDirectory() as z:
        r = subprocess.run(["npm", "pack", package, "--silent"], cwd=z, capture_output=True, text=True)
        got = glob.glob(os.path.join(z, "*.tgz"))
        if not got:
            return f"{package}를 받지 못했다. 네트워크 설정에서 npm이 막혀 있는지 본다.\n{r.stderr[-300:]}"
        with tarfile.open(got[0]) as t:
            for m in t.getmembers():
                if m.isfile() and want(m.name):
                    m.name = os.path.basename(m.name)
                    t.extract(m, d)
    return ""


def main(src=None):
    have, box, base = body_font()
    os.makedirs("글꼴", exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        given = src
        if not given:
            bad = fetch(d, PACKAGE, lambda n: n.endswith(".ttf") and "/VAR/" in n)
            if bad:
                sys.exit(bad)
            src = d
        for it, name in (("Roman", "BmExt"), ("Italic", "BmLatin")):
            p = glob.glob(os.path.join(src, "**", f"SourceSerifVariable-{it}.ttf"), recursive=True)
            if not p:
                sys.exit(f"{src}에 SourceSerifVariable-{it}.ttf가 없다.")
            for w, (wght, k) in FIT.items():
                make(p[0], wght, k, os.path.join("글꼴", f"{name}-{w}.ttf"), have if it == "Roman" else frozenset(), box)
        print("글꼴/에 BmExt와 BmLatin을 만들었다.")
        names = [f"noto-serif-{x}-wght-normal.woff2" for x in ("greek", "greek-ext")]
        bad = "" if given else fetch(d, GREEK, lambda n: os.path.basename(n) in names)
        p = [next(iter(glob.glob(os.path.join(src, "**", n), recursive=True)), None) for n in names]
        if None in p:          # 그리스어가 없는 책이면 없어도 된다
            return print("그리스어 글꼴(BmGreek)은 만들지 못했다. 강세 붙은 그리스어가 나오는 책이면 글자가 얼룩지게 찍힌다. " + (bad or f"{src}에 {names[0]}이 없다."))
        for w, (wght, k, space) in FIT_GREEK.items():
            greek(p, wght, k, space, os.path.join("글꼴", f"BmGreek-{w}.ttf"), box, base)
    print("글꼴/에 BmGreek을 만들었다.")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    main(*sys.argv[1:2])
