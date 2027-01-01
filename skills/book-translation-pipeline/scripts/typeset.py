#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""합본 조판. 책 폴더(책.json이 있는 곳)에서 돌린다. 이 파일 옆에 tool.py를 둔다.

  python3 typeset.py [출력.pdf] [--names "찾을 이름,다른 꼴"]     책 전체
  python3 typeset.py 맛보기.pdf --partial                        앞붙이 없이, 지금까지 옮긴 데만

읽는 것  책.json, 환경.md의 ‘옮긴이’, 작업/uNN.md와 작업/검토/의 고침(적용해서 쓴다), 작업/앞뒤.md(본문 앞뒤의 쪽), 원문/참고문헌.txt(책 끝) 또는 원문/참고문헌_NN.txt(그 장 끝), 그림/, 글꼴/
하는 일  원서의 주와 역주를 그 쪽 아래에 두고, 긴 주는 다음 쪽으로 나눈다. 원서 쪽이 바뀌는 자리에 ‘원문 N쪽’을 넣고, 장은 새 쪽에서 시작한다.
         다 짜면 눈으로 볼 쪽을 ‘확인할 것’으로 알린다.
필요한 것 pip install weasyprint==70.0 pymupdf lxml, 본문 글꼴 Noto Serif CJK KR(본명조와 같은 글꼴).
         fonts.py를 돌려 두면 로마자 기울임과 음역 부호까지 본문과 어울리게 나온다. 돌리지 않아도 짠다.
