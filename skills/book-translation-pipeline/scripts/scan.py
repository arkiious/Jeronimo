#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scan.py: 스캔한 책이나 글자 층이 깨진 책에서 쪽글을 만든다. 읽기는 모두 코드가 하고, 모델은 확실하지 않은 낱말만 잘라 모은 그림에서 본다.

  python3 scan.py read <원서.pdf> [--lang de] [--pages 12-340] [--key 다른판.txt …]    확인/쪽글.txt, 확인/의심.tsv, 확인/의심_01.png … 을 만든다
  python3 scan.py fix                                                            확인/답.tsv를 쪽글에 넣고, 남은 번호를 알린다

책 폴더에서, 원문/을 만들기 전에 돌린다. 먼저 쪽을 바로 세운다. 그늘을 지우고, 기운 것을 돌리고, 펼친 면과 여러 단을 나눈다. 그다음 쪽마다 조건을 바꾸어 세 번, 그리스어 토막은 두 번 더 읽는다. 여러 번 같게 읽힌 낱말은 그대로 쓰고,
늘 헷갈리는 글자(옛 활자의 κ는 거의 χ로 읽힌다)만 사전으로 가린다. 읽은 낱말을 지우고도 남은 먹이 있으면 빠진 글로 본다.
읽은 것은 확인/읽기/에 쪽마다 남으므로 끊겨도 같은 명령을 다시 돌리면 이어서 한다. '쪽'은 PDF에서 센 차례다.
--key에는 그리스어가 바르게 든 글(다른 판에서 뽑은 글, 원전)을 준다. 사전으로만 쓰고 베끼지 않는다.

쪽글에서 ⟦12:χαὶ⟧는 아직 확실하지 않은 자리다. 확인/답.tsv에 한 줄에 하나씩 '번호<탭>바른 글'을 적는다. 그림에서 붉은 줄을 그은 데만 적는다.
  =  읽은 것이 맞다      -  글이 아니다(얼룩, 줄)      ?  그림으로도 모르겠다      !바른 글  되돌아온 답을 그림에서 다시 보고 확인했다
