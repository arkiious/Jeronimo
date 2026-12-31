#!/usr/bin/env python3
"""원서 PDF의 그림(사진, 도판, 도표, 지도)을 꺼내고, 옮긴 책에 다 실렸는지 본다.

  python3 figures.py pull  <원서.pdf> [그림]                                    그림과 설명문을 찾아 꺼내고 그림/목록.tsv를 만든다. 목록이 이미 있으면 목록대로 다시 꺼낸다
  python3 figures.py crop  <원서.pdf> "<번호>" <쪽> <왼> <위> <오른> <아래> [그림]   쪽에서 잘라 목록에 넣거나 고친다. 네 값은 쪽의 너비와 높이를 100으로 본 자리다
  python3 figures.py check <그림> <옮긴책.pdf>                                   목록의 그림이 옮긴 책에 모두 있는지, 크기가 원서와 같은지 본다

pymupdf가 있어야 한다(pip install pymupdf). '쪽'은 인쇄된 쪽 번호가 아니라 PDF의 몇 번째 쪽인지다.
목록의 '번호'는 ‘그림 1.1’, ‘도판 IV’, ‘지도 2’처럼 종류와 함께 적고, 설명문이 없는 그림은 ‘쪽38-1’로 적는다.
'너비'는 원서에서 그 그림이 글 너비의 몇 %를 차지했는지다. '방법'은 이렇게 읽는다.
  꺼냄      PDF에 든 사진 파일을 그대로 꺼냈다.
  잘라 냄   쪽에서 잘라 냈다(조각난 사진, crop으로 자른 것).
  어림      설명문은 있는데 사진 파일이 없어(선으로 그린 도표, 스캔한 책) 자리를 어림으로 잘랐다. 눈으로 보고 crop으로 바로잡는다.
"""
import collections
import csv
import os
import re
import statistics
import sys

try:
    import pymupdf
except ImportError:
    sys.exit("pymupdf가 없다. pip install pymupdf --break-system-packages")

COLS = ["번호", "파일", "쪽", "왼", "위", "오른", "아래", "너비", "방법", "앞글", "뒷글", "설명문"]
KIND = {"그림": "Figure|Figura|Figuur|Fig|Illustration|Illus|Ilustración|Illustrazione|Abbildung|Abb|Afbeelding|Afb|그림|삽화", "도판": "Plate|Tafel|Planche|Lámina|Tavola|Tav|도판", "지도": "Map|Karte|Carte|Mapa|Mappa|Kaart|지도",
        "사진": "Photograph|Photo|Foto|Image|사진", "도표": "Diagram|Chart|Graph|Gráfico|Grafico|Grafiek|도표"}
NUM = r"(?:\d+|[IVXLC]+|[A-Z](?=[.\-–]?\d))(?:[.\-–]?\d+)*[a-z]?"
CAPS = [(k, re.compile(rf"^\s*(?i:{w})\.?\s*({NUM})(?!\w)")) for k, w in KIND.items()]
SRC = re.compile(r"(?i)^\s*(source|photo|credit|courtesy|quelle|foto|출처|사진)\b")
MANY = 4                      # 같은 그림이 이만큼의 쪽에 나오면 장식으로 본다. 그보다 적으면 저자가 다시 보인 그림일 수 있어 목록에 넣고 눈으로 가린다
SMALL, FULL = 0.03, 0.85      # 쪽 넓이의 3%보다 작으면 장식, 85%보다 크면 쪽 전체(스캔이나 표지)로 본다


def norm(s):
    return re.sub(r"\s+", " ", s).strip()


def label(t):
    """설명문이면 '그림 1.1', '도판 IV'처럼 종류와 번호를, 아니면 빈 글을 낸다. 종류를 함께 적어야 Figure 2와 Map 2가 섞이지 않는다."""
    return next((f"{k} {m.group(1)}" for k, p in CAPS if (m := p.match(t))), "")


def texts(page):
    return sorted(((pymupdf.Rect(b[:4]), norm(b[4])) for b in page.get_text("blocks") if b[6] == 0 and norm(b[4])), key=lambda x: (x[0].y0, x[0].x0))


def column(doc):
    """글 너비. 쪽마다 가장 넓은 글 덩어리를 재어 그 가운데 값을 쓴다."""
    ws = [max(r.width for r, _ in t) for p in doc for t in [texts(p)] if t]
    return statistics.median(ws) if ws else doc[0].rect.width * 0.75


