#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ocr.py: OCR로 만든 원문을 쪽 그림과 다시 맞댄다. 여기서 빠진 not 하나는 번역자, 검수자, 편집자가 모두 놓친다. 셋 다 같은 원문을 보기 때문이다.

  python3 ocr.py check <원서.pdf> [--pages 12-340] [--lang en]    쪽마다 다른 조건으로 한 번 더 읽어 원문/과 다른 데를 확인/목록.tsv에 적고, 볼 자리를 잘라 확인/NN.png로 모은다
  python3 ocr.py left                                            아직 판정하지 않은 줄을 보인다

스캔한 책에만 쓴다. 책 폴더에서, 원문/uNN.txt를 다 만든 뒤에 돌린다. '쪽'은 PDF에서 센 차례다. 읽은 것은 확인/읽기/에 남으므로 시간이 모자라 끊겨도 다시 돌리면 이어서 한다.
목록의 '까닭'은 이렇게 읽는다.
  부정·한정   not, only, without 같은 말이 두 읽기 가운데 한쪽에만 있다
  숫자        숫자가 다르다
  다른 낱말    둘 다 이 책에 나오는 멀쩡한 낱말인데 서로 다르다(causal과 casual)
  깨진 낱말    원문의 낱말이 이 책에서 한 번뿐이고, 다시 읽은 것은 다른 데도 나오는 낱말이다
  빠진 글     다시 읽은 것에는 있는데 원문에 없다
  흐림        두 읽기가 같지만 부정하는 말이나 숫자가 흐려서 믿을 수 없다
