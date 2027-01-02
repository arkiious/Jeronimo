#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""책 번역 도구. 책 폴더(책.json이 있는 곳)에서 돌린다. 번역하지는 않고, 세고 견주고 고침을 적용한다.

준비
  start     <책 폴더> [--update]   폴더를 만들고 도구와 지시문 본보기를 넣는다(스킬 폴더에 있는 이 파일로만 한다). --update는 하던 책을 이 판으로 맞춘다
  init      --title "우리말 제목" --author "지은이" --source "원서 서지" [--pdf 원서.pdf] [--folder "책 폴더 경로"]
                                 책.json을 만들고 지시문의 제목과 폴더를 채운다
  units                          원문/의 단위 파일을 점검하고 단위표를 낸다
  uses      <말> …               핵심어가 쓰인 원문 문단을 책 전체에서 모아 용례/에 적는다. 견줄 말을 한 번에 주고, 한 말의 여러 꼴은 ;로 묶는다
  get       <저장된 결과> …       커넥터가 내려 준 결과(내려받기 주소, 또는 파일의 글)를 제자리에 받는다
  ref       <파일> …             커넥터로 올릴 때 글 대신 적을 파일 참조
매 회차
  todo      [목록.json …] [--units 2]   이번에 할 일과 받을 파일. 목록을 주지 않으면 이 폴더를 본다. --units는 estimate.py turn이 낸 수다
  before    u03                  옮기기 전에 볼 것: hints, terms, repeats, kinds를 한 번에
  after     u03                  다 옮긴 뒤에 볼 것: flags와 check를 한 번에
  hints     [u03]                통독의 길잡이. 단위를 적으면 그 단위의 것만, 적지 않으면 어디까지 읽었고 무엇이 빠졌는지
  terms     u03                  이번 단위에 나오는 번역어, 이름, 저작
  repeats   [u03]                같은 원문이 되풀이되는 곳과, 이미 옮긴 우리말
  check     [u03]                누락, 형식, 숫자, 주, 역주 점검. 단위를 적지 않으면 책 전체를 보고, 고침이 쌓이며 빠진 것을 짚는다
  flags     u03                  우리말만 읽어도 걸릴 만한 문장
  side      u03                  원문과 번역을 문단마다 나란히 놓은 조각을 나란히/에 적는다
  fixes     <고침.json> … [--out 작업/검토/u03.json]   고침이 제자리를 찾는지 보고, 여러 벌이면 하나로 모은다
  glossary  <추가.tsv>            용어집 다음 판
  guide     <새 지침.md>          번역지침에 규칙을 더한 다음 판. 있던 글이 그대로 있는지 보고 작업/번역지침_NN.md로 적는다
  kinds     [--where]            지금까지의 고침을 유형별로 센 것과, 되풀이해 틀린 원문 낱말. --where는 단위의 앞뒤 어디를 고쳤는지도 센다
편집부터 합본까지
  apply                          고침을 모두 적용한 글을 원고/에 쓴다
  chapter   3                    셋째 장의 본문을 주와 역주 없이 읽기/에 쓴다
  compare   <고침.json> … [--terms] 고칠 자리를 원문 문단과 나란히. 한 문단의 고침은 묶어서 보인다. --terms는 용어집의 번역어도 보인다
  consistency [u03 …]            번역어가 흔들린 후보. 단위를 적으면 그 단위에 걸린 것만
  proof                          맞춤법, 띄어쓰기, 이름, 제목에서 고칠 만한 곳
  sample    [--chars 50000]      출간 판정에 쓸 표본. 골라 준 쪽(--add u05:87)에 무작위로 뽑은 쪽을 더한다. 검수자에게는 그 차수만 담은 표본_1.md를 준다. --plant 8은 고친 잘못을 표본에만 되돌려 심는다
  unsure    [u03 …]              요약의 ‘확인하지 않은 것’에 번호를 붙여, 아직 찾아보지 않은 것을 보인다
  bible                          원문의 성서 인용을 장마다 모은 목록