def pictures(page):
    """쪽에 놓인 사진: (자리, xref, 바로 선 온전한 사진인가)"""
    out = []
    for im in page.get_image_info(xrefs=True):
        r = pymupdf.Rect(im["bbox"]) & page.rect
        a, b, c, d = im["transform"][:4]
        if not r.is_empty and abs(r) / abs(page.rect) >= SMALL:
            out.append((r, im["xref"], a > 0 and d > 0 and abs(b) + abs(c) < 0.01 * (a + d) and page.rotation == 0))
    return out


def join(ims):
    """맞붙은 조각은 한 그림으로 본다."""
    ims = list(ims)
    done = False
    while not done:
        done = True
        for i in range(len(ims)):
            for j in range(i + 1, len(ims)):
                if (ims[i][0] + (-3, -3, 3, 3)).intersects(ims[j][0]):
                    ims[i] = (ims[i][0] | ims[j][0], 0, False)
                    del ims[j]
                    done = False
                    break
            if not done:
                break
    return ims


def ink(page, r):
    """빈 데를 잘라 내고 무언가 그려진 자리만 남긴다."""
    if r.is_empty or r.width < 20 or r.height < 20:
        return None
    k = 100 / 72
    px = page.get_pixmap(clip=r, dpi=100, colorspace=pymupdf.csGRAY)
    w, h, s, st = px.width, px.height, px.samples, px.stride
    rows = [y for y in range(h) if sum(1 for v in s[y * st:y * st + w] if v < 190) > 1]
    if not rows:
        return None
    cols = [x for x in range(w) if sum(1 for y in range(rows[0], rows[-1] + 1) if s[y * st + x] < 190) > 1]
    if not cols:
        return None
    b = pymupdf.Rect(r.x0 + cols[0] / k, r.y0 + rows[0] / k, r.x0 + (cols[-1] + 1) / k, r.y0 + (rows[-1] + 1) / k)
    return b + (-2, -2, 2, 2) if abs(b) / abs(page.rect) >= SMALL and b.height > 0.05 * page.rect.height else None


def gap(page, cap, ts, W):
    """설명문 위나 아래의, 본문이 없는 자리. 그림이 거기 있다고 어림한다."""
    H = page.rect.height
    wide = [r for r, t in ts if r not in cap and r.width >= 0.6 * W and len(t) > 25]
    head = max([r.y1 for r, _ in ts if r.y1 < 0.09 * H and r not in cap], default=0.04 * H)
    foot = min([r.y0 for r, _ in ts if r.y0 > 0.93 * H and r not in cap], default=0.96 * H)
    x0, x1 = min([r.x0 for r in wide] + [cap.x0]), max([r.x1 for r in wide] + [cap.x1])
    if x1 - x0 < W * 0.95:
        x0, x1 = max(0, min(x0, (page.rect.width - W) / 2)), min(page.rect.width, max(x1, (page.rect.width + W) / 2))
    up = max([r.y1 for r in wide if r.y1 <= cap.y0 + 2] + [head])
    down = min([r.y0 for r in wide if r.y0 >= cap.y1 - 2] + [foot])
    got = [b for b in (ink(page, pymupdf.Rect(x0, up + 2, x1, cap.y0 - 2)), ink(page, pymupdf.Rect(x0, cap.y1 + 2, x1, down - 2))) if b]
    return max(got, key=lambda b: b.height) if got else None


def whole_cap(ts, cap):
    """여러 토막으로 나뉜 설명문과 출처를 한데 모은다."""
    box, text = pymupdf.Rect(cap), next(t for r, t in ts if r == cap)
    for r, t in ts:
        d = r.y0 - box.y1
        if r != cap and r.x0 < box.x1 and box.x0 < r.x1 and -2 < d < (16 if SRC.match(t) else 5) and not label(t):
            box, text = box | r, text + " " + t
    return box, text


def body(doc, i):
    """쪽 머리글과 그림 설명문을 뺀 글"""
    ts, H = texts(doc[i]), doc[i].rect.height
    caps = [whole_cap(ts, r)[0] for r, t in ts if label(t)]
    return [(r, t) for r, t in ts if not (len(t) <= 60 and (r.y1 < 0.09 * H or r.y0 > 0.93 * H)) and not any(r in c for c in caps)]