'판정' 칸에 ‘원문이 맞다’, ‘고쳤다’, ‘모르겠다’ 가운데 하나를 적는다. 두 번 다 똑같이 잘못 읽은 자리는 여기서도 나오지 않는다.
"""
import argparse
import collections
import csv
import difflib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.dont_write_bytecode = True
_s = importlib.util.spec_from_file_location("tool", os.path.join(os.path.dirname(os.path.abspath(__file__)), "tool.py"))
T = importlib.util.module_from_spec(_s)
_s.loader.exec_module(T)

OUT, READ = "확인", os.path.join("확인", "읽기")
COLS = ["번호", "쪽", "자리", "까닭", "원문", "다시 읽은 것", "그림", "판정"]
DONE = ("원문이 맞다", "고쳤다", "모르겠다")
DPI, DIM, N = 240, 55, 3          # 원문을 만들 때(300dpi 안팎)와 다른 배율로 읽는다. DIM보다 믿음이 낮으면 흐린 것으로 본다. N낱말씩 견주어 자리를 찾는다
CARE = set("""not no never none nor neither nothing nobody nowhere cannot without only unless except hardly scarcely barely merely few little less least although though if
    nicht kein keine keinen keinem keiner keines nie niemals nichts niemand weder noch ohne nur kaum bloß wenig wenn obwohl außer
    ne pas non jamais rien aucun aucune ni sans seulement guère personne sauf moins nec neque nisi sine nihil numquam nunquam nullus nulla nullum haud minus tantum solum
    nunca ningún ninguno ninguna nada nadie sin sólo solo tampoco menos salvo senza mai nessun nessuno nessuna nulla niente né soltanto meno eccetto
    não nenhum nenhuma ninguém sem só apenas nem niet geen nooit niets niemand zonder slechts alleen maar noch nauwelijks""".split())
CHAR = "[^\\W_" + T.SUPS + "]"          # 어깨에 붙은 주 번호는 낱말이 아니다
WORD = re.compile(CHAR + "+(?:['’]" + CHAR + "+)*")
NOTEMARK = re.compile(r"\[\^\d+\]:?|" + T.UP)


def norm(w):
    return w.lower().replace("’", "'")


def careful(w):
    return w in CARE or w.endswith("n't")


def lines(tsv):
    """tesseract의 tsv → 줄마다 [(낱말, 믿음, 왼, 위, 오른, 아래)]. 줄 끝에서 갈라진 낱말은 다음 줄의 것과 잇는다."""
    G = collections.OrderedDict()
    for r in tsv.split("\n")[1:]:
        c = r.split("\t")
        if len(c) > 11 and c[0] == "5" and c[11].strip():
            x, y, w, h = map(int, c[6:10])
            G.setdefault((c[2], c[3], c[4]), []).append([c[11].strip(), float(c[10]), x, y, x + w, y + h])
    L = list(G.values())
    for a, b in zip(L, L[1:]):
        if a and b and re.search(r"[^\W\d_]{2,}[-‐¬]$", a[-1][0]) and re.match(r"[^\W\d_]", b[0][0]):
            a[-1][0] = re.sub(r"[-‐¬]$", "", a[-1][0]) + b[0][0]
            a[-1][1] = min(a[-1][1], b[0][1])
            del b[0]
    return [x for x in L if x]


def split(L):
    """줄의 낱말을 견줄 꼴로 푼다. 부호는 버리고 자리는 남긴다."""
    return [(norm(m.group(0)), w[1], w[2:]) for w in L for m in WORD.finditer(NOTEMARK.sub(" ", w[0]))]


def source():
    """원문/ 전체의 낱말: [(낱말, 단위, 원서 쪽, 바로 뒤에 주 번호가 있나)]"""
    out = []
    for f in [u + ".txt" for u in T.source_units()] + sorted(f for f in T.names(T.SRC) if re.match(r"(앞뒤|참고문헌)", f)):
        t = T.read(os.path.join(T.SRC, f))
        if f.startswith("u"):
            t = T.source(f[:-4])["text"]
        for lab, seg in T.pages(t):
            for m in re.finditer("(" + WORD.pattern + r")([^\w\s]{0,3}\s?" + T.UP + r")?|\[\^\d+\]:", T.nfc(seg)):
                if m.group(1):
                    out.append((norm(m.group(1)), f[:-4], lab, bool(m.group(2))))
                elif out:
                    out[-1] = (*out[-1][:3], True)
    return out


def read_page(pdf, i, langs):
    """한 쪽을 다시 읽는다. 읽어 둔 것이 있으면 그것을 쓴다."""
    import pymupdf
    p = os.path.join(READ, f"p{i:04d}.tsv")
    if not os.path.exists(p):
        with pymupdf.open(pdf) as d:
            img = d[i - 1].get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY).tobytes("png")
        r = subprocess.run(["tesseract", "stdin", "stdout", "-l", langs, "--psm", "4", "-c", "thresholding_method=2", "tsv"], input=img, capture_output=True, env=dict(os.environ, OMP_THREAD_LIMIT="1"))
        if r.returncode:
            sys.exit(f"{i}쪽을 읽지 못했다: {r.stderr.decode('utf-8', 'replace')[:300]}")
        T.write(p + ".새것", r.stdout.decode("utf-8", "replace"))
        os.replace(p + ".새것", p)
    return lines(T.read(p))


def votes(w, at):
    """이 낱말들이 원문의 어디쯤인가를 세 낱말씩 찾아 센다: {원문 자리: 가리킨 수}"""
    V = collections.Counter()
    for i in range(len(w) - N + 1):
        P = at.get(tuple(w[i:i + N]), ())
        for p in P if len(P) <= 40 else ():
            V[p - i] += 1
    return V


def anchor(V, home, near):
    """그 쪽의 글이 몰린 데(home)에서 먼저 고른다. 같은 구절이 책의 다른 데에 또 있으면, 틀린 줄이 거기 있는 멀쩡한 줄과 짝지어져 잘못이 숨기 때문이다."""
    V = {k: v for k, v in V.items() if home[0] <= k <= home[1]} or V
    if not V:
        return None
    around = {k: sum(V.get(k + d, 0) for d in (-2, -1, 0, 1, 2)) for k in V}
    best = max(around.values())
    return min((k for k in V if around[k] >= 0.8 * best), key=lambda k: (abs(k - near) if near is not None else 0, -V[k]))


def compare(L, S, at, freq):
    """한 쪽의 줄들을 원문과 맞댄다: ([(까닭, 원문 자리, 원문, 다시 읽은 것, 상자)], [(원문에 없는 줄, 상자)], 찾은 줄 수, 모든 줄 수)"""
    got, seen, found, total, near = [], set(), 0, 0, None
    W = [split(l) for l in L]
    box = lambda ws: (min(x[2][0] for x in ws), min(x[2][1] for x in ws), max(x[2][2] for x in ws), max(x[2][3] for x in ws))
    miss, spot, Vs = [], [], [votes([x[0] for x in w], at) if len(w) > N else {} for w in W]
    B = collections.Counter(b for V in Vs for b in {k // 300 for k in V})
    c = max(B, key=lambda b: B[b - 1] + 2 * B[b] + B[b + 1]) if B else 0
    home = (c - 1) * 300, (c + 2) * 300
    for i, w in enumerate(W):
        if len(w) < N + 1:
            spot.append(None)
            continue
        total += 1
        k = anchor(Vs[i], home, near)
        spot.append(k)
        if k is None:
            miss.append(i)
        else:
            found += 1
            near = k + len(w)
    first, end = min((i for i, k in enumerate(spot) if k is not None), default=-1), max((i for i, k in enumerate(spot) if k is not None), default=-1)
    for i, w in enumerate(W):
        if spot[i] is None:
            continue
        ws = list(w)
        for j in range(i + 1, min(i + 4, len(W))):          # 줄이 바뀌는 데서 빠진 말도 보이게 몇 줄씩 겹쳐 본다. 낱말이 몇 안 되는 줄은 앞 줄에 딸린 것으로 본다
            if len(W[j]) > N and (spot[j] is None or abs(spot[j] - spot[i] - len(ws)) > 12):
                break
            ws += W[j]
        a = max(0, spot[i] - 3)
        src = S[a:spot[i] + len(ws) + 6]
        x, y = [s[0] for s in src], [z[0] for z in ws]
        ops = difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes()
        same = [o for o in ops if o[0] == "equal" and (o[2] - o[1] >= 2 or o[3] == 0 or o[4] == len(y))]
        if not same:
            continue
        lo, hi = same[0][1], same[-1][2]          # 양 끝의 어긋남은 창을 넉넉히 잡아 생긴 것이다
        for tag, i1, i2, j1, j2 in ops:
            if tag == "equal":
                for d in range(i2 - i1):
                    z = ws[j1 + d]
                    if z[1] < DIM and (careful(z[0]) or z[0].isdigit() and len(z[0]) > 1) and (a + i1 + d, "흐림") not in seen:
                        seen.add((a + i1 + d, "흐림"))
                        got.append(("흐림", a + i1 + d, x[i1 + d], z[0], box(w)))
                continue
            if i1 < lo or i2 > hi:
                edge = [z for z in y[j1:j2] if careful(z) and z not in x[i1:i2]] if j2 - j1 <= 2 and (j1 == 0 and i == first or j2 == len(y) and i == end) else []
                if not edge:
                    continue          # 쪽의 첫머리와 끝에서는 부정하는 말만 본다
                i1 = i2 = lo if i1 < lo else hi
            if (a + i1, a + i2) in seen:
                continue
            o, r = x[i1:i2], y[j1:j2]
            if "".join(o) == "".join(r) or not o and all(z.isdigit() and len(z) < 4 for z in r) and any(s[3] for s in src[max(0, i1 - 1):i1 + 1]):
                continue          # 띄어쓰기만 다르거나, 어깨에 붙은 주 번호를 읽은 것이다
            mine, other = {z for z in o if careful(z)}, {z for z in r if careful(z)}
            sure = [z[1] for z in ws[j1:j2]]
            if mine != other:
                why = "부정·한정"
            elif [re.sub(r"\D", "", z) for z in o if re.search(r"\d", z)] != [re.sub(r"\D", "", z) for z in r if re.search(r"\d", z)]:
                why = "숫자"
            elif not o and len(r) >= 3 and sum(freq[z] > 0 for z in r) >= 0.6 * len(r):
                why = "빠진 글"
            elif o and r and all(freq[z] > 1 and len(z) > 2 for z in o) and all(freq[z] > 1 and len(z) > 2 for z in r) and min(sure) >= DIM:
                why = "다른 낱말"
            elif o and r and any(freq[z] == 1 and len(z) > 3 for z in o) and all(freq[z] > 1 for z in r) and min(sure) >= DIM:
                why = "깨진 낱말"
            else:
                continue
            seen.add((a + i1, a + i2))
            b = ws[max(0, j1 - 1):j2 + 1] or w
            mark = lambda t, p, q: " ".join(t[max(0, p - 5):p]) + " 【" + " ".join(t[p:q]) + "】 " + " ".join(t[q:q + 5])
            got.append((why, a + i1, mark(x, i1, i2), mark(y, j1, j2), box(b)))
    text = [(i, " ".join(z[0] for z in L[i])) for i in miss if sum(freq[z[0]] > 0 for z in W[i]) >= 0.6 * len(W[i]) or sum(z[1] for z in W[i]) >= 80 * len(W[i])]          # 그림이나 얼룩을 글로 읽은 줄은 뺀다
    return got, [(t, box(W[i])) for i, t in text], found, total


def span(s, n):
    P = [int(x) for x in re.findall(r"\d+", s or "")] or [1, n]
    return range(max(1, P[0]), min(n, P[-1]) + 1)


def sheets(pdf, rows, spots):
    """볼 자리를 원서에서 잘라 번호를 붙여 한 장에 스무 곳씩 모은다. 쪽을 통째로 보는 것보다 훨씬 가볍다."""
    import pymupdf
    src = pymupdf.open(pdf)
    rows, files = [r for r in rows if r["번호"] in spots], []
    for s in range(0, len(rows), 20):
        doc, y, part = pymupdf.open(), 8, rows[s:s + 20]
        page = doc.new_page(width=620, height=60 * len(part) + 400)
        for r in part:
            p = src[int(r["쪽"]) - 1]
            x0, y0, x1, y1 = (v * 72 / DPI for v in spots[r["번호"]])
            h = max(9, y1 - y0)
            clip = pymupdf.Rect(p.rect.x0 + p.rect.width * 0.04, p.rect.y0 + y0 - 0.8 * h, p.rect.x1 - p.rect.width * 0.04, p.rect.y0 + y1 + 0.8 * h) & p.rect
            high = 570 * clip.height / clip.width
            page.insert_text((4, y + 12), r["번호"], fontsize=11, color=(0.8, 0, 0))
            page.insert_image(pymupdf.Rect(40, y, 610, y + high), pixmap=p.get_pixmap(clip=clip, dpi=170))
            y += high + 8
        f = f"{s // 20 + 1:02d}.png"
        page.get_pixmap(clip=pymupdf.Rect(0, 0, 620, y), dpi=130).save(os.path.join(OUT, f))
        files.append(f)
        for r in part:
            r["그림"] = f
    return files


def table():
    p = os.path.join(OUT, "목록.tsv")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def cmd_check(a):
    try:
        import pymupdf
    except ImportError:
        sys.exit("pymupdf가 없다. pip install pymupdf --break-system-packages")
    if not shutil.which("tesseract"):
        sys.exit("tesseract가 없다. apt-get install -y tesseract-ocr를 하고 다시 돌린다.")
    c = json.loads(T.read("견적/세기.json")) if os.path.exists("견적/세기.json") else {}
    s = importlib.util.spec_from_file_location("estimate", os.path.join(os.path.dirname(os.path.abspath(__file__)), "estimate.py"))
    E = importlib.util.module_from_spec(s)
    s.loader.exec_module(E)
    langs = E.tess_langs(a.lang or c.get("lang") or "en")
    S = source()
    if not S:
        sys.exit("원문/에 글이 없다. 원문을 먼저 만든다.")
    at, freq = collections.defaultdict(list), collections.Counter(w for w, *_ in S)
    for i in range(len(S) - N + 1):
        at[tuple(w for w, *_ in S[i:i + N])].append(i)
    todo, begin, P = list(span(a.pages, len(pymupdf.open(a.pdf)))), time.time(), {}
    with ThreadPoolExecutor(max(1, min(4, os.cpu_count() or 1))) as ex:
        for k in range(0, len(todo), 8):
            if time.time() - begin > a.seconds:
                sys.exit(f"{len(todo)}쪽 가운데 {k}쪽을 읽고 시간이 다 되어 멈췄다. 같은 명령을 다시 돌리면 이어서 읽는다.")
            P.update(zip(todo[k:k + 8], ex.map(lambda i: read_page(a.pdf, i, langs), todo[k:k + 8])))
    old = {(r["쪽"], r["까닭"], r["원문"], r["다시 읽은 것"]): r["판정"] for r in table()}          # 다시 돌려도 판정한 것은 남긴다
    rows, spots, lost, gone = [], {}, [], collections.Counter()
    R = {i: compare(L, S, at, freq) for i, L in P.items()}
    for _, miss, _, _ in R.values():
        gone.update({re.sub(r"[\W\d_]+", "", t).lower() for t, _ in miss})          # 여러 쪽에 되풀이되는 줄은 쪽 머리글이다
    for i, (got, miss, found, total) in R.items():
        if total and found < 0.5 * total:
            lost.append(i)
            continue
        for why, pos, x, y, b in got + [("빠진 글", None, "", t, b) for t, b in miss if gone[re.sub(r"[\W\d_]+", "", t).lower()] < 3]:
            n = f"{len(rows) + 1}"
            u = "{1}:{2}".format(*S[min(pos, len(S) - 1)]) if pos is not None else ""
            rows.append({"번호": n, "쪽": str(i), "자리": u, "까닭": why, "원문": x, "다시 읽은 것": y, "그림": "", "판정": old.get((str(i), why, x, y), "")})
            spots[n] = b
    os.makedirs(OUT, exist_ok=True)
    F = sheets(a.pdf, [r for r in rows if not r["판정"]], spots)
    with open(os.path.join(OUT, "목록.tsv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLS, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    C = collections.Counter(r["까닭"] for r in rows)
    print(f"{len(P)}쪽을 다시 읽었다. 볼 자리 {len(rows)}곳: " + (", ".join(f"{k} {n}" for k, n in C.most_common()) or "없음") + f". 목록: {OUT}/목록.tsv" + (f", 그림 {len(F)}장: {OUT}/{F[0]}–{F[-1]}" if F else ""))
    if lost:
        print("원문/에서 절반도 찾지 못한 쪽(색인과 차례가 아니면 원문에 빠졌거나 크게 깨진 것이다): PDF " + ", ".join(map(str, lost)) + "쪽")
    print("그림을 보고 원문/을 고친 뒤 판정 칸을 채운다. 그다음 python3 ocr.py left를 돌린다.")


def cmd_left(a):
    R = table()
    if not R and not os.path.exists(os.path.join(OUT, "목록.tsv")):
        sys.exit("확인/목록.tsv가 없다. ocr.py check를 먼저 돌린다.")
    L = [r for r in R if (r["판정"] or "").strip() not in DONE]
    for r in L[:40]:
        print(f"{r['번호']}. PDF {r['쪽']}쪽 {r['자리']} {r['까닭']}: {r['원문']} / {r['다시 읽은 것']}")
    dim = [r for r in R if (r["판정"] or "").strip() == "모르겠다"]
    if dim:
        print("모르겠다고 한 자리. 그 단위의 [지침]에 ‘OCR이 못 미더운 곳’으로 적어 번역자가 역주나 ‘흔들린 곳’으로 다루게 한다: " + ", ".join(f"{r['자리'] or 'PDF ' + r['쪽'] + '쪽'}" for r in dim))
    print(f"{len(R)}곳 가운데 {len(L)}곳이 남았다." + (" 판정 칸에는 " + ", ".join(DONE) + " 가운데 하나를 적는다." if L else ""))
    sys.exit(1 if L else 0)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    q = p.add_subparsers(dest="cmd", required=True, metavar="명령")
    x = q.add_parser("check")
    x.add_argument("pdf")
    x.add_argument("--pages", help="PDF에서 센 차례. 12-340")
    x.add_argument("--lang", choices=("en", "de", "fr", "la", "es", "it", "pt", "nl"), help="주지 않으면 견적에서 센 말")
    x.add_argument("--seconds", type=int, default=480, help="이만큼 읽고 멈춘다. 다시 돌리면 잇는다")
    q.add_parser("left")
    a = p.parse_args()
    globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    main()