폴더
  원문/uNN.txt      첫 줄은 '# uNN | 장 이름'. 그 아래 [원문], 있으면 [원전]과 [지침]
  원문/앞뒤.txt      본문 앞뒤의 쪽(책 소개, 속표지, 판권면, 필자 소개). front.py가 뽑고 짠다
  작업/uNN.md       번역 원고. 한 번 올리면 고치지 않는다. 크면 uNN_1.md, uNN_2.md
  작업/검토/*.json   고침. {"fixes": [{"file": "u03.md", "old": "…", "new": "…", "why": "…"}]}. uNN.json이면 file을 적지 않아도 된다
  작업/용어집_NN.tsv  번호가 가장 큰 온전한 판만 쓴다
원고는 그대로 두고 고침만 쌓는다. 도구는 늘 원고에 고침을 차례대로 적용한 글을 본다.
내보일 글이 길면 화면에서 잘리므로 출력/에 파일로 적고 그 자리를 알린다.
"""
import argparse
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import unicodedata
import urllib.request
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
SRC, WORK, REV = "원문", "작업", os.path.join("작업", "검토")
UNIT = r"u\d{2,3}"
STAGES = ("u", "편집", "일관성", "2교", "교열", "교정", "판정", "합본")     # 고침을 적용하는 차례
KINDS = ("누락", "관계", "부정과 유보", "오역", "용어", "인용", "역주", "우리말")      # 고침의 유형. 뜻은 번역지침의 ‘고침의 유형’에 있다
NOKIND = ("교열", "교정", "합본")            # 글의 겉만 보는 단계는 유형을 적지 않는다
THIN = 0.85                 # 우리말이 보통의 이만큼보다 짧은 문단을 짚는다. 열다섯 단위에서 문장을 하나씩 빼 보며(2,808번) 맞춘 값이다.
                            # 이 값이면 다른 점검과 합쳐 빠진 문장의 45%(긴 문장은 61%)를 알아채고, 멀쩡한 문단은 단위마다 한두 곳 걸린다
COLS = ["원어", "원서의 말", "번역어", "종류", "뜻", "상태", "역주 근거", "역주 달림"]

MARK = re.compile(r"^\[p\. ([^\]\n]+)\][ \t]*$", re.M)
TN = re.compile(r"\[역주:[ \t]*([^\]]*)\]")
NOTE = re.compile(r"^\[\^(\d+)\]:[ \t]*(.*)$")
SUPS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
SUP2D = str.maketrans(SUPS, "0123456789")
UP = "[" + SUPS + "]+"
SUPRE = re.compile(UP)
HANGUL = re.compile(r"[\uac00-\ud7a3]")
ODD = re.compile(r"[\u0400-\u04ff\u3040-\u30ff\u3400-\u4dbf\uf900-\ufaff\ufffd]")   # 한자는 병기할 수 있으므로 뺀다
STOP = set("the of and to is that which in it as for with not be by this are from his has have was were "
           "der die und das ist nicht ein eine den von zu mit sich auf im dem des "
           "le la les des et une que qui dans est pour pas par sur du "
           "il di che è non per della del dei con si nel più el los las en no se por lo como o os da em não uma mais het een van dat op niet zijn".split())
LIMIT, PART = 64000, 60000          # 파일 참조로 한 번에 올릴 수 있는 크기(64KB)와, 용어집을 나누는 크기


# ───────── 파일 ─────────
def nfc(s):
    return unicodedata.normalize("NFC", s)


def read(p):
    with open(p, encoding="utf-8-sig") as f:
        return nfc(f.read())


def write(p, s):
    if os.path.dirname(p):
        os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(s)


def names(d):
    return {nfc(f): os.path.join(d, f) for f in os.listdir(d)} if os.path.isdir(d) else {}


def unum(u):
    return int(u[1:])


def book():
    if not os.path.exists("책.json"):
        sys.exit("책.json이 없다. 책 폴더에서 돌리거나, 원문/을 만든 뒤 init으로 만든다.")
    return json.loads(read("책.json"))


def env():
    """환경.md의 ‘도구가 읽는 값’. 스킬 폴더에서 바로 돌리면 그 본보기를 본다."""
    p = names(HERE).get("환경.md") or os.path.join(os.path.dirname(HERE), "assets", "environment.md")
    m = re.search(r"^```json\n(.*?)^```", read(p), re.M | re.S) if os.path.exists(p) else None
    try:
        return json.loads(m.group(1))
    except (AttributeError, ValueError) as x:
        sys.exit(f"환경.md의 ‘도구가 읽는 값’을 읽지 못했다: {x}")


def effort():
    """일마다의 노력 단계: 환경.md의 값에, 시험 번역에서 정한 검수의 값을 얹는다. 정하기 전의 검수는 견줄 두 단계다."""
    E = env().get("노력 단계", "xhigh")
    E = {"기본": E} if isinstance(E, str) else dict(E)
    E["검수"] = setting().get("review_effort") or E.get("검수", E["기본"])
    return E


def setting():
    """견적에서 정한 값(견적/설정_NN.json의 run, 번호가 가장 큰 것). 없으면 기본값."""
    s, N = dict(reviews=1, edit_batch_units=5, edit_passes=2), names("견적")
    V = {int(m.group(1)): N[f] for f in N for m in [re.fullmatch(r"설정_(\d+)\.json", f)] if m}
    if V:
        s.update(json.loads(read(V[max(V)])).get("run", {}))
    return s


# ───────── 원문과 원고 ─────────
def source(u):
    """원문/uNN.txt → 장 이름, 원문, 원전, 지침"""
    p = os.path.join(SRC, u + ".txt")
    if not os.path.exists(p):
        sys.exit(f"{p}가 없다.")
    t = read(p)
    cut = [(m.group(1), m.start(), m.end()) for m in re.finditer(r"^\[(원문|원전|지침)\][ \t]*$", t, re.M)]
    sec = {k: t[b:cut[i + 1][1] if i + 1 < len(cut) else len(t)].strip("\n") + "\n" for i, (k, a, b) in enumerate(cut)}
    head = (t[:cut[0][1]] if cut else "").strip().split("\n")[0]
    m = re.match(r"#\s*(" + UNIT + r")\s*(?:\|\s*([^|]+?)\s*(?:\||$)|(.*))", head)
    return dict(unit=m.group(1) if m else "", chapter=(m.group(2) or m.group(3) or "").strip() if m else "",
                text=sec.get("원문", "" if cut else t), orig=sec.get("원전", ""), guide=sec.get("지침", ""))


def source_units():
    return sorted((f[:-4] for f in names(SRC) if re.fullmatch(UNIT + r"\.txt", f)), key=unum)


def originals():
    """작업/의 원고. 나뉜 원고는 이어 붙인다."""
    U = {}
    for f, p in names(WORK).items():
        m = re.fullmatch("(" + UNIT + r")(?:_(\d))?\.md", f)
        if m:
            U.setdefault(m.group(1), []).append((int(m.group(2) or 0), p))
    return {u: "\n\n".join(read(p).strip("\n") for _, p in sorted(U[u])) + "\n" for u in sorted(U, key=unum)}


def pages(text):
    """[(쪽, 글)]. 쪽 가운데서 시작하는 단위의 첫 토막은 쪽 이름이 ''이다."""
    ms, out = list(MARK.finditer(text)), []
    if not ms or text[:ms[0].start()].strip():
        out.append(("", text[:ms[0].start()] if ms else text))
    return out + [(m.group(1).strip(), text[m.end():ms[i + 1].start() if i + 1 < len(ms) else len(text)]) for i, m in enumerate(ms)]


def blocks(seg):
    """주를 뺀 문단들"""
    return [b.strip() for b in re.split(r"\n\s*\n", "\n".join(l for l in seg.split("\n") if not NOTE.match(l))) if b.strip()]


def notes(seg):
    return {m.group(1): m.group(2) for m in map(NOTE.match, seg.split("\n")) if m}


def plain(s):
    return re.sub("[*" + SUPS + "]", "", s)


def runs_on(prev, b):
    """b가 앞쪽 문단 prev에서 넘어온 것인가"""
    return bool(prev and b) and (b[0].islower() or not re.search(r"[.?!:;”\"’')\]" + SUPS + r"]$", prev))


def aligned(src, t):
    """원문과 우리말의 문단과 주를 짝짓는다: [(자리, 원문, 우리말)]. 쪽을 넘는 문단은 잇고, 문단 수가 다른 쪽은 통째로 하나로 본다."""
    T, out, ns = dict(pages(t)), [], []
    for lab, seg in pages(src):
        if lab not in T:
            continue
        B, D = [[re.sub(r"^> ?", "", b, flags=re.M) for b in blocks(x) if not b.startswith(("#", "@", "!", "|"))] for x in (seg, T[lab])]
        on = bool(out and B) and runs_on(out[-1][1], B[0])
        if on and len(D) == len(B) - 1:          # 넘어온 문장을 앞쪽에서 끝내, 이 쪽에는 남은 것이 없다
            D = [""] + D
        P = list(zip(B, D)) if len(B) == len(D) else [("\n".join(B), "\n".join(D))]
        if on:
            at, b, d = out[-1]
            out[-1], P = (at, b + " " + P[0][0], d + " " + P[0][1]), P[1:]
        out += [(f"{lab}쪽" if lab else "첫머리", b, d) for b, d in P]
        x, y = notes(seg), notes(T[lab])
        ns += [((f"{lab}쪽" if lab else "첫머리") + f" 주 {n}", x[n], y[n]) for n in x if n in y]
    return out + ns


def spill(src):
    """쪽을 넘는 문장의 나머지: {쪽: 다음 쪽 첫머리의 글}. 우리말은 이 문장을 앞쪽에서 끝내므로, 한 쪽만 보여 줄 때는 이것을 붙여야 맞대어 볼 수 있다."""
    body, out = lambda seg: [re.sub(r"^> ?", "", b, flags=re.M) for b in blocks(seg) if not b.startswith(("#", "@", "!", "|"))], {}
    P = [(lab, body(seg)) for lab, seg in pages(src)]
    for (a, x), (_, y) in zip(P, P[1:]):
        if x and y and runs_on(x[-1], y[0]):
            m = re.match(r".{40,}?[.?!][”\"’')\]" + SUPS + r"]*(?=\s+[“‘\"'(\[]?[^\W\da-zß-ÿ]|\s*$)", y[0], re.S)          # 문장이 끝나는 데까지
            out[a] = m.group(0) if m else y[0]
    return out


def thin(src, t):
    """원문에 비해 우리말이 눈에 띄게 짧은 문단: [(보통에 견준 비율, 자리, 원문)]. 괄호 속과, 우리말에 로마자로 남긴 이름과 서지는 빼고 잰다."""
    bare, count, R = lambda s: re.sub(r"\((?:[^()]|\([^()]*\))*\)", "", TN.sub("", s)), lambda s: len(re.findall(r"[^\W\d_]", s)), []
    for at, b, d in aligned(src, t):
        ko = len(HANGUL.findall(bare(d)))
        en = count(bare(b)) - (count(bare(d)) - ko)
        if en >= 100:
            R.append((ko / en, at, b))
    mid = statistics.median(r for r, _, _ in R) if len(R) > 5 else 0
    return [(r / mid, at, b) for r, at, b in R if r < THIN * mid]


# ───────── 고침 ─────────
def load_fixes(p):
    x = json.loads(read(p) or "[]")
    name = nfc(os.path.basename(p))
    out = []
    for i, it in enumerate(x.get("fixes", []) if isinstance(x, dict) else x, 1):
        if "확인" in it or nfc(it.get("file") or name).startswith("앞뒤"):          # 찾아본 결과는 고침이 아니다. 본문 앞뒤의 쪽은 front.py가 고친다
            continue
        m = re.match(UNIT, nfc(it.get("file") or "")) or re.match(UNIT + r"(?=[._])", name)
        out.append(dict(it, unit=m.group(0) if m else "", 출처=name, 차례=i))
    return out


def looked(p):
    """찾아본 결과: [{"확인": "u05-1", "결과": "맞다", "근거": "…"}]. 고침과 한 배열에 있거나 ‘확인’에 따로 있다."""
    x = json.loads(read(p) or "[]")
    return [it for it in (x.get("확인", []) if isinstance(x, dict) else x) if isinstance(it, dict) and it.get("확인")]


def stage(name):
    m = re.match("(" + UNIT + r")(?:_(\d+))?\.", name)
    if m:
        return 0, unum(m.group(1)), int(m.group(2) or 1), name
    n = re.findall(r"\d+", name)
    return next((i for i, k in enumerate(STAGES) if i and name.startswith(k)), len(STAGES)), int(n[-1]) if n else 0, 0, name


def all_fixes(skip=()):
    """작업/검토/의 고침을 적용할 차례로. 다 끝난 파일이 있으면 그 '_부분'은 보지 않는다."""
    N = names(REV)
    return [it for f in sorted((f for f in N if f.endswith(".json")), key=stage) if f not in skip and not (f.endswith("_부분.json") and f.replace("_부분", "") in N) for it in load_fixes(N[f])]


def apply_to(U, todo):
    """U를 고친다. 뒤의 고침이 있어야 자리가 생기는 고침도 있어, 더 적용할 것이 없을 때까지 돈다.
    편집이 되돌린 문장을 2교가 다시 고치면 검수의 것과 똑같은 고침이 또 나온다. 그래서 같은 고침이라고 빼지 않는다."""
    def done(it):                            # 이미 그렇게 되어 있는가. 역주처럼 덧붙이는 고침을 두 번 하지 않으려는 것이다
        t, old, new = U[it["unit"]], it.get("old") or "\0", it.get("new")
        return bool(new) and new in t and t.count(old) == t.count(new) * new.count(old)
    ok, stray, todo = 0, [dict(it, 나온수=0) for it in todo if not it["unit"]], [it for it in todo if it["unit"] in U]
    while True:
        rest = []
        for it in todo:
            u, old, new = it["unit"], it.get("old"), it.get("new")
            if old and new is not None and old != new and U[u].count(old) == 1 and not done(it):
                U[u] = U[u].replace(old, new, 1)
                ok += 1
            else:
                rest.append(it)
        if len(rest) == len(todo):
            break
        todo = rest
    return ok, stray + [dict(it, 나온수=U[it["unit"]].count(it.get("old") or "\0")) for it in rest if not done(it)]


def texts(skip=()):
    """지금 글: 원고에 고침을 적용한 것"""
    U = originals()
    ok, bad = apply_to(U, all_fixes(skip))
    return U, ok, bad


def now(u):
    U = texts()[0]
    if u not in U:
        sys.exit(f"작업/{u}.md가 없다.")
    return U[u]


# ───────── 용어집 ─────────
def versions(N):
    """용어집_NN.tsv와 용어집_NN_1of2.tsv 꼴을 찾아 {번호: (조각들, 다 있는지)}로 묶는다."""
    G = {}
    for f in N:
        m = re.fullmatch(r"용어집_(\d+)(?:_(\d+)of(\d+))?\.tsv", f)
        if m:
            G.setdefault(int(m.group(1)), {}).setdefault(int(m.group(3) or 1), {})[int(m.group(2) or 1)] = f
    out = {}
    for n, S in G.items():
        z = max([z for z, q in S.items() if len(q) == z] or S)
        out[n] = ([S[z][i] for i in sorted(S[z])], len(S[z]) == z)
    return out


def newest(V):
    """읽을 판. 올리다 끊겨 조각이 모자란 판은 건너뛴다. 온전한 판이 하나도 없으면 번호가 가장 큰 것."""
    return max([n for n in V if V[n][1]] or V)


def table(p):
    L = [l for l in read(p).split("\n") if l.strip()]
    head = [h.strip() for h in L[0].split("\t")]
    return [dict(zip(head, l.split("\t") + [""] * len(head))) for l in L[1:]]


def glossary():
    """(가장 큰 번호, 읽을 판의 행들). 다음 판은 그 번호에 1을 더한다."""
    N = names(WORK)
    V = versions(N)
    if not V:
        return -1, []
    n = newest(V)
    if not V[n][1]:
        sys.exit(f"용어집_{n:02d}의 조각이 다 있지 않다(있는 것: {' '.join(V[n][0])}). 나머지도 받는다.")
    return max(V), [r for f in V[n][0] for r in table(N[f])]


def keys(r):
    return [k.strip(" *") for c in ("원어", "원서의 말") for k in re.split(r"[;,]" if c == "원서의 말" else ";", r.get(c) or "") if len(k.strip(" *")) > 1]


def hit(k, text):
    """원문에 그 말이 나오는가. 소문자로 적은 말은 대소문자를 가리지 않고 복수형까지 본다."""
    small = not re.search(r"[A-Z]", k)
    return re.search(r"(?<![^\W\d_])" + re.escape(k) + (r"(?:s|es|['’]s)?" if small else "") + r"(?![^\W\d_])", text, re.I if small else 0)


def korean(r):
    """번역어 칸을 찾아볼 말들로 나눈다. '본다/여긴다'처럼 둘이면 둘 다."""
    ko = [re.sub(r"\(.*?\)", "", k).strip(" *…") for k in re.split(r"[/;]", r.get("번역어") or "")]
    return [k[:-1] if len(k) > 2 and k.endswith("다") else k for k in ko if len(k) > 1]


# ───────── 준비 ─────────
COPY = {"assets/guidelines.md": "번역지침.md", "assets/run.md": "실행_지시문.md", "assets/edit.md": "절차_편집.md", "assets/finish.md": "절차_합본.md", "assets/settle.md": "절차_결산.md", "assets/schedule.md": "예약_지시문.md",
        "assets/environment.md": "환경.md",
        **{f"scripts/{f}.py": f"{f}.py" for f in ("tool", "proof", "round", "estimate", "figures", "front", "typeset", "fonts", "ocr", "scan", "settle", "share", "drive")}}


EDITION = "2027-01-02.21.1"          # 이 파이프라인의 판. 스킬을 고칠 때마다 SKILL.md의 것과 함께 올린다


def cmd_start(a):
    """--update면 하던 책의 도구와 지시문을 이 스킬의 것으로 맞춘다. 책마다 채우고 늘린 번역지침은 건드리지 않는다."""
    home = os.path.dirname(HERE)
    lost = [f for f in COPY if not os.path.exists(os.path.join(home, f))]
    if lost:
        sys.exit("스킬 폴더의 scripts/tool.py로 돌린다. 없는 것: " + " ".join(lost))
    for d in (SRC, REV, os.path.join(WORK, "요약"), os.path.join(WORK, "부분"), os.path.join(WORK, "진행"), "견적"):
        os.makedirs(os.path.join(a.folder, d), exist_ok=True)
    at = lambda t: os.path.join(a.folder, t)
    new = [t for t in COPY.values() if not os.path.exists(at(t))]        # 이미 고쳐 쓰고 있는 파일은 건드리지 않는다
    fill = {}
    if a.update:
        m = re.search(r"^책 폴더: (.+)$", read(at("실행_지시문.md")), re.M) if os.path.exists(at("실행_지시문.md")) else None
        b = json.loads(read(at("책.json"))) if os.path.exists(at("책.json")) else {}
        fill = {k: v for k, v in (("{{제목}}", b.get("제목")), ("{{지은이}}", b.get("지은이")), ("{{원서}}", b.get("원서")), ("{{책 폴더}}", m and m.group(1))) if v and "{{" not in v}
        new = [t for t in COPY.values() if t != "번역지침.md" or not os.path.exists(at(t)) or "{{제목}}" in read(at(t))]
    for f, t in COPY.items():
        if t in new:
            shutil.copyfile(os.path.join(home, f), at(t))
            if t.endswith(".md") and fill:
                s = read(at(t))
                for k, v in fill.items():
                    s = s.replace(k, v)
                write(at(t), s)
    print(f"{a.folder}에 넣은 것: {' '.join(new) or '없음(이미 있다)'} | 파이프라인 {EDITION}판"
          + ("\n예약 작업에 이미 넣은 글은 바뀌지 않는다. 예약_지시문.md의 새 글로 그 예약을 고친다." if a.update else ""))


def cmd_init(a):
    U = source_units()
    if not U:
        sys.exit("원문/에 uNN.txt가 없다. 단위를 먼저 나눈다.")
    if [unum(u) for u in U] != list(range(1, len(U) + 1)) or len({len(u) for u in U}) > 1:
        sys.exit("단위 번호가 u01부터 빠짐없이 이어지고 자릿수가 같아야 한다: " + " ".join(U))
    ch = []
    for u in U:
        c = source(u)["chapter"]
        if not ch or ch[-1]["이름"] != c:
            ch.append({"이름": c, "첫 단위": u})
    size = [431, 638]                       # 신국판(152×225mm)
    if a.pdf and not shutil.which("pdfinfo"):
        print("pdfinfo(poppler)가 없어 원서의 판형을 읽지 못했다. 신국판으로 둔다.")
    elif a.pdf:
        m = re.search(r"Page size:\s+([\d.]+) x ([\d.]+)", subprocess.run(["pdfinfo", a.pdf], capture_output=True, text=True).stdout)
        w, h = (float(m.group(1)), float(m.group(2))) if m else (0, 0)
        if 300 <= w <= 510 and 440 <= h <= 740:
            size = [w, h]
        elif not m:
            print(f"{a.pdf}에서 판형을 읽지 못했다. 신국판으로 둔다.")
        else:
            print(f"원서 쪽 크기({w:g}×{h:g}pt)가 책 판형이 아니어서 신국판으로 짠다. 다르게 하려면 책.json의 판형을 고친다.")
    old = json.loads(read("책.json")) if os.path.exists("책.json") else {}
    b = {"제목": a.title, "부제": a.subtitle, "지은이": a.author, "원서": a.source, "판형": size, "단위 수": len(U), "장": ch,
         "용도": "개인 독서용이며 배포하지 않는다.", "일러두기": [], "앞뒤": os.path.exists(os.path.join(SRC, "앞뒤.txt"))}
    b.update({k: old[k] for k in ("용도", "일러두기") if old.get(k)})           # 다시 돌려도 손으로 적은 것은 남긴다
    part = {c["이름"]: c["부"] for c in old.get("장", []) if c.get("부")}
    for c in ch:
        if c["이름"] in part:
            c["부"] = part[c["이름"]]
    write("책.json", json.dumps(b, ensure_ascii=False, indent=1) + "\n")
    if not b["앞뒤"]:
        print("확인할 것: 원문/앞뒤.txt가 없다. 책 소개, 속표지, 판권면, 필자 소개 같은 앞뒤 쪽을 front.py pull로 뽑고 init을 다시 돌린다")
    p = os.path.join("견적", "세기.json")
    if os.path.exists(p) and not any(os.path.exists(x) for x in ("확인/목록.tsv", "확인/의심.tsv")) and any(v.get("scan") or "OCR" in v.get("mode", "") for v in json.loads(read(p)).get("volumes", [])):
        print("확인할 것: 스캔한 책인데 원문을 쪽 그림과 맞대어 보지 않았다. ocr.py check를 돌린다(setup.md 3의 7)")
    print(f"책.json: {len(U)}단위, {len(ch)}장. " + ", ".join(f"{i}. {c['이름'] or '(이름 없음)'}({c['첫 단위']})" for i, c in enumerate(ch, 1)))
    fill, blank = {"{{제목}}": a.title, "{{지은이}}": a.author, "{{원서}}": a.source, "{{책 폴더}}": a.folder or "{{책 폴더}}"}, []
    for f, p in sorted(names(".").items()):
        if f.endswith(".md") and "{{" in read(p):
            t = read(p)
            for k, v in fill.items():
                t = t.replace(k, v)
            write(p, t)
            if "{{" in t:
                blank.append(f"{f} {t.count('{{')}곳")
    if blank:
        print("손으로 채울 자리({{ }}): " + ", ".join(blank))


def chapters():
    """[(번호, 이름, 단위들)]. 번호는 책에 나오는 차례다."""
    b = book()
    first = [unum(c["첫 단위"]) for c in b["장"]] + [b["단위 수"] + 1]
    w = len(b["장"][0]["첫 단위"]) - 1
    return [(i + 1, c["이름"], [f"u{n:0{w}d}" for n in range(first[i], first[i + 1])]) for i, c in enumerate(b["장"])]


def cmd_units(a):
    U, warn, last, lines = source_units(), [], None, Counter()
    for u in U:
        s = source(u)
        t, P = s["text"], pages(s["text"])
        if s["unit"] != u:
            warn.append(f"{u}: 첫 줄이 '# {u} | 장 이름'이 아니다")
        if not t.strip():
            warn.append(f"{u}: [원문]이 비었다")
        labs = [x for x, _ in P if x]
        for x in labs:
            if x.isdigit():
                if last is not None and int(x) not in (last, last + 1):
                    warn.append(f"{u}: 쪽이 {last}에서 {x}로 건너뛴다")
                last = int(x)
        n = 0
        for x, seg in P:
            f, calls = notes(seg), {c.translate(SUP2D) for c in SUPRE.findall("\n".join(blocks(seg)))}
            n += len(f)
            if set(f) != calls:
                warn.append(f"{u} {x or '첫머리'}쪽: 본문의 주 번호 {sorted(calls, key=int)}와 주 {sorted(f, key=int)}가 다르다")
            lines.update({re.sub(r"\d+", "#", l.strip()) for l in seg.split("\n") if 3 < len(l.strip()) < 60})
        if re.search(r"[a-zß-ÿ]-\n[a-zß-ÿ]", t):
            warn.append(f"{u}: 줄 끝에서 갈라진 낱말이 남아 있다")
        if t.count("\n") and sum(1 for l in t.split("\n") if l.strip()) > 1.8 * max(1, len(re.split(r"\n\s*\n", t))):
            warn.append(f"{u}: 문단 안에 줄바꿈이 남아 있다. 문단은 한 줄로 잇고 빈 줄로 나눈다")
        fig = sum(b.startswith("! ") for _, seg in P for b in blocks(seg))
        print(f"{u} | {s['chapter']} | {labs[0] + '–' + labs[-1] if labs else '?'}쪽 | {len(re.sub(chr(10) + '+', ' ', t)):,}자 | 주 {n}" + (f" | 그림 {fig}" if fig else ""))
    head = [l for l, c in lines.items() if c >= 5]
    if head:
        warn.append("여러 쪽에 되풀이되는 줄(쪽 머리글이면 지운다): " + " / ".join(head[:8]))
    print(f"모두 {len(U)}단위." + ("" if warn else " 걸리는 데가 없다."))
    for w in warn:
        print("- " + w)


KNOWN = re.compile(r"(?:^|/)((?:작업/(?:검토/|요약/|부분/|진행/)?|원문/|견적/|그림/)[^/]+)$")


def place(path):
    """커넥터가 알려 준 경로에서 책 폴더 안의 자리를 찾는다. 맨 위의 파일은 이름만 쓴다."""
    path = nfc(path).replace("\\", "/")
    m = KNOWN.search(path)
    return m.group(1) if m else os.path.basename(path)


def cmd_get(a):
    ok, bad = 0, []
    for f in a.files:
        d = json.loads(read(f))
        for e in d.get("entries", [d]):
            p = place(e.get("path_display") or (e.get("metadata") or {}).get("path_display") or e.get("path") or e.get("name") or e.get("title") or "")
            try:
                if e.get("download_url"):
                    b = urllib.request.urlopen(e["download_url"], timeout=120).read()
                    if e.get("size") is not None and len(b) != e["size"]:
                        raise ValueError(f"{len(b)}바이트만 왔다(원래 {e['size']})")
                elif "text" in e:
                    t = e["text"]                      # 글로 받으면 끝에 줄바꿈이 하나 더 붙는다
                    b = (t[:-1] if t.endswith("\n") else t).encode("utf-8")
                else:
                    continue
                if os.path.dirname(p):
                    os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "wb") as g:
                    g.write(b)
                ok += 1
            except Exception as x:
                bad.append(f"{p}: {x}")
    print(f"받은 파일 {ok}" + (f", 받지 못한 파일 {len(bad)}\n" + "\n".join(bad) if bad else ""))
    if bad:
        sys.exit(1)


def cmd_ref(a):
    for f in a.files:
        b = open(f, "rb").read()
        n = len(b.decode("utf-8", "ignore"))
        why = " ← 2,000자가 안 된다. 참조가 거절되면 글을 그대로 넣는다" if n < 2000 else " ← 64KB를 넘는다. 나누거나 파일째 올리는 도구를 쓴다" if len(b) > 65536 else ""
        print(f"{f} ({len(b)}바이트)\n  sha256:{hashlib.sha256(b).hexdigest()}:{os.path.abspath(f)}{why}")


# ───────── todo ─────────
def listing(files):
    """작업/과 그 아래 폴더의 파일 이름. 커넥터의 목록(JSON)이나 이 폴더에서 읽는다."""
    T = {"작업": set(), "검토": set(), "부분": set(), "요약": set(), "진행": set()}
    if not files:
        for k in T:
            T[k] = set(names(WORK if k == "작업" else os.path.join(WORK, k)))
    for f in files:
        for e in json.loads(read(f)).get("entries", []):
            p = place(e.get("path_display") or e.get("path") or e.get("name") or "").split("/")
            if len(p) > 1 and p[-2] in T:
                T[p[-2]].add(p[-1])
    return T


GUIDE = re.compile(r"번역지침_(\d+)\.md")


def cmd_guide(a):
    """규칙은 더하기만 한다. 있던 줄은 그대로 두거나 끝에 문장을 이을 수 있다."""
    old, new = [read(p).rstrip("\n").split("\n") for p in ("번역지침.md", a.file)]
    i, lost = 0, []
    for l in old:
        j = next((j for j in range(i, len(new)) if new[j].startswith(l) and (l.strip() or not new[j].strip())), None)
        if j is None:
            lost.append(l)
        else:
            i = j + 1
    if lost:
        sys.exit("있던 글을 고치거나 뺐다. 번역지침은 더하기만 한다: " + " / ".join(l[:60] for l in lost[:5]))
    if new == old:
        sys.exit("더한 것이 없다.")
    V = {int(m.group(1)) for f in names(WORK) if (m := GUIDE.fullmatch(f))}
    out = []
    if not V:
        shutil.copyfile("번역지침.md", os.path.join(WORK, "번역지침_01.md"))
        out, V = ["작업/번역지침_01.md"], {1}
    p = f"번역지침_{max(V) + 1:02d}.md"
    write(os.path.join(WORK, p), "\n".join(new) + "\n")
    shutil.copyfile(os.path.join(WORK, p), "번역지침.md")
    size = os.path.getsize("번역지침.md")
    print(f"{sum(map(len, new)) - sum(map(len, old))}자를 더했다. 올릴 파일: {' '.join(out + ['작업/' + p])} ({size:,}바이트)"
          + (f"\n주의: 지침이 {size:,}바이트다. 모든 에이전트가 읽는 글이라 길수록 토큰이 들고 규칙 하나하나가 묻힌다. 비슷한 규칙을 합칠지 사용자에게 묻는다." if size > SCREEN else ""))


def cmd_todo(a):
    T, S, C = listing(a.files), setting(), chapters()
    work, rev, part = T["작업"], T["검토"], T["부분"]
    law = max((f for f in work if GUIDE.fullmatch(f)), key=lambda f: int(GUIDE.fullmatch(f).group(1)), default="")          # 늘어난 번역지침의 마지막 판
    U = [u for _, _, us in C for u in us]
    done = [u for u in U if any(re.fullmatch(u + r"(_\d)?\.md", f) for f in work)]
    left, unrev = [u for u in U if u not in done], [u for u in done if u + ".json" not in rev]
    full = lambda us: all(u in done and u not in unrev for u in us)
    has = lambda k, n: f"{k}_{n:02d}.json" in rev
    want = lambda k, prev: [c for c in C if full(c[2]) and not has(k, c[0]) and (not prev or has(prev, c[0]))]
    last = "2교" if S["edit_passes"] > 1 else "편집"
    V = versions(work)
    print(f"진행: 번역 {len(done)}/{len(U)}단위, 검수 {len(done) - len(unrev)}, 편집 {sum(has('편집', c[0]) for c in C)}/{len(C)}장"
          + (f", 2교 {sum(has('2교', c[0]) for c in C)}" if last == "2교" else "") + f", 교열 {sum(has('교열', c[0]) for c in C)}"
          + f" | 용어집: {' '.join(V[newest(V)][0]) if V else '없음'} | 파이프라인 {EDITION}판")
    print("노력 단계: " + ", ".join(f"{k} {'와 '.join(v) + ' 가운데 시험 번역에서 정한다' if isinstance(v, list) else v}" for k, v in effort().items()))
    cut = [f for n in sorted(V) if n > newest(V) for f in V[n][0]] if V else []
    if cut or V and not V[newest(V)][1]:
        print(f"주의: 용어집_{max(V):02d}의 조각이 다 올라오지 않았다." + (f" 앞의 온전한 판을 쓴다. 남은 조각({' '.join(cut)})도 함께 받아야 다음 판의 번호가 겹치지 않는다." if cut else ""))

    B, around = book(), []                                    # 본문 앞뒤의 쪽은 본문이 다 끝난 뒤에 본다
    brief, more, new, half = set(), [], set(), []             # 요약까지 볼 단위, 그 밖에 볼 글, 이번에 옮길 원문, 하다 만 것

    def files(us, m=(), s=()):
        brief.update(us)
        more.extend(m)
        new.update(s)

    def group(L):
        """편집자가 한 번에 볼 만큼만"""
        out, n = [], 0
        for c in L:
            if out and n + len(c[2]) > S["edit_batch_units"]:
                break
            out.append(c)
            n += len(c[2])
        return out

    show = lambda L: ", ".join(f"{n}. {name}({us[0]}–{us[-1]})" if len(us) > 1 else f"{n}. {name}({us[0]})" for n, name, us in L)

    def plan():
        """할 일을 적는다. 할 일이 하나도 없으면 True를 돌려준다."""
        gone = [u for u in done if u + ".md" not in T["요약"]]
        if gone:
            print("할 일: 빠진 것 채우기 | " + " ".join(gone[:3]), "| 실행_지시문.md의 2 ‘요약이 없는 단위’. 앞 회차가 올리다 끊긴 단위다. 이것부터 한다")
            files(gone[:3])
        if unrev:
            print("할 일: 검수 | " + " ".join(unrev[:3]), "| 실행_지시문.md의 2에서 4–6. 앞 회차가 옮기고 검수하지 못한 단위다")
            files(unrev[:3])
            if not left:
                return
        L = want("편집", "")
        if L and (not left or sum(len(c[2]) for c in L) >= S["edit_batch_units"]):
            L = group(L)
            print("할 일: 편집 |", show(L), "| 절차_편집.md의 ‘편집’")
            return files([u for c in L for u in c[2]], ["브리핑.md"])
        if left:
            if not a.units:
                print("이번 회차는 새로 옮기지 않는다. 한도를 나누어 쓰려고 쉬는 차례다" + ("" if gone or unrev else ". 책의 파일은 받지 않는다"))
                return not (gone or unrev)
            print("할 일: 번역 |", " ".join(left[:a.units]) + (" …" if len(left) > a.units else ""), "| 실행_지시문.md의 2. 이번 회차에 옮길 수는 estimate.py turn이 정한다")
            p = sorted(f for f in part if f.startswith(left[0] + "_"))
            if p:
                print("이어서 할 부분 파일: 작업/부분/", " ".join(p))
                half.extend(p)
            i = U.index(left[0])
            return files(U[max(0, i - 1):i], ["브리핑.md", "원서검토.md", "통독.md"] + [f"통독_{n:02d}.md" for n, _, us in C if set(us) & set(left[:a.units])], left[:a.units])
        L = want("교열", last)
        if L:
            p = f"교열제안_{L[0][0]:02d}.json"
            print("할 일: 교열 |", show(L[:1]), "| 절차_편집.md의 ‘교열’" + (f". 앞 회차가 받아 둔 제안(작업/부분/{p})이 있으니 3부터 한다" if p in part else ""))
            half.extend([p] if p in part else [])
            return files(L[0][2])
        if last == "2교":
            L = want("2교", "편집")
            if L:
                L = group(L)
                p = [f for f in (f"2교제안_{c[0]:02d}.json" for c in L) if f in part]
                print("할 일: 편집 2교 |", show(L), "| 절차_편집.md의 ‘편집 2교’. 끝낸 장은 같은 회차에서 교열까지 한다" + (f". 앞 회차가 다 맞대어 둔 제안(작업/부분/ {' '.join(p)})이 있는 장은 4의 확인부터 한다" if p else ""))
                half.extend(p)
                return files(U, ["브리핑.md"])          # 책 전체를 알고 보아야 하므로 요약은 모두 받는다
        around.extend(["앞뒤.txt"] if B.get("앞뒤") else [])
        if B.get("앞뒤") and ("앞뒤.md" not in work or "앞뒤.json" not in rev):
            print("할 일: 앞뒤 | 절차_합본.md의 ‘앞뒤’. " + ("옮겨 둔 것이 있으니 검수부터 한다" if "앞뒤.md" in work else "본문 앞뒤의 쪽을 옮기고 검수한다"))
            return files(U, ["앞뒤.md"])
        if "보냄.json" in T["진행"] and "출간판정.md" in work:          # 합본을 보낸 책. 결산까지 해야 끝난다
            if "결산.md" in work:
                print("할 일: 결산 닫기 | 절차_결산.md의 ‘차례’ 7에서 닫기와 예약 끄기만 한다. 결산은 끝났다")
                return True
            half.extend(p := sorted(f for f in part if f.startswith("결산_")))
            print("할 일: 결산 | 절차_결산.md" + (". 앞 회차가 하다 만 것이 있다" if p else ""))
            return files([], ["출간판정.md"])
        if "교정.json" not in rev:
            print("할 일: 교정 | 절차_합본.md의 ‘교정’. " + ("앞 회차가 받아 둔 작업/검토/교정_부분.json이 있으니 2부터 한다. " if "교정_부분.json" in rev else "") + "시험 삼아 짤 때 쓸 원문/의 참고문헌 파일과, 그림이 있으면 원서 PDF도 받는다")
            return files(U, ["앞뒤.md"])
        if "출간판정.md" not in work:
            print("할 일: 출간 판정 | 절차_합본.md의 ‘출간 판정’" + (f" | 하다 만 기록: 작업/부분/ {' '.join(p)}" if (p := sorted(f for f in part if f.startswith("출간판정"))) else ""))
            half.extend(p)
            return files(U, ["앞뒤.md"])
        print("할 일: 합본 | 절차_합본.md의 ‘합본’. 원문/의 참고문헌 파일과, 그림이 있으면 원서 PDF도 받는다")
        files(U, ["앞뒤.md", "출간판정.md"])

    if plan():
        return print("받을 것: 없음")
    # 번역어와 되풀이되는 구절은 책 전체에서 견주고, 뒤 장의 편집이 앞 장의 문장을 고치기도 한다. 그래서 원문, 원고, 고침은 지금까지의 것을 모두 받는다
    G = {"작업/": sorted(f for f in work if re.fullmatch(UNIT + r"(_\d)?\.md", f)) + (V[newest(V)][0] + cut if V else []) + ([law] if law else []) + [f for f in more if f in work],
         "작업/검토/": sorted(f for f in rev if f.endswith(".json")), "작업/요약/": [u + ".md" for u in U if u in brief and u + ".md" in T["요약"]], "작업/부분/": half,
         "원문/": [u + ".txt" for u in U if u in done or u in new] + around}
    G = {k: [f for f in v if not os.path.exists(k + f)] for k, v in G.items()}          # 파일은 덮어쓰지 않으므로, 이미 있는 것은 다시 받지 않는다
    if law and os.path.exists(os.path.join(WORK, law)) and read(os.path.join(WORK, law)) != read("번역지침.md"):
        shutil.copyfile(os.path.join(WORK, law), "번역지침.md")
        print(f"번역지침.md를 마지막 판({law})으로 맞추었다.")
    print("받을 것:", " | ".join(k + " " + " ".join(v) for k, v in G.items() if v) or "없음")
    if os.path.exists(".드라이브.json") and any(G.values()):          # 구글 드라이브는 이름이 아니라 ID로 받는다
        r = subprocess.run([sys.executable, os.path.join(HERE, "drive.py"), "need"] + [k + f for k, v in G.items() for f in v], capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        print((r.stdout + r.stderr).rstrip())


# ───────── 옮기기 전: terms / repeats ─────────
def cmd_terms(a):
    s = source(a.unit)
    text, G = plain(s["text"] + "\n" + s["orig"]), {}
    for r in glossary()[1]:
        ks = [k for k in keys(r) if hit(k, text)]
        if ks:
            G.setdefault(r.get("종류") or "용어", []).append((ks, r))
    print("[용어] ※는 근거 역주를 아직 달지 않은 말이다. 이 단위에서 처음 나오는 자리에 단다. ◇는 국내 용례를 아직 찾아보지 않은 말이다")
    said = lambda ks, r: f"{r['원어']}({r['원서의 말']})" if r.get("원서의 말") else " ; ".join(ks[:3])          # 번역본을 다시 옮길 때는 어느 원어인지 함께 보인다
    for ks, r in G.pop("용어", []):
        print(f"{'◇' if r.get('상태') == '미확인' else ''}{said(ks, r)} → {r['번역어']}" + (f" | {r['뜻']}" if r.get("뜻") else "")
              + (f" ※역주: {r['역주 근거']}" if r.get("역주 근거") and not r.get("역주 달림") else ""))
    for k, L in G.items():
        sep = "\n" if k in ("문장", "성서") else " · "
        print(f"\n[{k}] " + sep.join(f"{ks[0]} {r['번역어']}" + (f"({r['뜻']})" if r.get("뜻") and k != "이름" else "") for ks, r in L))


def passages():
    """원문의 문단과 주를 차례대로. 자리는 (단위, 쪽, 주 번호, 문단 차례, 문단 수)."""
    for u in source_units():
        for lab, seg in pages(source(u)["text"]):
            B = blocks(seg)
            yield from (((u, lab, "", i, len(B)), re.sub(r"^> ?", "", b, flags=re.M)) for i, b in enumerate(B) if not b.startswith(("#", "! ", "@ ")))
            yield from (((u, lab, n, 0, 1), t) for n, t in notes(seg).items())


def excerpt(t, at, r0, r1):
    """원문의 그 자리에 해당하는 우리말을 앞뒤로 조금 넉넉하게 꺼낸다."""
    u, lab, n, i, k = at
    seg = next((x for y, x in pages(t) if y == lab), None)
    if seg is None:
        return "(그 쪽이 없다)"
    B = [re.sub(r"^> ?", "", b, flags=re.M).replace("\n", " ") for b in blocks(seg)]
    b = notes(seg).get(n, "") if n else B[i] if len(B) == k else " ".join(B[max(0, i - 1):i + 2])
    if not n and len(B) != k:
        r0, r1 = 0, 1
    S = [x for x in re.split(r"(?<=[.?!”’)\]" + SUPS + r"])\s+(?=\S)", TN.sub("", b).strip()) if x]
    tot, pos, out = sum(map(len, S)) or 1, 0, []
    for x in S:
        p, pos = pos / tot, pos + len(x)
        if pos / tot >= r0 - 0.04 and p <= r1 + 0.04:
            out.append(x)
    x = " ".join(out) or b
    return x if len(x) < 420 else x[:200] + " … " + x[-200:]


def cmd_repeats(a, N=11):
    P, first, found = list(passages()), {}, []
    W = [[(m.group(0).lower(), m.start(), m.end()) for m in re.finditer(r"[^\W\d_]+", t)] for _, t in P]
    for j, w in enumerate(W):
        i, new = 0, []
        while i + N <= len(w):
            g = tuple(x[0] for x in w[i:i + N])
            if g in first:
                p, q = first[g]
                n = N
                while i + n < len(w) and q + n < len(W[p]) and w[i + n][0] == W[p][q + n][0]:
                    n += 1
                if sum(x[0] in STOP for x in w[i:i + n]) >= 3:        # 되풀이되는 서지는 뺀다
                    found.append((p, q, j, i, n))
                i += n
            else:
                new.append((g, i))
                i += 1
        for g, i in new:
            first.setdefault(g, (j, i))
    U, k, rate = texts()[0], 0, lambda j, i, n: (W[j][i][1] / len(P[j][1]), W[j][i + n - 1][2] / len(P[j][1]))
    where = lambda at: f"{at[0]} {at[1] + '쪽' if at[1] else '첫머리'}" + (f" 주 {at[2]}" if at[2] else "")
    for p, q, j, i, n in found:
        x, y = P[p][0], P[j][0]
        if a.unit and a.unit not in (x[0], y[0]):
            continue
        k += 1
        if x[0] not in U and y[0] not in U:
            continue
        print(f"■ {where(x)} ~ {where(y)}: {P[j][1][W[j][i][1]:W[j][i + n - 1][2]][:160]}")
        for at, r in ((x, rate(p, q, n)), (y, rate(j, i, n))):
            print(f"  {at[0]}: " + (excerpt(U[at[0]], at, *r) if at[0] in U else "(원고가 여기 없다. 이미 옮긴 단위면 받아서 다시 본다)"))
    print(f"되풀이되는 구절 {k}곳. 이미 옮긴 데가 있는 것만 보였다. 원문이 같은 만큼 우리말도 같아야 한다.")


# ───────── 옮긴 뒤: check / flags / fixes ─────────
def cmd_before(a):
    """옮기기 전에 볼 것을 한 번에 보인다. 명령을 따로 부르면 그때마다 지금까지의 대화를 모두 다시 읽는다."""
    print("── 이 단위의 길잡이")
    beside(argparse.Namespace(cmd="hints", unit=a.unit))
    print("\n── 번역어")
    cmd_terms(a)
    print("\n── 앞에서 이미 옮긴 구절")
    cmd_repeats(a)
    print("\n── 이 책에서 자주 고친 잘못")
    cmd_kinds(a)


def cmd_after(a):
    """다 옮긴 뒤에 볼 것을 한 번에 보인다."""
    print("── 우리말만 읽어도 걸릴 만한 문장")
    cmd_flags(a)
    print("\n── 누락과 형식")
    cmd_check(argparse.Namespace(cmd="check", unit=a.unit))


PRON = re.compile(r"(?<![가-힣])(?:그것|이것|그|그들|이것들|그것들|그 자체|자기|그녀)(?:은|는|이|가|을|를|의|에|에게|에서|과|와|로)?(?![가-힣])")
SENT = re.compile(r"[^.?!…]+(?:[.?!…]+[”’)\]]*|$)")
FLAG = [("비교+부정", r"(?:처럼|듯이|같이|만큼).{0,110}?(?:지 않|지 못하|없다|아니)"),
        ("모두+부정", r"(?:모든|모두|언제나|항상|반드시|어느 것도|아무것도)[^.]{0,60}(?:지 않|지 못하|아니|부정)"),
        ("나란한 부정", r"지 않고[^.]{0,40}지 않"), ("금지로 읽힘", r"서는 안 "), ("그것에 의해", r"그것(?:에 의해|을 통해|으로써|으로 인해)"),
        ("의 겹침", r"(?:[가-힣]+의 ){3,}"), ("번역투", r"되어지|지게 되|에 있어서|로부터의|에로의")]
LINK = re.compile(r"^(?:[>\s“‘(*\[" + SUPS + r"])*(그러나|하지만|그렇지만|그런데|그래서|따라서|그러므로|그리하여)(?![가-힣])")


def cmd_flags(a):
    n, link = 0, []
    for lab, seg in pages(TN.sub("", now(a.unit))):
        for b in [x for x in blocks(seg) if not x.startswith(("#", "@", "!", "|"))] + list(notes(seg).values()):
            for m in SENT.finditer(b.replace("\n", " ")):
                s = m.group(0).strip()
                if LINK.match(s):
                    link.append(f"[{lab or '첫머리'}] {s[:46]}{'…' if len(s) > 46 else ''}")
                if len(s) < 12 or not HANGUL.search(s):
                    continue
                why, p = [k for k, x in FLAG if re.search(x, s)], len(PRON.findall(s))
                why += [f"가리키는 말 {p}개"] * (p >= 3) + [f"{len(s)}자"] * (len(s) > 190)
                if why:
                    n += 1
                    print(f"[{lab or '첫머리'}] {'·'.join(why)}: {s[:120]}{'…' if len(s) > 120 else ''}")
    print(f"걸린 문장 {n}개. 한 뜻으로 읽히는지 보고, 아니면 원문을 확인해 고친다. 멀쩡하면 둔다.")
    if link:
        print(f"\n이음말로 시작하는 문장 {len(link)}개. 원문에 그 말이나 그런 구문이 없는데 보탠 것이면 뺀다.\n" + "\n".join(link))


def loose(t, old):
    """읽기용 글에서 옮겨 적어 주 번호나 역주가 빠진 구절을, 지금 글에 있는 꼴로 찾는다."""
    if not 4 <= len(old) <= 600:
        return None
    m = list(re.finditer(("(?:" + UP + r"|\[역주:[^\]]*\])*").join(map(re.escape, old)), t))
    return m[0].group(0) if len(m) == 1 else None


def cmd_fixes(a):
    gone = [f for f in a.files if not os.path.exists(f)]
    if gone:
        sys.exit(f"없는 파일: {' '.join(gone)}. 검수자가 하나였으면 있는 파일만 적는다. 둘이었으면 그 검수가 끝나지 않은 것이니 다시 맡긴다.")
    mine = {nfc(os.path.basename(f)) for f in a.files} | ({nfc(os.path.basename(a.out))} if a.out else set())
    U, L, bad, good = texts(mine)[0], [it for f in a.files for it in load_fixes(f)], 0, []
    span = {}
    for i, it in enumerate(L):
        u, old, new = it["unit"], it.get("old") or "", it.get("new")
        t = U.get(u, "")
        why = "어느 단위인지 없다(file)" if not u else f"작업/{u}.md가 없다" if u not in U else f"글에 {t.count(old) if old else 0}번 나온다" if not old or t.count(old) != 1 else "old와 new가 같거나 new가 없다" if new is None or new == old else ""
        if not why:
            x = t.index(old), t.index(old) + len(old)
            same = [j for j, y in span.items() if y[0] == u and y[1] < x[1] and x[0] < y[2]]
            twin = next((L[j] for j in same if L[j].get("new") == new and (L[j].get("old") or "") == old), None)
            if twin:                                         # 두 검수자가 똑같이 고쳤다. 한쪽이라도 뜻이 달라진다고 보았으면 그 표시를 남긴다
                twin["meaning"] = twin.get("meaning") is True or it.get("meaning") is True
                continue
            why = "".join(f"{L[j]['출처']}의 고침과 자리가 겹친다: {str(L[j].get('old'))[:40]!r}" for j in same[:1])
            span[i] = (u, *x)
        if why.startswith("글에 0번") and loose(t, old):
            why += ". 주 번호나 역주가 빠졌다. 글에는 이렇게 있다: " + loose(t, old)
        if why:
            bad += 1
            print(f"- {it['출처']} {it['차례']}번째: {why} | {old[:60]!r}")
        else:
            good.append(it)
    odd = [f"{it['출처']} {it['차례']}번째" for it in L if it.get("kind") not in KINDS and not it["출처"].startswith(NOKIND)]
    if odd:
        print(f"유형(kind)이 없거나 목록에 없는 고침 {len(odd)}곳. 번역지침의 ‘고침의 유형’에서 골라 적는다: " + ", ".join(odd[:12]) + (" …" if len(odd) > 12 else ""))
    print(f"고침 {len(L)}곳 가운데 {len(good)}곳이 제자리를 찾았다." + (f" 나머지 {bad}곳을 바로잡아 다시 돌린다. old는 지금 글에 꼭 한 번 나오는 구절이어야 한다." if bad else ""))
    if a.out:
        extra = {}
        for f in a.files:
            x = json.loads(read(f))
            extra.update({k: v for k, v in x.items() if k != "fixes"} if isinstance(x, dict) else {})
        seen = [it for f in a.files for it in looked(f)]
        extra.update({"확인": seen} if seen else {})
        one = re.fullmatch(UNIT + r"(_\d+)?\.json", nfc(os.path.basename(a.out)))
        out = [dict({} if one else {"file": it["unit"] + ".md"}, **{k: v for k, v in it.items() if k not in ("unit", "출처", "차례", "file")}) for it in good]
        write(a.out, json.dumps(dict(fixes=out, **extra), ensure_ascii=False, indent=1) + "\n")
        print(f"{a.out}에 {len(out)}곳을 적었다.")
    if bad:
        sys.exit(1)


def cmd_glossary(a):
    n, rows = glossary()
    add = table(a.file) if re.match("원어\t", read(a.file)) else [dict(zip(COLS, l.split("\t") + [""] * len(COLS))) for l in read(a.file).split("\n") if l.strip()]
    head = COLS + [h for h in (rows[0] if rows else {}) if h not in COLS]
    split = lambda s, p: [k.strip(" *") for k in re.split(p, s or "") if k.strip(" *")]
    first = lambda r: [k.lower() for k in split(r.get("원어"), ";")]           # 원어로만 같은 말인지 가린다. esse와 ens는 원서가 둘 다 being으로 옮겼어도 다른 말이다
    idx, new, upd = {k: i for i, r in enumerate(rows) for k in first(r)}, 0, 0
    for r in add:
        for h, z in (("뜻", 80), ("역주 근거", 160)):
            if len(r.get(h) or "") > z:
                print(f"너무 길다({h} {len(r[h])}자, {z}자 안으로): {r['원어'][:40]}")
        i = next((idx[k] for k in first(r) if k in idx), None)
        if i is None:
            idx.update({k: len(rows) for k in first(r)})
            rows.append(r)
            new += 1
        else:
            said = "; ".join(dict.fromkeys(split(rows[i].get("원서의 말"), "[;,]") + split(r.get("원서의 말"), "[;,]")))       # 원서가 한 원어를 두 말로 옮겼으면 둘 다 남긴다
            rows[i].update({h: v for h, v in r.items() if v and h != "원어"}, **({"원서의 말": said} if said else {}))
            upd += 1
    L = ["\t".join((r.get(h) or "").replace("\t", " ") for h in head).rstrip("\t") + "\n" for r in rows]
    top, size = "\t".join(head) + "\n", sum(len(l.encode("utf-8")) for l in L)
    z, parts, acc = size // PART + 1, [[]], 0
    for l in L:
        if parts[-1] and len(parts) < z and acc >= size / z * len(parts):
            parts.append([])
        parts[-1].append(l)
        acc += len(l.encode("utf-8"))
    fs = [os.path.join(WORK, f"용어집_{n + 1:02d}" + (f"_{i}of{len(parts)}" if len(parts) > 1 else "") + ".tsv") for i in range(1, len(parts) + 1)]
    for f, x in zip(fs, parts):
        write(f, top + "".join(x))
    print(f"새 말 {new}, 고친 말 {upd}, 모두 {len(rows)}. 올릴 파일: " + ", ".join(f"{f}({os.path.getsize(f)}바이트)" for f in fs))


def cmd_kinds(a):
    """고침을 유형과 단계로 세고, 여러 고침에 되풀이해 나온 원문 낱말을 짚는다. 이 폴더에 있는 고침만 센다."""
    where = lambda it: "검수" if stage(it["출처"])[0] == 0 else (STAGES + ("그 밖",))[stage(it["출처"])[0]]
    L = [it for it in all_fixes() if where(it) not in NOKIND]
    if not L:
        return print("아직 고침이 없다.")
    cols, kind = [c for c in ("검수", *STAGES[1:], "그 밖") if any(where(it) == c for it in L)], lambda it: it["kind"] if it.get("kind") in KINDS else "적지 않음"
    n, heavy = Counter((kind(it), where(it)) for it in L), Counter(kind(it) for it in L if it.get("meaning") is True)
    print(f"고침 {len(L)}건({', '.join(f'{c} {sum(where(it) == c for it in L)}' for c in cols)}). 그대로 두면 뜻이 달라지는 것 {sum(heavy.values())}건. 이 폴더에 있는 고침만 셌다")
    for k in sorted({k for k, _ in n}, key=lambda k: -sum(n[k, c] for c in cols)):
        print(f"- {k} {sum(n[k, c] for c in cols)}건({', '.join(f'{c} {n[k, c]}' for c in cols if n[k, c])})" + (f", 뜻이 달라지는 것 {heavy[k]}건" if heavy[k] else ""))
    words = lambda s: {w for w in re.findall(r"(?<![A-Za-zß-ÿ])[a-zß-ÿ]{4,}(?![A-Za-zß-ÿ])", s) if not re.fullmatch("[ivxlc]+", w)} - STOP      # 이름과 쪽 번호는 뺀다
    F, P = [x for x in (words(str(it.get("source") or it.get("why") or "")) for it in L) if x], [{w[:6] for w in words(t)} for _, t in passages()]
    W, form = Counter(k for x in F for k in {w[:6] for w in x}), {}            # 앞 여섯 글자가 같으면 한 낱말로 본다(suggest, suggested)
    for w in (w for x in F for w in x):
        form.setdefault(w[:6], Counter())[w] += 1
    often = [(c, form[k].most_common(1)[0][0]) for k, c in W.items() if c >= 3 and (not P or 0 < 1.5 * sum(k in p for p in P) / len(P) < c / len(F))]      # 책에 흔한 낱말과, 까닭에만 적힌 낱말은 뺀다
    if often:
        print("되풀이해 고친 원문 낱말: " + ", ".join(f"{w} {c}건" for c, w in sorted(often, key=lambda x: (-x[0], x[1]))[:10]))
    if getattr(a, "where", False):
        O, T = originals(), texts()[0]
        def fifth(it):                          # 고침이 단위의 앞에서부터 다섯으로 나눈 어디에 있는가
            t, x = next(((t, x) for t, x in ((O.get(it["unit"], ""), it.get("old")), (T.get(it["unit"], ""), it.get("new"))) if x and x in t), (None, None))
            return None if t is None else min(4, 5 * t.index(x) // len(t))
        row = lambda z: "·".join(str(z.count(i)) for i in range(5))
        for c in ("검수", "2교"):                # 원문과 처음부터 끝까지 맞댄 두 단계만 견준다
            P = [(fifth(it), it.get("meaning") is True) for it in L if where(it) == c]
            if P:
                print(f"{c}가 고친 자리(단위를 앞에서부터 다섯으로 나눔): {row([i for i, _ in P])}. 그 가운데 뜻이 달라지는 것 {row([i for i, m in P if m])}")


# ───────── 편집부터 ─────────
def cmd_apply(a):
    U, ok, bad = texts()
    for u, t in U.items():
        write(os.path.join("원고", u + ".md"), t)
    print(f"원고/에 {len(U)}단위를 썼다. 고침 {ok}곳을 적용했고, {len(bad)}곳은 자리를 찾지 못했다.")
    for x in bad:
        print(f"- {x['출처']} " + (f"{x['unit']}: 글에 {x['나온수']}번 나온다" if x["unit"] else f"{x['차례']}번째: 어느 단위인지 없어 적용하지 못했다(file을 적는다)") + f" | {str(x.get('old'))[:70]!r}")


def cmd_chapter(a):
    n, name, us = next((c for c in chapters() if c[0] == a.number), (0, "", []))
    U, L = texts()[0], []
    for u in us:
        if u not in U:
            sys.exit(f"작업/{u}.md가 없다.")
        t = TN.sub("", "\n".join(l for l in U[u].split("\n") if not NOTE.match(l)))
        t = SUPRE.sub("", MARK.sub(lambda m: f"〔{m.group(1)}〕", t))
        L.append(f"〈〈{u}〉〉\n\n" + re.sub(r"\n{3,}", "\n\n", t).strip())
    if not L:
        sys.exit("그 번호의 장이 없다. " + ", ".join(f"{c[0]}. {c[1]}" for c in chapters()))
    out = os.path.join("읽기", f"{n:02d}.md")
    write(out, "\n\n".join(L) + "\n")
    print(f"{out}: {name}, {len(L)}단위, {sum(map(len, L)):,}자. 〈〈uNN〉〉은 단위가 갈리는 자리, 〔N〕은 원서 쪽이다.")


def beside(a):
    """proof, bible, uses, check, compare, consistency, sample, duel, unsure, side, hints는 옆의 proof.py에 있다. 한 파일이 64KB를 넘으면 커넥터로 올릴 수 없어 나누어 두었다."""
    sys.dont_write_bytecode = True
    s = importlib.util.spec_from_file_location("proof", os.path.join(HERE, "proof.py"))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    m.run(globals(), a)


cmd_proof = cmd_bible = cmd_uses = cmd_check = cmd_compare = cmd_consistency = cmd_sample = cmd_duel = cmd_unsure = cmd_side = cmd_planted = cmd_hints = beside


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    q = p.add_subparsers(dest="cmd", required=True, metavar="명령")
    x = q.add_parser("start")
    x.add_argument("folder")
    x.add_argument("--update", action="store_true", help="하던 책의 도구와 지시문을 이 스킬의 것으로 맞춘다")
    x = q.add_parser("init")
    for k in ("title", "author", "source"):
        x.add_argument("--" + k, required=True)
    x.add_argument("--subtitle", default="")
    x.add_argument("--pdf", help="판형을 읽을 원서")
    x.add_argument("--folder", help="지시문에 적을 책 폴더 경로")
    for k in ("units", "apply", "proof", "bible"):
        q.add_parser(k)
    q.add_parser("kinds").add_argument("--where", action="store_true", help="고친 자리가 단위의 앞뒤 어디에 몰렸는지도 센다")
    for k in ("consistency", "unsure"):
        q.add_parser(k).add_argument("units", nargs="*")
    x = q.add_parser("uses")
    x.add_argument("words", nargs="+")
    x.add_argument("--max", type=int, default=10, help="말마다 보일 문단 수")
    x.add_argument("--out", help="적을 파일. 주지 않으면 용례/<첫 말>.md")
    for k in ("get", "ref"):
        q.add_parser(k).add_argument("files", nargs="+")
    x = q.add_parser("todo")
    x.add_argument("files", nargs="*")
    x.add_argument("--units", type=int, default=4, help="이번 회차에 옮길 단위 수")
    for k in ("terms", "flags", "before", "after"):
        q.add_parser(k).add_argument("unit")
    for k in ("repeats", "check", "hints"):
        q.add_parser(k).add_argument("unit", nargs="?")
    x = q.add_parser("fixes")
    x.add_argument("files", nargs="+")
    x.add_argument("--out")
    for k in ("glossary", "guide"):
        q.add_parser(k).add_argument("file")
    x = q.add_parser("compare")
    x.add_argument("files", nargs="+")
    x.add_argument("--terms", action="store_true", help="문단마다 용어집의 번역어를 함께 보인다")
    q.add_parser("chapter").add_argument("number", type=int)
    x = q.add_parser("duel")
    x.add_argument("unit")
    x.add_argument("--score", action="store_true", help="심판의 답을 센다")
    x = q.add_parser("sample")
    x.add_argument("--chars", type=int, default=50000, help="골라 준 쪽까지 합친 원문 글자 수")
    x.add_argument("--seed", type=int, default=1, help="다시 뽑을 때는 다른 수를 준다")
    x.add_argument("--add", nargs="*", metavar="u05:87", help="무작위 말고 꼭 넣을 자리(단위:쪽)")
    x.add_argument("--skip", nargs="*", metavar="u05:87", help="앞에서 이미 뽑아 피할 자리. 표본.md가 남아 있으면 주지 않아도 된다")
    x.add_argument("--out", default="표본.md")
    x.add_argument("--plant", type=int, default=0, help="이 책에서 고친 잘못을 표본에만 되돌려 심을 수")
    x = q.add_parser("side")
    x.add_argument("unit")
    x.add_argument("--chars", type=int, default=4000, help="한 조각의 원문 글자 수")
    x = q.add_parser("planted")
    x.add_argument("files", nargs="+")
    x.add_argument("--seed", type=int, default=1)
    a = p.parse_args()
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)       # head로 잘라 보아도 오류를 내지 않는다
    out, keep = io.StringIO(), sys.stdout
    try:
        sys.stdout = out
        globals()["cmd_" + a.cmd](a)
    finally:
        sys.stdout = keep
        show(out.getvalue(), "_".join([a.cmd] + [os.path.splitext(os.path.basename(x))[0] for x in sys.argv[2:] if not x.startswith("-")][:2]))


SCREEN = 28000                              # 명령의 출력은 30,000바이트에서 잘린다. 잘리면 뒤쪽을 보지 못한 채 넘어가기 쉽다


def show(s, name):
    if len(s.encode("utf-8")) <= SCREEN:
        return print(s, end="", flush=True)
    p = os.path.join("출력", nfc(name) + ".txt")
    write(p, s)
    L = s.rstrip("\n").split("\n")
    print(f"출력이 길어({len(s.encode('utf-8')):,}바이트, {len(L)}줄) {p}에 적었다. 이 파일을 처음부터 끝까지 나누어 읽는다. 마지막 줄: {L[-1][:300]}", flush=True)


if __name__ == "__main__":
    main()