def around(doc, i, box, cap):
    """그림이 놓인 자리의 바로 앞 글과 뒷글. 원문에 자리를 표시할 때 쓴다. 그 쪽에 없으면 앞뒤 쪽에서 찾는다."""
    top, bot = (min(box.y0, cap.y0), max(box.y1, cap.y1)) if cap else (box.y0, box.y1)
    a = [t for r, t in body(doc, i) if r.y1 <= top + 3]
    b = [t for r, t in body(doc, i) if r.y0 >= bot - 3]
    for j in range(i - 1, max(-1, i - 4), -1):
        a = a or [t for _, t in body(doc, j)]
    for j in range(i + 1, min(len(doc), i + 4)):
        b = b or [t for _, t in body(doc, j)]
    return (a[-1][-45:] if a else ""), (b[0][:45] if b else "")


def row(doc, i, no, box, how, W, cap=None, text=""):
    R = doc[i].rect
    a, b = around(doc, i, box, cap)
    v = [100 * (box.x0 - R.x0) / R.width, 100 * (box.y0 - R.y0) / R.height, 100 * (box.x1 - R.x0) / R.width, 100 * (box.y1 - R.y0) / R.height]
    return dict(zip(COLS, [no, "", i + 1, *(round(min(100, max(0, x)), 2) for x in v), min(100, round(100 * box.width / W)), how, a, b, text]))


def find(doc):
    W, pics = column(doc), [pictures(p) for p in doc]
    whole = [any(abs(r) / abs(doc[i].rect) > FULL for r, *_ in ps) for i, ps in enumerate(pics)]
    scan = sum(whole) >= 0.5 * len(doc)
    seen = collections.Counter(x for ps in pics for x in {x for _, x, _ in ps if x})
    got, loose = {}, []
    deco = {x: [i + 1 for i, ps in enumerate(pics) if any(x == q for _, q, _ in ps)] for x, n in seen.items() if n > 1 and not scan}
    twice, deco = {x: v for x, v in deco.items() if len(v) < MANY}, {x: v for x, v in deco.items() if len(v) >= MANY}
    if deco:
        print("여러 쪽에 되풀이되어 장식으로 보고 뺀 그림(한 쪽씩은 눈으로 본다. 본문의 그림이면 crop으로 넣는다): " + "; ".join("PDF " + ", ".join(map(str, v[:6])) + ("…" if len(v) > 6 else "") + "쪽" for v in deco.values()))
    if twice:
        print("두세 쪽에 되풀이된 그림. 목록에 넣었으니 장식이면 그 줄을 지운다: " + "; ".join("PDF " + ", ".join(map(str, v)) + "쪽" for v in twice.values()))
    for i, page in enumerate(doc):
        ims = join(p for p in pics[i] if abs(p[0]) / abs(page.rect) <= FULL and (seen[p[1]] < 2 if scan else p[1] not in deco))
        if whole[i] and not scan and 0 < i < len(doc) - 1:      # 한 쪽을 다 차지한 도판
            ims = [p for p in pics[i] if abs(p[0]) / abs(page.rect) > FULL][:1]
        ts, used = texts(page), set()
        for cap, t in ts:
            no = label(t)
            if not no:
                continue
            cap, t = whole_cap(ts, cap)
            near = sorted((min(abs(cap.y0 - r.y1), abs(r.y0 - cap.y1)), k) for k, (r, *_) in enumerate(ims) if k not in used and r.x0 < cap.x1 and cap.x0 < r.x1)
            if near and near[0][0] < 0.15 * page.rect.height:
                r, _, ok = ims[near[0][1]]
                used.add(near[0][1])
                new = row(doc, i, no, r, "꺼냄" if ok else "잘라 냄", W, cap, t)
            else:
                r = gap(page, cap, ts, W)
                if not r:
                    continue
                new = row(doc, i, no, r, "어림", W, cap, t)
            old = got.get(no)
            if not old or (old["방법"] == "어림") > (new["방법"] == "어림"):
                got[no] = new
        for k, (r, _, ok) in enumerate(ims):
            if k not in used and 0 < i < len(doc) - 1:      # 첫 쪽과 끝 쪽은 표지다
                loose.append(row(doc, i, f"쪽{i + 1}-{k + 1}", r, "꺼냄" if ok else "잘라 냄", W))
    if scan:
        print("쪽마다 한 장으로 스캔한 책이다. 설명문을 보고 자리를 어림했으므로 모두 눈으로 보고 crop으로 바로잡는다. 설명문이 없는 그림은 찾지 못한다.")
    return sorted([*got.values(), *loose], key=lambda r: (r["쪽"], float(r["위"])))


