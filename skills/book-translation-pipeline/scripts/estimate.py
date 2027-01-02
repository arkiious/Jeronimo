#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""estimate.py: 책 한 권(또는 여러 권)의 번역 견적을 낸다. 절차는 references/estimate.md에 있다.

  count   원서.pdf [2권.pdf …]          책을 센다 → 견적/세기.json, 표본_쉬움·보통·어려움.txt
  plan    --density 2 [--plan max]      어림 견적 → 견적/설정_01.json, 견적/견적서.md
  usage                                 지금 사용률(상태 줄이 남긴 값)
  pilot   --duel                        시험 번역으로 잰 값을 넣어 검수의 노력 단계, 검수 횟수, 단위 크기를 확정한다
  turn                                  이번 회차에 옮길 단위 수
  next                                  다음 예약의 cron. 24시간에 나누어떨어지지 않는 간격이면 회차마다 이것으로 옮긴다
  recheck --chars N --units N --escaped M …   한 장이 끝날 때마다 다시 잰다
  pace    --every 8 | --mode 이어서      하던 책의 예약 간격을 바꾼다
  statusline                            상태 줄에 걸어 두면 사용률을 파일로 남긴다(환경.md의 ‘사용량 재기’)

설정은 덮어쓰지 않는다. 값이 바뀔 때마다 다음 번호로 적고, 늘 번호가 가장 큰 것을 쓴다.
요금제와 토큰의 값은 환경.md의 ‘도구가 읽는 값’에서 읽는다. 이 파일 옆에 tool.py를 둔다.
필요한 것: Python 3.9 이상, poppler(pdftotext·pdfinfo·pdftoppm). 스캔본이면 tesseract도.
"""
import argparse, importlib.util, json, math, os, re, shutil, statistics as st, subprocess, sys, time, unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from pathlib import Path

sys.dont_write_bytecode = True          # 책 폴더에 __pycache__를 남기지 않는다
_s = importlib.util.spec_from_file_location("tool", os.path.join(os.path.dirname(os.path.abspath(__file__)), "tool.py"))
_t = importlib.util.module_from_spec(_s)
_s.loader.exec_module(_t)
ENV = _t.env()

# ── 기준값 ─────────────────────────────────────────────────────────────
# 단위: 논문집 한 권(29단위)을 옮기며 고친 기록에서 얻은 출발점이다. 검수자가 한 번에 잡는 잘못은
# 단위가 길든 짧든 비슷했고(다섯 곳쯤), 1만 자에 한 곳쯤은 검수를 통과했다. 시험 번역으로 고쳐 쓴다.
UNIT_MAX, UNIT_BASE, UNIT_MIN, UNIT_STEP = 26000, 24000, 12000, 800   # 원문 글자 수, 난도 1점마다 줄이는 양
ESCAPE_MANY, ESCAPE_FEW = 1.0, 0.3      # 첫 검수가 놓친 '뜻이 달라지는 잘못'이 원문 1만 자에 몇 곳인가
# 쓰는 양: 한 단위에 드는 값을 달러로 어림한 식(k는 원문 천 자)과, 요금제의 한 주 치. 값과 그 출처는 환경.md에 있다.
COST = {k: (lambda k, a=a, b=b: a + b * k) for k, (a, b) in (("translate", ENV["한 단위에 드는 값"]["번역"]), ("review", ENV["한 단위에 드는 값"]["검수"]), ("edit", ENV["한 단위에 드는 값"]["편집"]))}
PLANS = ENV["요금제"]
PER_MINUTE = ENV["일한 1분에 드는 값"]      # 사용률도 토큰도 모를 때만 쓴다
PRICE = dict(zip(("input", "cache_write", "cache_read", "output"), (ENV["토큰 100만 개의 값"][k] for k in ("입력", "캐시 쓰기", "캐시 읽기", "출력"))))
SHARES = (0.125, 0.25, 0.5, 1, 1.5, 2, 2.5, 3) # 한 회차에 옮기는 단위 수
SLACK = 1.1                             # 남겨 두기로 한 몫을 이만큼까지는 넘겨도 된다. 옮기는 양이 띄엄띄엄이라 조금 모자란다고 한 칸 줄이면 며칠이 더 걸린다
BATCH = 5                               # 편집자가 한 번에 이어 읽는 단위 수
GAP, TWICE = 3, 2                       # 시험 번역에서 높은 단계의 검수가 이만큼 더, 그리고 이 배로 더 잡아야 높은 단계로 간다
PILOT_UNITS = 3                         # 시험 번역의 단위 수. 책 첫머리의 진짜 단위라 버리는 것이 없다
USAGE_FILE = Path(ENV["사용률 파일"]).expanduser()

STOP = {
    "en": "the of and to in that is was it for as with be by on not he this are or his from at which but have an had they were their been has there we who will more no if one all when so what".split(),
    "de": "der die und in den von zu das mit sich des auf für ist im dem nicht ein eine als auch es an er hat aus bei sie nach wird sind noch einer um am haben nur oder aber vor bis mehr durch man dass daß so wie über einem einen war".split(),
    "fr": "le la les de des et en du un une que qui dans est pour par sur au ne pas plus ce il se son sa ses avec sont mais ou cette comme nous elle leur aux été être on à d l".split(),
    "la": "et est non ut cum sed quod qui quae ad ex enim autem esse sunt per ab hoc nec si quia ipse eius eum deus dei deo christus christi quam vel atque sicut ergo etiam aut quid nihil omnia omnes sit in de a".split(),
    "es": "de la que el en y a los no se un por con una su para es al lo como más pero sus le o ha si porque esta sin son cuando muy sobre también hasta desde todo ya entre ser del las ni este fue era".split(),
    "it": "di che e il la a in non un per è del l i una le si con della da sono ma al ha come più dei se nel alla anche lo gli delle o questo dal ci su essere cui d nella dell all tra quale stato degli sua suo".split(),
    "pt": "de a que o e do da em um para é com não uma os no se na por mais as dos como mas foi ao ele das tem à seu sua ou ser quando muito há nos já está também só pelo pela até isso".split(),
    "nl": "de van het een en in is op dat voor te met niet zijn die als er maar om aan hij ook ze door naar uit bij dan dit was we wat heeft of over nog deze hebben kan meer zo geen tot wordt worden".split(),
}
NAMES = {"en": "영어", "de": "독일어", "fr": "프랑스어", "la": "라틴어", "es": "스페인어", "it": "이탈리아어", "pt": "포르투갈어", "nl": "네덜란드어"}
TESS = {"en": "eng", "de": "deu", "fr": "fra", "la": "lat", "es": "spa", "it": "ita", "pt": "por", "nl": "nld"}
EXPECT = {"en": 0.40, "de": 0.36, "fr": 0.38, "la": 0.20, "es": 0.44, "it": 0.38, "pt": 0.38, "nl": 0.38}   # 멀쩡한 글에서 흔한 낱말이 차지하는 몫
STOPSET = {k: set(v) for k, v in STOP.items()}
WORD = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>')
OLDSCRIPT = re.compile(r"[\u0370-\u03ff\u1f00-\u1fff]{3,}|[\u0590-\u05ff\u0600-\u06ff\u0700-\u074f\u0900-\u097f]{2,}|[\u4e00-\u9fff]+")
LETTER = re.compile(r"[^\W\d_]")
SENT = re.compile(r"([^\W\d_]{3,}|\d(?=[)\]\"»”’]))[\"»”’)\]]*[.!?][\"»”’)\]\d]*\s+(?=[\"„“«(¿¡]?[A-ZÀ-ÖØ-Þ])")
BIBHEAD = re.compile(r"(?:[\divxlc]+ )?(?:works (?:cited|consulted)|(?:select(?:ed)? )?bibliography|references|literature cited|(?:quellen- und )?literatur(?:verzeichnis|angaben)?|bibliogra(?:ph|f)ie|ouvrages cités|références(?: bibliographiques)?|bibliograf[ií]a(?: citada)?|(?:obras|opere) cita[dt][ae]s?|referencias(?: bibliográficas)?|referências(?: bibliográficas)?|riferimenti bibliografici|literatuur(?:lijst)?|geraadpleegde literatuur)(?: [\divxlc]+)?", re.I)
ABBR = set("vgl cap resp bzw usw etc vol bde ebd epist hist eccl apol adv strom dial tom lib theol phil joh matth marc luc act cor rom gal prof rev mrs fig chap trans eds orat hom comm cfr ecc pág pag págs núm bijv enz blz dhr".split())


def run(cmd, data=None):
    p = subprocess.run(cmd, input=data, capture_output=True, env=dict(os.environ, OMP_THREAD_LIMIT="1"))
    if p.returncode and not p.stdout:
        sys.exit("실패: %s\n%s" % (" ".join(map(str, cmd[:4])), p.stderr.decode("utf-8", "replace")[:400]))
    return p.stdout


def need(tool):
    if not shutil.which(tool):
        sys.exit("%s가 없다. poppler-utils(스캔본이면 tesseract-ocr도)를 먼저 깐다." % tool)


def n_pages(pdf):
    return int(re.search(rb"Pages:\s+(\d+)", run(["pdfinfo", str(pdf)])).group(1))


def text_pages(pdf, a, b):
    """글자 층에서 줄을 뽑는다. 줄마다 (위치, 글자 높이, 글). 높이는 쪽 높이로 나눈 값."""
    out = run(["pdftotext", "-bbox-layout", "-q", "-f", str(a), "-l", str(b), str(pdf), "-"]).decode("utf-8", "replace")
    for i, pg in enumerate(out.split("<page ")[1:]):
        h = float(re.search(r'height="([\d.]+)"', pg).group(1)) or 1.0
        rows = []
        for ln in pg.split("<line ")[1:]:
            w = WORD.findall(ln)
            if w:
                rows.append((min(float(x[1]) for x in w) / h, st.median(float(x[3]) - float(x[1]) for x in w) / h,
                             " ".join(unescape(x[4]) for x in w), float(w[0][0])))
        yield a + i, [r[:3] for r in sorted(rows, key=lambda r: (round(r[0] / 0.008), r[3]))]


def ocr_page(pdf, p, langs, dpi=220):
    img = run(["pdftoppm", "-r", str(dpi), "-gray", "-f", str(p), "-l", str(p), "-png", str(pdf)])
    tsv = run(["tesseract", "stdin", "stdout", "-l", langs, "--psm", "4", "tsv"], img).decode("utf-8", "replace").splitlines()
    height, rows, conf = 1.0, {}, []
    for r in tsv[1:]:
        c = r.split("\t")
        if len(c) < 12:
            continue
        if c[0] == "1":
            height = float(c[9]) or 1.0
        if c[0] == "5" and c[11].strip():
            rows.setdefault((c[2], c[3], c[4]), []).append((float(c[7]), float(c[9]), c[11]))
            conf.append(float(c[10]))
    lines = sorted((min(x[0] for x in w) / height, st.median(x[1] for x in w) / height, " ".join(x[2] for x in w)) for w in rows.values())
    return lines, (st.mean(conf) / 100 if conf else 0.0)


def tess_langs(src):
    have = set(run(["tesseract", "--list-langs"]).decode().split())
    if TESS[src] not in have:
        sys.exit("tesseract에 %s 자료(%s)가 없다. apt-get install -y tesseract-ocr-%s를 하고 다시 돌린다. 다른 말의 자료로 읽으면 글자가 틀린다." % (NAMES[src], TESS[src], TESS[src]))
    return "+".join(x for x in dict.fromkeys([TESS[src], "lat", "grc"]) if x in have)


def tokens(text):
    return re.findall(r"[^\W\d_]+", text.lower())


def likely(text):
    """[(점수, 말)]을 높은 것부터. 1이면 그 말로 쓴 멀쩡한 글만큼 흔한 낱말이 나온다."""
    t = tokens(text)
    return sorted(((sum(w in STOPSET[k] for w in t) / max(1, len(t)) / EXPECT[k], k) for k in STOPSET), key=lambda x: -x[0])


def guess_lang(text):
    return likely(text)[0][1] if tokens(text) else "en"


def other_share(text, src):
    """원서 말이 아닌 글이 차지하는 몫: 옛 문자와, 열두 낱말씩 끊어 보아 다른 말로 읽히는 토막."""
    letters = len(LETTER.findall(text)) or 1
    old = sum(map(len, OLDSCRIPT.findall(text)))
    t, other, i = tokens(OLDSCRIPT.sub(" ", text)), 0, 0
    while i < len(t):
        w = t[i:i + 12]
        s = {k: sum(x in STOPSET[k] for x in w) / EXPECT[k] for k in STOPSET}
        best = max(s, key=s.get)
        if best != src and s[best] >= 3 / EXPECT[best] and s[best] > 1.5 * s[src]:
            other += sum(map(len, w))
        i += 12
    return min(1.0, (old + other) / letters)


def stats(p, lines, src):
    text = " ".join(x[2] for x in lines)
    t = tokens(text)
    return dict(p=p, chars=len(re.sub(r"\s+", " ", text)), lines=lines, text=text, words=len(t),
                stop=sum(w in STOPSET[src] for w in t) / len(t) if t else 0.0,
                digit=sum(c.isdigit() for c in text) / max(1, len(text)),
                other=other_share(text, src))


def drop_bibliography(pg, src):
    """참고문헌은 옮기지 않고 원어대로 싣는다. 제목 줄부터, 문장이 아니라 서지로 읽히는 쪽이 이어지는 데까지 분량에서 뺀다."""
    on, cut = False, 0
    for i, s in enumerate(pg):
        head = next((j for j, x in enumerate(s["lines"]) if BIBHEAD.fullmatch(" ".join(x[2].split()))), None)
        if head is None and not on:
            continue
        rest = s["lines"][head or 0:]
        t = tokens(" ".join(x[2] for x in rest))
        if head is not None and len(t) < 20:        # 제목만 쪽 끝에 걸렸으면 다음 쪽을 보고 정한다
            on = True
            continue
        on = sum(w in STOPSET[src] for w in t) < 0.7 * EXPECT[src] * len(t)
        if on:
            pg[i] = stats(s["p"], s["lines"][:head or 0], src)
            cut += s["chars"] - pg[i]["chars"]
    return cut


def spread(pages, n):
    return pages if len(pages) <= n else [pages[len(pages) // 2]] if n == 1 else [pages[round(i * (len(pages) - 1) / (n - 1))] for i in range(n)]


def count_one(pdf, lang, ocr_n, note):
    total = n_pages(pdf)
    raw = [(p, L) for a in range(1, total + 1, 120) for p, L in text_pages(pdf, a, min(total, a + 119))]
    mid = [L for p, L in raw[total // 10: max(total // 10 + 1, total * 9 // 10)]]
    sample = " ".join(x[2] for L in spread(mid, 40) for x in L)
    has_text = sum(sum(len(x[2]) for x in L) > 400 for L in mid) > 0.7 * len(mid)
    src = lang or (guess_lang(sample) if has_text else None)
    good, conf, mode = False, None, "글자 층"
    if has_text:
        t = tokens(sample)
        good = sum(w in STOPSET[src] for w in t) / max(1, len(t)) > 0.6 * EXPECT[src]
    scan = bool(re.search(rb"\n\s*\d+\s+\d+\s+(?:image|smask|mask|stencil)\s+(\d{4,})", run(["pdfimages", "-list", "-f", str(total // 2), "-l", str(total // 2 + 1), str(pdf)]))) if shutil.which("pdfimages") else not good
    ocr = {}
    if (scan or not good) and shutil.which("tesseract") and ocr_n > 0:
        pick = spread(list(range(1, total + 1)) if not good else list(range(max(1, total // 10), total - total // 10)), ocr_n if not good else min(ocr_n, 8))
        if src is None or not good and not lang:          # 글자 층이 깨졌으면 거기서 짚은 말도 믿을 수 없다. 그림에서 읽어 다시 짚는다
            have = set(run(["tesseract", "--list-langs"]).decode().split())
            top = likely(" ".join(x[2] for p in pick[::4] for x in ocr_page(pdf, p, "+".join(x for x in ("eng", "deu", "fra") if x in have) or "eng")[0]))[0]
            if top[0] < 0.6:
                sys.exit("%s: 원서의 말을 가리지 못했다. 표본 쪽을 그림으로 떠서 보고 --lang으로 적는다(%s). 그 밖의 말이면 셀 수 없으니 사용자에게 알린다." % (pdf.name, ", ".join("%s %s" % x for x in NAMES.items())))
            src = top[1]
        langs = tess_langs(src)
        with ThreadPoolExecutor(max(1, min(4, os.cpu_count() or 1))) as ex:
            got = list(ex.map(lambda p: ocr_page(pdf, p, langs), pick))
        ocr = {p: stats(p, L, src) for p, (L, c) in zip(pick, got)}
        conf = st.mean([c for L, c in got if c] or [0])
    elif not good:
        note.append("%s: 글자 층이 없거나 깨졌거나 모르는 말인데 %s 세지 못했다." % (pdf.name, "--ocr-pages가 0이라" if shutil.which("tesseract") else "tesseract가 없어"))
        src = src or "en"
    if good:
        pg = [stats(p, L, src) for p, L in raw]
        old = lambda s: sum(map(len, OLDSCRIPT.findall(s["text"]))) / max(1, len(LETTER.findall(s["text"])))
        extra = max(0.0, st.mean(old(s) for s in ocr.values()) - st.mean(old(s) for s in pg if s["p"] in ocr)) if ocr else 0.0
        if extra > 0.004:
            note.append("%s: 글자 층에서 그리스어·히브리어가 깨져 있다. 원문을 만들 때 그 문자를 넣어 다시 OCR한다(scan.py read, setup.md 3의 1)." % pdf.name)
        if ocr and "grc" not in tess_langs(src).split("+"):
            note.append("%s: 스캔한 책인데 그리스어 판독 자료(grc)가 없어, 글자 층의 그리스어가 깨졌는지 보지 못했다. apt-get update && apt-get install -y tesseract-ocr-grc tesseract-ocr-lat를 하고 다시 센다." % pdf.name)
    else:
        pg, extra, mode = list(ocr.values()), 0.0, "OCR 표본 %d쪽" % len(ocr)
        if ocr:
            note.append("%s: 글자 층이 %s. 원문을 만들 때 모든 쪽을 OCR한다(scan.py read, setup.md 3의 1)." % (pdf.name, "깨져 있다" if has_text else "없다"))
    if not pg:
        sys.exit("\n".join(note) or "셀 수 있는 쪽이 없다.")
    bib = drop_bibliography(pg, src)
    full = st.median(s["chars"] for s in pg if s["chars"] > 200)
    front = next((s["p"] for i, s in enumerate(pg) if s["chars"] > 0.6 * full and all(x["chars"] > 0.5 * full for x in pg[i:i + 3])), pg[0]["p"])
    tail = [s for s in pg if s["p"] > total * 0.6 and s["digit"] > 0.075 and s["stop"] < 0.55 * EXPECT[src]]
    skip = {s["p"] for s in tail}
    body = [s for s in pg if s["p"] >= front and s["p"] not in skip and s["chars"] > 0.25 * full and s["stop"] > 0.3 * EXPECT[src]]
    k = total / len(pg) if not good else 1.0
    hist = Counter()
    for s in body:
        for y, h, x in s["lines"]:
            if len(x.split()) >= 5:
                hist[round(h, 4)] += len(x)
    # 본문 글자 높이: 글자가 몰린 봉우리 가운데 가장 큰 높이. 주가 본문보다 많은 책도 있어 가장 높은 봉우리를 쓰지 않는다
    hist = hist or Counter({0.0: 1})
    smooth = {h: sum(c for g, c in hist.items() if abs(g - h) <= 0.05 * h) for h in hist}
    top = max(smooth.values())
    main = max(h for h, c in smooth.items() if c > 0.35 * top and c >= max(v for g, v in smooth.items() if abs(g - h) <= 0.08 * h))
    small = lambda s: sum(len(x) for y, h, x in s["lines"] if h < 0.92 * main)
    for s in body:
        s["small"] = small(s) / max(1, s["chars"])
    prose = " ".join(x for s in body for y, h, x in s["lines"] if h >= 0.92 * main)
    ends = sum(w.lower() not in ABBR for w in SENT.findall(prose))
    r = dict(file=pdf.name, pages=total, mode=mode, lang=src, body_pages=round(len(body) * k), chars=round(sum(s["chars"] for s in body) * k),
             chars_per_page=round(st.mean(s["chars"] for s in body)), skipped_index_pages=round(len(skip) * k), skipped_bibliography_chars=round(bib * k), first_body_page=front,
             small_share=round(sum(s["small"] * s["chars"] for s in body) / sum(s["chars"] for s in body), 3),
             other_share=round(min(1.0, st.mean(s["other"] for s in body) + extra), 3),
             sentence_words=round(len(tokens(prose)) / ends, 1) if ends > 20 else None,
             stop_rate=round(st.mean(s["stop"] for s in body) / EXPECT[src], 2), ocr_conf=round(conf, 2) if conf else None, scan=scan)
    return r, body


def write_samples(out, picks):
    got = []
    for name, pdf, s, src, mode in picks:
        last = s["p"] >= n_pages(pdf)          # 책의 마지막 쪽이면 다음 쪽이 없다
        nxt = [] if last else [L for p, L in text_pages(pdf, s["p"] + 1, s["p"] + 1)][0] if mode == "글자 층" else ocr_page(pdf, s["p"] + 1, tess_langs(src))[0]
        f = out / ("표본_%s.txt" % name)
        f.write_text("[%s, PDF %d–%d쪽 | 작은 글자 %d%%, 다른 말 %d%%]\n\n%s\n\n----\n\n%s\n" % (
            pdf.name, s["p"], s["p"] + 1, 100 * s["small"], 100 * s["other"],
            "\n".join(x[2] for x in s["lines"]), "\n".join(x[2] for x in nxt)), encoding="utf-8")
        got.append(f.name)
    return got


def cmd_count(a):
    need("pdftotext"); need("pdfinfo")
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    note, vols, pool = [], [], []
    for f in map(Path, a.pdf):
        if not f.exists():
            sys.exit("파일이 없다: %s" % f)
        r, body = count_one(f, a.lang, a.ocr_pages, note)
        vols.append(r); pool += [(f, s, r["lang"], r["mode"]) for s in body]
    hard = lambda s: s["small"] + 3 * s["other"]
    order = sorted(pool, key=lambda x: hard(x[1]))
    at = lambda q: order[min(len(order) - 1, int(q * len(order)))]
    picks = [(n, x[0], x[1], x[2], "글자 층" if x[3] == "글자 층" else "OCR") for n, x in (("쉬움", at(0.15)), ("보통", at(0.5)), ("어려움", at(0.93)))]
    ch = sum(v["chars"] for v in vols)
    w = lambda key: round(sum((v[key] or 0) * v["chars"] for v in vols) / ch, 3)
    res = dict(volumes=vols, chars=ch, body_pages=sum(v["body_pages"] for v in vols), lang=vols[0]["lang"], small_share=w("small_share"),
               other_share=w("other_share"), sentence_words=w("sentence_words"), read_quality=min(v["ocr_conf"] or min(1.0, v["stop_rate"]) for v in vols),
               rescan=any("OCR" in n for n in note), notes=note, samples=write_samples(out, picks), when=time.strftime("%Y-%m-%d %H:%M"))
    (out / "세기.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for v in vols:
        print("%s: %s, 본문 %d쪽, %s자(쪽마다 %d자), 작은 글자 %d%%, 다른 말 %.1f%%, 문장 %s낱말 [%s]" % (
            v["file"], NAMES.get(v["lang"], v["lang"]), v["body_pages"], format(v["chars"], ","), v["chars_per_page"], 100 * v["small_share"], 100 * v["other_share"], v["sentence_words"], v["mode"]))
    print("모두 본문 %d쪽, %s자. 읽을 표본: %s" % (res["body_pages"], format(ch, ","), ", ".join(res["samples"])))
    for n in note:
        print("알림:", n)


def difficulty(c, density):
    """난도 0–11점: 주와 인용, 섞인 말, 문장 길이, 판독 상태는 코드가, 논증 밀도는 모델이 매긴다."""
    lang = c["lang"]
    long1, long2 = (22, 30) if lang == "de" else (26, 34)
    s = c.get("sentence_words") or 0
    pts = {"작은 글자(주·인용)": 2 if c["small_share"] >= .35 else 1 if c["small_share"] >= .18 else 0,
           "섞인 말": 2 if c["other_share"] >= .06 else 1 if c["other_share"] >= .015 else 0,
           "문장 길이": 2 if s >= long2 else 1 if s >= long1 else 0,
           "판독": 2 if c["read_quality"] < .75 else 1 if (c["read_quality"] < .9 or c["rescan"]) else 0,
           "논증 밀도": density}
    return sum(pts.values()), pts


def layout(chars, unit, reviews, passes, week, gap, scale, volumes, measured=None, windows=None):
    """정해진 간격에서 한 주 예산에 맞는 회차당 단위 수를 고른다. 한도가 모자라도 간격은 늘리지 않고 옮기는 양을 줄인다. 단위 수 1.5는 하나와 둘을 번갈아 한다는 뜻이다.
    windows(한 주가 다섯 시간 한도 몇 번 치인가)를 주면 쉬지 않고 이어 가는 것으로 셈한다."""
    k = unit / 1000
    per_unit = measured or scale * (COST["translate"](k) + reviews * COST["review"](k))
    edit = scale * COST["edit"](k * BATCH)
    n = max((n for n in SHARES if n <= SLACK * week / per_unit * gap / 168), default=SHARES[0])
    units = math.ceil(chars / unit)
    runs_t = math.ceil(units / n)
    groups = math.ceil(units / BATCH)
    edits, cost = groups * passes, units * per_unit + groups * passes * edit
    if windows:
        minutes = units * (4 + 8 + 0.55 * k) + edits * 35 + groups * 20 + 60          # 논문집 한 권을 이어서 옮긴 기록에서 어림했다. 뒤의 둘은 교열과, 교정부터 합본까지다
        days = max(cost // week * 7 + cost % week / (week / windows * 24 / 5), minutes / 1440)          # 다섯 시간 한도를 쓰는 대로 이어 가고, 한 주 치를 다 쓰면 다음 주를 기다린다
        return dict(unit=int(unit), reviews=reviews, passes=passes, units=units, per_run=1, every=1, runs_translate=units, runs_edit=edits, runs_final=3 * volumes, runs=units + edits + groups + 3 * volumes,
                    days=math.ceil(days), per_unit=round(per_unit, 2), weeks_of_quota=round(cost / week, 1), minutes=round(4 + 8 + 0.55 * k))
    runs_e = math.ceil(edits / max(n / 2, min(3, int(n * per_unit / edit) or 1)))
    total = runs_t + runs_e + 3 * volumes
    return dict(unit=int(unit), reviews=reviews, passes=passes, units=units, per_run=n, every=gap, runs_translate=runs_t, runs_edit=runs_e,
                runs_final=3 * volumes, runs=total, days=math.ceil(total * gap / 24), per_unit=round(per_unit, 2),
                weeks_of_quota=round(cost / week, 1), minutes=round(4 + math.ceil(n) * (8 + 0.55 * k)))


def share_text(n):
    return {0.125: "여덟 회차에 한 단위를", 0.25: "네 회차에 한 단위를", 0.5: "두 회차에 한 단위를", 1: "한 회차에 한 단위를", 1.5: "한 회차에 하나와 둘을 번갈아", 2: "한 회차에 두 단위를", 2.5: "한 회차에 둘과 셋을 번갈아", 3: "한 회차에 세 단위를"}[n]


def rnd(x):
    return int(round(max(UNIT_MIN, min(UNIT_MAX, x)) / 500.0) * 500)


def build(c, s):
    """고른 안과, 아직 어림일 때는 견주어 볼 다른 안을 만든다."""
    on = s.get("mode") == "이어서"
    week = (s.get("week_measured") or PLANS[s["plan"]][1]) * (1 - (0 if on else s["reserve"]) / 100)
    left = max(1, c["chars"] - s.get("done_chars", 0))
    gap = s.get("every_fixed") or s["every_wish"]
    u, r, m = s["unit"], s["reviews"], s.get("per_unit_measured")
    f = lambda unit, rev: COST["translate"](unit / 1000) + rev * COST["review"](unit / 1000)
    mk = lambda unit, rev, ps: layout(left, unit, rev, ps, week, gap, s.get("scale", 1.0), len(c["volumes"]), m and m * f(unit, rev) / f(u, r), (PLANS[s["plan"]][2] or 12) if on else None)
    opts = {s["choice"]: mk(u, r, s["passes"])}
    if s["state"] == "어림" and s["choice"] == "권장":
        opts["꼼꼼히"], opts["빠르게"] = mk(rnd(u * .8), 2, 2), mk(rnd(u * 1.25), 1, 2)
    return opts


def when_text(d):
    return "%d일" % d if d < 60 else "%d일(%.1f달)" % (d, d / 30.4)


def report(c, s, opts):
    name = PLANS[s["plan"]][0]
    best = opts[s["choice"]]
    per = c["chars"] / max(1, c["body_pages"])
    L = ["# 번역 견적서", "", "상태: %s (%s)" % (s["state"], s["when"]), "",
         "%s 원서 %d권, %s본문 %s쪽, %s자. %s 요금제로 셈했다." % (NAMES.get(c["lang"], c["lang"]), len(c["volumes"]), "참고문헌과 색인을 빼고 " if any(v["skipped_bibliography_chars"] or v["skipped_index_pages"] for v in c["volumes"]) else "", format(c["body_pages"], ","), format(c["chars"], ","), name), "",
         "%s은 %s한 단위를 원문 %s자(원서 %.1f쪽쯤)로 잡아 %d단위로 나누고, 단위마다 검수를 %d번 한다. %s." % (
             {"권장": "권장안", "꼼꼼히": "꼼꼼한 안", "빠르게": "빠른 안"}[s["choice"]], "남은 분량에서 " if s.get("done_chars") else "", format(best["unit"], ","), best["unit"] / per, best["units"], best["reviews"],
             "쉬지 않고 이어 가면 합본까지 %s쯤 걸린다. 이만큼은 한도를 이 책에만 쓸 때의 값이다" % when_text(best["days"]) if s.get("mode") == "이어서" else
             "%s 옮기며 %d시간마다 돌면 편집과 교정까지 %d회차, %s쯤 걸린다" % (share_text(best["per_run"]), best["every"], best["runs"], when_text(best["days"])))]
    if len(opts) > 1:
        on = s.get("mode") == "이어서"
        L += [""] + (["| 안 | 한 단위 | 단위 수 | 검수 | 기간 | 주간 한도 |", "|---|---|---|---|---|---|"] if on else ["| 안 | 한 단위 | 단위 수 | 검수 | 회차마다 | 간격 | 전체 회차 | 기간 | 주간 한도 |", "|---|---|---|---|---|---|---|---|---|"])
    for n, o in opts.items() if len(opts) > 1 else ():
        L.append("| %s | %s자 | %d | %d번 | %s | %.1f주 치 |" % (n, format(o["unit"], ","), o["units"], o["reviews"], when_text(o["days"]), o["weeks_of_quota"]) if s.get("mode") == "이어서" else "| %s | %s자 | %d | %d번 | %g단위 | %d시간 | %d | %s | %.1f주 치 |" % (n, format(o["unit"], ","), o["units"], o["reviews"], o["per_run"], o["every"], o["runs"], when_text(o["days"]), o["weeks_of_quota"]))
    L += ["", "단위는 한 에이전트가 한 번에 맡는 양이고 품질을 보고 정했다. " + ("쉬지 않고 이어 가므로 한도를 다른 일에 남겨 두지 않는다. 같은 계정으로 다른 일을 하면 그만큼 늦어진다." if s.get("mode") == "이어서" else "회차는 예약이 도는 횟수이고 한도를 보고 정했다. 주간 한도의 %d%%쯤은 다른 일에 쓰시도록 남겨 두었다." % s["reserve"])
          + " 주간 한도의 몫에는 번역, 검수, 편집, 2교만 들어 있다. 교열부터 합본까지는 잰 값이 없어 넣지 않았다.", "",
          "난도 %d점: %s." % (s["points"], ", ".join("%s %d" % x for x in s["points_by"].items()))]
    if s["state"] == "어림":
        L += ["", "아직 어림이다. 첫 %d단위를 옮겨 재고 나면 숫자가 바뀐다. 토큰이 절반이 될 수도, 두 배가 될 수도 있다." % PILOT_UNITS]
    else:
        L += ["", "잰 결과: " + " ".join(s.get("remarks", []))]
    if c["notes"]:
        L += ["", "알림: " + " ".join(c["notes"])]
    return "\n".join(L) + "\n"


def save(out, c, s):
    s["when"] = time.strftime("%Y-%m-%d %H:%M")
    opts = build(c, s)
    b = opts[s["choice"]]
    s["run"] = dict(unit_chars=b["unit"], reviews=b["reviews"], units_per_run=b["per_run"], every_hours=b["every"], edit_batch_units=BATCH, edit_passes=b["passes"], reocr=c["rescan"], mode=s.get("mode", "간격"), **({"review_effort": s["review_effort"]} if s.get("review_effort") else {}))
    s["estimate"] = opts
    new = out / ("설정_%02d.json" % (latest(out)[0] + 1))
    new.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "견적서.md").write_text(report(c, s, opts), encoding="utf-8")
    with open(out / "기록.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(when=s["when"], state=s["state"], run=s["run"], days=b["days"], runs=b["runs"], remarks=s.get("remarks", [])), ensure_ascii=False) + "\n")
    print((out / "견적서.md").read_text(encoding="utf-8"))
    print("설정: %s (한 단위 %s자, 검수 %d번, 회차마다 %g단위, %d시간마다)" % (new, format(b["unit"], ","), b["reviews"], b["per_run"], b["every"]))
    if c["read_quality"] < 0.6:
        print("멈춤: 글자를 읽어 낸 상태가 나쁘다. 더 나은 스캔본이나 다른 판을 찾게 한다.")
    if b["days"] > 150 and not s.get("every_fixed"):
        print("멈춤: 이 요금제로는 %s이 걸린다. 사용자에게 견적서를 보이고 요금제나 범위를 정하게 한다." % when_text(b["days"]))


def latest(out):
    """번호가 가장 큰 설정 파일: (번호, 경로)"""
    F = {int(m.group(1)): p for p in out.glob("*.json") for m in [re.fullmatch(r"설정_(\d+)\.json", unicodedata.normalize("NFC", p.name))] if m}
    return (max(F), F[max(F)]) if F else (0, None)


def load(out):
    c, s = out / "세기.json", latest(out)[1]
    if not s or not c.exists():
        sys.exit("%s에 세기.json이나 설정_NN.json이 없다. count와 plan을 먼저 돌린다." % out)
    c, s = json.loads(c.read_text(encoding="utf-8")), json.loads(s.read_text(encoding="utf-8"))
    s["passes"] = 2          # 어느 안이든 2교를 한다. 7판까지 ‘빠르게’로 시작한 책도 다음에 잴 때 바뀐다
    return c, s


def find_plan():
    """환경.md에 적힌 명령으로 요금제 이름만 읽는다: (요금제, 명령이 답한 말). 계정 정보는 남기지 않는다."""
    f = ENV["요금제 찾기"]
    try:
        t = str(json.loads(run(f["명령"]).decode()).get(f["칸"]) or "").lower()
    except (Exception, SystemExit):
        t = ""
    return next((k for k, ws in f["낱말"].items() if t and any(w in t for w in ws)), None), t


def cmd_plan(a):
    out = Path(a.out)
    c = json.loads((out / "세기.json").read_text(encoding="utf-8"))
    found, said = find_plan() if a.plan == "auto" else (a.plan, "")
    if not found:
        c["notes"].append("요금제를 알 수 없어%s 기본값(%s)으로 셈했다." % ("(답은 ‘%s’)" % said if said else "", next(iter(PLANS.values()))[0]))
    a.plan = found or next(iter(PLANS))
    pts, by = difficulty(c, a.density)
    s = dict(state="어림", mode=a.mode or ENV.get("진행", "간격"), plan=a.plan, reserve=a.reserve, every_wish=a.every, points=pts, points_by=by, unit=rnd(UNIT_BASE - UNIT_STEP * pts), reviews=2 if pts >= 5 else 1, passes=2, choice=a.choose, remarks=[])
    if a.choose == "꼼꼼히":
        s["unit"], s["reviews"] = rnd(s["unit"] * .8), 2
    elif a.choose == "빠르게":
        s["unit"], s["reviews"] = rnd(s["unit"] * 1.25), 1
    save(out, c, s)


def read_usage():
    try:
        u = json.loads(USAGE_FILE.read_text(encoding="utf-8"))
        return u if time.time() - u["at"] < 1800 else None
    except Exception:
        return None


def cmd_usage(a):
    u = read_usage()
    print(json.dumps(u, ensure_ascii=False) if u else "없음")


def cmd_statusline(a):
    try:
        r = json.load(sys.stdin).get("rate_limits") or {}
    except Exception:
        r = {}
    g = lambda k: (r.get(k) or {}).get("used_percentage")
    if g("five_hour") is not None or g("seven_day") is not None:
        USAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
        USAGE_FILE.write_text(json.dumps(dict(at=time.time(), session=g("five_hour"), weekly=g("seven_day"), weekly_resets_at=(r.get("seven_day") or {}).get("resets_at"))), encoding="utf-8")
    print(" · ".join(t % v for t, v in (("5시간 %.0f%%", g("five_hour")), ("주간 %.0f%%", g("seven_day"))) if v is not None))


def cmd_turn(a):
    """이번 회차에 옮길 단위 수. 1.5단위면 하나와 둘이 번갈아 나오고, 0이면 이번 회차는 쉰다."""
    p = latest(Path(a.out))[1]
    if not p:
        sys.exit("%s에 설정_NN.json이 없다. count와 plan을 먼저 돌린다." % a.out)
    s = json.loads(p.read_text(encoding="utf-8"))
    n, every = s["run"]["units_per_run"], s["run"]["every_hours"]
    t = int((time.time() + time.localtime().tm_gmtoff) // 3600 // every) if a.index is None else a.index
    print(int(math.floor(n * (t + 1)) - math.floor(n * t)))


def cmd_next(a):
    """다음 예약의 cron(이 환경의 시계). cron은 날마다 0시부터 다시 세어 5시간 간격을 적지 못한다. 그래서 회차마다 지금부터 5·10·15·20시간 뒤로 옮긴다.
    뒤의 셋은 다음 회차가 한도에 걸려 예약을 옮기지 못했을 때 이어받을 자리다."""
    p = latest(Path(a.out))[1]
    if not p:
        sys.exit("%s에 설정_NN.json이 없다. count와 plan을 먼저 돌린다." % a.out)
    every = json.loads(p.read_text(encoding="utf-8"))["run"]["every_hours"]
    if 24 % every == 0:
        print("그대로 둔다: %s" % ("17 * * * *" if every == 1 else "17 0 * * *" if every == 24 else "17 */%d * * *" % every))
        return
    h = time.localtime().tm_hour if a.hour is None else a.hour
    print("옮긴다: 17 %s * * *" % ",".join(str(x) for x in sorted((h + k) % 24 for k in range(every, 24, every))))


def dollars(tok):
    i, w, r, o = (float(x) for x in tok.split(","))
    return (i * PRICE["input"] + w * PRICE["cache_write"] + r * PRICE["cache_read"] + o * PRICE["output"]) / 1e6


def measure(s, a, units, share_note):
    """잰 것을 '한 단위가 한 주 치의 몇 %인가'로 바꾼다. 우선순위: 주간 사용률, 다섯 시간 사용률, 토큰."""
    name, week, win = PLANS[s["plan"]]
    pct, how = None, None
    if a.weekly and a.weekly[1] - a.weekly[0] >= 4:
        pct, how = (a.weekly[1] - a.weekly[0]) / units, "주간 사용률"
    elif a.session and a.session[1] > a.session[0] and win:
        pct, how = (a.session[1] - a.session[0]) / units / win, "다섯 시간 사용률"
    elif a.weekly and a.weekly[1] > a.weekly[0]:
        pct, how = (a.weekly[1] - a.weekly[0]) / units, "주간 사용률(눈금이 거칠다)"
    if pct is not None:
        if a.promo:
            pct *= a.promo          # 사용량을 덜 세는 행사 중에 쟀으면 평소 값으로 되돌린다
        s["week_measured"], s["per_unit_measured"] = 100.0, round(pct, 3)
        s["scale"] = pct / (COST["translate"](s["unit"] / 1000) + s["reviews"] * COST["review"](s["unit"] / 1000))
        return "%s로 재니 한 단위%s가 주간 한도의 %.1f%%를 쓴다." % (how, share_note, pct)
    if a.tokens and not s.get("week_measured"):
        d = dollars(a.tokens) / units
        s["per_unit_measured"] = round(d, 2)
        s["scale"] = d / (COST["translate"](s["unit"] / 1000) + s["reviews"] * COST["review"](s["unit"] / 1000))
        return "쓴 토큰을 세니 한 단위%s에 API 정가로 %.1f달러어치가 든다. 요금제의 한 주 치는 아직 어림값이다." % (share_note, d)
    if a.minutes and not s.get("week_measured"):
        d = a.minutes * PER_MINUTE / units
        s["per_unit_measured"] = round(d, 2)
        s["scale"] = d / (COST["translate"](s["unit"] / 1000) + s["reviews"] * COST["review"](s["unit"] / 1000))
        return "에이전트가 일한 시간으로 어림하니 한 단위%s에 API 정가로 %.1f달러어치가 든다. 사용률로 잰 값이 아니라 거칠다." % (share_note, d)
    return "사용률을 새로 재지 못해 토큰은 앞의 값을 그대로 쓴다."


def duel(a):
    """두 검수를 견준 결과(견주기/결과.json) → 검수의 노력 단계, 그 단계가 놓친 잘못의 수, 견적서에 적을 말. 아직 가르기 어려우면 알리고 끝낸다."""
    if not os.path.exists("견주기/결과.json"):
        sys.exit("견주기/결과.json이 없다. 단위마다 tool.py duel을 먼저 한다.")
    R = json.loads(_t.read("견주기/결과.json"))
    n = {k: sum(r[k] for r in R.values()) for k in next(iter(R.values()))}
    E = _t.env().get("노력 단계", "xhigh")
    E = E.get("검수", E.get("기본")) if isinstance(E, dict) else E
    a.chars, a.units, a.first = n["글자"], len(R), n["둘 다"] + n["갑만"]
    if isinstance(E, str):                      # 같은 단계의 두 검수다. 한 사람이 놓친 것은 상대만 잡은 것의 평균이다
        a.second = round((n["갑만"] + n["을만"]) / 2 + n["둘 다 놓침"])
        return E, "두 검수가 함께 잡은 뜻의 잘못은 %d곳, 한쪽만 잡은 것은 %d곳이다." % (n["둘 다"], n["갑만"] + n["을만"])
    low, high = E
    up, down = n["을만"] + n["갑이 틀리게 고침"], n["갑만"] + n["을이 틀리게 고침"]          # 틀리게 고친 것은 상대가 나은 자리로 친다
    say = "%d단위에서 뜻의 잘못을 두 검수가 함께 잡은 것이 %d곳, %s만 %d곳, %s만 %d곳이고, 틀리게 고친 것은 %s %d곳, %s %d곳이다." % (len(R), n["둘 다"], low, n["갑만"], high, n["을만"], low, n["갑이 틀리게 고침"], high, n["을이 틀리게 고침"])
    big = up - down >= GAP and up >= TWICE * down
    if not big and up > down and len(R) < 2 * PILOT_UNITS:
        print(say + "\n아직 가르기 어렵다. 다음 %d단위도 두 검수로 견준 뒤 다시 돌린다." % (2 * PILOT_UNITS - len(R)))
        sys.exit(0)
    a.first, a.second = (n["둘 다"] + n["을만"], n["갑만"] + n["둘 다 놓침"]) if big else (n["둘 다"] + n["갑만"], n["을만"] + n["둘 다 놓침"])
    return high if big else low, say + (" 차이가 커서 검수는 %s로 한다." % high if big else " 차이가 작아 검수는 %s로 한다." % low)


def cmd_pilot(a):
    out = Path(a.out); c, s = load(out)
    if s["state"] != "어림":
        sys.exit("시험 결과는 이미 넣었다. 그 뒤로는 recheck를 쓴다. 처음부터 다시 하려면 plan을 다시 돌린다.")
    if a.duel:
        s["review_effort"], say = duel(a)
    elif a.chars is None or a.second is None:
        sys.exit("--duel을 붙이거나, --chars와 --second를 준다.")
    old = s["unit"], s["reviews"]
    s["state"], s["reviews"] = "확정", 2          # 시험은 늘 검수 두 번으로 잰다
    rate = a.second / (a.chars / 1e4)
    msg = measure(s, a, a.units, "(번역 한 번, 검수 두 번)")
    if rate >= ESCAPE_MANY:
        new, rev, why = rnd(s["unit"] * .75), 2, "%.1f곳이나 나와 단위를 줄이고 검수를 두 번 하기로 했다"
    elif rate >= ESCAPE_FEW and s["choice"] != "빠르게":
        new, rev, why = s["unit"], 2, "%.1f곳 나와 검수를 두 번 하기로 했다"
    else:
        new, rev, why = s["unit"], 1, "%.1f곳뿐이라 검수는 한 번만 하기로 했다"
    retune(s, new, rev)
    s["remarks"] = ([say] if a.duel else []) + ["시험 번역에서 한 번의 검수가 놓친 잘못이 1만 자에 " + why % rate + ".", msg]
    s["pilot"] = dict(chars=a.chars, first=a.first, second=a.second, rate=round(rate, 2), before=dict(unit=old[0], reviews=old[1]))
    s["done_chars"] = a.chars
    save(out, c, s)
    print("예약 간격은 %d시간으로 만든다." % s["run"]["every_hours"])


def cmd_pace(a):
    """하던 책의 간격을 바꾼다. 잰 값은 그대로 두고 설정만 새 번호로 적는다."""
    out = Path(a.out); c, s = load(out)
    s["mode"] = "이어서" if a.mode == "이어서" else "간격"
    s.pop("every_fixed", None)
    if a.every:
        s["every_wish"] = a.every
    save(out, c, s)
    print("예약 간격을 %d시간으로 고친다." % s["run"]["every_hours"])


def retune(s, unit, reviews):
    if s.get("per_unit_measured") and (unit, reviews) != (s["unit"], s["reviews"]):
        f = lambda u, r: COST["translate"](u / 1000) + r * COST["review"](u / 1000)
        s["per_unit_measured"] = round(s["per_unit_measured"] * f(unit, reviews) / f(s["unit"], s["reviews"]), 3)
    s["unit"], s["reviews"] = unit, reviews


def cmd_recheck(a):
    out = Path(a.out); c, s = load(out)
    s["every_fixed"] = s["run"]["every_hours"]              # 예약 간격은 도중에 스스로 바꾸지 않는다
    rate = a.escaped / (a.chars / 1e4)
    msg = measure(s, a, a.units, "") if (a.weekly or a.session or a.tokens or a.minutes) else None
    if rate >= ESCAPE_MANY and s["reviews"] == 1:
        retune(s, s["unit"], 2); why = "다음 장부터 검수를 두 번 한다"
    elif rate >= ESCAPE_MANY and s["unit"] > UNIT_MIN:
        retune(s, rnd(s["unit"] * .8), 2); why = "다음 장부터 단위를 줄인다"
    elif rate >= ESCAPE_MANY:
        why = "단위와 검수로는 더 줄일 데가 없다. 어떤 잘못이 되풀이되는지 보고 번역지침을 고친다"
    else:
        why = "이대로 간다"
    s["done_chars"] = s.get("done_chars", 0) + a.chars
    s["remarks"] = ["%s 뒤에 다시 쟀다. 검수를 통과한 잘못을 편집자가 1만 자에 %.1f곳 찾았다. %s." % (a.name, rate, why)] + ([msg] if msg else [])
    save(out, c, s)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    q = p.add_subparsers(dest="cmd", required=True)
    x = q.add_parser("count"); x.add_argument("pdf", nargs="+"); x.add_argument("--lang", choices=tuple(NAMES)); x.add_argument("--ocr-pages", type=int, default=24)
    x = q.add_parser("plan"); x.add_argument("--plan", choices=["auto", *PLANS], default="auto"); x.add_argument("--density", type=int, choices=range(4), required=True, help="논증 밀도 0–3")
    x.add_argument("--choose", choices=("권장", "꼼꼼히", "빠르게"), default="권장"); x.add_argument("--mode", choices=("이어서", "간격"), help="쉬지 않고 이어 갈지, 간격을 둘지. 주지 않으면 환경.md의 ‘진행’"); x.add_argument("--every", type=int, choices=range(1, 25), metavar="시간", default=ENV.get("간격", 5), help="예약 간격(시간). 주지 않으면 환경.md의 ‘간격’"); x.add_argument("--reserve", type=int, default=25, help="다른 일에 남겨 둘 주간 한도(%%)")
    q.add_parser("usage"); q.add_parser("statusline"); q.add_parser("turn").add_argument("--index", type=int, help=argparse.SUPPRESS)
    q.add_parser("next").add_argument("--hour", type=int, help=argparse.SUPPRESS)
    x = q.add_parser("pace"); x.add_argument("--every", type=int, choices=range(1, 25), metavar="시간"); x.add_argument("--mode", choices=("이어서", "간격"))
    for n in ("pilot", "recheck"):
        x = q.add_parser(n); x.add_argument("--chars", type=int, required=n == "recheck", help="옮긴 원문 글자 수")
        x.add_argument("--weekly", type=float, nargs=2, metavar=("앞", "뒤")); x.add_argument("--session", type=float, nargs=2, metavar=("앞", "뒤"))
        x.add_argument("--tokens", help="입력,캐시쓰기,캐시읽기,출력"); x.add_argument("--minutes", type=float, help="에이전트들이 일한 시간의 합(분)"); x.add_argument("--promo", type=float, default=0, help="사용량을 절반만 세는 행사 중이면 2")
        if n == "pilot":
            x.add_argument("--units", type=int, default=PILOT_UNITS); x.add_argument("--first", type=int, default=0, help="첫 검수가 찾은 잘못"); x.add_argument("--second", type=int, help="둘째 검수가 더 찾은, 뜻이 달라지는 잘못"); x.add_argument("--duel", action="store_true", help="두 검수를 견준 결과(견주기/결과.json)를 읽는다")
        else:
            x.add_argument("--units", type=int, required=True); x.add_argument("--escaped", type=int, required=True, help="편집자가 찾은, 뜻이 달라지는 잘못"); x.add_argument("--name", default="이 장")
    for x in q.choices.values():
        x.add_argument("--out", default="견적")
    a = p.parse_args()
    globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    main()