답도 검사한다. 읽은 것보다 짧거나, 여러 번 똑같이 읽힌 것과 다르면 되돌린다. 붉은 줄의 낱말을 빠뜨리거나, 원서의 오자를 저도 모르게 고쳐 적기 쉽다.
필요한 것: tesseract(원서의 말, lat, grc), pip install pymupdf pillow numpy. 사전은 tesseract의 판독 자료에 든 것을 꺼내 쓰고, wordfreq가 깔려 있으면 더한다(볼 자리가 준다).
"""
import argparse
import collections
import csv
import difflib
import functools
import importlib.util
import io
import itertools
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor

sys.dont_write_bytecode = True
_s = importlib.util.spec_from_file_location("tool", os.path.join(os.path.dirname(os.path.abspath(__file__)), "tool.py"))
T = importlib.util.module_from_spec(_s)
_s.loader.exec_module(T)

OUT, READ = "확인", os.path.join("확인", "읽기")
TEXT, ROWS, ANSWER = (os.path.join(OUT, f) for f in ("쪽글.txt", "의심.tsv", "답.tsv"))
COLS = ["번호", "쪽", "까닭", "읽은 것", "모두 같게", "그림"]
DPI = 300
GREEK = re.compile(r"[\u0370-\u03ff\u1f00-\u1fff]")
MARK = re.compile(r"⟦(\d+):([^⟧]*)⟧")
CARE = set("""nicht kein keine keinen keinem keiner nie niemals nichts niemand weder noch ohne nur kaum not no never none nor neither without only unless
    ne pas non jamais rien aucun sans seulement nec neque nisi sine nihil nunca nada sin sólo mai senza nessuno niet geen nooit""".split())
SHORT = set("""in an zu so es er um da ja wo am im ab du die der das den dem des und von mit bei ist ein wie als aber auch ep vgl sagt al et ad ex est non ut cum
    the and of to a is it as by on or if we he be at for la le les de du un une en il se sa et au que qui no el lo los su con por per di che""".split())

COMMON = set("""και δε γαρ του της των τον την τους τας τοις ταις υπο προς απο περι κατα μετα παρα δια επι εις ουκ ουχ ουδε ουτε μητε μηδε αλλα αλλ οτι ινα ωστε αυτου αυτον αυτω αυτοις αυτην αυτης αυτος
    υπερ ουτως ουτος τουτο ταυτα τουτου εστι εστιν ειναι ουν μεν αρα γε αν εαυτου εαυτον θεου θεος θεον θεω κυριου υιου υιος υιον πατρος πατηρ πνευμα λογος λογου λογον χριστου χριστος ημων ημας ημιν υμων υμας τινα τινες ουδεν ουδενι παντα παντων εξ εκ εν συν""".split())


# ───────── 글자 ─────────
def nfc(s):
    return unicodedata.normalize("NFC", s).replace("ϑ", "θ").replace("ϕ", "φ").replace("ϰ", "κ")


@functools.lru_cache(None)
def bare(w):
    """강세와 숨표, 대소문자를 뗀 꼴"""
    return "".join(c for c in unicodedata.normalize("NFD", w.lower()) if not unicodedata.combining(c)).replace("ς", "σ")


def strip(w):
    return re.sub(r"^[^\w]+|[^\w’]+$", "", w.replace("᾽", "’").replace("'", "’"))


def letters(s):
    return re.sub(r"[\W_]", "", s.lower())


def latin(w):
    return bool(re.search(r"[A-Za-zÀ-ɏ]", w))


def greek(w):
    return bool(GREEK.search(w)) and not re.search(r"[a-zß-ɏ]{3}", w)


class Words:
    """사전. tesseract의 판독 자료에 든 낱말 목록과 이 책에 되풀이해 나온 낱말이다. 따로 깔 것이 없다"""
    def __init__(self, langs, keys=()):
        try:
            from wordfreq import zipf_frequency
            self.rank = functools.lru_cache(None)(lambda w, l=langs[:2]: zipf_frequency(w, l))
        except ImportError:
            self.rank = lambda w: 3.5 if w in self.main else 0
        self.main, self.lang = set(), langs.split("+")[0]
        self.book, self.gr, self.shape, self.list = collections.Counter(), collections.Counter(), collections.defaultdict(set), set()
        for l in langs.split("+"):
            W = wordlist(l)
            if l == "grc":
                self.add(strip(w) for w in W if greek(w) and not w.isupper())
            else:
                self.list.update(w.lower() for w in W if w.isalpha())
                self.main = self.main or {w.lower() for w in W if w.isalpha()}
        for k in keys:
            self.add(strip(w) for w in nfc(T.read(k)).split() if greek(w))

    def add(self, ws):
        for w in ws:
            self.gr[w] += 1
            self.shape[bare(w)].add(w)

    @functools.lru_cache(None)
    def old(self, w):
        """사전에 있는 말인가. 옛 철자(Prädicat, constituirt, theilt)와 겹낱말까지 본다"""
        if w in self.list or self.rank(w) > 1.5:
            return True
        V = {w}
        for a, b in (("th", "t"), ("c", "k"), ("c", "z"), ("irt", "iert"), ("iren", "ieren"), ("niss", "nis"), ("ss", "ß"), ("y", "i"), ("aa", "a"), ("ck", "k"), ("giltig", "gültig"), ("v", "u"), ("j", "i")):
            V |= {v.replace(a, b) for v in V}
        V |= {re.sub(r"c(?=[ieäöy])", "z", v).replace("c", "k") for v in V}
        if V & self.list:
            return True
        part = lambda x: (x in self.main or self.rank(x) > 2) and not any(self.rank(v) - self.rank(x) >= 2 for v in slips(x))
        cut = {v[:-n] for v in V for n in (1, 2, 3) if len(v) - n > 3 and v[-n:] in ("e", "en", "er", "es", "em", "s", "n", "t", "te", "ten", "ter", "tes", "tem")}
        return bool(cut & self.list) or any((part(v[:i]) or part(v[:i].rstrip("s"))) and part(v[i:]) for v in V for i in range(4, len(v) - 3))

    def known(self, w):
        w = w.lower()
        if any(self.rank(v) - max(self.rank(w), 1) >= 2.4 for v in slips(w)):
            return False                       # bielten보다 hielten이, uni보다 um이 훨씬 흔하다
        return self.old(w) or self.book[w] >= 3 and not any(self.old(v) for v in slips(w))          # 되풀이해 잘못 읽힌 것(nieht, unverstündlich)은 책에 여러 번 나와도 낱말이 아니다

    def sure(self, w):
        """그리스어 옆에 있어도 로마자 낱말이라고 믿을 만한가. 짧은 것은 그리스어를 잘못 읽은 것이 많다(ob는 οὐ, xal은 καὶ)"""
        return w.lower() in SHORT or len(w) > 3 and self.known(w)


def slips(w):
    """모양이 비슷한 글자 하나를 잘못 읽었을 때의 본디 꼴들"""
    for a, b in ("ce", "ec", "lt", "tl", "il", "li", "nu", "un", "hb", "bh", "fs", "sf", "üä", "äü", "óö", "ôö", "òö", "àä", "áä", "uü", "aä", "oö", "oe", "eo", ("rn", "m"), ("m", "rn"), ("ni", "m"), ("ii", "ü"), ("ri", "n")):
        for m in re.finditer(a, w):
            yield w[:m.start()] + b + w[m.end():]


@functools.lru_cache(None)
def wordlist(lang):
    """판독 자료에서 낱말 목록을 꺼낸다"""
    r = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True)
    m = re.search(r'"(.+?)"', r.stdout + r.stderr)
    f = os.path.join(m.group(1) if m else "", lang + ".traineddata")
    if not (os.path.exists(f) and shutil.which("combine_tessdata") and shutil.which("dawg2wordlist")):
        return ()
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "x.")
        subprocess.run(["combine_tessdata", "-u", f, p], capture_output=True)
        subprocess.run(["dawg2wordlist", p + "lstm-unicharset", p + "lstm-word-dawg", p + "txt"], capture_output=True)
        return tuple(nfc(T.read(p + "txt")).split("\n")) if os.path.exists(p + "txt") else ()


# ───────── 읽기 ─────────
def boxes(tsv, k=1.0):
    """tesseract의 tsv → 줄마다 [[낱말, 믿음, 왼, 위, 오른, 아래]]. 300dpi의 자리로 고친다"""
    G = collections.OrderedDict()
    for r in tsv.split("\n")[1:]:
        c = r.split("\t")
        if len(c) > 11 and c[0] == "5" and c[11].strip():
            x, y, w, h = (float(v) / k for v in c[6:10])
            G.setdefault(tuple(c[2:5]), []).append([nfc(c[11].strip()), round(float(c[10])), round(x), round(y), round(x + w), round(y + h)])
    return [sorted(l, key=lambda w: w[2]) for l in G.values()]


def tess(img, langs, psm, dpi, *more):
    b = io.BytesIO()
    img.save(b, "PNG", dpi=(dpi, dpi))
    r = subprocess.run(["tesseract", "stdin", "stdout", "-l", langs, "--psm", str(psm), *more], input=b.getvalue(), capture_output=True, env=dict(os.environ, OMP_THREAD_LIMIT="1"))
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf-8", "replace")[:300])
    return r.stdout.decode("utf-8", "replace")


def mid(w):
    return (w[3] + w[5]) / 2


def spans(l, D):
    """한 줄에서 그리스어 토막의 낱말 범위 [(처음, 끝)]. 사이에 낀 로마자 토막은 그리스어를 잘못 읽은 것으로 본다"""
    at = [j for j, w in enumerate(l) if greek(w[0])]
    out = []
    for j in at:
        if out and sum(len(strip(w[0])) > 2 and D.sure(strip(w[0])) for w in l[out[-1][1] + 1:j]) < 3:
            out[-1][1] = j
        else:
            out.append([j, j])
    edge = lambda w: bool(letters(w[0])) and not re.search(r"\d", w[0]) and not D.sure(strip(w[0])) and not w[0].endswith((".", ":"))
    for n, r in enumerate(out):
        while r[0] > (out[n - 1][1] + 1 if n else 0) and edge(l[r[0] - 1]):
            r[0] -= 1
        while r[1] < (out[n + 1][0] if n + 1 < len(out) else len(l)) - 1 and not l[r[1]][0].endswith((",", ".", ";", ":")) and edge(l[r[1] + 1]):
            r[1] += 1
    return out


def join(B, C):
    """B가 통째로 건너뛴 줄을 C에서 메운다"""
    L = [list(l) for l in B]
    for l in C:
        new = [w for w in l if not any(min(w[4], v[4]) - max(w[2], v[2]) > 0.3 * (w[4] - w[2]) and abs(mid(w) - mid(v)) < 22 for b in B for v in b)]
        if len(new) >= 3 and len(new) > 0.7 * len(l):
            y = sum(map(mid, new)) / len(new)
            at = next((i for i, b in enumerate(L) if sum(map(mid, b)) / len(b) > y), len(L))
            L.insert(at, new)
    return L


# 쪽 바로 세우기. 기운 쪽, 그늘진 쪽, 두 쪽을 펼쳐 한 장에 뜬 것, 두세 단으로 짠 쪽을 그대로 읽으면 옆 줄끼리 이어 붙고, 그것은 어느 그물에도 걸리지 않는다
def flat(im):
    """그늘과 바탕색을 지우고, 책등이나 가장자리의 검은 띠를 지운다"""
    import numpy as np
    from PIL import Image, ImageFilter
    a = np.array(im).astype(float)
    if (a > 250).mean() < 0.6:                 # 바탕이 이미 새하얀 흑백 스캔은 건드리지 않는다. 굵은 활자가 뭉개진다
        k = max(1, round(im.height / 150))
        s = im.resize((max(1, im.width // k), max(1, im.height // k)), Image.BOX).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.BoxBlur(3)).resize(im.size, Image.BILINEAR)
        a = np.clip(a / np.maximum(np.asarray(s), 40) * 250, 0, 255)
    a[:, (a < 130).mean(0) > 0.5] = 250        # 위아래로 줄곧 검은 줄은 글자가 아니다. 가로로는 굵은 활자의 밑동이 그만큼 검을 수 있어 가장자리에서만 지운다
    row, e = (a < 130).mean(1) > 0.7, max(1, int(len(a) * 0.05))
    row[e:-e] = False
    a[row] = 250
    return Image.fromarray(a.astype("uint8"))


def small(im):
    import numpy as np
    from PIL import Image
    return np.asarray(im.resize((max(1, im.width // 4), max(1, im.height // 4)), Image.BOX)) < 150


def tilt(im):
    """글줄이 가장 또렷이 갈라지는 각도"""
    import numpy as np
    from PIL import Image
    b = Image.fromarray((small(im) * 255).astype("uint8"))
    f = lambda a: float((np.diff(np.asarray(b.rotate(a, resample=Image.NEAREST)).astype(float).sum(1)) ** 2).sum())
    c = max(np.arange(-5, 5.01, 0.5), key=f)
    a = float(max(np.arange(c - 0.4, c + 0.41, 0.1), key=f))
    return a if abs(a) > 0.15 and f(a) > 1.03 * f(0) else 0.0


def halves(im):
    """가운데에 위아래로 길게 빈 띠가 있으면 [위, 왼쪽, 오른쪽, 아래]의 자리. 없으면 []"""
    import numpy as np
    b = small(im)
    h, w = b.shape
    wide, best, have = 7, (0, 0, 0, 0), np.concatenate([[0], b.any(1).cumsum()])
    for x in range(int(w * 0.28), int(w * 0.72) - wide, 2):
        full = np.concatenate([[1], (b[:, x:x + wide].sum(1) > 0).astype(int), [1]])
        at = np.flatnonzero(full)
        n = int((have[at[1:] - 1] - have[at[:-1]]).argmax())          # 글이 있는 줄만 센다. 쪽 아래의 빈 종이는 띠가 아니다
        run = int(have[at[n + 1] - 1] - have[at[n]])
        if run > best[0] + 4 or abs(run - best[0]) <= 4 and best[0] and abs(x - w / 2) < abs(best[1] - w / 2) - 1:
            best = run, x, int(at[n]), int(at[n + 1] - 1)
    _, x, y0, y1 = best
    line = b.sum(1) > 1                        # 글줄 가운데를 자르지 않게 빈 줄로 물러선다
    while y0 > 0 and y0 < y1 and line[y0]:
        y0 += 1
    while y1 < h and y1 > y0 and line[y1 - 1]:
        y1 -= 1
    if y1 - y0 < 0.15 * h:
        return []
    rows = lambda z: int((np.diff((z.sum(1) > 0).astype(int)) == 1).sum())
    L, M = b[y0:y1, :x], b[y0:y1, x + wide:]
    if min(L.sum(), M.sum()) < 0.25 * (L.sum() + M.sum()) or min(rows(L), rows(M)) < 9:
        return []
    band = ~b[y0:y1].any(0)                    # 띠의 한가운데를 자른다
    s = e = x + wide // 2
    while s > 0 and band[s - 1]:
        s -= 1
    while e < w - 1 and band[e + 1]:
        e += 1
    m, W, H = (s + e) * 2 if e > s else (x + wide // 2) * 4, im.width, im.height
    top, low = b[:y0].sum() > 40, b[y1:].sum() > 40
    y0, y1 = y0 * 4 if top else 0, y1 * 4 if low else H
    return ([(0, 0, W, y0)] if top else []) + [(0, y0, m, y1), (m, y0, W, y1)] + ([(0, y1, W, H)] if low else [])


def plan(im, deep=0):
    """한 장을 어떻게 세우고 나눌지: [[일, …], …]. 일은 ('돌리기', 각도)나 ('자르기', 왼, 위, 오른, 아래)이고 자리는 300dpi다"""
    a = tilt(im)
    first = [("돌리기", a)] if a else []
    im = work(im, first)
    C = halves(im) if deep < 2 else []
    return [first + [("자르기", *c), *r] for c in C for r in plan(work(im, [("자르기", *c)]), deep + 1)] if C else [first]


def work(im, ops, k=1):
    from PIL import Image
    for o in ops:
        im = im.rotate(o[1], resample=Image.BICUBIC, fillcolor=250) if o[0] == "돌리기" else im.crop(tuple(int(v * k) for v in o[1:]))
    return im


def move(w, size, ops):
    """글자 층의 낱말을 세운 쪽의 자리로 옮긴다. 잘려 나갔으면 None"""
    x, y, (W, H) = (w[2] + w[4]) / 2, (w[3] + w[5]) / 2, size
    for o in ops:
        if o[0] == "돌리기":
            a, p, q = math.radians(o[1]), x - W / 2, y - H / 2
            x, y = W / 2 + p * math.cos(a) + q * math.sin(a), H / 2 - p * math.sin(a) + q * math.cos(a)
        else:
            if not (o[1] <= x < o[3] and o[2] <= y < o[4]):
                return None
            x, y, W, H = x - o[1], y - o[2], o[3] - o[1], o[4] - o[2]
    p, q = (w[4] - w[2]) / 2, (w[5] - w[3]) / 2
    return [*w[:2], round(x - p), round(y - q), round(x + p), round(y + q)]


def raw(pdf, i, dpi=DPI):
    import pymupdf
    from PIL import Image
    with pymupdf.open(pdf) as d:
        p = d[i - 1].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
        W = d[i - 1].get_text("words") if dpi == DPI else ()
    return flat(Image.frombytes("L", (p.width, p.height), p.samples)), W


def picture(pdf, i):
    """한 장을 세우고 나눈 것: [(그림, 글자 층의 줄들, 한 일)]"""
    im, W = raw(pdf, i)
    out = []
    for ops in plan(im):
        L = collections.OrderedDict()
        for w in W:
            m = move([nfc(w[4]), 90, *(round(v * DPI / 72) for v in w[:4])], im.size, ops)
            if m:
                L.setdefault((w[5], w[6]), []).append(m)
        out.append((work(im, ops), [sorted(l, key=lambda w: w[2]) for l in L.values()], ops))
    return out


def read_page(pdf, i, lang, langs, D):
    """한 쪽을 여러 번 읽어 확인/읽기/q0012.json에 적는다. 펼친 면이나 여러 단이면 나눈 것마다 하나씩이다"""
    f = os.path.join(READ, f"q{i:04d}.json")
    if os.path.exists(f):
        return json.loads(T.read(f))
    r = [read_part(pdf, i, *x, lang, langs, D) for x in picture(pdf, i)]
    T.write(f + ".새것", json.dumps(r, ensure_ascii=False))
    os.replace(f + ".새것", f)
    return r


def read_part(pdf, i, im, layer, ops, lang, langs, D):
    from PIL import Image, ImageOps, ImageFilter
    B = boxes(tess(im, langs, 4, DPI, "tsv"))
    half = im.resize((int(im.width * 0.8), int(im.height * 0.8)), Image.LANCZOS)
    C = boxes(tess(half, langs, 4, 240, "-c", "thresholding_method=2", "tsv"), 0.8)
    good = sum(len(w[0]) for l in layer for w in l) > 0.6 * sum(len(w[0]) for l in B for w in l) > 0          # 글자 층이 있으면 그것도 한 번 읽은 것으로 친다
    A = layer if good else boxes(tess(im, lang, 4, DPI, "tsv"))
    L, extra = join(B, C), []
    if "grc" in langs.split("+"):
        for n, l in enumerate(L):
            for a, b in spans(l, D):
                W = l[a:b + 1]
                x0 = (l[a - 1][4] + W[0][2]) / 2 if a else W[0][2] - 14
                x1 = (l[b + 1][2] + W[-1][4]) / 2 if b < len(l) - 1 else W[-1][4] + 14
                c = im.crop((int(x0), min(w[3] for w in W) - 10, int(x1), max(w[5] for w in W) + 10))
                got = []
                for k, soft in ((1.5, False), (2.0, True)):
                    z = c.resize((max(1, int(c.width * k)), max(1, int(c.height * k))), Image.LANCZOS)
                    z = ImageOps.autocontrast(z.filter(ImageFilter.GaussianBlur(1))) if soft else z
                    got.append(nfc(" ".join(tess(ImageOps.expand(z, 20, 255 if not soft else 245), "grc", 7, int(DPI * k)).split())))
                extra.append([n, a, b, got])
    return dict(ops=ops, size=im.size, layer=good, A=A, L=L, C=C, greek=extra, num=numbers(pdf, i, L, ops), ink=ink(im, [w for X in (A, L) for l in X for w in l]))


def numbers(pdf, i, L, ops=()):
    """숫자가 든 낱말을 두 배로 떠서 따로 읽는다: [[줄, 자리, 읽은 것, 8로 읽힌 글자가 3처럼 왼쪽이 뚫렸나]]. 옛 굵은 활자의 3은 몇 번을 읽어도 8로 나온다"""
    import numpy as np
    from PIL import ImageOps
    at = [(n, j) for n, l in enumerate(L) for j, w in enumerate(l) if re.search(r"\d", w[0])]
    if not at:
        return []
    im, out = work(raw(pdf, i, DPI * 2)[0], ops, 2), []
    for n, j in at:
        w = L[n][j]
        c = im.crop((w[2] * 2 - 10, w[3] * 2 - 8, w[4] * 2 + 10, w[5] * 2 + 8))
        c = ImageOps.expand(c, 30, int(np.percentile(np.asarray(c), 90)))
        s, gap = "", False
        for r in tess(c, "eng", 7, DPI * 2, "makebox").split("\n"):
            r = r.split(" ")
            if len(r) < 6:
                continue
            s += r[0]
            if r[0] == "8":
                x0, y0, x1, y1 = int(r[1]), c.height - int(r[4]), int(r[3]), c.height - int(r[2])
                g = np.asarray(c.crop((x0, y0, x1, y1))).astype(float)
                if g.shape[0] > 15 and g.shape[1] > 8:
                    b = g < (g.min() + np.percentile(np.asarray(c), 90)) / 2
                    side = lambda a, z: max((int(v.argmax()) if v.any() else len(v)) for v in b[int(len(b) * a):int(len(b) * z)]) / b.shape[1]
                    gap |= max(side(.3, .42), side(.6, .72)) > 0.42
        out.append([n, j, nfc(s), bool(gap)])
    return out


def ink(im, W):
    """읽은 낱말의 자리를 지우고도 남은, 글자만 한 먹 [(왼, 위, 오른, 아래)]. 무엇을 읽었는지와 상관없이 본다"""
    import numpy as np
    from PIL import Image, ImageFilter
    a = np.asarray(im.filter(ImageFilter.BoxBlur(1))).astype(float)
    small = im.resize((max(1, im.width // 16), max(1, im.height // 16)), Image.BOX).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.BoxBlur(3))
    paper = np.asarray(small.resize(im.size, Image.BILINEAR)).astype(float)
    dark = a < 0.68 * paper
    h, w = dark.shape
    for m in W:
        dark[max(0, m[3] - 6):m[5] + 7, max(0, m[2] - 6):m[4] + 7] = False
    e = int(w * 0.03)
    dark[:, :e] = dark[:, w - e:] = False
    dark[:e] = dark[h - e:] = False
    S = 6
    g = dark[:h // S * S, :w // S * S].reshape(h // S, S, w // S, S).sum((1, 3))
    on = g >= 4
    wide = on.copy()
    for d in (1, 2):
        wide[:, d:] |= on[:, :-d]
        wide[:, :-d] |= on[:, d:]
    left, out = {(int(y), int(x)) for y, x in zip(*wide.nonzero())}, []
    while left:
        todo, P = [left.pop()], []
        while todo:
            y, x = todo.pop()
            P.append((y, x))
            for q in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1), (y + 1, x + 1), (y - 1, x - 1), (y + 1, x - 1), (y - 1, x + 1)):
                if q in left:
                    left.discard(q)
                    todo.append(q)
        y0, y1, x0, x1 = min(p[0] for p in P) * S, max(p[0] for p in P) * S + S, min(p[1] for p in P) * S, max(p[1] for p in P) * S + S
        if 14 <= y1 - y0 <= 90 and x1 - x0 >= 30 and g[y0 // S:y1 // S, x0 // S:x1 // S].sum() > 110:
            out.append([x0, y0, x1, y1])
    return out


# ───────── 가리기 ─────────
def edit(a, b):
    p = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        q = [i]
        for j, y in enumerate(b, 1):
            q.append(min(p[j] + 1, q[-1] + 1, p[j - 1] + (x != y)))
        p = q
    return p[-1]


def pair(t, o):
    """두 읽기의 낱말을 차례대로 짝짓는다: {t의 자리: o의 자리}"""
    m, n, g = len(t), len(o), 0.55
    s = lambda a, b: edit(bare(a), bare(b)) / max(len(a), len(b), 1)
    D, B = [[0.0] * (n + 1) for _ in range(m + 1)], {}
    for i in range(m + 1):
        for j in range(n + 1):
            c = ([(D[i - 1][j] + g, 1)] if i else []) + ([(D[i][j - 1] + g, 2)] if j else []) + ([(D[i - 1][j - 1] + min(1.05, s(t[i - 1], o[j - 1])), 0)] if i and j else [])
            if c:
                D[i][j], B[i, j] = min(c)
    out, i, j = {}, m, n
    while i or j:
        k = B[i, j]
        i, j = i - (k != 2), j - (k != 1)
        if k == 0:
            out[i] = j
    return out


def kappa(r, after, D):
    """χ로 읽힌 글자가 κ인지 사전으로 가린다: (낱말, 확실한가)"""
    P = [i for i, c in enumerate(r) if c == "χ"]
    if not P or len(P) > 5:
        return r, not P
    if bare(r) == "ουχ":                       # 뒤에 오는 말의 숨표로 정해진다
        d = unicodedata.normalize("NFD", after[:2])
        return (r if "\u0314" in d else r.replace("χ", "κ")), bool(after) and bare(after[0]) in "αεηιουω"
    V = ["".join("κ" if i in S else c for i, c in enumerate(r)) for n in range(len(P) + 1) for S in itertools.combinations(P, n)]
    size = lambda v: max([D.gr[v]] + [D.gr[x] for x in D.shape.get(bare(v), ())])
    E = sorted((v for v in V if D.gr[v] or D.shape.get(bare(v))), key=lambda v: -size(v))
    if not E:
        return r.replace("χ", "κ"), False
    return E[0], len(E) == 1 or size(E[0]) >= 8 * size(E[1])


def decide(R, after, D):
    """같은 자리를 읽은 것들에서 하나를 고른다: (낱말, 확실한가). 여러 번 같게 읽혔으면 사전에 없어도 인쇄된 그대로 둔다"""
    X = [r for r in R if r and not re.search(r"[A-Za-z0-9]", r)]
    if not X:
        return next((r for r in R if r), ""), False
    fold = lambda r: r.replace("χ", "κ")
    f, c = collections.Counter(map(fold, X)).most_common(1)[0]
    same = [r for r in X if fold(r) == f]
    r = "".join("χ" if any(q[i] == "χ" for q in same) else ch for i, ch in enumerate(same[0]))
    w, sure = kappa(r, after, D)
    if sure and bare(w) not in COMMON and any(bare(w)[:k] + b + bare(w)[k + 1:] in COMMON for k, x in enumerate(bare(w)) for a, b in ("ου", "υο", "ει", "ιε", "νυ", "υν", "σο") if x == a):
        sure = False                           # ὁπὸ는 흔한 말 ὑπὸ를 잘못 읽은 것일 수 있다
    plain = unicodedata.normalize("NFC", unicodedata.normalize("NFD", w).replace("\u0300", "\u0301"))
    if sure and len(w) > 2 and D.gr and not (D.gr[w] or D.gr[plain] or D.gr[w.lower()] or D.gr[plain.lower()]):
        sure = False                           # 늘 같은 꼴로 잘못 읽히기도 한다(ὑπὸ는 ὁπὸ, οὐδενὶ는 οὐδενὲ)
    if c >= 3 or c == 2 and len(X) == 2 and len(r) > 4:
        return w, sure
    there = {x for x in map(fold, X) if D.gr[x] or any(D.gr[y] for y in X if fold(y) == x)}          # 사전에 있는 꼴이 하나뿐이고 두 번 읽혔으면 그것이다
    return w, c == 2 and sure and D.gr[w] > 0 and len(there) == 1 and len(w) > 2


def greek_words(P, D):
    """그리스어 토막마다 [(줄, 낱말 자리, 고른 글, 확실한가)]와, 줄마다 토막의 자리"""
    out, cover = {}, collections.defaultdict(set)
    for n, a, b, got in P["greek"]:
        l = P["L"][n]
        W = l[a:b + 1]
        y, x0, x1 = sum(map(mid, W)) / len(W), W[0][2] - 12, W[-1][4] + 12
        C = [w[0] for w in sorted((w for c in P["C"] for w in c if abs(mid(w) - y) < 22 and w[2] > x0 and w[4] < x1), key=lambda w: w[2])]
        base, cols = [strip(w[0]) for w in W], [[strip(w[0])] for w in W]
        for o in (C, *(g.split() for g in got)):
            o = [strip(w) for w in o if strip(w)]
            m = pair(base, o)
            for q in range(len(base)):
                cols[q].append(o[m[q]] if q in m else "")
        for q in range(len(W)):
            cover[n].add(a + q)
            if not base[q]:                    # 글자가 없는 것은 부호여야 한다. 그리스어 낱말이 >나 %로 읽히기도 한다
                out[n, a + q] = W[q][0], bool(re.fullmatch(r"[.,;:·’'()\[\]—–\-„“”»«?!*\"|…]+", W[q][0])) and W[q][4] - W[q][2] < 30 * max(1, len(W[q][0])) + 30, False
                continue
            first = " ".join(strip(w[0]) for x in P["A"] for w in x if abs(mid(w) - mid(W[q])) < 20 and min(w[4], W[q][4]) - max(w[2], W[q][2]) > 0.5 * (w[4] - w[2]))
            inner = any(greek(w[0]) for w in W[:q]) and any(greek(w[0]) for w in W[q + 1:])          # 그리스어 사이에 낀 것은 흔한 말만 믿는다
            if latin(base[q]) and not GREEK.search(base[q]) and first == base[q] and (base[q].lower() in SHORT if inner else D.sure(base[q])):
                out[n, a + q] = W[q][0], True, False          # 토막에 딸려 온 로마자 낱말
                continue
            after = next((c[0] for c in cols[q + 1:] if c[0]), "")
            w, sure = decide(cols[q], after, D)
            m = re.match(r"^([^\w]*)(.*?)([^\w’]*)$", W[q][0].replace("᾽", "’").replace("'", "’"))
            out[n, a + q] = m.group(1) + w + m.group(3), sure, collections.Counter(bare(r).replace("χ", "κ") for r in cols[q] if r and not latin(r)).get(bare(w).replace("χ", "κ"), 0) >= 3
    return out, cover


def line_of(X, l, skip=()):
    """다른 읽기에서 이 줄에 놓인 낱말들. 그리스어 토막의 자리는 뺀다"""
    y, x0, x1 = sorted(map(mid, l))[len(l) // 2], l[0][2] - 30, l[-1][4] + 30
    slope = (mid(l[-1]) - mid(l[0])) / max(1, l[-1][2] - l[0][2]) if len(l) > 4 else 0
    at = lambda w: mid(l[0]) + slope * (w[2] - l[0][2]) if len(l) > 4 else y
    W = [w for m in X for w in m if abs(mid(w) - at(w)) < 20 and w[2] > x0 and w[4] < x1]
    return sorted((w for w in W if not any(s[2] - 6 < (w[2] + w[4]) / 2 < s[4] + 6 for s in skip)), key=lambda w: w[2])


def swaps(w):
    """옛 활자에서 늘 헷갈리는 움라우트를 바꾸어 본 꼴(schümen은 schämen이다)"""
    w = re.sub("[óòôõ]", "ö", re.sub("[àáâã]", "ä", w))
    P = [i for i, c in enumerate(w) if c in "üäuao"][:6]
    yield w
    for i in P:
        yield w[:i] + {"ü": "ä", "ä": "ü", "u": "ü", "a": "ä", "o": "ö"}[w[i]] + w[i + 1:]


def plain_words(P, n, cover, D):
    """한 줄의 로마자 낱말을 다른 두 읽기와 글자로 맞댄다: {낱말 자리: (고른 글, 까닭)}. 까닭이 비면 확실하다"""
    l, out = P["L"][n], {}
    skip = [l[j] for j in cover]
    at, S = [], ""
    for j, w in enumerate(l):
        if j not in cover:
            for c in letters(w[0]):
                at.append(j)
                S += c
    side = {}                                  # 줄 끝에서 갈라진 낱말은 이어서 사전을 본다
    for m, j, other, k in ((n, len(l) - 1, n + 1, 0), (n, 0, n - 1, -1)):
        if 0 <= other < len(P["L"]) and P["L"][other]:
            x, y = (l[j][0], P["L"][other][k][0]) if other > n else (P["L"][other][k][0], l[j][0])
            if re.search(r"[-‐¬]$", x):
                side[j] = [letters(x) + letters(y)]
    for j, w in enumerate(l):
        if re.search(r"\w[-|/]\w", w[0]):
            side.setdefault(j, []).append(letters(w[0]) if "|" in w[0] else max(w[0].split("-"), key=len) if all(D.known(strip(x)) for x in w[0].split("-")) else letters(w[0]))
    O = []
    num = {j: (s, g) for m, j, s, g in P["num"] if m == n}
    for X in (P["A"], P["C"]):
        s = "".join(letters(w[0]) for w in line_of(X, l, skip))
        diff, more = {}, {}
        for tag, a, b, c, d in difflib.SequenceMatcher(None, S, s, autojunk=False).get_opcodes() if s else [("none", 0, 0, 0, 0)]:
            if tag == "insert" and d - c >= 2:
                more[at[min(a, len(at) - 1)] if at else 0] = s[c:d]
            elif tag in ("replace", "delete", "insert"):
                for j in {at[q] for q in range(a, b)} or ({at[min(a, len(at) - 1)]} if at else ()):
                    diff.setdefault(j, []).append((a, b, s[c:d]))
        O.append((bool(s), diff, more))
    for j, w in enumerate(l):
        if j in cover or not letters(w[0]):
            continue
        t, first = letters(w[0]), next((q for q, v in enumerate(at) if v == j), 0)
        def other(diff):
            z, shift = t, 0
            for a, b, s in sorted(diff[j]):
                a, b = max(0, a - first), min(len(t), b - first)
                z, shift = z[:a + shift] + s + z[b + shift:], shift + len(s) - (b - a)
            return z
        V = [None if not ok else other(d) if j in d else t for ok, d, _ in O]
        seen = [v for v in V if v is not None]
        word = re.sub(r"(?<=\D)\d{1,2}$", "", t)                # 어깨에 붙은 주 번호
        trim = [re.sub(r"(?<=\D)\d{1,2}$", "", v) for v in seen]
        same = sum(v == word for v in trim)
        known = len(word) < 2 or any(D.known(x) for x in {strip(w[0]), word, *(side.get(j) or ())})
        why = ""
        if seen and not same and len(seen) == 2 and trim[0] == trim[1] and len(trim[0]) > 1 and D.known(trim[0]) and not known:
            out[j] = (w[0][:1] if w[0][:1].lower() == trim[0][:1] else "") + (trim[0][1:] if w[0][:1].lower() == trim[0][:1] else trim[0]) + (re.search(r"[^\w]*$", w[0]).group(0)), ""
            continue
        nums, digit = {re.sub(r"\D", "", v) for v in trim + [word]}, lambda s: re.sub(r"\D", "", s)
        s2, open8 = num.get(j, ("", False))
        alone = not re.search(r"[^\W\d_]{3}", w[0])
        if same < len(trim) and len(nums) > 1 and max(map(len, nums)) > 1:
            why = "숫자"
        elif alone and (open8 or not P["layer"] and digit(w[0]) == "8" or digit(s2) and not digit(s2).startswith(digit(w[0])) and not digit(w[0]).startswith(digit(s2)) or not digit(s2) and w[0].strip(".,;:()") == "1" and re.search("[Il]", s2)):
            why = "숫자"
        elif re.fullmatch(r"[IVXLCTl1|]{2,7}", strip(w[0])) and re.search(r"[IVX]", w[0]) and re.search(r"[Tl1|]", w[0]):
            why = "로마 숫자"
        elif same < len(trim) and {v for v in trim + [word]} & CARE:
            why = "부정·한정"
        elif seen and not same and len(word + trim[0]) > 3:
            why = "다르게 읽힘"
        elif not known and len(word) > 2 and not re.search(r"\d", word) and not (same == 2 and (P["layer"] or D.lang != "deu" and w[0].lstrip("„(»,“")[:1].isupper())):          # 독일어는 이름이 아니어도 대문자로 쓴다
            fixed = next((v for v in swaps(w[0]) if D.known(letters(v))), None)
            if fixed:
                out[j] = fixed, ""
                continue
            why = "모르는 말"
        out[j] = w[0], why
    lost = {j: s for j, s in O[0][2].items() if O[1][0] and j in O[1][2] or len(s) > 5}
    return out, lost


def odd(w, l):
    """상자의 너비가 글자 수와 맞지 않는다"""
    R = sorted((v[4] - v[2]) / len(v[0]) for v in l if len(v[0]) > 2)
    if len(R) < 3:
        return False
    thin = sum(c in "ilItjfr.,:;'’1()-ιϊἰἱίὶῖ" for c in w[0])
    e, x = len(w[0]) - 0.45 * thin, w[4] - w[2]
    return x > 1.9 * e * R[len(R) // 2] and x > 60


def mixed(L):
    """여러 줄이 같은 자리에서 넓게 끊겨 있나. 나누지 못한 단이 섞였을 때 그렇다"""
    at = collections.Counter()
    for l in L:
        g = [(b[2] - a[4], (a[4] + b[2]) // 2) for a, b in zip(l, l[1:])]
        if len(g) > 4:
            m = sorted(x for x, _ in g)[len(g) // 2]
            at.update({x // 24 + d for w, x in g if w > max(34, 2.2 * m) for d in (0, 1)})
    return max(at.values(), default=0) >= 9


# ───────── 그림 ─────────
def sheets(pdf, R):
    """볼 자리를 잘라 번호를 붙이고 여러 칸으로 모은다. 읽을 것 밑에 붉은 줄을 긋는다"""
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.load_default(15)
    keep, n = {}, 0
    for f in os.listdir(OUT):
        if re.fullmatch(r"의심_\d+\.png", nfc(f)):
            os.remove(os.path.join(OUT, f))
    for s in range(0, len(R), 60):
        n, x, y, high = n + 1, 0, 0, 0
        im = Image.new("RGB", (1120, 9000), "white")
        d = ImageDraw.Draw(im)
        for r in R[s:s + 60]:
            if r["p"] not in keep:
                keep.clear()
                keep[r["p"]] = work(raw(pdf, r["쪽"])[0], r["ops"])
            x0, y0, x1, y1 = r["box"]
            a, b = r["near"]
            a, b = max(a, x0 - 420), min(b, x1 + 420)
            k = min(0.72, 1060 / max(1, b - a + 16))
            c = keep[r["p"]].crop((int(a) - 8, y0 - 10, int(b) + 8, y1 + 12))
            c = c.resize((max(1, int(c.width * k)), max(1, int(c.height * k))), Image.LANCZOS)
            if x and x + c.width + 46 > 1120:
                x, y, high = 0, y + high + 5, 0
            d.text((x + 1, y + 6), str(r["번호"]), fill=(190, 0, 0), font=font)
            im.paste(c, (x + 38, y))
            d.line((x + 38 + (x0 - a + 8) * k, y + c.height, x + 38 + (x1 - a + 8) * k, y + c.height), fill=(220, 0, 0), width=2)
            x, high = x + c.width + 46, max(high, c.height)
            r["그림"] = f"의심_{n:02d}.png"
        im.crop((0, 0, 1120, y + high + 4)).save(os.path.join(OUT, f"의심_{n:02d}.png"))
    return n


# ───────── 명령 ─────────
def cmd_read(a):
    for m in ("pymupdf", "PIL", "numpy"):
        if not importlib.util.find_spec(m):
            sys.exit(f"{m}이 없다. pip install pymupdf pillow numpy --break-system-packages")
    if not shutil.which("tesseract"):
        sys.exit("tesseract가 없다. apt-get update && apt-get install -y tesseract-ocr tesseract-ocr-lat tesseract-ocr-grc를 하고 다시 돌린다.")
    import pymupdf
    c = json.loads(T.read("견적/세기.json")) if os.path.exists("견적/세기.json") else {}
    s = importlib.util.spec_from_file_location("estimate", os.path.join(os.path.dirname(os.path.abspath(__file__)), "estimate.py"))
    E = importlib.util.module_from_spec(s)
    s.loader.exec_module(E)
    lang = a.lang or c.get("lang") or "en"
    langs = E.tess_langs(lang)
    if "grc" not in langs.split("+") and not a.no_greek:
        sys.exit("그리스어 판독 자료(grc)가 없다. 이대로 읽으면 그리스어가 로마자로 깨져도 알 수 없다. apt-get update && apt-get install -y tesseract-ocr-grc tesseract-ocr-lat를 하고 다시 돌린다. 그리스어가 한 낱말도 없는 책이면 --no-greek를 붙인다.")
    D = Words(langs, a.key or ())
    if not D.list:
        print("알림: 판독 자료에서 낱말 목록을 꺼내지 못했다(combine_tessdata, dawg2wordlist). 사전에 없는 말이 모두 볼 자리로 나온다.")
    os.makedirs(READ, exist_ok=True)
    N = len(pymupdf.open(a.pdf))
    g = [int(x) for x in re.findall(r"\d+", a.pages or "")] or [1, N]
    todo, begin, P = list(range(max(1, g[0]), min(N, g[-1]) + 1))[::a.step], time.time(), {}
    with ThreadPoolExecutor(max(1, min(4, os.cpu_count() or 1))) as ex:
        for k in range(0, len(todo), 8):
            if time.time() - begin > a.seconds:
                sys.exit(f"{len(todo)}쪽 가운데 {k}쪽을 읽고 시간이 다 되어 멈췄다. 같은 명령을 다시 돌리면 이어서 읽는다.")
            P.update(zip(todo[k:k + 8], ex.map(lambda i: read_page(a.pdf, i, lang and E.TESS[lang], langs, D), todo[k:k + 8])))
    P = {(i, k): p for i, r in P.items() for k, p in enumerate(r)}
    low = lambda p, l: mid(l[0]) > 0.92 * p["size"][1] and l[0][2] > 0.35 * p["size"][0]
    for p in P.values():                       # 쪽마다 맨 아래 같은 데 찍힌 짧은 줄은 상표다. 먹 검사에는 이미 쓴 뒤다
        keep = [n for n, l in enumerate(p["L"]) if not (low(p, l) and sum(any(low(q, m) and abs(mid(m[0]) - mid(l[0])) < 45 for m in q["L"] if m) for q in P.values()) > max(3, 0.15 * len(P)))]
        new = {n: k for k, n in enumerate(keep)}
        p["L"], p["greek"] = [p["L"][n] for n in keep], [[new[n], *r] for n, *r in p["greek"] if n in new]
    for p in P.values():                       # 책 자신을 사전으로 쓴다: 두 읽기가 같은 낱말만 센다
        other = collections.Counter(strip(w[0]).lower() for l in p["A"] for w in l)
        D.book.update(x for l in p["L"] for w in l for x in [strip(w[0]).lower()] if other[x])
    same = collections.Counter((b[0] // 12, b[1] // 12) for p in P.values() for b in p["ink"])          # 쪽마다 같은 데 있는 먹은 도장이나 상표다
    R, text, old = [], [], {}
    stat = collections.Counter()
    for (i, part), p in sorted(P.items()):
        L, lines = p["L"], []
        gw, cover = greek_words(p, D)
        ends = [(w, n, j) for n, l in enumerate(L) for j, w in enumerate(l)]
        bad, alike = {}, set()
        for n, l in enumerate(L):
            pw, lost = plain_words(p, n, cover[n], D)
            out = {}
            for j, w in enumerate(l):
                if j in cover[n]:
                    t, sure, one = gw.get((n, j), (w[0], True, False))
                    out[j] = t, "" if sure else "그리스어"
                    if one:
                        alike.add((n, j))
                    stat["그리스어", bool(sure)] += 1
                else:
                    t, why = pw.get(j, (w[0], ""))
                    if not why and letters(t) and any(k in cover[n] for k in (j - 1, j + 1)) and not re.search(r"\d", t) and not D.sure(strip(t)) and not t.endswith((".", ":")):
                        why = "그리스어 옆"
                    if not why and odd(w, l):
                        why = "너비"
                    out[j] = t, why
                    stat["로마자", not why] += 1
            for j, s_ in lost.items():
                out[j] = out[j][0], out[j][1] or "빠진 글"
            bad[n] = out
        add = collections.defaultdict(list)
        for b in p["ink"]:
            if same[b[0] // 12, b[1] // 12] >= max(3, len(P) // 8):
                continue
            y = (b[1] + b[3]) / 2
            near = min(ends, key=lambda e: (max(0, abs(mid(e[0]) - y) - 12) * 8 + max(0, e[0][2] - b[0], b[0] - e[0][4])), default=None)
            add[near[1], near[2] if near[0][2] < b[0] else near[2] - 1].append(b) if near else add[0, -1].append(b)
        for n, l in enumerate(L):
            z, j, out = [], 0, bad[n]
            if n == 0 and mid(l[0]) < 0.1 * p["size"][1] and re.search(r"\d", l[0][0] + l[-1][0]):          # 쪽 머리글은 원문에 들지 않으니 보지 않는다
                out = {j: (v[0], "") for j, v in out.items()}
            def spot(box, why, t, j0, j1):
                R.append({"모두 같게": "예" if j0 <= j1 and all((n, q) in alike for q in range(j0, j1 + 1)) else "", "번호": len(R) + 1, "쪽": i, "p": (i, part), "ops": p["ops"], "까닭": why, "읽은 것": t, "그림": "", "box": box, "near": (min(box[0], l[j0 - 1][2] if j0 > 0 else box[0] - 25), max(box[2], l[j1 + 1][4] if j1 + 1 < len(l) else box[2] + 25))})
                z.append(f"⟦{len(R)}:{t}⟧")
            for b in add.get((n, -1), ()):
                spot(b, "안 읽힌 먹", "", 0, -1)
            while j < len(l):
                k = j
                while k < len(l) and out[k][1]:
                    k += 1
                    if (n, k - 1) in add:
                        break
                if k > j:
                    W = l[j:k]
                    spot([min(w[2] for w in W), min(w[3] for w in W), max(w[4] for w in W), max(w[5] for w in W)], out[j][1], " ".join(out[q][0] for q in range(j, k)), j, k - 1)
                    j = k
                else:
                    z.append(out[j][0])
                    j += 1
                for b in add.get((n, j - 1), ()):
                    spot(b, "안 읽힌 먹", "", j, j - 1)
            s_ = " ".join(z)
            if not re.fullmatch(r"\W*(Digitized by|Google|\W)+", s_):
                lines.append(s_)
        if part:
            text[-1] += "\n[나눈 데]\n" + "\n".join(lines)
        else:
            text.append(f"[PDF {i}쪽]\n" + "\n".join(lines))
    used = {int(m.group(1)) for t in text for m in MARK.finditer(t)}
    R = [r for r in R if r["번호"] in used]
    old = {(r["쪽"], r["까닭"], r["읽은 것"]) for r in table()} if os.path.exists(ROWS) else None
    n = sheets(a.pdf, R)
    if os.path.exists(ANSWER) and old != {(str(r["쪽"]), r["까닭"], r["읽은 것"]) for r in R}:
        os.replace(ANSWER, ANSWER + f".{int(time.time())}")          # 번호가 달라졌으니 옛 답은 쓰지 않는다
        print("알림: 볼 자리가 달라져 옛 답은 이름을 바꾸어 두었다.")
    T.write(TEXT, "\n\n".join(text) + "\n")
    with open(ROWS, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLS, delimiter="\t", lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(R)
    G = stat["그리스어", True] + stat["그리스어", False]
    cut = sorted({i for i, k in P if k})
    if cut:
        print(f"{len(cut)}쪽은 펼친 면이나 여러 단이라 나누어 읽었다. 쪽글의 [나눈 데]가 그 자리다. 단이면 지우고 잇고, 펼친 면이면 거기서 인쇄된 쪽이 바뀐다. 표를 단으로 잘못 나눈 데가 없는지 본다: PDF " + ", ".join(map(str, cut[:40])) + ("쪽" if len(cut) < 41 else "쪽 …"))
    odd_ = sorted({i for (i, _), p in P.items() if mixed(p["L"])})
    if odd_:
        print("단이 섞였거나 표일 수 있다. 그 쪽을 그림으로 떠서 쪽글의 차례와 견준다: PDF " + ", ".join(map(str, odd_[:40])) + "쪽")
    print(f"{len({i for i, _ in P})}쪽: 로마자 낱말 {stat['로마자', True] + stat['로마자', False]:,}개, 그리스어 낱말 {G:,}개" + (f"(그대로 쓰는 것 {stat['그리스어', True] / G:.0%})" if G else "") + f". 볼 자리 {len(R)}곳, 그림 {n}장")
    print("  " + ", ".join(f"{k} {v}" for k, v in collections.Counter(r["까닭"] for r in R).most_common()))
    print(f"쪽글: {TEXT}" + (f". 그림 {OUT}/의심_01.png–{n:02d}.png를 보고 {ANSWER}에 답을 적은 뒤 python3 scan.py fix를 돌린다." if R else ". 볼 자리가 없다."))


def table():
    with open(ROWS, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def cmd_fix(a):
    if not os.path.exists(TEXT) or not os.path.exists(ROWS):
        sys.exit("확인/쪽글.txt가 없다. scan.py read를 먼저 돌린다.")
    A = {}
    for l in T.read(ANSWER).split("\n") if os.path.exists(ANSWER) else ():
        m = re.match(r"\s*(\d+)\t(.*)$", l)
        if m:
            A[int(m.group(1))] = nfc(m.group(2).strip())
    t, dim, back, info = T.read(TEXT), [], [], {int(r["번호"]): r for r in table()}
    def put(m):
        n, r = int(m.group(1)), m.group(2)
        v = A.get(n)
        if not v:
            return m.group(0)
        if v == "?":
            dim.append(n)
            return r + "(?)"
        if v in ("=", "-"):
            return r if v == "=" else ""
        if v[0] == "!":
            return v[1:].strip()
        if r and (len(letters(r)) - len(letters(v)) >= 2 or len(v.split()) < len(r.split())):
            back.append(f"{n}. ‘{v}’: 읽은 것({r})보다 짧다. 붉은 줄에 든 낱말을 모두 적었는지 본다")
            return m.group(0)
        if info[n].get("모두 같게") and bare(strip(v)).replace("χ", "κ") != bare(strip(r)).replace("χ", "κ"):
            back.append(f"{n}. ‘{v}’: 세 번 넘게 ‘{r}’로 읽혔다. 원서에 인쇄된 오자를 고쳐 적은 것이 아닌지 본다")
            return m.group(0)
        return v
    t = re.sub(r"[ \t]+(?=\n)|(?<=\S) {2,}", lambda m: " " if m.group(0)[-1:] == " " and m.end() < len(t) and t[m.end()] != "\n" else "", MARK.sub(put, t))
    T.write(TEXT, t)
    left = [int(m.group(1)) for m in MARK.finditer(t)]
    page = {n: r["쪽"] for n, r in info.items()}
    if back:
        print("되돌린 답. 그림을 다시 보고, 그래도 맞으면 앞에 !를 붙여 적는다:\n  " + "\n  ".join(back))
    if dim:
        print("모르겠다고 한 자리(쪽글에 (?)가 붙어 있다). 그 단위의 [지침]에 ‘OCR이 못 미더운 곳’으로 적는다: " + ", ".join(f"PDF {page[n]}쪽" for n in dim))
    print(f"남은 자리 {len(left)}곳" + (": " + ", ".join(map(str, left[:60])) if left else ". 쪽글이 다 되었다. 원문/을 이 글에서 만든다."))
    sys.exit(1 if left else 0)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    q = p.add_subparsers(dest="cmd", required=True, metavar="명령")
    x = q.add_parser("read")
    x.add_argument("pdf")
    x.add_argument("--lang", choices=("en", "de", "fr", "la", "es", "it", "pt", "nl"), help="주지 않으면 견적에서 센 말")
    x.add_argument("--pages", help="PDF에서 센 차례. 12-340")
    x.add_argument("--step", type=int, default=1, help="몇 쪽에 한 쪽씩 읽는다(표본)")
    x.add_argument("--key", nargs="*", help="그리스어가 바르게 든 글 파일")
    x.add_argument("--no-greek", action="store_true")
    x.add_argument("--seconds", type=int, default=480, help="이만큼 읽고 멈춘다. 다시 돌리면 잇는다")
    q.add_parser("fix")
    a = p.parse_args()
    globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    main()