def save(doc, r, out):
    page = doc[int(r["쪽"]) - 1]
    R = page.rect
    box = pymupdf.Rect(R.x0 + R.width * float(r["왼"]) / 100, R.y0 + R.height * float(r["위"]) / 100, R.x0 + R.width * float(r["오른"]) / 100, R.y0 + R.height * float(r["아래"]) / 100)
    name, data, ext = re.sub(r"[^0-9A-Za-z가-힣]+", "_", r["번호"]).strip("_"), None, ""
    if r["방법"] == "꺼냄":
        for q, x, ok in pictures(page):
            if x and ok and abs(q & box) > 0.95 * abs(q | box):
                im = doc.extract_image(x)
                if im["ext"] in ("jpeg", "jpg", "png") and im["colorspace"] in (1, 3) and not im["smask"]:
                    data, ext = im["image"], "png" if im["ext"] == "png" else "jpg"
    if data is None:
        px = page.get_pixmap(clip=box, dpi=300)
        data, ext = px.tobytes("png"), "png"
        if len(data) > 4_000_000:
            data, ext = px.tobytes("jpeg", jpg_quality=92), "jpg"
        r["방법"] = "잘라 냄" if r["방법"] == "꺼냄" else r["방법"]
    r["파일"] = f"{name}.{ext}"
    open(os.path.join(out, r["파일"]), "wb").write(data)


def read(out):
    p = os.path.join(out, "목록.tsv")
    return list(csv.DictReader(open(p, encoding="utf-8"), delimiter="\t")) if os.path.exists(p) else None


