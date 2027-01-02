#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""settle.py: 책을 마친 뒤의 결산. 배운 것을 스킬에 거두어 다음 책이 쓰게 한다. 책 폴더에서 돌린다. 차례는 절차_결산.md에 있다.

  gather [목록.json]     고침, 늘린 규칙, 번역어, 실적을 모아 결산/자료.md, 고침.json, 용어.tsv, 실적.tsv를 만든다
  weigh                  결산/갈래.json의 갈래마다 근거를 세어, 스킬에 올릴 자격이 있는지 알린다
  quiz                   결산/지침.md로 바뀌는 규칙의 시험지를 네 벌 만든다(시험/가–라). 어느 벌이 옛 지침인지는 적지 않는다
  sheet                  네 답안을 섞어 채점지를 만든다
  grade                  채점을 세어 갈래마다 올릴지, 대기로 둘지 알린다
  save                   끊겨도 남도록 결산/의 것을 작업/부분/결산_*로 베낀다. gather가 되살린다
  pack                   받아들인 것을 스킬에 합쳐 다음 판을 만들고, 시험을 돌려 .skill 파일로 묶는다
새 책을 준비할 때(스킬 폴더의 이 파일로)
  borrow <분야>          공용 용어집에서 이 책의 원문에 나오는 말만 후보.tsv로 꺼낸다