WeasyPrint 70.0에서 확인했다. 다른 판에서는 긴 주가 나뉘지 않고 통째로 다음 쪽으로 넘어갈 수 있다.
--names에 사용자의 이름을 주면 원고에서 찾아 알린다. 이름은 파일에 적어 두지 않는다.
"""
import argparse
import csv
import datetime
import html as H
import importlib.util
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True          # 책 폴더에 __pycache__를 남기지 않는다
_s = importlib.util.spec_from_file_location("tool", os.path.join(HERE, "tool.py"))
T = importlib.util.module_from_spec(_s)
_s.loader.exec_module(T)
FRONT = None                            # 본문 앞뒤의 쪽이 있으면 front.py를 불러 둔다

ORG = r"\(((?:[^()]|\([^()]*\))*[^\W\d_가-힣](?:[^()]|\([^()]*\))*)\)"      # 원제. 안에 괄호가 한 겹 더 있어도 가려낸다
UP = T.UP
BOOK, PIC, WORKS = {}, {}, []
ANY = False                             # --any-engine: 긴 주를 나누지 못하는 WeasyPrint로도 짠다


def esc(s):
    return H.escape(re.sub(r"[\u2000-\u200a\u202f\u205f]", " ", str(s or "")), quote=True)      # 글꼴에 없는 빈칸은 보통 빈칸으로


# ───────── 원고 → HTML ─────────
def glue_calls(parts):
    """주 번호가 줄 첫머리로 떨어지지 않게 앞 글자와 묶는다. parts는 (종류, html): t 글, k·em 강조, n 주."""
    wrap, out, i = {"t": ("", ""), "n": ("", ""), "k": ('<span class="k">', "</span>"), "em": ("<em>", "</em>")}, [], 0
    while i < len(parts):
        kind, h = parts[i]
        j = i + 1
        while j < len(parts) and parts[j][0] == "n":
            j += 1
        tail, (o, c) = "".join(x for _, x in parts[i + 1:j]), wrap[kind]
        m = re.search(r"(?:[가-힣]{1,2}[^\s가-힣;&]*|[^\s가-힣;&]{1,16})$", h) if kind != "n" else None
        if tail and m:
            a, b = h[:m.start()], m.group(0)
            out.append((o + a + c if a else "") + f'<span class="w">{o}{b}{c}{tail}</span>')
        else:
            out.append(o + h + c + tail)
        i = j
    return "".join(out)


def inline(text, fns, tn, fn_ok=True):
    out, pos = [], 0

    def txt(x):
        if x:
            out.append(("t", re.sub(r"(?<=\S)·", "\u2060·", esc(x))))      # 가운뎃점이 줄 첫머리에 오지 않게 한다
    for m in re.finditer(r"\[역주:[ \t]*([^\]]*)\]|" + UP + r"|\*([^*\n]+)\*", text):
        txt(text[pos:m.start()])
        t = m.group(0)
        if t.startswith("[역주:"):
            if fn_ok:
                tn[0] += 1
                out.append(("n", f'<span class="tnc" id="tnc{tn[0]}"></span><span class="tn" data-mark="{{M{tn[0]}}}">{esc(m.group(1))}</span>'))
            else:
                out.append(("t", f" [역주: {esc(m.group(1))}]"))
        elif t[0] in T.SUPS:
            n = t.translate(T.SUP2D)
            if fn_ok and fns and n in fns:
                out.append(("n", f'<span class="fn" data-n="{n}">{fns.pop(n)}</span>'))
            else:
                out.append(("n", f'<sup class="nref">{n}</sup>'))
        else:
            k = esc(m.group(2))
            out.append(("k" if T.HANGUL.search(k) else "em", k))
        pos = m.end()
    txt(text[pos:])
    return glue_calls(out)


def words(s):
    """제목에서 낱말 가운데가 끊기지 않게 한다. s는 이미 HTML로 바뀐 글이다."""
    return " ".join(f'<span class="w">{w}</span>' if "<" not in w else w for w in s.split(" "))


def split_org(raw):
    """'제목 (원제)¹' → 제목¹, 원제"""
    raw = re.sub(r"(\s*" + ORG + ")(" + UP + r")\s*$", r"\3\1", raw)
    m = re.match(r"^(.*?)\s*" + ORG + r"\s*$", raw)
    return (m.group(1), m.group(2)) if m else (raw, "")


def head(raw, label, tn, fns):
    """'# 제목: 부제 (원제)' → 머리표, 제목, 부제, 원제. 제목 끝에 달린 주 번호는 각주로 단다."""
    def note(x):
        m = re.search("(" + UP + r")\s*$", x)
        if not m:
            return x, ""
        n = m.group(1).translate(T.SUP2D)
        return x[:m.start()], f'<span class="fn" data-n="{n}">{fns.pop(n)}</span>' if fns and n in fns else f'<sup class="nref">{n}</sup>'

    ko, org = split_org(T.TN.sub("", raw))
    if label and re.match(re.escape(label) + r"[:.]?\s", ko):
        ko = re.sub("^" + re.escape(label) + r"[:.]?\s*", "", ko)
    if ko == label:
        label = ""
    main, _, sub = ko.partition(": ")
    (main, n1), (sub, n2) = note(main), note(sub)
    text = T.plain(f"{label} {main}".strip())
    h = (f'<h1 class="chap" data-short="{esc(text)}">' + (f'<span class="lab">{esc(label)}</span>' if label else "")
         + f'<span class="tit">{words(inline(main, None, tn, False))}{n1}</span>'
         + (f'<span class="subt">{words(inline(sub, None, tn, False))}{n2}</span>' if sub else "")
         + (f'<span class="org">{inline(org, None, tn, False)}</span>' if org else "") + "</h1>")
    return h, (label, T.plain(main + (": " + sub if sub else "")))


def picture(b, fns, tn):
    """'! 그림 1.1 설명문'. 번호로 그림/목록.tsv에서 파일과 원서에서의 너비를 찾는다."""
    no = next((k for k in sorted(PIC, key=len, reverse=True) if re.match(re.escape(k) + r"(?!\d)", b)), None)
    r = PIC.get(no, {})
    f = os.path.abspath(os.path.join("그림", r["파일"])) if r.get("파일") else ""
    if not f or not os.path.exists(f):
        print(f"확인할 것: ‘{b[:30]}’의 그림이 그림/에 없어 설명문만 실린다")
        f = ""
    cap = re.sub(r"^쪽\d+-\d+\s*", "", b)                      # 설명문이 없는 그림의 번호는 찍지 않는다
    img = f'<img src="file://{esc(f)}" style="max-width: {r.get("너비") or 78}%; max-height: 150mm">' if f else ""
    return f'<div class="fig">{img}' + (f"<p>{inline(cap, fns, tn)}</p>" if cap else "") + "</div>"


def grid(b, fns, tn):
    """'| 가 | 나 |' 줄들을 표로 짠다. 둘째 줄이 |---|이면 첫 줄이 머리다."""
    rows = [[c.strip() for c in l.strip().strip("|").split("|")] for l in b.split("\n") if l.strip()]
    top = len(rows) > 1 and all(re.fullmatch(r":?-+:?", c) for c in rows[1])
    rows = rows[:1] + rows[2:] if top else rows
    cell = lambda c, k: f"<{k}>{inline(c, fns, tn)}</{k}>"
    return "<table>" + "".join("<tr>" + "".join(cell(c, "th" if top and i == 0 else "td") for c in r) + "</tr>" for i, r in enumerate(rows)) + "</table>"


def md_html(md, tn, label="", marks=True):
    out, title = [], None
    for lab, seg in T.pages(md):
        fns = {n: inline(x, None, tn, False) for n, x in T.notes(seg).items()}
        src, hb = f'<p class="src">원문 {esc(lab)}쪽</p>' if lab and marks else "", []
        for b in T.blocks(seg):
            if b.startswith("# "):
                h, title_ = head(b[2:], label, tn, fns)
                title = title or title_
                hb.append(h)
                continue
            if b.startswith("@ "):
                hb.append('<p class="by">' + ", ".join(f'<span class="w">{inline(x, None, tn, False)}</span>' for x in b[2:].split(", ")) + "</p>")
                continue
            if src:
                hb.append(src)
                src = ""
            if b.startswith("! "):
                hb.append(picture(b[2:].strip(), fns, tn))
            elif re.match("###? ", b):                # ##은 원서의 차례에도 오른 소제목, ###은 그 아래 단계
                ko, org = split_org(T.TN.sub("", b.lstrip("#").strip()))
                hb.append(f'<h2 class="sub{" low" if b.startswith("### ") else ""}">{inline(ko, fns, tn)}' + (f' <span class="org">{inline(org, None, tn, False)}</span>' if org else "") + "</h2>")
            elif b.startswith(">"):
                q = re.sub(r"^>[ \t]?", "", b, flags=re.M)
                ps = ["<br>".join(inline(re.sub(r"\s*\n\s*", " ", l), fns, tn) for l in re.split(r"[ \t]{2,}\n", p)) for p in re.split(r"\n\s*\n", q) if p.strip()]
                hb.append("<blockquote>" + "".join(f"<p>{p}</p>" for p in ps) + "</blockquote>")
            elif b.startswith("|"):
                hb.append(grid(b, fns, tn))
            elif re.fullmatch(r"(?:\*\s*){3,}|-{3,}", b):
                hb.append('<p class="brk">＊　＊　＊</p>')
            else:
                hb.append(f"<p>{inline(b.replace(chr(10), ' '), fns, tn)}</p>")
        rest = "".join(f'<span class="fn" data-n="{k}">{v}</span>' for k, v in fns.items())
        if rest and hb:
            print(f"확인할 것: 원문 {lab}쪽에 부르는 자리가 없는 주 {sorted(fns, key=int)}")
            hb[-1] = re.sub(r"</p>(?=(</blockquote>)?$)", lambda m: rest + "</p>", hb[-1])
        out.append("".join(hb) + src)
    return "".join(out), title


def glue_last_words(html):
    """문단과 주의 마지막 낱말을 묶어, 끝줄에 ‘다.’ 같은 한두 글자만 남지 않게 한다."""
    try:
        from lxml import etree, html as LH
    except ImportError:
        return html
    root = LH.fragment_fromstring(html, create_parent="div")

    def is_note(e):
        return e.tag == "span" and (e.get("class") or "") in ("fn", "tn")

    def slots(e):
        yield (e, "text")
        for c in e:
            if not is_note(c) and isinstance(c.tag, str):
                yield from slots(c)
            yield (c, "tail")

    for e in root.iter("p"):
        if not e.get("class") and any(is_note(c) and len("".join(c.itertext())) >= 480 for c in e.iter("span")):
            e.set("class", "long")
    for e in list(root.iter("p", "span")):
        if not (is_note(e) or (e.tag == "p" and e.get("class") in (None, "long"))):
            continue
        last = None
        for n, kind in slots(e):
            s = getattr(n, kind)
            if s and s.strip():
                last = (n, kind)
        if not last:
            continue
        n, kind = last
        s = getattr(n, kind)
        m = re.search(r"(\S+)(\s*)$", s)
        w = m.group(1)
        if not T.HANGUL.search(w):             # ‘(Smith 2004, 5)’의 ‘5)’만 끝줄에 남지 않게 앞 낱말과 묶는다
            m = re.search(r"(\S{1,9} \S{1,3})(\s*)$", s)
            w = m.group(1) if m else ""
        if not 2 <= len(w) <= 16:
            continue
        g = etree.Element("span")
        g.set("class", "w")
        g.text, g.tail = w, m.group(2)
        setattr(n, kind, s[: m.start()])
        if kind == "text":
            n.insert(0, g)
        else:
            par = n.getparent()
            par.insert(par.index(n) + 1, g)
    return re.sub(r"^<div>|</div>$", "", LH.tostring(root, encoding="unicode"))


# ───────── 판면 ─────────
def fonts():
    """본문은 Noto Serif CJK KR. fonts.py가 만든 글꼴이 글꼴/에 있으면 로마자 기울임(BmLatin)과 음역 부호(BmExt), 그리스어(BmGreek)를 거기서 쓴다."""
    fam = "'Noto Serif CJK KR', 'Source Han Serif K', 'Source Han Serif KR', 'Noto Serif KR'"
    try:
        got = subprocess.run(["fc-list", ":lang=ko", "family"], capture_output=True, text=True).stdout
        if not re.search(r"Noto Serif CJK KR|Source Han Serif|Noto Serif KR", got):
            print("확인할 것: 본명조(Noto Serif CJK KR)가 없어 다른 글꼴로 짠다. apt-get install -y fonts-noto-cjk fonts-noto-cjk-extra")
    except FileNotFoundError:
        pass
    path = lambda n, w: os.path.abspath(os.path.join("글꼴", f"{n}-{w}.ttf"))
    made = lambda n: all(os.path.exists(path(n, w)) for w in (400, 600, 700))
    face = lambda n, s="normal": "".join(f"@font-face {{ font-family: '{n}'; font-weight: {w}; font-style: {s}; src: url('file://{path(n, w)}'); }}\n" for w in (400, 600, 700))
    css, gr = (face("BmGreek"), "'BmGreek', ") if made("BmGreek") else ("", "")          # 그리스어만 든 글꼴이라 맨 앞에 두어도 다른 글자는 본문 글꼴로 간다
    if made("BmExt") and made("BmLatin"):
        return css + face("BmExt") + face("BmLatin", "italic"), f"{gr}{fam}, 'BmExt', serif", f"{gr}'BmLatin', {fam}, 'BmExt', serif"
    return css, f"{gr}{fam}, 'Noto Serif', 'DejaVu Serif', serif", f"{gr}'Source Serif 4', 'Noto Serif', 'Liberation Serif', 'DejaVu Serif', {fam}, serif"


def facestyle():
    """글꼴만 정하는 CSS. 앞뒤 쪽(front.py)도 같은 글꼴로 짠다."""
    face, fam, em = fonts()
    return face + f"""