def write(out, rows):
    with open(os.path.join(out, "목록.tsv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLS, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def cmd_pull(pdf, out="그림"):
    os.makedirs(out, exist_ok=True)
    doc, rows = pymupdf.open(pdf), read(out)
    again = rows is not None
    rows = rows if again else find(doc)
    for r in rows:
        save(doc, r, out)
    write(out, rows)
    print(f"그림 {len(rows)}개를 {'목록대로 다시 꺼냈다' if again else '찾아 꺼냈다'}. 목록: {os.path.join(out, '목록.tsv')}")
    for r in rows:
        note = " ← 눈으로 보고 crop으로 바로잡는다" if r["방법"] == "어림" else " ← 설명문이 없다. 장식이면 목록에서 지운다" if not r["설명문"] else ""
        print(f"  {r['번호']} | PDF {r['쪽']}쪽 | 글 너비의 {r['너비']}% | {r['방법']} | {r['파일']} | {r['설명문'][:60]}{note}")


def cmd_crop(pdf, no, page, x0, y0, x1, y1, out="그림"):
    os.makedirs(out, exist_ok=True)
    doc, rows, i = pymupdf.open(pdf), read(out) or [], int(page) - 1
    no = no if re.match(r"(그림|도판|지도|사진|도표|쪽)", no) else f"그림 {no}"
    R, v = doc[i].rect, [float(x) / 100 for x in (x0, y0, x1, y1)]
    if not (0 <= v[0] < v[2] <= 1 and 0 <= v[1] < v[3] <= 1):
        sys.exit("네 값은 왼 < 오른, 위 < 아래이고 0에서 100 사이여야 한다")
    ts = texts(doc[i])
    cap = next((whole_cap(ts, r) for r, t in ts if label(t) == no), (None, ""))
    new = row(doc, i, no, pymupdf.Rect(R.x0 + R.width * v[0], R.y0 + R.height * v[1], R.x0 + R.width * v[2], R.y0 + R.height * v[3]), "잘라 냄", column(doc), *cap)
    save(doc, new, out)
    for r in rows:
        if r["번호"] == no and r["파일"] and r["파일"] != new["파일"] and os.path.exists(os.path.join(out, r["파일"])):
            os.remove(os.path.join(out, r["파일"]))
    write(out, sorted([r for r in rows if r["번호"] != no] + [new], key=lambda r: (int(r["쪽"]), float(r["위"]))))
    print(f"{no}: {new['파일']}, 글 너비의 {new['너비']}%")


def face(px):
    """그림을 열여섯 칸씩 줄인 밝기. 설명문이 없는 그림을 생김새로 찾을 때 쓴다."""
    px = pymupdf.Pixmap(px, 0) if px.alpha else px
    px = px if px.colorspace and px.colorspace.n == 1 else pymupdf.Pixmap(pymupdf.csGRAY, px)
    px = pymupdf.Pixmap(px, 16, 16, None)
    return [px.samples[y * px.stride + x] for y in range(16) for x in range(16)]


def alike(doc, pics, f, used):
    """옮긴 책에서 그 그림 파일과 생김새가 같은 자리: (쪽, 차례) 또는 None"""
    if not os.path.exists(f):
        return None
    src = pymupdf.Pixmap(f)
    want, shape, got = face(src), src.width / src.height, []
    for i, ps in enumerate(pics):
        for k, b in enumerate(ps):
            if (i, k) in used or abs(b) / abs(doc[i].rect) < 0.005 or abs(b.width / max(1, b.height) / shape - 1) > 0.06:
                continue
            d = sum(abs(x - y) for x, y in zip(want, face(doc[i].get_pixmap(clip=b, dpi=100)))) / 256
            if d < 14:
                got.append((round(d), i, k))
    return min(got)[1:] if got else None


def cmd_check(out, pdf):
    rows, doc = read(out), pymupdf.open(pdf)
    if rows is None:
        sys.exit(f"{out}/목록.tsv가 없다. 먼저 pull을 돌린다")
    W, bad, shown, used = column(doc), 0, 0, set()
    only = collections.Counter(r["번호"].split()[1] for r in rows if r["설명문"])
    pics = [[pymupdf.Rect(im["bbox"]) for im in p.get_image_info()] for p in doc]
    lines = [[(pymupdf.Rect(l["bbox"]), norm("".join(s["text"] for s in l["spans"]))) for b in p.get_text("dict")["blocks"] for l in b.get("lines", [])] for p in doc]
    for r in sorted(rows, key=lambda r: not r["설명문"]):          # 설명문이 있는 것부터 짝을 지어 두고, 없는 것은 남은 그림에서 생김새로 찾는다
        hit = None
        if not r["설명문"]:
            at = alike(doc, pics, os.path.join(out, r["파일"] or "-"), used)
            hit = at and (at[0], pics[at[0]][at[1]])
            used |= {at} if at else set()
        for i, ls in enumerate(lines if r["설명문"] else []):
            for c, t in ls:
                no = label(re.sub(r"(?<=\d)(?=[가-힣])", " ", t))
                if no == r["번호"] or no and no.split()[1] == r["번호"].split()[1] and only[no.split()[1]] == 1:      # Plate를 ‘그림’으로 옮겼어도 번호가 하나뿐이면 찾는다
                    q = [b for b in pics[i] if abs(b) / abs(doc[i].rect) > 0.01 and min(abs(c.y0 - b.y1), abs(b.y0 - c.y1)) < 0.08 * doc[i].rect.height]
                    hit = hit or (q and (i, max(q, key=abs)))
        if not hit:
            bad += 1
            print(f"빠짐: {r['번호']} (원서 PDF {r['쪽']}쪽) {r['설명문'][:50] or '설명문이 없는 그림이다. 장식이라 싣지 않은 것이면 목록에서 지운다'}")
            continue
        shown += 1
        used |= {(hit[0], k) for k, b in enumerate(pics[hit[0]]) if b == hit[1]}
        w = round(100 * hit[1].width / W)
        print(f"있음: {r['번호']} → {hit[0] + 1}쪽, 글 너비의 {w}%(원서 {r['너비']}%)" + (" ← 크기가 다르다" if abs(w - int(r["너비"])) > 8 else ""))
    print(f"그림 {shown + bad}개 가운데 {shown}개가 실렸다." + (" 빠진 것을 채우고 다시 짠다." if bad else " 그림이 든 쪽을 원서의 그 쪽과 나란히 떠서 자리와 방향을 본다."))
    sys.exit(1 if bad else 0)


CMDS = dict(pull=(cmd_pull, 1, 2), crop=(cmd_crop, 7, 8), check=(cmd_check, 2, 2))
if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] not in CMDS or not CMDS[a[0]][1] <= len(a) - 1 <= CMDS[a[0]][2]:
        sys.exit(__doc__)
    CMDS[a[0]][0](*a[1:])