스킬 폴더는 --skill로 준다. 스킬 폴더의 이 파일로 돌리면 주지 않아도 된다.
"""
import argparse
import calendar
import importlib.util
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import zipfile
from collections import Counter

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("tool", os.path.join(HERE, "tool.py"))
T = importlib.util.module_from_spec(_s)
_s.loader.exec_module(T)

OUT, QUIZ = "결산", "시험"
KEEP = ("갈래.json", "지침.md", "옛지침.md", "용어.tsv", "실적.tsv", "시험결과.json")       # 끊긴 뒤에 다시 만들 수 없는 것
CAP = 17000          # 스킬의 번역지침 본보기가 넘지 못할 크기(바이트). 책마다 ‘이 책’과 늘린 규칙이 7–12KB 더 붙고, 28KB를 넘으면 규칙 하나하나가 묻힌다
MORE = 2             # 한 번의 결산에서 새 번호를 달아 늘릴 수 있는 규칙의 수. 나머지는 있는 규칙과 합친다
PER, TARGETS, GUARDS = 6, 18, 6          # 갈래마다 낼 문제, 바뀌는 규칙의 문제, 다른 규칙이 무뎌지지 않았는지 볼 문제
CASES = 60           # 스킬에 남기는 시험 문제의 수
RULES = ["번호", "갈래", "보기", "책", "상태", "어디", "시험", "때"]
TERMS = ["분야", "원어", "번역어", "종류", "뜻", "상태", "책"]
RECORD = ["책", "원서", "분야", "말", "판", "마친 날", "원문 글자", "단위", "회차", "일한 시간", "고침", "뜻이 달라지는 고침", "단계별", "유형별", "출간 판정", "메모"]
SIDES = "가나다라"


# ───────── 읽고 쓰기 ─────────
def path(f):
    return os.path.join(OUT, f)


def load(f, default=None):
    p = path(f)
    if not os.path.exists(p):
        if default is None:
            sys.exit(f"{p}가 없다. 절차_결산.md의 차례를 본다.")
        return default
    return json.loads(T.read(p) or "[]")


def dump(p, x):
    T.write(p, json.dumps(x, ensure_ascii=False, indent=1) + "\n")


def rows(p, cols):
    """탭으로 나눈 표. 없으면 빈 표다."""
    return [{c: (r.get(c) or "").strip() for c in cols} for r in T.table(p)] if os.path.exists(p) and T.read(p).strip() else []


def put(p, cols, R):
    cell = lambda x: re.sub(r"\s+", " ", str(x if x is not None else "")).strip()
    T.write(p, "\t".join(cols) + "\n" + "".join("\t".join(cell(r.get(c)) for c in cols) + "\n" for r in R))


def skill(a):
    """스킬 폴더. 책 폴더에 든 이 파일로 돌리면 --skill이 있어야 한다."""
    s = a.skill or os.path.dirname(HERE)
    if not os.path.exists(os.path.join(s, "SKILL.md")) or not os.path.exists(os.path.join(s, "assets", "guidelines.md")):
        sys.exit("스킬 폴더를 --skill로 준다. Skill 도구로 book-translation-pipeline을 부르면 첫 줄에 폴더가 나온다. 스킬이 목록에 없으면 절차_결산.md의 ‘스킬이 없을 때’대로 한다.")
    return os.path.abspath(s)


def know(s, f):
    return os.path.join(s, "knowledge", f)


def title():
    return T.book()["제목"]


def place():
    """단위 → 장 번호"""
    return {u: n for n, _, us in T.chapters() for u in us}


def where(it):
    k = T.stage(it["출처"])[0]
    return "검수" if k == 0 else (T.STAGES + ("그 밖",))[k]


# ───────── 모으기 ─────────
PAGES = re.compile(r"\d+[\d–·,\-\s]*쪽(?:은|는|에서는|에서|에|의|부터|까지|만)?\s*[.,:]?\s*")


def work(files):
    """회차의 수와 일한 시간. 시작과 끝이 다 있는 회차만 더한다."""
    at = {}
    for f in files:
        for e in json.loads(T.read(f)).get("entries", []):
            m, t = re.search(r"R(\d+)_(시작|끝)\.json$", T.nfc(e.get("path_display") or e.get("path") or e.get("name") or "")), (e.get("modified_time") or "")[:19]
            if m and t:
                at[m.group(1), m.group(2)] = calendar.timegm(time.strptime(t, "%Y-%m-%dT%H:%M:%S"))
    N = {} if files else T.names(os.path.join(T.WORK, "진행"))
    for f, p in N.items():
        m = re.fullmatch(r"R(\d+)_(시작|끝)\.json", f)
        t = m and re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d)", json.loads(T.read(p)).get("때", ""))
        if t:
            at[m.group(1), m.group(2)] = calendar.timegm(time.strptime(t.group(1), "%Y-%m-%d %H:%M"))
    R = {n for n, _ in at}
    both = [at[n, "끝"] - at[n, "시작"] for n in R if (n, "시작") in at and (n, "끝") in at]
    return len(R), sum(x for x in both if x > 0) / 3600


def cmd_gather(a):
    for f, p in newest_saved().items():
        if not os.path.exists(path(f)):
            os.makedirs(OUT, exist_ok=True)
            shutil.copyfile(p, path(f))
            print(f"되살렸다: {path(f)}")
    b, ch = T.book(), place()
    F = [dict(번호=i, 단위=it["unit"], 장=ch.get(it["unit"], 0), 단계=where(it), kind=it.get("kind") or "", meaning=it.get("meaning") is True,
              **{k: str(it.get(k) or "") for k in ("source", "old", "new", "why")}) for i, it in enumerate(T.all_fixes(), 1)]
    if not F:
        sys.exit("작업/검토/에 고침이 없다. 고침 파일을 모두 받았는지 본다.")
    dump(path("고침.json"), F)
    deep, wash = [f for f in F if f["단계"] not in T.NOKIND], [f for f in F if f["단계"] in T.NOKIND]
    per = lambda L, k: ", ".join(f"{x} {n}({sum(f['meaning'] for f in L if f[k] == x)})" for x, n in Counter(f[k] or "적지 않음" for f in L).most_common())
    cut = lambda s, n: s if len(s) <= n else s[:n] + "…"
    L = [f"# 『{b['제목']}』 결산 자료", "", f"고침 {len(F)}건, 그대로 두면 뜻이 달라지는 것 {sum(f['meaning'] for f in F)}건. 괄호 안은 뜻이 달라지는 것의 수다.",
         f"- 단계별: {per(F, '단계')}",
         f"- 유형별: {per(deep, 'kind')}", "", "## 이 책에서 번역지침에 더한 것", ""]
    law = [l for l in T.read("번역지침.md").split("\n") if "넣었다" in l] if os.path.exists("번역지침.md") else []
    L += law or ["없음"]
    L += ["", "## 뜻이 달라지는 고침", ""]
    L += [f"[{f['번호']}] {f['단위']}({f['장']}번 장) {f['단계']} {f['kind']}\n  원문: {cut(f['source'], 400)}\n  틀림: {cut(f['old'], 300)}\n  바름: {cut(f['new'], 300)}\n  까닭: {cut(f['why'], 300)}" for f in deep if f["meaning"]] or ["없음"]
    L += ["", "## 그 밖의 고침", ""]
    L += [f"[{f['번호']}] {f['단위']}({f['장']}번 장) {f['단계']} {f['kind']} | {cut(f['source'], 90)} | {cut(f['why'], 170)}" for f in deep if not f["meaning"]] or ["없음"]
    if wash:
        L += ["", "## 교열과 교정", ""] + [f"[{f['번호']}] {f['단위']} {f['단계']} | {cut(f['why'], 110)}" for f in wash]
    T.write(path("자료.md"), "\n".join(L) + "\n")
    G = [r for r in T.glossary()[1] if (r.get("종류") or "용어") != "문장" and (r.get("상태") or "") != "미확인" and r.get("번역어")]
    if not os.path.exists(path("용어.tsv")):
        put(path("용어.tsv"), TERMS, [dict(분야="", 원어=r["원어"], 번역어=r["번역어"], 종류=r.get("종류") or "용어", 뜻=re.sub(r"\s*\(\s*\)", "", PAGES.sub("", r.get("뜻") or "")).strip(), 상태=r.get("상태") or "", 책=b["제목"]) for r in G])
    n, h = work(a.files)
    if not os.path.exists(path("실적.tsv")):
        C = json.loads(T.read("견적/세기.json")) if os.path.exists("견적/세기.json") else {}
        put(path("실적.tsv"), RECORD, [{"책": b["제목"], "원서": b.get("원서"), "말": C.get("lang"), "판": T.EDITION, "마친 날": time.strftime("%Y-%m-%d"),
            "원문 글자": sum(len(T.source(u)["text"]) for u in T.source_units()), "단위": b["단위 수"], "회차": n or "", "일한 시간": f"{h:.1f}" if h else "", "고침": len(F),
            "뜻이 달라지는 고침": sum(f["meaning"] for f in F), "단계별": per(F, "단계"), "유형별": per(deep, "kind")}])
    size = os.path.getsize(path("자료.md"))
    print(f"결산/자료.md({size:,}바이트): 고침 {len(F)}건, 뜻이 달라지는 것 {sum(f['meaning'] for f in F)}건, 지침에 더한 줄 {len(law)}. 결산/용어.tsv: 말 {len(G)}. 결산/실적.tsv: 회차 {n}, {h:.1f}시간")


def newest_saved():
    """작업/부분/에 베껴 둔 것 가운데 번호가 가장 큰 것: {갈래.json: 경로}"""
    out = {}
    for f, p in T.names(os.path.join(T.WORK, "부분")).items():
        m = re.fullmatch(r"결산_(.+)_(\d+)(\.\w+)", f)
        if m and m.group(1) + m.group(3) in KEEP:
            k, n = m.group(1) + m.group(3), int(m.group(2))
            if n > out.get(k, (0, ""))[0]:
                out[k] = (n, p)
    return {k: p for k, (n, p) in out.items()}


def cmd_save(a):
    """커넥터는 덮어쓰지 못하므로, 달라졌을 때만 다음 번호로 베낀다."""
    old, new = newest_saved(), []
    for f in KEEP:
        if os.path.exists(path(f)) and not (f in old and T.read(old[f]) == T.read(path(f))):
            n = int(re.search(r"_(\d+)\.\w+$", old[f]).group(1)) + 1 if f in old else 1
            p = os.path.join(T.WORK, "부분", "결산_{}_{}{}".format(os.path.splitext(f)[0], n, os.path.splitext(f)[1]))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            shutil.copyfile(path(f), p)
            new.append(p)
    print("올릴 것: " + (" ".join(new) or "없음"))
    for p in new:
        if os.path.getsize(p) > T.LIMIT:
            print(f"주의: {p}가 64KB를 넘어 커넥터로 올릴 수 없다. 용어면 이 책에만 맞는 말을 더 뺀다.")


# ───────── 저울 ─────────
def ledger(s):
    return rows(know(s, "rules.tsv"), RULES)


def books(r):
    """장부의 ‘책’ 칸: {책: 뜻이 달라진 장의 수}"""
    return {m.group(1): int(m.group(2)) for x in (r.get("책") or "").split("; ") for m in [re.match(r"(.+): \d+장 \d+건, 뜻 (\d+)장 \d+건$", x)] if m}


def weigh(s):
    """갈래마다 [갈래, 근거, 장부의 줄, 자격, 까닭]"""
    F, R, me = {f["번호"]: f for f in load("고침.json")}, {r["번호"]: r for r in ledger(s)}, title()
    out, used = [], Counter(n for k in load("갈래.json") for n in k.get("근거", []))
    for k in load("갈래.json"):
        miss = [n for n in k.get("근거", []) if n not in F]
        if miss or not k.get("근거") or not k.get("갈래"):
            sys.exit(f"갈래 {k.get('갈래')!r}: " + (f"고침.json에 없는 번호 {miss}" if miss else "갈래와 근거를 적는다"))
        if k.get("번호") and k["번호"] not in R:
            sys.exit(f"갈래 {k['갈래']!r}: 장부에 {k['번호']}가 없다. 새 갈래면 번호를 비운다.")
        E, r = [F[n] for n in k["근거"]], R.get(k.get("번호"), {})
        heavy = {f["장"] for f in E if f["meaning"]}
        past = [b for b in books(r) if b != me]
        ok = bool(past) or len(heavy) >= 2
        why = f"다른 책에서도 나왔다({', '.join(past)})" if past else f"뜻을 바꾼 것이 {len(heavy)}개 장에서 나왔다"
        out.append(dict(갈래=k, 고침=E, 장부=r, 자격=ok, 까닭=why, 두권=bool(past),
                        책=f"{me}: {len({f['장'] for f in E})}장 {len(E)}건, 뜻 {len(heavy)}장 {sum(f['meaning'] for f in E)}건"))
    twice = [n for n, c in used.items() if c > 1]
    if twice:
        print(f"주의: 두 갈래에 함께 든 고침 {sorted(twice)}. 한 고침은 가장 가까운 갈래 하나에만 넣는다.")
    return out


def cmd_weigh(a):
    s = skill(a)
    W = weigh(s)
    for w in W:
        k = w["갈래"]
        print(f"{'자격 있음' if w['자격'] else '대기      '} | {k.get('번호') or '새 갈래'} {k['갈래']} | {w['책']} | {w['까닭']}" + (f" | 장부: {w['장부']['상태']} {w['장부']['어디']}" if w["장부"] else ""))
    if not os.path.exists(path("옛지침.md")):
        shutil.copyfile(os.path.join(s, "assets", "guidelines.md"), path("옛지침.md"))
    if not os.path.exists(path("지침.md")):
        shutil.copyfile(path("옛지침.md"), path("지침.md"))
    size = os.path.getsize(path("옛지침.md"))
    print(f"자격이 있는 갈래 {sum(w['자격'] for w in W)}가지. 결산/지침.md는 스킬의 지침을 베낀 것이다({size:,}바이트, 한도 {CAP:,}). 자격이 있는 것만 거기서 고친다.")


# ───────── 시험 ─────────
def body(t):
    """시험을 치를 사람에게 줄 지침. 책마다 다른 절과 형식은 뺀다."""
    m = re.search(r"^## 번역의 목표\n.*?(?=^## 고침의 유형)", t, re.M | re.S)
    return m.group(0) if m else t


def around(f):
    """고침이 든 원문 문단. 너무 길면 고친 문장 앞뒤만."""
    flat = lambda s: re.sub(r"\s+", " ", re.sub(T.UP, "", s)).strip()
    src, p = flat(f["source"]), os.path.join(T.SRC, f.get("단위", "") + ".txt")
    key = re.split(r"\s*(?:\[p\. |…|\.\.\.)", src)[0][:60]
    if len(key) < 15:
        return ""
    if not os.path.exists(p):
        return src[:1200]
    for l in T.source(f["단위"])["text"].split("\n"):
        l = re.sub(r"^\[\^\d+\]:\s*|^[>#]+\s*", "", flat(l))
        if key in l:
            m = re.match(r"[a-zß-ÿ].*?[.?!][”\")]*\s+(?=[A-ZÀ-Þ“\"])", l)          # 앞쪽에서 넘어온 문장의 꼬리는 뺀다
            l = l[m.end():] if m and key in l[m.end():] else l
            if len(l) <= 1200:
                return l
            S, i, n = re.split(r"(?<=[.?!][”\")]) |(?<=[a-z][.?!]) ", l), l.index(key), 0
            for k, x in enumerate(S):
                if i < n + len(x) + 1:
                    return " ".join(S[max(0, k - 2):k + 3])[:2500]
                n += len(x) + 1
    return src[:1200]


def changed(W):
    """지침의 글을 바꾸려는 갈래. ‘글’은 새 지침에 들어간 구절이다."""
    t = T.read(path("지침.md"))
    out = [w for w in W if w["갈래"].get("글")]
    for w in out:
        k = w["갈래"]
        if not w["자격"]:
            sys.exit(f"자격이 없는 갈래인데 ‘글’이 적혀 있다: {k['갈래']}. 지침에서 빼고 ‘글’을 비운다.")
        if k["글"] not in t:
            sys.exit(f"결산/지침.md에 그 글이 없다: {k['글'][:60]!r}")
    return out


def cmd_quiz(a):
    s, rnd = skill(a), random.Random(a.seed)
    W = weigh(s)
    C = changed(W)
    if not C:
        return print("지침을 바꾸는 갈래가 없다. 시험은 건너뛰고 pack으로 간다.")
    hot, Q, seen = {w["갈래"]["갈래"] for w in C}, [], set()

    def add(source, wrong, right, why, name, guard, key):
        if source and source not in seen:
            seen.add(source)
            Q.append(dict(원문=source, 틀림=wrong, 바름=right, 까닭=why, 갈래=name, 지킴=guard, 근거=key))

    for _ in range(PER):                     # 갈래마다 한 문제씩 돌아가며 뽑는다. 뜻이 달라진 것, 아직 뽑지 않은 장의 것부터
        for w in C:
            took = [f["장"] for f in w["고침"] if around(f) in seen]
            E = sorted((f for f in w["고침"] if around(f) and around(f) not in seen), key=lambda f: (not f["meaning"], f["장"] in took, rnd.random()))
            if E and len(Q) < TARGETS:
                add(around(E[0]), E[0]["old"], E[0]["new"], E[0]["why"], w["갈래"]["갈래"], False, E[0]["번호"])
    old = [c for c in json.loads(T.read(know(s, "cases.json"))) if c["갈래"] not in hot] if os.path.exists(know(s, "cases.json")) else []
    rnd.shuffle(old)
    for c in old[:GUARDS]:
        add(c["원문"], c["틀림"], c["바름"], c["까닭"], c["갈래"], True, c.get("번호"))
    mine = {f["번호"] for w in C for f in w["고침"]}
    rest = [f for f in load("고침.json") if f["meaning"] and f["번호"] not in mine]
    rnd.shuffle(rest)
    for f in rest:
        if sum(q["지킴"] for q in Q) >= GUARDS:
            break
        add(around(f), f["old"], f["new"], f["why"], f["kind"], True, f["번호"])
    rnd.shuffle(Q)
    shutil.rmtree(QUIZ, ignore_errors=True)
    side = ["옛", "옛", "새", "새"]
    rnd.shuffle(side)
    for d, k in zip(SIDES, side):
        T.write(os.path.join(QUIZ, d, "지침.md"), body(T.read(path("옛지침.md" if k == "옛" else "지침.md"))))
        T.write(os.path.join(QUIZ, d, "문제.md"), "\n\n".join(f"■ {i}\n{q['원문']}" for i, q in enumerate(Q, 1)) + "\n")
    dump(path("열쇠.json"), dict(벌=dict(zip(SIDES, side)), 문제=Q))
    print(f"시험/가–라에 같은 문제 {len(Q)}개를 넣었다(바뀌는 규칙 {sum(not q['지킴'] for q in Q)}, 다른 규칙 {sum(q['지킴'] for q in Q)}). 네 사람에게 한 벌씩 맡긴다. 결산/열쇠.json은 아무에게도 보이지 않는다.")


def answers(d, n):
    p = os.path.join(QUIZ, d, "답.json")
    A = {x.get("문제"): x.get("번역") for x in json.loads(T.read(p))} if os.path.exists(p) else {}
    miss = [i for i in range(1, n + 1) if not A.get(i)]
    if miss:
        sys.exit(f"{p}에 답이 없는 문제: {', '.join(map(str, miss))}. 그 사람에게 돌려보낸다.")
    return A


def order(n):
    """문제마다 네 벌을 놓는 차례. 자리로 누구인지 알 수 없게 한다."""
    L = list(SIDES)
    random.Random(f"결산/{n}").shuffle(L)
    return L


def cmd_sheet(a):
    K = load("열쇠.json")
    A, L = {d: answers(d, len(K["문제"])) for d in SIDES}, ["# 채점지", ""]
    for i, q in enumerate(K["문제"], 1):
        L += [f"■ {i}", f"원문: {q['원문']}", f"전에 나온 잘못: {q['틀림']}", f"바로잡은 말: {q['바름'] or '(지웠다)'}", f"까닭: {q['까닭']}"] + [f"답 {n}: {A[d][i]}" for n, d in enumerate(order(i), 1)] + [""]
    T.write(os.path.join(QUIZ, "채점지.md"), "\n".join(L))
    print(f"시험/채점지.md에 {len(K['문제'])}문제를 적었다. 채점자에게 이 파일만 주고 시험/채점.json을 받는다.")


def cmd_grade(a):
    K, p = load("열쇠.json"), os.path.join(QUIZ, "채점.json")
    Q, G = K["문제"], {x.get("문제"): x for x in json.loads(T.read(p))} if os.path.exists(p) else {}
    bad = [i for i in range(1, len(Q) + 1) if i not in G or any(n not in (1, 2, 3, 4) for k in ("같은 잘못", "다른 잘못") for n in G[i].get(k, [None]))]
    if bad:
        sys.exit(f"채점이 없거나 답 번호가 1–4가 아닌 문제: {', '.join(map(str, bad))}. 채점자에게 돌려보낸다.")
    hit, n, other = Counter(), Counter(), Counter()
    for i, q in enumerate(Q, 1):
        who = [K["벌"][d] for d in order(i)]
        for x in who:
            n[q["갈래"], x] += 1
        for k in set(G[i]["같은 잘못"]):
            hit[q["갈래"], who[k - 1]] += 1
            other["지킴", who[k - 1]] += q["지킴"]
        for k in set(G[i]["다른 잘못"]):
            other["다른", who[k - 1]] += 1
    R, two = {}, {w["갈래"]["갈래"]: w["두권"] for w in weigh(skill(a))}
    for g in dict.fromkeys(q["갈래"] for q in Q if not q["지킴"]):
        x, y = hit[g, "옛"], hit[g, "새"]
        r = "올림" if x - y >= 2 or x - y == 1 and two.get(g) else "대기"
        R[g] = dict(결정=r, 옛=f"{x}/{n[g, '옛']}", 새=f"{y}/{n[g, '새']}")
        print(f"{r} | {g} | 옛 지침 {R[g]['옛']}, 새 지침 {R[g]['새']}" + ("" if r == "올림" else " | 둘 다 틀리지 않아 시험이 가리지 못했다" if x == y == 0 else " | 줄었다고 보기 어렵다"))
    hurt = {k: (other[k, "옛"], other[k, "새"]) for k in ("지킴", "다른")}
    worse = [k for k, (x, y) in hurt.items() if y - x >= 2]
    print(f"다른 규칙의 잘못: 옛 {hurt['지킴'][0]}, 새 {hurt['지킴'][1]}. 그 밖의 뜻 잘못: 옛 {hurt['다른'][0]}, 새 {hurt['다른'][1]}."
          + (" 새 지침에서 늘었다. 합치거나 줄인 규칙이 무뎌진 것이 아닌지 보고 고쳐서 다시 치른다. 그대로는 묶을 수 없다." if worse else ""))
    dump(path("시험결과.json"), dict(갈래=R, 다른_규칙=hurt["지킴"], 그_밖=hurt["다른"], 나빠짐=bool(worse), 지침=T.read(path("지침.md")), 때=time.strftime("%Y-%m-%d")))


# ───────── 묶기 ─────────
def merge_terms(old, new, me):
    """같은 분야의 같은 원어는 한 줄로 둔다. 번역어가 갈리면 둘 다 남기고, 어느 책의 것인지 뜻 칸에 적는다."""
    key = lambda r: (r["분야"], r["원어"].split(";")[0].strip().lower())
    R = {key(r): dict(r) for r in old}
    fresh = both = 0
    for r in new:
        k, o = key(r), R.get(key(r))
        if not o:
            R[k], fresh = dict(r, 책=me), fresh + 1
            continue
        ko, B = [x.strip() for x in o["번역어"].split("/")], [x for x in o["책"].split("; ") if x]
        more = [x.strip() for x in r["번역어"].split("/") if x.strip() not in ko]
        if more and me not in B:
            o["번역어"], both = "/".join(ko + more), both + 1
            o["뜻"] = (o["뜻"] + "; " if o["뜻"] else "") + f"{'/'.join(more)}는 『{me}』" + (f": {r['뜻']}" if r["뜻"] else "")
        o["뜻"], o["책"] = (o["뜻"] or r["뜻"])[:160], "; ".join(dict.fromkeys(B + [me]))
    return sorted(R.values(), key=lambda r: (r["분야"], r["종류"], r["원어"].lower())), fresh, both


def law(old, new):
    """스킬의 지침으로 삼아도 되는지 본다. 규칙이 불어나거나, 책마다 채울 자리와 절이 사라지지 않게 한다."""
    head, num = lambda t: re.findall(r"^## .+$", t, re.M), lambda t: len(re.findall(r"^\d+\. ", t, re.M))
    size = len(new.encode("utf-8"))
    bad = []
    if head(old) != head(new) or sorted(re.findall(r"\{\{", old)) != sorted(re.findall(r"\{\{", new)):
        bad.append("절의 이름이나 {{ }}로 채울 자리가 달라졌다")
    if size > CAP:
        bad.append(f"지침이 {size:,}바이트로 한도({CAP:,})를 넘는다. 비슷한 규칙을 합치거나 줄인다")
    if num(new) > num(old) + MORE:
        bad.append(f"번호 붙은 규칙이 {num(new) - num(old)}개 늘었다. 한 번에 {MORE}개까지만 늘리고 나머지는 있는 규칙과 합친다")
    if re.search(r"u\d\d (?:뒤|편집)|넣었다", new):
        bad.append("‘(u13 뒤에 넣었다)’ 같은 책의 표시가 남아 있다")
    if bad:
        sys.exit("묶을 수 없다. " + " / ".join(bad))
    return size


def cmd_pack(a):
    s, me = skill(a), title()
    W, day = weigh(s), time.strftime("%Y-%m-%d")
    old = T.read(os.path.join(s, "assets", "guidelines.md"))
    base, new = T.read(path("옛지침.md")) if os.path.exists(path("옛지침.md")) else old, T.read(path("지침.md")) if os.path.exists(path("지침.md")) else old
    if base != old:
        sys.exit("결산을 시작한 뒤에 스킬의 지침이 바뀌었다. 결산/옛지침.md를 스킬의 지금 지침으로 바꾸고, 바꾸려던 것을 결산/지침.md에 다시 얹어 시험부터 다시 한다.")
    X, C = load("시험결과.json", {}), changed(W)
    if new != old:
        if not C:
            sys.exit("지침이 달라졌는데 ‘글’을 적은 갈래가 없다. 무엇을 막으려고 바꾸었는지 갈래.json에 적고 시험한다.")
        lose = [w["갈래"]["갈래"] for w in C if X.get("갈래", {}).get(w["갈래"]["갈래"], {}).get("결정") != "올림"]
        if lose:
            sys.exit(f"시험에서 줄이지 못했거나 시험하지 않은 갈래가 지침에 남아 있다: {', '.join(lose)}. 지침에서 빼고 ‘글’을 비운다.")
        if X.get("나빠짐"):
            sys.exit("새 지침에서 다른 잘못이 늘었다. 고쳐서 시험을 다시 치른다.")
        said = lambda t: re.split(r"(?<=[.)])\s+", t)
        extra = [x for x in said(new) if x not in set(said(X["지침"])) | set(said(old))]
        if extra:
            sys.exit(f"시험한 지침에 없던 문장이 있다: {extra[0][:60]!r}. 시험을 다시 치른다.")
    size = law(old, new)
    name = "book-translation-pipeline"
    d = os.path.join(OUT, "스킬", name)
    shutil.rmtree(os.path.join(OUT, "스킬"), ignore_errors=True)
    shutil.copytree(s, d, ignore=shutil.ignore_patterns("__pycache__", ".git", ".DS_Store"))
    subprocess.run(["chmod", "-R", "u+w", d], check=False)
    os.makedirs(os.path.join(d, "knowledge"), exist_ok=True)
    T.write(os.path.join(d, "assets", "guidelines.md"), new)

    R = ledger(s)
    at = {r["번호"]: r for r in R}
    top = max([int(r["번호"][1:]) for r in R if re.fullmatch(r"E\d+", r["번호"])] or [0])
    for w in W:
        k = w["갈래"]
        r = at.get(k.get("번호"))
        if not r:
            top += 1
            r = dict.fromkeys(RULES, "")
            r.update(번호=f"E{top:02d}", 상태="대기")
            R.append(r)
        B = [x for x in r["책"].split("; ") if x and not x.startswith(me + ": ")]
        t = X.get("갈래", {}).get(k["갈래"])
        r.update(갈래=k["갈래"], 보기=k.get("보기") or r["보기"], 책="; ".join(B + [w["책"]]), 때=day)
        if t:
            r["시험"] = "; ".join([x for x in r["시험"].split("; ") if x and not x.startswith(me + " ")] + [f"{me} 옛 {t['옛']} 새 {t['새']}"])
        if k.get("글"):
            r.update(상태=k.get("방식") or "합침", 어디=k.get("어디") or r["어디"])
        elif k.get("어디") and r["상태"] == "대기" and not t:
            r.update(상태="이미 있다", 어디=k["어디"])
        w["번호"] = r["번호"]
    put(know(d, "rules.tsv"), RULES, R)

    N = rows(path("용어.tsv"), TERMS)
    lost = [r["원어"] for r in N if not r["분야"]]
    if lost:
        sys.exit(f"결산/용어.tsv에 분야가 없는 말이 {len(lost)}개 있다({', '.join(lost[:5])}). 다른 책에서도 쓸 말이면 분야를 적고, 아니면 줄을 지운다.")
    G, fresh, both = merge_terms(rows(know(s, "terms.tsv"), TERMS), N, me)
    put(know(d, "terms.tsv"), TERMS, G)

    K = load("열쇠.json", {"문제": []})
    cases = [c for c in (json.loads(T.read(know(s, "cases.json"))) if os.path.exists(know(s, "cases.json")) else []) if c["책"] != me]
    no = {w["갈래"]["갈래"]: w["번호"] for w in W}
    cases += [dict(갈래=q["갈래"], 장부=no.get(q["갈래"], ""), 책=me, 번호=f"{me} {q['근거']}", 원문=q["원문"][:1200], 틀림=q["틀림"][:400], 바름=q["바름"][:400], 까닭=q["까닭"][:300]) for q in K["문제"] if not q["지킴"]]
    while len(cases) > CASES:                 # 가장 많이 쌓인 갈래의 오래된 것부터 뺀다
        big = Counter(c["갈래"] for c in cases).most_common(1)[0][0]
        cases.remove(next(c for c in cases if c["갈래"] == big))
    dump(know(d, "cases.json"), cases)
    put(know(d, "record.tsv"), RECORD, [r for r in rows(know(s, "record.tsv"), RECORD) if r["책"] != me] + rows(path("실적.tsv"), RECORD))

    ed = lambda t: re.search(r"^판: (\S+)", t, re.M).group(1)
    now = ed(T.read(os.path.join(s, "SKILL.md")))
    nxt = f"{day}.{int(now.split('.')[1]) + 1}"          # 19판이든 19.1판이든 다음은 20판이다
    for f, x, y in (("SKILL.md", f"판: {now}", f"판: {nxt}"), (os.path.join("scripts", "tool.py"), f'EDITION = "{now}"', f'EDITION = "{nxt}"')):
        t = T.read(os.path.join(d, f))
        if x not in t:
            sys.exit(f"{f}에서 판({now})을 찾지 못했다.")
        T.write(os.path.join(d, f), t.replace(x, y, 1))
    fat = [f for f in T.COPY if os.path.getsize(os.path.join(d, f)) > T.LIMIT]
    if fat:
        sys.exit(f"64KB를 넘어 책 폴더에 올릴 수 없는 파일: {' '.join(fat)}")
    if a.untested:
        print("시험을 돌리지 않았다. 사용자에게 보내지 않는다.")
    else:
        r = subprocess.run([sys.executable, os.path.join(d, "tests", "run.py"), "--old", s], capture_output=True, text=True)
        print(r.stdout.strip().split("\n지금 판: ")[-1])
        if r.returncode:
            sys.exit("스킬의 시험에서 틀리거나 나빠진 것이 있다. 묶지 않았다.\n" + r.stdout[-3000:])
    for x, ds, _ in os.walk(d):
        for y in [y for y in ds if y == "__pycache__"]:
            shutil.rmtree(os.path.join(x, y), ignore_errors=True)
    z = path(f"{name}_{nxt}.skill")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as g:
        for x, _, fs in sorted(os.walk(d)):
            for f in sorted(fs):
                p = os.path.join(x, f)
                g.write(p, os.path.relpath(p, os.path.dirname(d)))
    gone = [l for l in old.split("\n") if l.strip() and l not in new]
    print(f"{z}: {now}판 → {nxt}판. 지침 {len(old.encode('utf-8')):,} → {size:,}바이트(한도 {CAP:,}), 고치거나 합친 줄 {len(gone)}. "
          f"장부 {len(R)}가지(이번 {len(W)}), 공용 용어집 {len(G)}개(새 말 {fresh}, 번역어가 갈린 말 {both}), 시험 문제 {len(cases)}개, 실적 한 줄.")


# ───────── 새 책에서 ─────────
def cmd_borrow(a):
    G = rows(know(skill(a), "terms.tsv"), TERMS)
    have = Counter(r["분야"] for r in G)
    if not have.get(a.field):
        return print(f"공용 용어집에 ‘{a.field}’ 분야가 없다. " + ("있는 분야: " + ", ".join(f"{k} {n}개" for k, n in have.most_common()) if have else "아직 결산한 책이 없다."))
    text = T.plain("\n".join(T.source(u)["text"] for u in T.source_units()))
    if not text.strip():
        sys.exit("원문/에 단위 파일이 없다. 원문을 만든 뒤에 한다.")
    L = []
    for r in G:
        if r["분야"] == a.field and any(T.hit(k, text) for k in T.keys(dict(원어=r["원어"]))):
            sure = r["종류"] in ("이름", "저작")            # 개념어는 저자마다 뜻이 달라 이 책의 용례로 다시 따진다
            L.append({"원어": r["원어"], "번역어": r["번역어"], "종류": r["종류"], "뜻": (r["뜻"] if sure else f"『{r['책'].split('; ')[-1]}』의 번역어. {r['뜻']}")[:80], "상태": r["상태"] if sure else "미확인"})
    put("후보.tsv", T.COLS, L)
    print(f"후보.tsv: {a.field} {have[a.field]}개 가운데 이 책의 원문에 나오는 말 {len(L)}개. 개념어 {sum(r['상태'] == '미확인' for r in L)}개는 ‘미확인’으로 두었다. 용어집을 처음 만들 때 python3 tool.py glossary 후보.tsv로 넣는다.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    q = p.add_subparsers(dest="cmd", required=True, metavar="명령")
    q.add_parser("gather").add_argument("files", nargs="*")
    q.add_parser("save")
    q.add_parser("sheet")
    for k in ("weigh", "quiz", "grade", "pack", "borrow"):
        x = q.add_parser(k)
        x.add_argument("--skill", help="스킬 폴더")
        if k == "quiz":
            x.add_argument("--seed", type=int, default=1, help="문제를 바꾸어 다시 치를 때는 다른 수를 준다")
        if k == "pack":
            x.add_argument("--untested", action="store_true", help=argparse.SUPPRESS)          # 스킬의 시험이 이 명령을 부를 때만 쓴다
        if k == "borrow":
            x.add_argument("field", metavar="분야")
    a = p.parse_args()
    globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    main()
