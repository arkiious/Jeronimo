#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""본문 앞뒤의 쪽(책 소개, 총서 목록, 속표지, 판권면, 필자 소개, 헌사, 책 끝의 저자 소개)을 원서와 같은 자리에 우리말로 앉힌다.

  python3 front.py pull 원서.pdf 1-5,8-9 [--toc 6-7]     글과 자리를 원문/앞뒤.txt로 뽑고, 그 쪽의 그림과 출판사 표시를 그림/에 둔다
  python3 front.py check                                번역(작업/앞뒤.md)이 원문과 쪽, 덩이, 문단 수까지 맞는지 본다
  python3 front.py build 앞뒤.pdf [--pages 2-5]          앞뒤 쪽만 따로 짠다. 책 전체를 짤 때는 typeset.py가 불러 쓴다
  python3 front.py figs 원서.pdf                        그림과 출판사 표시만 다시 꺼낸다(회차마다 새 환경에서 열릴 때)
  python3 front.py cover 원서.pdf [--skip 6-7]          원서에서 원문/ 어디에도 들지 않은 쪽과, 들어간 쪽에서 빠진 줄을 알린다

쪽 번호는 모두 PDF에서 센 차례다. 형식은 원문과 번역이 같다.
  [쪽 8 | 필자 소개]                             | 뒤는 차례에 올릴 이름이다. 올리지 않으면 적지 않는다
  @ x=56.7 y=215.1~569.1 w=331.6 글=10/12 맞춤 내어=12
                                               글 한 덩이. 왼쪽 자리, 첫 줄과 끝줄의 밑선, 너비, 글자 크기/줄 간격, 양끝 맞춤, 내어 쓴 너비
  **재러드 베벌리**는 …                           한 줄이 한 문단이다. **굵게**, *기울임*, ((작게 붙인 원제))
  +6 **켄트 L. 브린트널**은 …                    +6은 위 문단과 6pt 더 띄운다는 뜻이다
  ! 앞뒤_4-1.png x=56.7 y=565.0 w=80.0 h=40.0    그림이나 출판사 표시. 원서의 것을 그대로 싣는다
  @ x=… y=… w=… 글=20/24 가운데 흰글             가운데로 모은 글, 검은 띠 위의 흰 글
  ! 띠 x=56.7 y=565.0 w=80.0 h=40.0             검은 띠. 그 위에 앉을 글보다 먼저 적는다
  [차례]                                       우리말 차례가 들어갈 자리. 원서의 차례 쪽은 옮기지 않고 새로 짠다
  [본문]                                       본문이 들어갈 자리. 이 뒤의 쪽은 책 끝에 붙는다