html {{ font-family: {fam}; font-weight: 400; font-feature-settings: "halt"; }}
body {{ margin: 0; }}
.fl em.la {{ font-family: {em}; }}
"""


def css():
    face, fam, em = fonts()
    hd, (w, h) = "font-size: 8pt; color: #222;", BOOK["판형"]
    mm = lambda pt: pt * 25.4 / 72
    side, top, foot = min(24, max(14, mm(w) * 0.141)), min(25, max(16, mm(h) * 0.098)), min(23, max(15, mm(h) * 0.09))
    none = "@top-left { content: none; } @top-center { content: none; } @top-right { content: none; }"
    return face + f"""
@page {{ size: {w}pt {h}pt; margin: {top:.1f}mm {side:.1f}mm {foot:.1f}mm;
  @footnote {{ border-top: 0.4pt solid #777; border-clip: 24mm; padding-top: 1.4mm; margin-top: 3.2mm; }} }}
@page front {{ {none} }}
@page chap:left {{ @top-left {{ content: counter(page); {hd} }} @top-center {{ content: "{BOOK['제목'].replace(chr(34), chr(39))}"; {hd} letter-spacing: 0.06em; }} }}
@page chap:right {{ @top-center {{ content: string(chap); {hd} letter-spacing: 0.04em; }} @top-right {{ content: counter(page); {hd} }} }}
@page chap:blank {{ {none} }}
@page :nth(1 of chap) {{ {none} @bottom-center {{ content: counter(page); {hd} }} }}
html {{ font-family: {fam}; font-size: 9.9pt; line-height: 1.8; font-weight: 400; font-feature-settings: "halt"; }}
body {{ margin: 0; }}
p {{ margin: 0; text-indent: 1em; text-align: justify; overflow-wrap: break-word; orphans: 1; widows: 2; }}
section {{ display: block; }}
section.front {{ page: front; break-before: page; }}
section.front p {{ text-indent: 0; }}
section.chapter {{ page: chap; break-before: page; }}

h1, h2 {{ font-weight: 600; word-break: keep-all; break-after: avoid; }}
h1.chap {{ text-align: center; margin: 16mm 4mm 9mm; line-height: 1.5; string-set: chap attr(data-short); bookmark-level: 1; bookmark-label: attr(data-short); }}
h1 .lab {{ display: block; font-size: 10.5pt; letter-spacing: 0.14em; margin-bottom: 3.4mm; }}
h1 .tit {{ display: block; font-size: 15pt; }}
h1 .subt {{ display: block; font-size: 11.2pt; margin-top: 1.6mm; }}
h1 .org {{ display: block; font-size: 8.6pt; font-weight: 400; line-height: 1.45; margin-top: 2.6mm; color: #333; }}
p.part {{ text-align: center; text-indent: 0; font-size: 9.5pt; letter-spacing: 0.12em; margin-top: 8mm; }}
p.by {{ text-align: center; text-indent: 0; font-size: 9.2pt; line-height: 1.65; margin: -3.5mm 6mm 11mm; word-break: keep-all; }}
h2.sub {{ font-size: 11.2pt; line-height: 1.5; margin: 8mm 0 3.4mm; bookmark-level: 2; }}
h2.low {{ font-size: 10.2pt; margin: 6mm 0 2.6mm; bookmark-level: 3; }}
h2.sub .org {{ display: block; font-size: 8.2pt; font-weight: 400; line-height: 1.4; margin-top: 0.8mm; color: #333; }}
h2.wc {{ font-size: 10.6pt; margin: 11mm 0 3mm; bookmark-level: 2; }}

.w {{ white-space: nowrap; }}
p.long {{ widows: 1; }}
p.src {{ text-align: right; text-indent: 0; font-size: 6.8pt; color: #777; line-height: 1; margin: 1.4mm 0 0.8mm; break-after: avoid; }}
p.brk {{ text-align: center; text-indent: 0; margin: 3mm 0; }}
blockquote {{ margin: 2.6mm 0 2.6mm 7mm; font-size: 0.93em; line-height: 1.76; }}
blockquote p {{ text-indent: 0; }}
.fn, .tn {{ white-space: normal; word-break: normal; letter-spacing: normal; color: #000; float: footnote; footnote-policy: line; font-size: 7.8pt; line-height: 1.64; text-indent: 0; text-align: justify; font-weight: 400; }}
.fn::footnote-call {{ content: attr(data-n); font-size: 0.66em; vertical-align: super; line-height: 0; }}
.fn::footnote-marker {{ content: attr(data-n) "  "; }}
.tn::footnote-call {{ content: attr(data-mark); font-size: 0.8em; vertical-align: super; line-height: 0; }}
.tn::footnote-marker {{ content: attr(data-mark) " "; }}
sup.nref {{ font-size: 0.66em; line-height: 0; vertical-align: super; }}
em {{ font-style: italic; font-family: {em}; }}
.k {{ font-weight: 600; }}
h1 .k, h2 .k {{ font-weight: 700; }}
.fig {{ margin: 4mm 0; text-align: center; break-inside: avoid; }}
.fig p {{ text-indent: 0; text-align: center; font-size: 8.6pt; line-height: 1.5; margin-top: 1.5mm; }}
table {{ border-collapse: collapse; margin: 4mm auto; font-size: 8.8pt; line-height: 1.55; }}
th, td {{ border-top: 0.4pt solid #777; border-bottom: 0.4pt solid #777; padding: 1mm 2mm; text-align: left; vertical-align: top; }}
th {{ font-weight: 600; }}
p.wc {{ text-indent: -5mm; padding-left: 5mm; font-size: 8.2pt; line-height: 1.5; margin-bottom: 0.9mm; text-align: left; break-inside: avoid; }}

.half {{ margin-top: 60mm; text-align: center; font-size: 13pt; letter-spacing: 0.05em; }}
.ttit {{ margin-top: 42mm; text-align: center; font-size: 21pt; font-weight: 600; line-height: 1.45; word-break: keep-all; }}
.tsub {{ margin-top: 4mm; text-align: center; font-size: 11pt; word-break: keep-all; }}
.tby {{ margin-top: 16mm; text-align: center; font-size: 10pt; line-height: 1.9; word-break: keep-all; }}
.tfoot {{ margin-top: 40mm; text-align: center; font-size: 8.6pt; }}
.colo {{ padding-top: {max(20, mm(h) * 0.38):.0f}mm; font-size: 8pt; line-height: 1.65; }}
.colo p {{ margin-bottom: 1.8mm; text-align: left; }}
.toch {{ text-align: center; font-size: 13pt; letter-spacing: 0.3em; margin: 8mm 0; text-indent: 0.3em; }}
section.front p.part {{ text-align: left; font-size: 9.6pt; font-weight: 600; letter-spacing: 0; margin: 5mm 0 1mm; }}
table.toc {{ width: 100%; margin: 0; font-size: 9.6pt; line-height: 1.5; }}
table.toc td {{ border: none; padding: 1mm 0; }}
table.toc td.tl {{ width: 1%; white-space: nowrap; padding-right: 4mm; }}
table.toc p {{ text-align: left; word-break: keep-all; }}
table.toc a {{ color: inherit; text-decoration: none; }}
table.toc a::after {{ content: leader(' . ') target-counter(attr(href), page); }}
table.toc .ta {{ font-size: 8.2pt; color: #444; }}
""" + (f"@page fac {{ margin: 0; {none} }}\n.fl em.la {{ font-family: {em}; }}\n{FRONT.CSS}" if FRONT else "")


# ───────── 각주 엔진 ─────────
NOTE_HEAD, NOTE_TAIL, NOTE_MIN = 1, 1, 3      # 나눈 각주가 앞쪽과 뒤쪽에 적어도 몇 줄 있어야 하는가, 몇 줄짜리부터 나누는가
SPLITS = []


def cut_boxes(children, stack):
    """글상자들을 stack 자리에서 둘로 나눈다. 글 안의 자리는 UTF-8 바이트로 센다."""
    from weasyprint.formatting_structure import boxes
    (i, sub), = stack.items()
    before, after, c = list(children[:i]), list(children[i + 1:]), children[i]
    if sub is None:
        after.insert(0, c)
    elif isinstance(c, boxes.TextBox):
        (k, _), = sub.items()
        raw = c.text.encode()
        a, b = raw[:k].decode(), raw[k:].decode()
        if a:
            before.append(c.copy_with_text(a))
        if b:
            after.insert(0, c.copy_with_text(b))
    else:
        a, b = cut_boxes(c.children, sub)
        if a:
            before.append(c.copy_with_children(a))
        if b:
            after.insert(0, c.copy_with_children(b))
    return before, after


def note_text(bs):
    from weasyprint.formatting_structure import boxes
    return "".join(b.text if isinstance(b, boxes.TextBox) else note_text(b.children) if hasattr(b, "children") else "" for b in bs)


def split_note(context, box, child, footnote, new_children, page_is_empty, bottom, line_h, bottom_space, resume_at, fls, fst, line):
    """이 줄의 각주가 다 들어가지 않을 때, 들어가는 데까지만 이 쪽에 싣는다. 나누었거나 다음 쪽으로 넘기고 줄은 두어도 되면 True."""
    from math import inf
    from weasyprint.formatting_structure import build
    from weasyprint.layout.block import block_level_layout
    from weasyprint.layout.inline import iter_line_boxes
    if footnote.style["footnote_policy"] != "line" or context.in_column:
        return False
    if context.reported_footnotes:
        if getattr(context.reported_footnotes[-1], "_line", None) != id(line):
            return False
        context.report_footnote(footnote)      # 같은 줄의 앞 주가 나뉘었으면, 뒤의 주는 그 나머지 다음에 싣는다
        footnote._line = id(line)
        return True
    if getattr(footnote, "_cont", False):
        return False
    rest = []        # 이 줄 뒤로 몇 줄을 더 이 쪽에 두어야 문단의 첫머리나 끝이 한 줄만 남지 않는가
    if resume_at is not None:
        for ln, _ in iter_line_boxes(context, child, bottom, bottom_space, resume_at, box, [], [], fls, fst):
            rest.append(any(getattr(d, "footnote", None) is not None for d in ln.descendants()))
            if len(rest) > 4:
                break
    have, extra = len(new_children) + 1, None
    for need in (2, box.style["widows"]):      # 끝줄 하나만 넘어가지 않는 자리를 먼저 찾고, 없으면 하나가 넘어가더라도 나눈다
        for e in range(0, len(rest) + 1):
            if any(rest[:e]):
                break
            left = len(rest) - e
            if (have + e >= box.style["orphans"] or page_is_empty) and (left == 0 or left >= need):
                extra = e
                break
        if extra is not None:
            break
    if extra is None:
        return False
    limit = bottom + extra * line_h
    context.current_page_footnotes.remove(footnote)
    context._update_footnote_area()
    area = context.current_footnote_area.deepcopy()
    area.children = [footnote]
    area = build.create_anonymous_boxes(area.deepcopy())
    line_box, = area.children[0].children
    laid = block_level_layout(context, area, -inf, None, context.current_footnote_area.page)[0].children[0]
    n = len(laid.children)
    if n < NOTE_MIN:
        n = 0
    page = context.current_footnote_area.page
    most = int((page.height - 3 * line_h - 20) / max(laid.children[0].height, 1)) if n else 0      # 다음 쪽에 들어갈 수 있는 줄 수
    for k in range(n - NOTE_TAIL, max(NOTE_HEAD, n - most) - 1, -1):
        a, b = cut_boxes(line_box.children, laid.children[k - 1].resume_at)
        first, tail = footnote.copy_with_children(a), footnote.copy_with_children(b)
        first.style = footnote.style.copy()
        first.style["text_align_last"] = "justify"
        tail._cont = True
        tail._line = id(line)
        context.current_page_footnotes.append(first)
        context._update_footnote_area()
        if not context.overflows_page(bottom_space, limit):
            assert note_text(a) + note_text(b) == note_text(line_box.children)
            context.reported_footnotes.append(tail)
            footnote._parts = (first, tail)
            SPLITS.append((context.current_page, footnote.element.get("data-n") or "*"))
            return True
        context.current_page_footnotes.remove(first)
        context._update_footnote_area()
    context.current_page_footnotes.append(footnote)
    context._update_footnote_area()
    return False


def patch_engine():
    """WeasyPrint의 각주 배치를 바로잡는다. ① 각주 자리 높이의 소수점 오차 ② 문단 첫 줄을 지키려고 각주를 넘기는 일 ③ 긴 각주 나누기."""
    import inspect
    import textwrap
    import weasyprint
    import weasyprint.layout as L
    if getattr(L, "_split_notes", False):
        return
    L._split_notes = True
    import weasyprint.layout.block as B
    source = lambda o, k: inspect.getsource(getattr(o, k)) if hasattr(o, k) else ""          # 판이 달라 그 함수가 없으면 아래에서 걸린다
    s = textwrap.dedent(source(L.LayoutContext, "_update_footnote_area"))
    one = s.replace("last_child_bottom > footnote_area_bottom", "last_child_bottom > footnote_area_bottom + 0.05")
    t = source(B, "_linebox_layout")
    two = t.replace("report = not context.in_column and can_break_now and not could_break_before", "report = False")
    three = two.replace("""                if overflow:
                    context.report_footnote(footnote)
""", """                if overflow and split_note(
                        context, box, child, footnote, new_children, page_is_empty,
                        new_position_y + offset_y, line.height, bottom_space, resume_at,
                        first_letter_style, first_line_style, line):
                    continue
                if overflow:
                    context.report_footnote(footnote)
""")
    if one == s or two == t or three == two:
        say = f"WeasyPrint {weasyprint.__version__}에서는 긴 주를 나누지 못한다. pip install weasyprint==70.0 --break-system-packages를 하고 다시 짠다."
        if not ANY:
            sys.exit(say + " 70.0을 깔 수 없는 환경이면 --any-engine을 붙여 짜고, 긴 주가 있는 쪽을 모두 눈으로 본다.")
        return print("확인할 것: " + say + " 이번에는 그대로 짰으니 긴 주가 있는 쪽을 모두 눈으로 본다")
    exec(compile(one, "patch1", "exec"), L.__dict__)
    L.LayoutContext._update_footnote_area = L.__dict__["_update_footnote_area"]
    B.split_note = split_note
    exec(compile(three, "patch2", "exec"), B.__dict__)
    old = L.LayoutContext.unlayout_footnote

    def unlayout(self, footnote):
        parts = footnote.__dict__.pop("_parts", None)
        if parts:
            for lst in (self.current_page_footnotes, self.reported_footnotes):
                for q in parts:
                    if q in lst:
                        lst.remove(q)
            if footnote not in self.footnotes:
                self.footnotes.append(footnote)
            self._update_footnote_area()
            return
        old(self, footnote)

    L.LayoutContext.unlayout_footnote = unlayout


# ───────── 짜고 살피기 ─────────
def look(doc, out):
    """짠 PDF에서 눈으로 볼 쪽을 짚는다."""
    try:
        import pymupdf
    except ImportError:
        return print("pymupdf가 없어 쪽마다 살피지 못했다. 모든 쪽을 그림으로 떠서 본다.")
    pdf, see = pymupdf.open(out), {}
    first = {i for i, p in enumerate(doc.pages) if any(re.fullmatch(r"c\d+", k) for k in p.anchors)}
    mark = lambda i, w: see.setdefault(i + 1, []).append(w)
    for i, pg in enumerate(pdf):
        W, HH, ls, n = pg.rect.width, pg.rect.height, [], 0
        for b in pg.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                sp = [x for x in l["spans"] if x["text"].strip()]
                for x in sp:
                    n += len(x["text"].strip())
                    if "\ufffd" in x["text"] or "\x00" in x["text"]:
                        mark(i, f"깨진 글자 {x['text'].strip()[:20]!r}")
                    if x["bbox"][0] < 20 or x["bbox"][2] > W - 20:
                        mark(i, f"여백을 넘은 글 {x['text'].strip()[:20]!r}")
                if sp and 0.07 * HH < l["bbox"][1] < HH - 0.085 * HH:
                    ls.append((l["bbox"][1], l["bbox"][3], max(x["size"] for x in sp)))
        if n < 40 and 6 <= i < len(pdf) - 1 and not pg.get_images():
            mark(i, f"거의 빈 쪽({n}자)")
        rule = [d["rect"].y0 for d in pg.get_drawings() if d["rect"].width > 0.55 * W and d["rect"].height < 2]
        if not rule or not ls:
            continue
        y = max(rule)
        above = [x for x in ls if x[1] <= y + 3]
        if any(x[0] < y - 3 and x[1] > y + 3 for x in ls) or any(x[2] > 9 and x[0] > y for x in ls) or y < 60:
            mark(i, "주가 본문과 겹친다")
        elif above and y - max(x[1] for x in above) > 90 and i + 1 not in first and i + 1 < len(pdf):
            mark(i, f"주 위가 {round(y - max(x[1] for x in above))}pt 비었다")
        elif len({round(x[0]) for x in above}) <= 2 and i not in first:
            mark(i, "본문이 두 줄 이하다(아주 긴 주가 걸린 쪽)")
    for i, w in sorted(see.items()):
        print(f"확인할 것: {i}쪽 " + " / ".join(list(dict.fromkeys(w))[:3]))


def render(body, out):
    """역주 표(*)를 쪽마다 다시 매기며 짠다."""
    try:
        import weasyprint
    except ImportError:
        sys.exit("weasyprint가 없다. pip install weasyprint==70.0 pymupdf lxml --break-system-packages")
    patch_engine()
    if re.search("[\u0370-\u0390\u03aa-\u03b0\u03ca-\u03ff\u1f00-\u1fff]", body) and not os.path.exists(os.path.join("글꼴", "BmGreek-400.ttf")):          # 본명조에 없는 그리스 글자
        print("확인할 것: 강세 붙은 그리스어가 나오는데 그리스어 글꼴이 없어 한 낱말이 두 글꼴로 얼룩진다. python3 fonts.py를 돌리고 다시 짠다")
    marks, doc = {}, None
    base = (f'<!DOCTYPE html><html><head><meta charset="utf-8"><title>{esc(BOOK["제목"])}</title><meta name="author" content="{esc(BOOK["지은이"])}">'
            f'<style>{css()}</style></head><body>{body}</body></html>')      # lang="ko"를 주면 본명조의 줄 끝이 조금 모자란다. 언어는 아래에서 PDF에만 적는다
    for _ in range(4):
        SPLITS.clear()
        page = re.sub(r"\{M(\d+)\}", lambda m: marks.get(m.group(1), "*"), base)
        doc = weasyprint.HTML(string=page, base_url=os.getcwd()).render()
        new = {}
        for pg in doc.pages:
            ids = sorted((pos[1], pos[0], k) for k, pos in pg.anchors.items() if k.startswith("tnc"))
            new.update({k[3:]: "*" * (j + 1) for j, (_, _, k) in enumerate(ids)})
        if new == marks:
            break
        marks = new
    doc.metadata.lang = "ko"
    if os.path.dirname(out):
        os.makedirs(os.path.dirname(out), exist_ok=True)
    doc.write_pdf(out)
    print(f"{out}: {len(doc.pages)}쪽, 역주 {len(marks)}개" + (f"(한 쪽에 많아야 {max(map(len, marks.values()))}개)" if marks else "") + f", 다음 쪽으로 나눈 주 {len(set(SPLITS))}개")
    look(doc, out)


def bibliography(name):
    """원문/의 참고문헌 파일. 문헌 하나를 한 문단으로 적고, 갈래 제목은 '## '로 적는다. 용어집에 확인한 국역본이 있으면 덧붙인다."""
    p = os.path.join(T.SRC, name)
    if not os.path.exists(p):
        return ""
    out = []
    for b in re.split(r"\n\s*\n", re.sub(r"^# .*$", "", T.read(p), flags=re.M)):
        b = b.strip().replace("\n", " ")
        if b.startswith("## "):
            out.append(f'<h2 class="wc">{inline(b[3:], None, [0], False)}</h2>')
        elif b:
            kr = next((r["뜻"] for r in WORKS if any(len(k) > 5 and k in T.plain(b) for k in T.keys(r))), "")
            out.append(f'<p class="wc">{inline(b, None, [0], False)}{" [국역본: " + esc(kr) + "]" if kr else ""}</p>')
    return "".join(out)


def sections(us, U):
    """장의 원고를 이어 '# ' 제목마다 나눈다. 제목 바로 앞의 [p. N]은 새 토막에 붙인다."""
    t = "\n\n".join(U[u].strip("\n") for u in us)
    cut = []
    for m in re.finditer(r"^# ", t, re.M):
        a = t[:m.start()].rstrip("\n")
        k = a.rfind("\n") + 1
        cut.append(k if T.MARK.fullmatch(a[k:].strip()) else m.start())
    cut = [0] + [c for c in cut if t[:c].strip()] + [len(t)]
    return [t[a:b].strip("\n") for a, b in zip(cut, cut[1:]) if t[a:b].strip()]


def main():
    global BOOK, FRONT, ANY
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("out", nargs="?", default="합본.pdf")
    p.add_argument("--partial", action="store_true")
    p.add_argument("--names", default="")
    p.add_argument("--any-engine", action="store_true", help="WeasyPrint 70.0을 깔 수 없을 때만")
    a = p.parse_args()
    ANY = a.any_engine
    BOOK = T.book()
    q = os.path.join("그림", "목록.tsv")
    if os.path.exists(q):
        with open(q, encoding="utf-8") as f:
            PIC.update({r["번호"]: r for r in csv.DictReader(f, delimiter="\t")})
    WORKS.extend(r for r in T.glossary()[1] if r.get("종류") == "저작" and r.get("뜻") and r.get("상태") != "미확인")
    U, _, bad = T.texts()
    if bad:
        print(f"확인할 것: 자리를 찾지 못한 고침 {len(bad)}곳(tool.py apply로 본다)")
    N = T.names(T.WORK)
    fac = ([], [], [])                  # 차례 앞, 차례 뒤, 책 끝에 놓을 쪽
    if "앞뒤.md" in N and not a.partial:
        s = importlib.util.spec_from_file_location("front", os.path.join(HERE, "front.py"))
        FRONT = importlib.util.module_from_spec(s)
        s.loader.exec_module(FRONT)
        fac = FRONT.sections(BOOK["판형"], facestyle())
    elif BOOK.get("앞뒤") and not a.partial:
        print("확인할 것: 작업/앞뒤.md가 없어 책 소개, 판권면, 필자 소개 같은 앞뒤 쪽을 싣지 않았다")
    who = "|".join(re.escape(x.strip()) for x in a.names.split(",") if x.strip())
    if not who and not a.partial:
        print("확인할 것: 사용자의 이름이 남았는지 보지 않았다. --names 뒤에 찾을 이름을 적어 다시 짠다")
    for k, s in [*U.items(), ("앞뒤.md", T.read(N["앞뒤.md"]) if "앞뒤.md" in N else ""), ("책.json", str(BOOK))]:
        if who and re.search(who, s):
            print(f"확인할 것: {k}에 사용자의 이름이 있다. 지우고 다시 짠다")

    tn, body, toc, last, k = [0], [], [], None, 0
    entry = lambda i, lab, ttl, by="": f'<tr><td class="tl">{esc(lab)}</td><td><p><a href="#{i if isinstance(i, str) else f"c{i}"}">{esc(ttl)}</a></p>' + (f'<p class="ta">{esc(by)}</p>' if by else "") + "</td></tr>"
    for c, (n, name, us) in zip(BOOK["장"], T.chapters()):
        got = [u for u in us if u in U]
        if not got:
            continue
        if got != us and not a.partial:
            print(f"확인할 것: {name}에서 {' '.join(u for u in us if u not in U)}가 빠졌다")
        S = sections(got, U)
        for i, md in enumerate(S):
            h, ttl = md_html(md, tn, name if i == 0 else "")
            lab, ttl = ttl or (("", name) if i == 0 else ("", ""))
            part = c.get("부") if i == 0 and c.get("부") != last else ""
            if part:
                last = part
                toc.append(f'<tr><td colspan="2"><p class="part">{esc(part)}</p></td></tr>')
            by = re.search(r"^@ (.*)$", md, re.M)
            toc.append(entry(k, lab, ttl, T.plain(re.sub(r"\s*\([^)]*\)", "", by.group(1))) if by else ""))
            bib = bibliography(f"참고문헌_{n:02d}.txt") if i == len(S) - 1 and got == us else ""
            body.append(f'<section class="chapter" id="c{k}">' + (f'<p class="part">{esc(part)}</p>' if part else "") + glue_last_words(h)
                        + ('<h2 class="wc">참고문헌</h2>' + bib if bib else "") + "</section>")
            k += 1
    if not body:
        sys.exit("작업/에 원고가 없다.")
    if a.partial:
        return render("".join(body), a.out)
    bib = bibliography("참고문헌.txt")
    if bib:
        toc.append(entry(k, "", "참고문헌"))
        body.append(f'<section class="chapter" id="c{k}"><h1 class="chap" data-short="참고문헌"><span class="tit">참고문헌</span></h1>{bib}</section>')
    today = datetime.date.today()
    show = ["본문 오른쪽의 작은 ‘원문 N쪽’은 원서에서 그 쪽이 시작되는 자리다.", "숫자를 단 주는 원서의 주이고, *를 단 주는 옮기면서 붙인 역주다.",
            "원서의 기울임은 조금 굵은 글자나 기울임으로 살렸다.", *BOOK.get("일러두기", [])]
    colo = (f'<section class="front colo"><p>원서: {esc(BOOK["원서"])}</p><p>번역·조판: {esc(T.env()["옮긴이"])}, {today.isoformat()}. 기계가 옮긴 책이다. {esc(BOOK.get("용도"))}</p>'
            f'<p>{esc(" ".join(show))}</p></section>')
    if any(fac):                        # 원서의 앞뒤 쪽을 옮겨 실었으면 그 차례대로 놓고, 옮긴 책의 판권면은 책 끝에 둔다
        put = lambda P: "".join(f'<section class="fac" id="f{n}">{h}</section>' for n, _, h in P)
        name = lambda P: [entry(f"f{n}", "", ttl) for n, ttl, _ in P if ttl]
        toc = name(fac[0]) + name(fac[1]) + toc + name(fac[2])
        return render(put(fac[0]) + '<section class="front"><h2 class="toch">차례</h2><table class="toc">' + "".join(toc) + "</table></section>" + put(fac[1]) + "".join(body) + put(fac[2]) + colo, a.out)
    front = [f'<section class="front"><p class="half">{esc(BOOK["제목"])}</p></section>', '<section class="front"><p>&nbsp;</p></section>',
             f'<section class="front"><p class="ttit">{esc(BOOK["제목"])}</p>' + (f'<p class="tsub">{esc(BOOK["부제"])}</p>' if BOOK.get("부제") else "")
             + f'<p class="tby">{esc(BOOK["지은이"])}</p><p class="tfoot">한국어 번역<br>{today.year}</p></section>',
             colo, '<section class="front"><h2 class="toch">차례</h2><table class="toc">' + "".join(toc) + "</table></section>"]
    render("".join(front + body), a.out)


if __name__ == "__main__":
    main()