줄 간격은 우리말이 원서와 같은 높이를 채우도록 저절로 정한다. 손으로 정하려면 @ 줄에 줄=14.5를 적는다.
이어지는 글(맞춤이 붙은 덩이)은 원서가 들여 쓰지 않았어도 문단 첫 줄을 한 글자 들여 쓴다. 우리말 책의 관습이다. 들이지 않으려면 @ 줄에 들여=0을 적는다.
내어쓰기(내어=12)인 덩이, 제목, 목록, 판권면은 들이지 않는다.
필요한 것: pip install weasyprint==70.0 pymupdf --break-system-packages
"""
import argparse
import collections
import html as H
import os
import re
import sys
import unicodedata

SRC, KO = os.path.join("원문", "앞뒤.txt"), os.path.join("작업", "앞뒤.md")
PAGE = re.compile(r"^\[쪽 (\d+)(?:\s*\|\s*([^\]]+))?\]$")
SIZE = 0.93                     # 본명조는 같은 크기의 로마자 글꼴보다 커 보인다. 원서의 글자 크기에 이만큼 곱한다
TIGHT, LOOSE = 1.28, 1.72       # 줄 간격은 글자 크기의 이 배수 사이에서 정한다
LIG = str.maketrans({"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl"})


def read(p):
    with open(p, encoding="utf-8-sig") as f:
        return unicodedata.normalize("NFC", f.read())


def span(s):
    """'2-5,8' → [2, 3, 4, 5, 8]"""
    out = []
    for x in filter(None, re.split(r"[,\s]+", s or "")):
        a, _, b = x.partition("-")
        out += range(int(a), int(b or a) + 1)
    return out


# ───────── 원서에서 뽑기 ─────────
def lines_of(page):
    """쪽의 줄을 위에서 아래로. 밑선이 같은 조각은 한 줄로 잇는다. (x0, 밑선, x1, 크기, [(굵게, 기울임, 글)])"""
    L = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            S = [s for s in l["spans"] if s["text"]]
            if not "".join(s["text"] for s in S).strip() or abs(l["dir"][1]) > 0.1:
                continue
            run = [(bool(s["flags"] & 16 or re.search("bold|black|heavy", s["font"], re.I)), bool(s["flags"] & 2 or re.search("ital|obli", s["font"], re.I)), s["text"].translate(LIG)) for s in S]
            ink = [s for s in S if s["text"].strip()]
            L.append([ink[0]["bbox"][0], S[0]["origin"][1], ink[-1]["bbox"][2], max(s["size"] for s in S), run])
    out = []
    for l in sorted(L, key=lambda l: (round(l[1]), l[0])):
        if out and abs(out[-1][1] - l[1]) < 1.5 and 0 <= l[0] - out[-1][2] < 40:
            gap = [] if l[0] - out[-1][2] < 1 else [(False, False, " ")]
            out[-1] = [out[-1][0], out[-1][1], l[2], max(out[-1][3], l[3]), out[-1][4] + gap + l[4]]
        else:
            out.append(l)
    return out


def marked(runs):
    """[(굵게, 기울임, 글)] → 표시를 단 글. 빈칸은 표시 밖으로 뺀다."""
    J = []
    for b, i, t in runs:
        if J and (J[-1][:2] == [b, i] or not t.strip()):
            J[-1][2] += t
        else:
            J.append([b, i, t])
    out = ""
    for b, i, t in J:
        a, z, m = t[:len(t) - len(t.lstrip())], t[len(t.rstrip()):], ("**" if b else "") + ("*" if i else "")
        out += a + (m + t.strip() + m[::-1] if t.strip() else "") + z
    return re.sub(r"\s+", " ", out).strip()


def blocks_of(page):
    """줄을 덩이(같은 크기로 이어지는 글)로, 덩이를 문단으로 묶는다. 쪽 맨 위에 떨어져 있는 한 줄은 머리글이므로 따로 둔다."""
    F = []
    for l in lines_of(page):
        f = F[-1] if F else None
        if f and not (len(F) == 1 == len(f) and l[1] - f[0][1] > 1.6 * l[3] and f[0][1] < 0.09 * page.rect.height) and abs(f[-1][3] - l[3]) < 0.6 and 0 < l[1] - f[-1][1] < 2.9 * l[3] and l[0] < max(z[2] for z in f) and l[2] > min(z[0] for z in f):
            f.append(l)
        else:
            F.append([l])
    out = []
    for f in F:
        x, right, size = min(l[0] for l in f), max(l[2] for l in f), f[0][3]
        steps = [b[1] - a[1] for a, b in zip(f, f[1:])]
        lead = min(steps) if steps else 1.2 * size
        inn = [l[0] - x for l in f if l[0] - x > 3]
        hang = round(min(inn), 1) if inn and len(inn) >= len(f) / 3 else 0
        P = []
        for k, l in enumerate(f):
            up = steps[k - 1] - lead if k else 0
            short = k and f[k - 1][2] < x + 0.9 * (right - x)
            new = not k or up > 0.12 * lead or short or (not hang and l[0] - x > 3) or re.match(r"https?://|www\.", l[4][0][2]) or (hang and l[0] - x < 2 and f[k - 1][0] - x > 2)
            if new:
                P.append([round(up, 1) if up > 0.3 else 0, [l]])
            else:
                P[-1][1].append(l)
        full = [l[2] for _, q in P for l in q[:-1]]
        just = len(full) > 2 and sum(right - r < 4 for r in full) >= 0.8 * len(full)
        T = []
        for up, q in P:
            runs = []
            for l in q:
                if runs and re.search(r"[a-z]-\s*$", runs[-1][2]) and re.match(r"\s*[a-zà-ÿ]", l[4][0][2]):
                    runs[-1] = (*runs[-1][:2], re.sub(r"-\s*$", "", runs[-1][2]))        # 줄 끝에서 갈라진 낱말
                elif runs:
                    runs.append((*runs[-1][:2], " "))
                runs += l[4]
            T.append((up, marked(runs)))
        out.append(dict(rows=[len(q) for _, q in P], x=x, y=f[0][1], y2=f[-1][1], right=right, size=size, lead=lead, hang=hang, just=just, P=T))
    return out


def crop(page, q, f):
    page.get_pixmap(clip=q, dpi=300 if q.width > 0.8 * page.rect.width else 600).save(os.path.join("그림", f))


def cmd_figs(a):
    import pymupdf
    pdf, n = pymupdf.open(a.pdf), 0
    os.makedirs("그림", exist_ok=True)
    for x in parse(read(KO if os.path.exists(KO) else SRC))[0]:
        for b in x[3] if x[0] == "쪽" else []:
            if "file" in b and b["file"] != "띠":
                crop(pdf[x[1] - 1], pymupdf.Rect(b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]), b["file"])
                n += 1
    print(f"그림/에 {n}개를 꺼냈다.")


def cmd_pull(a):
    import pymupdf
    if os.path.exists(SRC) and not a.force:
        sys.exit(f"{SRC}가 이미 있다. 다시 뽑으려면 --force를 붙인다. 손으로 고친 것이 사라진다.")
    pdf, toc = pymupdf.open(a.pdf), span(a.toc)
    want = span(a.pages)
    lost = [n for n in want + toc if not 1 <= n <= len(pdf)]
    if lost:
        sys.exit(f"원서는 {len(pdf)}쪽이다. 없는 쪽: {lost}")
    r = pdf[want[0] - 1].rect
    out, put, tail = [f"# 앞뒤 | {r.width:.1f}×{r.height:.1f}"], False, False
    os.makedirs("그림", exist_ok=True)
    os.makedirs("원문", exist_ok=True)
    for n in want:
        if toc and not put and n > max(toc):
            out.append("[차례]")
            put = True
        if n > len(pdf) / 2 and not tail:
            out += (["[차례]"] if toc and not put else []) + ["[본문]"]
            put = tail = True
        page = pdf[n - 1]
        B = blocks_of(page)
        right = max([b["right"] for b in B] or [0])
        part = [f"[쪽 {n}]"]
        for b in B:
            w = max(right, page.rect.width - b["x"]) - b["x"]                 # 한 줄짜리만 있는 덩이는 왼쪽 여백만큼 오른쪽을 비운다
            if not b["just"] and any(n > 1 for n in b["rows"]):
                w = b["right"] - b["x"] + 4                                  # 오른쪽을 맞추지 않은 글은 원서에서 줄이 끊긴 너비를 따른다
            part.append(f"@ x={b['x']:.1f} y={b['y']:.1f}" + (f"~{b['y2']:.1f}" if b["y2"] - b["y"] > 1 else "") + f" w={w:.1f} 글={b['size']:g}/{b['lead']:.4g}".replace(".0/", "/")
                        + (" 맞춤" if b["just"] else "") + (f" 내어={b['hang']:g}" if b["hang"] else "") + "\n"
                        + "\n".join((f"+{up:g} " if up else "") + t for up, t in b["P"]))
        R = [pymupdf.Rect(i["bbox"]) for i in page.get_image_info()] + [q for q in page.cluster_drawings(x_tolerance=12, y_tolerance=12)]
        R = [q & page.rect for q in R if q.width > 8 and q.height > 8]
        while True:                                                         # 서로 닿거나 가까운 조각은 한 그림으로 본다
            j = next(((i, k) for i in range(len(R)) for k in range(i + 1, len(R)) if (R[i] + (-12, -12, 12, 12)).intersects(R[k])), None)
            if not j:
                break
            R[j[0]] |= R.pop(j[1])
        for k, q in enumerate(R, 1):
            f = f"앞뒤_{n}-{k}.png"
            crop(page, q, f)
            part.append(f"! {f} x={q.x0:.1f} y={q.y0:.1f} w={q.width:.1f} h={q.height:.1f}")
        if len(part) == 1:
            print(f"확인할 것: {n}쪽에서 글을 찾지 못했다. 스캔한 쪽이면 그림으로 떠서 보고 @ 줄을 손으로 적는다")
        if R and any(q.width * q.height > 0.5 * page.rect.width * page.rect.height for q in R):
            print(f"확인할 것: {n}쪽은 거의 그림이다. 표지면 그대로 두고, 스캔한 쪽이면 ! 줄을 지우고 글을 적는다")
        out.append("\n\n".join(part))
    if toc and not put:
        out.append("[차례]")
    with open(SRC, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n\n".join(out) + "\n")
    print(f"{SRC}: {len(want)}쪽. 원서의 쪽 그림과 견주어 문단과 굵기가 맞는지 보고 고친다")


# ───────── 읽기와 점검 ─────────
def parse(t):
    """[('쪽', 번호, 이름, [덩이…]) | ('차례',) | ('본문',)], (너비, 높이)"""
    m = re.search(r"^# 앞뒤 \| ([\d.]+)×([\d.]+)", t, re.M)
    out, cur = [], None
    for l in t.splitlines():
        l = l.strip()
        p = PAGE.match(l)
        if p:
            out.append(("쪽", int(p.group(1)), (p.group(2) or "").strip(), []))
            cur = None
        elif l in ("[차례]", "[본문]"):
            out.append((l[1:-1],))
            cur = None
        elif not l or l.startswith("# 앞뒤"):
            continue
        elif not out or out[-1][0] != "쪽":
            sys.exit(f"앞뒤: [쪽 N] 아래에 있지 않은 줄이다: {l[:40]}")
        elif l.startswith("! "):
            v = dict(re.findall(r"(\S+?)=([\d.\-]+)", l))
            out[-1][3].append(dict(file=l.split()[1], **{k: float(v[k]) for k in "xywh"}))
        elif l.startswith("@ "):
            v = dict(re.findall(r"(\S+?)=(\S+)", l))
            y, _, y2 = v["y"].partition("~")
            s, _, lead = v["글"].partition("/")
            cur = dict(x=float(v["x"]), y=float(y), y2=float(y2 or y), w=float(v["w"]), size=float(s), lead=float(lead), just="맞춤" in l.split(), mid="가운데" in l.split(), white="흰글" in l.split(), hang=float(v.get("내어", 0)), dent=float(v.get("들여", "맞춤" in l.split() and "내어" not in v)),
                       fix=float(v.get("줄", 0)), P=[])
            out[-1][3].append(cur)
        elif cur is None:
            sys.exit(f"앞뒤: @ 줄 없이 나온 글이다: {l[:40]}")
        else:
            q = re.match(r"\+([\d.]+) (.*)", l)
            cur["P"].append((float(q.group(1)), q.group(2)) if q else (0, l))
    return out, (float(m.group(1)), float(m.group(2))) if m else None


def patch(t):
    """작업/검토/의 고침 가운데 file이 앞뒤.md인 것을 적용한다. 자리를 찾지 못한 것도 돌려준다."""
    import json
    d, bad = os.path.join("작업", "검토"), []
    N = {unicodedata.normalize("NFC", f): os.path.join(d, f) for f in os.listdir(d) if f.endswith(".json")} if os.path.isdir(d) else {}
    N = {f: p for f, p in N.items() if not (f.endswith("_부분.json") and f.replace("_부분", "") in N)}          # 다 끝난 파일이 있으면 같은 고침이 거기 있다
    for f in sorted(N, key=lambda f: (next((i for i, k in enumerate(("앞뒤", "교정", "판정", "합본")) if f.startswith(k)), 9), f)):
        x = json.loads(read(N[f]) or "[]")
        for it in x.get("fixes", []) if isinstance(x, dict) else x:
            if (it.get("file") or "").startswith("앞뒤") or f.startswith("앞뒤") and not it.get("file"):
                old, new = it.get("old") or "\0", it.get("new")
                if new is not None and t.count(old) == 1:
                    t = t.replace(old, new)
                elif not new or new not in t:
                    bad.append(f"{f}: {old[:40]}")
    return t, bad


def cmd_check(a):
    A, B = parse(read(SRC))[0], None
    t, bad = patch(read(KO))
    B, say = parse(t)[0], [f"자리를 찾지 못한 고침 {x}" for x in bad]
    kind = lambda x: x[0] + (f" {x[1]}" if x[0] == "쪽" else "")
    if [kind(x) for x in A] != [kind(x) for x in B]:
        say.append(f"쪽 차례가 다르다. 원문 {[kind(x) for x in A]} / 번역 {[kind(x) for x in B]}")
    for x, y in zip(A, B):
        if x[0] != "쪽" or y[0] != "쪽":
            continue
        n = lambda z: [len(b["P"]) if "P" in b else b["file"] for b in z[3]]
        if n(x) != n(y):
            say.append(f"{x[1]}쪽: 덩이마다 문단 수가 다르다. 원문 {n(x)} / 번역 {n(y)}")
            continue
        for p, q in zip(x[3], y[3]):
            for (_, e), (_, k) in zip(p.get("P", []), q.get("P", [])):
                if e == k and len(re.findall(r"[a-z]{3,}", e)) > 1 and "http" not in e:
                    say.append(f"{x[1]}쪽: 옮기지 않은 문단 {e[:50]!r}")
                miss = [d for d in set(re.findall(r"\d{2,}", e)) if d not in k]
                if miss:
                    say.append(f"{x[1]}쪽: 숫자 {', '.join(sorted(miss))}이 없다 {k[:30]!r}")
                if k.count("**") % 2 or k.replace("**", "").count("*") % 2:
                    say.append(f"{x[1]}쪽: 굵게나 기울임 표시가 짝이 맞지 않는다 {k[:30]!r}")
    print("\n".join("확인할 것: " + s for s in say) or "원문과 맞는다.")


def cmd_cover(a):
    """줄마다 글자만 남겨 원문/ 전체에서 찾는다. 찾은 줄이 절반이 안 되는 쪽을 알리고, 나머지 쪽에서는 찾지 못한 줄을 하나씩 알린다. 낱말 하나만 빠져도 그 줄은 찾지 못한다."""
    import pymupdf
    only = lambda s: re.sub(r"[\W\d_]+", "", unicodedata.normalize("NFC", s).translate(LIG).lower())
    text = "".join(only(read(os.path.join("원문", f))) for f in sorted(os.listdir("원문")) if f.endswith(".txt"))
    skip, out, pdf, lost, scans = span(a.skip), {}, pymupdf.open(a.pdf), [], 0
    page = [[(only(l), l.strip()) for l in p.get_text().splitlines() if only(l)] for p in pdf]
    base = os.path.join("확인", "쪽글.txt")
    told = {}                                 # 스캔한 책은 글자 층 대신 scan.py가 만든 쪽글과 맞댄다
    if os.path.exists(base):
        for m in re.finditer(r"^\[PDF (\d+)쪽\]\n(.*?)(?=^\[PDF |\Z)", read(base), re.M | re.S):
            told[int(m.group(1))] = [(only(l), l.strip()) for l in re.sub(r"⟦\d+:|⟧", "", m.group(2)).split("\n") if only(l)]
    page = [told.get(i, P) for i, P in enumerate(page, 1)]
    often = collections.Counter(x for P in page for x in {x for x, _ in P})          # 세 쪽 넘게 되풀이되는 줄은 쪽 머리글이다
    for i, p in enumerate(pdf, 1):
        P = page[i - 1]
        L = [x for x, _ in P if len(x) > 11]
        hit = sum(x in text for x in L)
        if i in skip:
            continue
        if not L:
            out.setdefault("글이 없다(빈 쪽이거나 그림이다)", []).append(i)
        elif hit < 0.5 * len(L):
            out.setdefault("원문/에 없다", []).append(i)
        elif i not in told and any(abs(pymupdf.Rect(m["bbox"]) & p.rect) > 0.85 * abs(p.rect) for m in p.get_image_info()):
            scans += 1                                # 스캔한 쪽은 글자 층을 믿을 수 없다. ocr.py가 본다
        else:
            lost += [(i, l) for n, (x, l) in enumerate(P) if len(x) > 11 and x not in text and often[x] < 3 and not (n in (0, len(P) - 1) and len(x) < 40)]
    for k, v in out.items():
        r = []
        for n in v:
            if r and r[-1][1] == n - 1:
                r[-1][1] = n
            else:
                r.append([n, n])
        print(f"{k}: " + ", ".join(f"{x}" if x == y else f"{x}-{y}" for x, y in r))
    if "원문/에 없다" in out:
        print("색인과 원서의 차례가 아니면 옮겨야 할 쪽이다. 글이 이어지는 쪽은 단위로, 자리가 중요한 쪽은 front.py pull로 넣는다.")
    if lost:
        print(f"원문/에서 찾지 못한 줄 {len(lost)}개. 그 쪽을 보고 빠졌으면 넣는다. 머리글, 그림 속의 글, 일부러 고친 줄이면 그대로 둔다.")
        for i, l in lost[:60]:
            print(f"  {i}쪽: {l[:90]}")
        if len(lost) > 60:
            print(f"  … 그 밖에 {len(lost) - 60}개. 고치고 다시 돌린다")
    if scans:
        print(f"스캔한 쪽 {scans}쪽은 줄마다 보지 않았다. ocr.py check로 본다.")
    if not out and not lost and not scans:
        print("모든 쪽이 원문/에 들어 있다.")


# ───────── 짜기 ─────────
def rich(s):
    out = []
    for m in re.finditer(r"\*\*(.+?)\*\*|\*(.+?)\*|\(\((.+?)\)\)|([^*(]+|[*(])", s):
        b, i, o, t = m.groups()
        t = H.escape(b or i or o or t)
        if i:
            ko = re.search("[가-힣]", t)                 # 한글에는 기울임이 없어 비스듬히 눕힌다. 줄이 바뀔 만큼 길면 세워 둔다
            t = f'<em class="{"la" if not ko else "ko lean" if len(t) < 46 else "ko"}">{t}</em>'
        out.append(f"<b>{t}</b>" if b else f'<span class="o">{t}</span>' if o else t)
    return "".join(out)


CSS = """
section.fac { page: fac; break-before: page; position: relative; height: 1px; }
.fl { position: absolute; margin: 0; font-weight: 400; }
.fl p { margin: 0; text-indent: 0; text-align: left; word-break: keep-all; overflow-wrap: anywhere; orphans: 1; widows: 1; }
.fl.just p { text-align: justify; word-break: normal; }
.fl b { font-weight: 600; }
.fl em.la { font-style: italic; }
.fl em.ko { font-style: normal; font-family: inherit; }
.fl em.lean { display: inline-block; white-space: nowrap; transform: skewX(-9deg); transform-origin: 0 70%; }
.fl .o { font-size: 0.7em; font-weight: 400; color: #444; line-height: 0; white-space: nowrap; }
.fl.mid p { text-align: center; }
.fl.white { color: #fff; }
.band { position: absolute; background: #4a4a4a; }
img.fac { position: absolute; }
"""


def measure(F, k, head):
    """덩이마다 줄 수를 세고, 줄 상자의 가운데에서 밑선까지가 글자 크기의 몇 배인지 잰다."""
    import weasyprint
    from weasyprint.formatting_structure import boxes
    body = "".join(f'<section class="m"><div class="fl{" just" if f["just"] else ""}" style="{shape(f, k, 20)}">{inner(f, 20)}</div></section>' for f in F)
    doc = weasyprint.HTML(string=f"<html><head><style>{head}{CSS}@page m {{ size: 2000pt 4000pt; margin: 0; }} section.m {{ page: m; break-before: page; }} .m .fl {{ position: static; }}</style></head><body>{body}</body></html>", base_url=os.getcwd()).render()
    out = []
    for f, p in zip(F, doc.pages):
        L = [l for b in p._page_box.descendants() if b.element_tag == "p" and isinstance(b, boxes.BlockBox) for l in b.children if isinstance(l, boxes.LineBox)]
        out.append((len(L), (L[0].baseline * 0.75 - 10) / (f["size"] * SIZE * k)))
    return out


def shape(f, k, lead):
    return f"width:{f['w'] * k:.2f}pt;font-size:{f['size'] * SIZE * k:.2f}pt;line-height:{lead:.2f}pt;"


def inner(f, lead):
    hang = f"padding-left:{f['hang']}pt;text-indent:-{f['hang']}pt;" if f["hang"] else f"text-indent:{f['dent']:g}em;" if f["dent"] else ""
    return "".join(f'<p style="{hang}' + (f"margin-top:{up / f['lead'] * lead:.2f}pt" if up else "") + f'">{rich(t)}</p>' for up, t in f["P"])


def sections(size, head, want=()):
    """(차례 앞의 쪽들, 차례 뒤 본문 앞의 쪽들, 책 끝의 쪽들). 쪽은 (번호, 이름, html). size는 우리말 책의 판형, head는 글꼴을 정한 CSS."""
    t, bad = patch(read(KO))
    X, own = parse(t)
    for x in bad:
        print(f"확인할 것: 앞뒤.md에서 자리를 찾지 못한 고침 {x}")
    own = own or size
    k = min(size[0] / own[0], size[1] / own[1])
    dx, dy = (size[0] - own[0] * k) / 2, (size[1] - own[1] * k) / 2
    F = [b for x in X if x[0] == "쪽" for b in x[3] if "P" in b]
    M = dict(zip(map(id, F), measure(F, k, head)))
    out, at = ([], [], []), 0
    for x in X:
        if x[0] != "쪽":
            at = 1 if x[0] == "차례" else 2
            continue
        if want and x[1] not in want:
            continue
        h = []
        for b in x[3]:
            if b.get("file") == "띠":
                h.append(f'<div class="band" style="left:{dx + b["x"] * k:.2f}pt;top:{dy + b["y"] * k:.2f}pt;width:{b["w"] * k:.2f}pt;height:{b["h"] * k:.2f}pt"></div>')
                continue
            if "file" in b:
                p = os.path.abspath(os.path.join("그림", b["file"]))
                if not os.path.exists(p):
                    print(f"확인할 것: 그림/{b['file']}이 없다. python3 front.py figs 원서.pdf로 다시 꺼낸다")
                h.append(f'<img class="fac" src="file://{p}" style="left:{dx + b["x"] * k:.2f}pt;top:{dy + b["y"] * k:.2f}pt;width:{b["w"] * k:.2f}pt;height:{b["h"] * k:.2f}pt">')
                continue
            n, c = M[id(b)]
            em, rows = b["size"] * SIZE * k, n - 1 + sum(up for up, _ in b["P"]) / b["lead"]
            tall = (b["y2"] - b["y"]) * k
            lead = b["fix"] * k or (min(max(tall / rows, TIGHT * em), max(LOOSE * em, b["lead"] * k)) if rows > 0 and tall else b["lead"] * k)
            if tall and rows * lead > tall + 0.5 * em:
                print(f"확인할 것: 앞뒤 {x[1]}쪽의 글이 원서보다 {rows * lead - tall:.0f}pt 길다. {b['P'][0][1][:20]!r}")
            top = dy + b["y"] * k - lead / 2 - c * em
            h.append(f'<div class="fl{" just" if b["just"] else ""}{" mid" if b["mid"] else ""}{" white" if b["white"] else ""}" style="left:{dx + b["x"] * k:.2f}pt;top:{top:.2f}pt;{shape(b, k, lead)}">{inner(b, lead)}</div>')
        out[at].append((x[1], x[2], "".join(h)))
    return out


def cmd_build(a):
    import importlib.util
    import weasyprint
    s = importlib.util.spec_from_file_location("typeset", os.path.join(os.path.dirname(os.path.abspath(__file__)), "typeset.py"))
    Y = importlib.util.module_from_spec(s)
    s.loader.exec_module(Y)
    size = a.size or parse(read(KO))[1] or (431, 638)
    head = Y.facestyle()
    S = [p for part in sections(size, head, span(a.pages)) for p in part]
    page = f"@page fac {{ size: {size[0]}pt {size[1]}pt; margin: 0; }}"
    doc = weasyprint.HTML(string=f'<html><head><meta charset="utf-8"><style>{page}{head}{CSS}</style></head><body>' + "".join(f'<section class="fac">{h}</section>' for _, _, h in S) + "</body></html>", base_url=os.getcwd()).render()
    doc.metadata.lang = "ko"
    doc.write_pdf(a.out)
    print(f"{a.out}: {len(doc.pages)}쪽 (원서 {', '.join(str(n) for n, _, _ in S)}쪽)" + ("" if len(doc.pages) == len(S) else f" 확인할 것: {len(S)}쪽이어야 한다"))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    q = s.add_parser("pull")
    q.add_argument("pdf")
    q.add_argument("pages")
    q.add_argument("--toc", default="")
    q.add_argument("--force", action="store_true")
    s.add_parser("check")
    q = s.add_parser("build")
    q.add_argument("out")
    q.add_argument("--pages", default="")
    q.add_argument("--size", type=lambda v: tuple(float(x) for x in v.split("x")), help="판형(pt). 예: 431x638")
    s.add_parser("figs").add_argument("pdf")
    q = s.add_parser("cover")
    q.add_argument("pdf")
    q.add_argument("--skip", default="", help="보지 않을 쪽. 색인처럼 옮기지 않기로 한 쪽을 적는다")
    a = p.parse_args()
    {"pull": cmd_pull, "check": cmd_check, "build": cmd_build, "figs": cmd_figs, "cover": cmd_cover}[a.cmd](a)


if __name__ == "__main__":
    main()
