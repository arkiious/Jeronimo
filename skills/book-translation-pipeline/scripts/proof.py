#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""누락과 형식(check), 교정할 만한 곳(proof), 성서 인용 목록(bible), 핵심어의 용례(uses), 고침 대조(compare), 번역어의 일관성(consistency), 출간 판정의 표본(sample), 두 검수 견주기(duel), 확인하지 않은 것(unsure), 원문과 번역을 나란히 놓은 조각(side), 통독의 길잡이(hints).
이 파일을 바로 돌리지 않고 `python3 tool.py proof`처럼 부른다."""
import difflib
import itertools
import json
import os
import random
import re
import sys
from collections import Counter


def run(tool, a):
    globals().update({k: tool[k] for k in ("TN", "SUPS", "texts", "glossary", "keys", "source", "source_units", "unum", "passages", "hit", "plain", "write",
                                                "load_fixes", "loose", "pages", "blocks", "notes", "spill", "korean", "read", "chapters", "originals", "names", "UNIT", "WORK", "REV", "looked",
                                                "runs_on", "aligned", "thin", "now", "all_fixes", "nfc", "HANGUL", "NOTE", "SUPRE", "SUP2D", "ODD", "STOP", "LIMIT")})
    globals()["cmd_" + a.cmd](a)


# ───────── 누락과 형식 ─────────
def faults(u, t):
    """원문과 우리말을 맞대어 걸리는 데를 모은다: [(후보인가, 머리, 열쇠, 말)]. 후보는 번역자가 원문을 보고 그대로 둘 수 있는 것이다."""
    s, I = source(u), []
    bad = lambda x: I.append((False, "", x, x))
    P, Q = pages(s["text"]), pages(t)
    x, y = [p for p, _ in P], [p for p, _ in Q]
    if x != y:
        bad(f"쪽 표시가 원문과 다르다. 빠짐 {[p for p in x if p not in y] or '없음'}, 남음 {[p for p in y if p not in x] or '없음'}")
    T, ratio, prev = dict(Q), {}, ""
    for lab, seg in P:
        body = [b for b in blocks(seg) if not b.startswith(("#", ">", "@", "!", "|"))]
        on = runs_on(prev, body[0] if body else "")
        prev = body[-1] if body else prev
        if lab not in T:
            continue
        name, B, D = f"{lab}쪽" if lab else "첫머리", blocks(seg), blocks(T[lab])
        for m, what in (("# ", "제목"), ("## ", "소제목"), ("### ", "아래 단계 소제목"), (">", "인용 문단"), ("! ", "그림"), ("|", "표")):
            i, j = sum(b.startswith(m) for b in B), sum(b.startswith(m) for b in D)
            if i != j:
                bad(f"{name}: {what} 수가 다르다(원문 {i}, 번역 {j})")
        i, j = [sum(not b.startswith(("#", ">", "@", "!", "|")) for b in z) for z in (B, D)]
        if not i - on <= j <= i:                    # 쪽을 넘는 문장은 앞쪽에서 끝내므로, 넘어온 문단은 없어질 수 있다
            bad(f"{name}: 문단 수가 다르다(원문 {i}, 번역 {j})")
        f, g = set(notes(seg)), set(notes(T[lab]))
        if f != g:
            bad(f"{name}: 주가 다르다(원문 {sorted(f, key=int)}, 번역 {sorted(g, key=int)})")
        calls = {c.translate(SUP2D) for c in SUPRE.findall(TN.sub("", "\n".join(D)))}
        if calls != g:
            bad(f"{name}: 본문의 주 번호와 주가 맞지 않는다(본문 {sorted(calls, key=int)}, 주 {sorted(g, key=int)})")
        i, j = len(re.sub(r"\s", "", seg)), len(re.sub(r"\s", "", TN.sub("", T[lab])))
        if i > 300:
            ratio[lab] = j / i
    mean = sum(ratio.values()) / max(1, len(ratio))             # 문단이 몇 안 되는 단위에서는 아래의 문단 비교가 서지 않으므로 쪽으로도 견준다
    I += [(True, "다른 쪽보다 눈에 띄게 짧은 쪽(누락 의심): ", p, f"{p}쪽" if p else "첫머리") for p, r in ratio.items() if r < 0.68 * mean]
    I += [(True, "짧은 문단(빠진 문장이 없는지 원문과 맞대어 볼 곳. 없으면 둔다): ", at, f"{at} {100 * r:.0f}% ‘{' '.join(b.split()[:7])} …’") for r, at, b in sorted(thin(s["text"], t))]
    num = lambda z: Counter(re.findall(r"(?<![\d.])\d{2,4}(?!\d)", re.sub(r"\[p\. [^\]]+\]", "", z)))      # 쪽을 넘는 문장이 있어 단위 전체로 센다
    I += [(True, "번역에서 줄어든 숫자(문장이나 출처 누락 의심): ", x, x) for x in (k + (f"×{v}" if v > 1 else "") for k, v in (num(s["text"]) - num(TN.sub("", t))).items())]
    for m in re.finditer(r"\[역주:", t):
        end, nxt = t.find("]", m.end()), t.find("[역주:", m.end())
        if end < 0 or 0 <= nxt < end or "*" in t[m.end():end]:
            bad(f"역주 꼴이 깨졌다(안에 ]와 *를 쓰지 않는다): {t[m.start():m.start() + 60]!r}")
    for l in t.split("\n"):
        if NOTE.match(l) or l.startswith(("#", "@")):
            continue
        for run in re.findall(r"(?:[^\W\d_]+['’-]?[ ,;:]+){7,}[^\W\d_]+", re.sub(r"\[[^\]]*\]|\([^)]*\)|“[^”]*”|\*[^*]*\*", " ", l)):
            w = [x for x in re.findall(r"[^\W\d_]+", run.lower()) if not HANGUL.search(x)]
            if len(w) >= 8 and sum(x in STOP for x in w) >= 3:
                bad(f"옮기지 않은 문장이 남은 듯하다: {run[:80]!r}")
        if l.count("*") % 2 and l.strip(" *"):
            bad(f"* 짝이 맞지 않는다: {l[:60]!r}")
    m = ODD.search(t)
    if m:
        bad(f"엉뚱한 글자: {t[max(0, m.start() - 20):m.end() + 20]!r}")
    src, nt = plain(s["text"]), " ".join(TN.findall(t))
    for r in glossary()[1]:
        if (r.get("종류") or "용어") == "용어" and r.get("역주 근거") and not r.get("역주 달림"):
            ko = korean(r)
            if any(hit(k, src) for k in keys(r)) and any(k in plain(t) for k in ko) and not any(k in nt for k in ko):
                I.append((True, "근거 역주가 없다: ", keys(r)[0], f"{keys(r)[0]} → {r['번역어']}"))
    return I


def lines(I):
    """같은 머리의 것은 한 줄에 묶는다."""
    G = {}
    for _, top, key, x in I:
        G.setdefault(top or key, []).append(x)
    return [x if x == L[0] else x + " / ".join(L[:25]) + (f" … 모두 {len(L)}곳" if len(L) > 25 else "") for x, L in G.items()]


KEPT = 0.5          # 문장의 글자 짝이 이만큼도 남지 않았으면 사라진 문장으로 본다. 898문장을 하나씩 빼 보면 99%가 이 아래였다
size = lambda s: len(HANGUL.findall(TN.sub("", s)))


def vanished(old, new):
    """고치기 전에는 있었는데 고친 글에는 없는 문장. 고쳐 쓴 문장은 새 글이 그만큼 생겼을 것이므로 뺀다. 절만 빠졌으면 문단의 길이로 알아챈다."""
    cut = lambda s: [x.strip() for x in re.findall(r"[^.?!]+(?:[.?!]+[”’\")\]" + SUPS + r"]*|$)", TN.sub("", s)) if size(x) >= 4]

    def pairs(s):
        s = "".join(HANGUL.findall(TN.sub("", s)))
        return {s[i:i + 2] for i in range(len(s) - 1)}
    left = lambda x, z: len(pairs(x) & pairs(z)) >= KEPT * len(pairs(x))          # x가 z에 남아 있는가
    gone = [x for x in cut(old) if not left(x, new)]
    came = [y for y in cut(new) if not left(y, old) and not any(left(x, y) for x in cut(old))]          # 있던 문장을 늘린 것은 새 글로 치지 않는다
    a, b, lost = size(old), size(new), sum(map(size, gone))
    if gone and lost - sum(map(size, came)) >= lost / 2:
        return ["‘" + x[:50] + ("…" if len(x) > 50 else "") + "’" for x in gone]
    return [f"문단이 {100 * b / a:.0f}%로 줄었다 ‘{old[:30].strip()}…’"] if a - b >= 15 and b < 0.85 * a else []


def cmd_check(a):
    if a.unit:
        t, I = now(a.unit), []
        if max([len(read(p).encode("utf-8")) for f, p in names(WORK).items() if re.fullmatch(a.unit + r"(_\d)?\.md", f)]) > LIMIT:
            I.append("원고가 64KB를 넘는다. 파일 참조로 올리려면 문단 경계에서 uNN_1.md, uNN_2.md로 나눈다")
        return print("\n".join("- " + x for x in I + lines(faults(a.unit, t))) or "걸리는 데가 없다.")
    # 책 전체. 번역한 뒤에 쌓인 고침이 문장이나 주를 지웠는지 본다. 번역자가 이미 보고 둔 후보는 수만 센다
    U, D, S = texts()[0], originals(), source_units()
    n = seen = 0
    for u in (u for u in S if u in U):
        was, is_ = {(k, x) for _, k, x, _ in faults(u, D[u])}, faults(u, U[u])
        old = [i for i in is_ if i[0] and i[1:3] in was]
        L = lines([i for i in is_ if i not in old])
        L += [f"고침에서 사라진 글: {at} {x}" for at, p, q in (aligned(D[u], U[u]) if D[u] != U[u] else []) if p != q for x in vanished(p, q)]
        seen += len(old)
        n += len(L)
        if L:
            print(f"■ {u}\n" + "\n".join("- " + x for x in L))
    miss = [f"{u}({'원고' if u in S else '원문'})" for u in sorted(set(S) ^ set(U), key=unum)]
    if miss:
        print("맞대지 못한 단위(없는 파일): " + " ".join(miss) + ". 받은 뒤에 다시 돌린다")
    print(f"{len(set(S) & set(U))}단위를 원문과 맞대었다. " + (f"걸린 데 {n}곳. 일부러 뺀 것인지 원문에서 본다." if n else "" if miss else "걸리는 데가 없다.")
          + (f" 번역할 때 이미 짚은 후보 {seen}곳은 세기만 했다(check uNN으로 본다)." if seen else ""))
    if miss:
        sys.exit(1)


JOSA = {"은": 1, "는": 0, "이": 1, "가": 0, "을": 1, "를": 0, "과": 1, "와": 0, "으로": 2, "로": 3}
TYPO = [("안 되 → 안 돼", r"안 되(?=[\s.,]|요)"), ("몇일", r"몇일"), ("웬지", r"웬지"), ("오랫만", r"오랫만"), ("금새", r"금새"), ("희안", r"희안"), ("-ㄹ려고", r"[할갈올볼](?:려고|러고)"),
        ("되요", r"되요"), ("어떻해", r"어떻해"), ("역활", r"역활"), ("들어나다", r"들어나(?:다|는|고|지|며)"), ("로써/로서", r"(?:사람|주체|학자|필자|저자|작가)(?:으)?로써"),
        ("같은 낱말 겹침", r"(?<![가-힣])([가-힣]{2,}) \1(?![가-힣])"), ("조사 겹침", r"[가-힣](?:(?<![마가노고])을을|를를|은은|는는|이이라)(?![가-힣])"), ("마침표 뒤 붙음", r"[가-힣]다\.(?=[가-힣])"),
        ("부호 앞 빈칸", r"[가-힣] [,.?!](?=\s|$)"), ("빈칸 둘", r"[^\s]  +[^\s]"), ("곧은 따옴표", r"[\"']"), ("부호 겹침", r"\.\.(?!\.)|,,|。"), ("빈 괄호", r"\(\s*\)|\[\s*\]"),
        ("의존명사 붙음", r"(?<![가-힣])(?!한때)[가-힣]*(?:할|될|을|날|올|는|은|던|한|된)(?:것(?:은|이|을|도|과|으로|에|만|의|이다)?|수(?= 있| 없|밖)|뿐|때(?:는|도|마다|에|의)?)(?![가-힣])")]


def cmd_proof(a):
    U, G, rows = texts()[0], {}, glossary()[1]
    add = lambda k, u, s: G.setdefault(k, []).append(f"{u} …{s}…")
    near = lambda t, m, w=22: re.sub(r"\s+", " ", t[max(0, m.start() - w):m.end() + w])
    std = {k: r["번역어"] for r in rows if r.get("종류") == "이름" for k in keys(r)}
    works = [r for r in rows if r.get("종류") == "저작"]
    who, title, tok, pair = {}, {}, Counter(), Counter()
    for u, t in U.items():
        body = "\n".join(l for l in t.split("\n") if not l.startswith(("#", "@")))
        flat = TN.sub("", body)
        n = [int(x) for x in re.findall(r"^\[\^(\d+)\]:", t, re.M)]
        jump = [f"{x}→{y}" for x, y in zip(n, n[1:]) if y not in (x + 1, 1)]
        if jump:
            G.setdefault("주 번호가 이어지지 않음", []).append(f"{u}: {' '.join(jump)}")
        for m in re.finditer(r"([가-힣])((?:\*|\((?:[^()]|\([^()]*\))*\)|\[[^\]\n]{0,60}\]|[’”』」〉])+)(으로|로|은|는|이|가|을|를|과|와)(?=[\s.,;:)])", flat):
            f, want = (ord(m.group(1)) - 0xAC00) % 28, JOSA[m.group(3)]
            if not re.search(r"\[[^\]]*[가-힣]", m.group(2)) and ((want == 1 and not f) or (want == 0 and f) or (want == 2 and f in (0, 8)) or (want == 3 and f not in (0, 8))):
                add("조사가 받침과 어긋남", u, near(flat, m, 16))
        for k, p in TYPO:
            for m in re.finditer(p, body):
                if k != "곧은 따옴표" or not re.search(r"[A-Za-z]['\"]|['\"][A-Za-z]", body[max(0, m.start() - 1):m.end() + 1]):
                    add(k, u, near(body, m))
        for b in body.split("\n\n"):
            q = re.sub(r"(?<=[^\W\d_])’(?=[a-zA-Z])|’(?=\d\d)|(?<![^\s(])(?:\d{1,2}|[a-z])\)", "", b)      # 줄임표와 ‘1)’은 짝을 세지 않는다
            for x, y in (("“", "”"), ("‘", "’"), ("(", ")"), ("〈", "〉"), ("『", "』"), ("「", "」"), ("[", "]")):
                if q.count(x) != q.count(y) and not b.startswith(">"):
                    add(f"{x}{y} 짝이 안 맞음", u, b[:60].replace("\n", " "))
        for m in TN.finditer(t):
            if not re.search(r"[.?!]$", m.group(1).strip()):
                add("역주 끝에 마침표가 없음", u, m.group(1)[-40:])
        for m in re.finditer(r"([가-힣][가-힣.·\- ]{0,24}[가-힣])\(([A-Z][^\W\d_][^\d()\n]{2,40}?)(?:,? \d{4}[a-z]?)?\)", flat):
            ko, la = m.group(1), m.group(2).strip()
            if ko.endswith("다") or re.search(r"[은는을를]$", ko):       # 문장 끝에 단 출처 표시
                continue
            if la in std:
                want = re.sub(r"\(.*?\)", "", std[la]).split("/")[0].strip()
                if not ko.replace(" ", "").endswith(want.split()[-1]):
                    add("이름이 용어집과 다름", u, f"{ko[-14:]}({la}), 용어집은 {std[la]}")
            elif re.fullmatch(r"(?:[A-Z][^\W\d_]*['’.\-]?[^\W\d_]* ?){2,4}", la):
                who.setdefault(la, {}).setdefault(ko.split()[-1], u)
        for m in re.finditer(r"[『「]([^』」\n]{2,60})[』」](?:\(\*?([^()*\n]{4,120}))?", flat):
            title.setdefault(m.group(1), u)
            for r in works:
                ko = re.sub(r"[『』「」]", "", r["번역어"]).split(":")[0].strip()
                if m.group(2) and any(k.lower() in m.group(2).lower() for k in keys(r) if len(k) > 5) and ko not in m.group(1) and m.group(1) not in ko:
                    add("제목이 용어집과 다름", u, f"{m.group(1)}({m.group(2)[:40]}), 용어집은 {r['번역어']}")
        W = re.findall(r"[가-힣]+", re.sub(r"\((?:[^()]|\([^()]*\))*\)|[〈〉‘’“”『』「」*" + SUPS + "]", "", flat))
        tok.update(W)
        pair.update(zip(W, W[1:]))
    for la, f in who.items():
        if len(f) > 1:
            G.setdefault("한 이름에 두 표기", []).append(f"{la}: " + ", ".join(f"{k}({v})" for k, v in f.items()))
    L = sorted(title)
    for i, x in enumerate(L):
        for y in L[i + 1:]:
            if abs(len(x) - len(y)) < 6 and x not in y and y not in x and difflib.SequenceMatcher(None, x, y).ratio() > 0.8:
                G.setdefault("닮았는데 다른 제목", []).append(f"{x}({title[x]}) / {y}({title[y]})")
    stem = Counter()                    # 붙여 쓴 꼴과 띄어 쓴 꼴이 함께 나오는 말. 명사끼리만 보려고 앞말이 조사나 어미로 끝나면 뺀다
    for w, n in tok.items():
        stem.update({w[:k]: n for k in range(4, min(len(w), 9) + 1)})
    seen = set()
    for (x, y), n in pair.most_common():
        k = x + y[:2]
        if 2 <= len(x) <= 5 and len(y) > 1 and not re.search(r"[은는이가을를의에도만로며고서면지게한된할]$", x) and stem[k] and k not in seen:
            seen.add(k)
            G.setdefault("띄어쓰기가 두 가지", []).append(f"{x} {y[:4]}… {n}번 / 붙여 쓴 꼴 {k}… {stem[k]}번")
    for k, v in G.items():
        print(f"\n■ {k}: {len(v)}\n" + "\n".join("  " + x for x in v[:60]) + (f"\n  … {len(v) - 60}개 더" if len(v) > 60 else ""))
    print("\n후보일 뿐이다. 맞는 것은 둔다." if G else "걸리는 데가 없다.")


BIBLE = {"창세기": "Genesis Gen", "출애굽기": "Exodus Exod Ex", "레위기": "Leviticus Lev", "민수기": "Numbers Num", "신명기": "Deuteronomy Deut", "여호수아기": "Joshua Josh", "사사기": "Judges Judg",
         "룻기": "Ruth", "사무엘기": "Samuel Sam", "열왕기": "Kings Kgs", "역대지": "Chronicles Chron Chr", "에스라기": "Ezra", "느헤미야기": "Nehemiah Neh", "에스더기": "Esther Esth", "욥기": "Job",
         "시편": "Psalms Psalm Pss Ps", "잠언": "Proverbs Prov", "전도서": "Ecclesiastes Eccles Eccl", "아가": "Canticles Cant", "이사야서": "Isaiah Isaias Isa", "예레미야서": "Jeremiah Jeremias Jer",
         "예레미야 애가": "Lamentations Lam", "에스겔서": "Ezekiel Ezechiel Ezek", "다니엘서": "Daniel Dan", "호세아서": "Hosea Osee Hos", "요엘서": "Joel", "아모스서": "Amos", "요나서": "Jonah", "미가서": "Micah Mic",
         "하박국서": "Habakkuk Hab", "스가랴서": "Zechariah Zech", "말라기서": "Malachi Malachias Mal", "지혜서": "Wisdom Wis", "집회서": "Ecclesiasticus Ecclus Sirach Sir",
         "마태복음서": "Matthew Matt", "마가복음서": "Mark", "누가복음서": "Luke", "요한복음서": "John", "사도행전": "Acts", "로마서": "Romans Rom", "고린도서": "Corinthians Cor", "갈라디아서": "Galatians Gal",
         "에베소서": "Ephesians Eph", "빌립보서": "Philippians Phil", "골로새서": "Colossians Col", "데살로니가서": "Thessalonians Thess", "디모데서": "Timothy Tim", "디도서": "Titus Tit", "빌레몬서": "Philemon",
         "히브리서": "Hebrews Hebr Heb", "야고보서": "James Jas", "베드로서": "Peter Pet", "유다서": "Jude", "요한계시록": "Revelation Apocalypse Apoc Rev"}


def cmd_bible(a):
    B = {k: ko for ko, ks in BIBLE.items() for k in ks.split()}
    pat = re.compile(r"\b([1-3]|I{1,3})?\s?(" + "|".join(sorted(B, key=len, reverse=True)) + r")\.?\s+(\d{1,3})\s*[,:.]\s*(\d{1,3}(?:\s*[-–]\s*\d{1,3})?)(?![\d)])")
    out = {}
    for u in source_units():
        for m in pat.finditer(re.sub(r"\s+", " ", source(u)["text"])):
            n, ko = m.group(1) or "", B[m.group(2)]
            if n and ko in ("고린도서", "데살로니가서", "디모데서", "베드로서"):
                ko = ko[:-1] + ("전서" if n in "1I" else "후서")
            elif n and ko in ("사무엘기", "열왕기", "역대지"):
                ko += "상" if n in "1I" else "하"
            elif n and ko == "요한복음서":
                ko = "요한" + {"1": "1", "I": "1", "2": "2", "II": "2"}.get(n, "3") + "서"
            out.setdefault((ko, int(m.group(3))), {}).setdefault(m.group(4).replace(" ", ""), set()).add(u)
    for (ko, c), v in out.items():
        print(f"{ko} {c}장: " + ", ".join(f"{x}절({' '.join(sorted(us, key=unum))})" for x, us in v.items()))
    print(f"모두 {len(out)}장. 장마다 한 번에 찾아 확인한다.")


def cmd_uses(a):
    """핵심어가 쓰인 원문 문단을 책 전체에서 모은다. 번역어는 저자가 이 책에서 그 말을 어떻게 쓰는지를 보고 정한다.
    한 말의 여러 꼴은 ;로 묶어 준다(Dogma;Dogmen). 용어집의 원어 칸과 같은 꼴이다."""
    P = [(at, plain(t)) for at, t in passages()]
    forms = {w: [k.strip() for k in w.split(";") if k.strip()] for w in a.words}
    H = {w: [i for i, (_, t) in enumerate(P) if any(hit(k, t) for k in forms[w])] for w in a.words}
    where = lambda i: f"{P[i][0][0]} {P[i][0][1] + '쪽' if P[i][0][1] else '첫머리'}" + (f" 주 {P[i][0][2]}" if P[i][0][2] else "")
    spread = lambda L, n: L if len(L) <= n else [L[round(j * (len(L) - 1) / max(1, n - 1))] for j in range(n)]       # 책 처음부터 끝까지 고르게. 뒤에서 뜻을 고치는 곳을 놓치지 않으려는 것이다

    def cut(i, ws):
        """그 말이 든 문장과 앞뒤 문장"""
        S = re.split(r"(?<=[.?!”’)])\s+(?=[“‘(A-ZÀ-Þ])", P[i][1])
        k = [j for j, x in enumerate(S) if any(hit(f, x) for w in ws for f in forms[w])]
        return " ".join(S[max(0, k[0] - 1):k[-1] + 2])[:900] if k else P[i][1][:900]
    L = ["# 용례", "", "원문에서 뽑은 것이다. 말마다 본다: 저자가 뜻을 정하는 곳, 다른 말과 가르는 곳, 바꿔 쓰는 곳, 뒤에서 뜻을 고치는 곳.", ""]
    for w, I in H.items():
        by = Counter(P[i][0][0] for i in I)
        print(f"{w}: " + (f"{len(I)}문단 | " + " ".join(f"{u} {n}" for u, n in by.items()) if I else "원문에 나오지 않는다. 적은 꼴을 본다"))
    both = [i for i in range(len(P)) if sum(i in I for I in H.values()) > 1]
    shown = spread(both, a.max * 2)
    if both:
        L += ["## 함께 나오는 문단", f"{len(both)}곳." + (f" 그 가운데 {len(shown)}곳을 고르게 뽑았다." if len(shown) < len(both) else ""), ""]
        L += [f"- {where(i)} ({', '.join(w for w in H if i in H[w])}): {cut(i, a.words)}" for i in shown] + [""]
    for w, I in H.items():
        rest = [i for i in I if i not in shown]
        pick = spread(rest, a.max)
        L += [f"## {w}", f"{len(I)}문단에 나온다." + (f" 위의 것 말고 {len(pick)}곳을 고르게 뽑았다." if len(pick) < len(rest) else ""), ""] + [f"- {where(i)}: {cut(i, [w])}" for i in pick] + [""]
    out = a.out or os.path.join("용례", re.sub(r"[^\w-]+", "_", forms[a.words[0]][0]) + ".md")        # 맨 위에 두면 회차마다 받는 파일에 낀다
    write(out, "\n".join(L))
    print(f"{out}에 적었다." + (f" 함께 나오는 문단 {len(both)}곳." if both else ""))


# ───────── 고침 대조 ─────────
def around(u, t, at):
    """at이 든 문단을 원문 문단과 짝짓는다: (쪽, 주 번호, 원문, 우리말). 우리말에는 at의 앞뒤에 \x01과 \x02를 넣는다."""
    K, E = pages(t.replace(at, "\x01" + at + "\x02", 1)), dict(pages(source(u)["text"]))
    lab, seg = next((x, y) for x, y in K if "\x01" in y)
    en, fn = E.get(lab), next((n for n, s in notes(seg).items() if "\x01" in s), None)
    if en is None:
        return lab, fn, None, "\x01" + at + "\x02"
    if fn:
        return lab, fn, notes(en).get(fn, "(원문에 그 주가 없다)"), notes(seg)[fn]
    B, D, more = blocks(seg), blocks(en), spill(source(u)["text"]).get(lab)
    x = next((j for j, b in enumerate(B) if "\x01" in b), 0)
    y = next((j for j, b in enumerate(B) if "\x02" in b), x)
    ko, src = "\n".join(B[x:y + 1]), "\n".join(D[x:y + 1] if len(B) == len(D) else D)
    if more and src.endswith([b for b in D if not b.startswith(("#", "@", "!", "|"))][-1]):
        src += f" ⟨다음 쪽으로 이어진다: {more}⟩"
    return lab, fn, src, ko


def cmd_compare(a):
    for f in a.files:
        if len(a.files) > 1:
            print(f"── {f}")
        compare(f, a.terms)


def compare(file, terms):
    """고침이 이미 적용되어 있으면 고친 말을, 아직이면 고칠 말을 【 】로 싸서 원문 문단과 나란히 보여 준다. 한 문단에 고침이 여럿이면 문단은 한 번만 보인다."""
    U, lost, G = texts()[0], [], {}
    x = json.loads(read(file) or "[]")
    asked = [dict(it, unit=(re.match(r"u\d{2,3}", it.get("file") or "") or [""])[0], old=it.get("문장"), why=it.get("까닭"), 뜻=True) for it in (x.get("앞뒤가 안 맞는 곳", []) if isinstance(x, dict) else [])]          # 교열자가 고치지 않고 넘긴 문장
    L = load_fixes(file) + asked
    for i, it in enumerate(L, 1):
        u, old, new = it["unit"], it.get("old") or "", it.get("new") or ""
        t = U.get(u, "")
        done = new and t.count(new) == 1 and (old in new or not (t.count(old) or loose(t, old)))
        at = new if done else old if old and t.count(old) == 1 else loose(t, old)
        if at is None:
            lost.append(f"{i}. {u}: {old!r} → {new!r}")
            continue
        lab, fn, src, ko = around(u, t, at)
        off, src = src is None, src or "(원문에서 그 쪽을 찾지 못했다)"
        clean = ko.replace("\x01", "").replace("\x02", "")
        p = ko.find("\x01")
        q = ko.find("\x02") - 1
        key, alone = (u, lab, fn, clean), off or p < 0 or q < p
        span = G.setdefault(key, []) if not alone else []
        if alone or any(p < s[1] and s[0] < q for g in span for s in [g[0]]):          # 자리가 겹치는 고침은 문단을 따로 보인다
            key = key + (i,)
            span = G.setdefault(key, [])
        span.append(((p, q), i, src, ko, "앞뒤가 안 맞는 곳: 고친 말은 없다. 원문에서 뜻이 맞는지 본다" if it.get("뜻") else f"고치기 전: {old}" if done else f"고칠 말: {new or '(지운다)'}", it.get("why")))
    words = [r for r in glossary()[1] if (r.get("종류") or "용어") in ("용어", "이름")] if terms else []
    for (u, lab, fn, clean, *_), g in G.items():
        head = f"{u} {lab or '첫머리'}쪽{' 주 ' + fn if fn else ''}"
        W = [f"{keys(r)[0]} → {r['번역어']}" + ("" if any(k in plain(clean) for k in forms(r)) else "(이 문단에 없다)") for r in words if any(hit(k, plain(g[0][2])) for k in keys(r))]
        tail = "\n번역어: " + " · ".join(W) + "\n" if W else "\n"
        if len(g) == 1:
            _, i, src, ko, say, why = g[0]
            print(f"■ {i}. {head}\n원문: {src}\n지금: " + ko.replace("\x01", "【").replace("\x02", "】"))
            print(say + (f"\n까닭: {why}" if why else "") + tail)
            continue
        ko = clean
        for (p, q), i, *_ in sorted(g, reverse=True):
            ko = ko[:p] + f"【{i}: {ko[p:q]}】" + ko[q:]
        print(f"■ {', '.join(str(x[1]) for x in g)}. {head} (고침 {len(g)}곳. 【 】 안의 수는 고침의 번호이고 글에는 없다)\n원문: {g[0][2]}\n지금: {ko}")
        print("\n".join(f"{i}번 {say}" + (f"\n{i}번 까닭: {why}" if why else "") for _, i, _, _, say, why in g) + tail)
    print(f"고침 {len(L)}곳 가운데 {len(L) - len(lost)}곳을 보였다." + ("\n자리를 하나로 찾지 못한 고침(지운 말이거나 뒤의 고침이 덮었다):\n" + "\n".join(lost) if lost else ""))


# ───────── 나란히 ─────────
SHORT = ("#", "@", "!", "|")


def couples(src, t):
    """원문과 번역의 문단을 하나도 빼지 않고 짝짓는다: [[쪽, 주 번호, 원문, 번역]]. 글은 원고에 있는 그대로 두고, 쪽을 넘는 문단은 잇는 자리에 ⟨16쪽⟩을 넣는다.
    문단 수가 달라 짝지을 수 없는 쪽은 통째로 하나로 둔다. aligned는 제목과 표, 그림을 빼고 글을 다듬으므로 검수자에게 보이지 않는다."""
    T, out, bare = dict(pages(t)), [], lambda b: re.sub(r"^> ?", "", b, flags=re.M)
    for lab, seg in pages(src):
        B, D = blocks(seg), blocks(T.get(lab, ""))
        last = next((x for x in reversed(out) if not x[1]), None)
        on = bool(last and B) and not B[0].startswith(SHORT) and not last[2].split("\n")[-1].startswith(SHORT) and runs_on(bare(last[2]), bare(B[0]))
        if on and len(D) == len(B) - 1:          # 넘어온 문장을 앞쪽에서 끝내, 이 쪽에는 남은 것이 없다
            D = [""] + D
        P = [list(x) for x in zip(B, D)] if len(B) == len(D) else [["\n\n".join(B), "\n\n".join(D)]]
        if on and P:
            last[2] += f"\n⟨{lab}쪽⟩ {P[0][0]}"
            last[3] += f"\n⟨{lab}쪽⟩ {P[0][1]}" if P[0][1] else ""
            P = P[1:]
        out += [[lab, "", b, d] for b, d in P if b or d]
        x, y = notes(seg), notes(T.get(lab, ""))
        out += [[lab, n, x.get(n, ""), y.get(n, "")] for n in sorted(set(x) | set(y), key=int)]
    return out + [[lab, "", "", seg.strip()] for lab, seg in T.items() if lab not in dict(pages(src)) and seg.strip()]


def cmd_side(a):
    """원문과 번역을 문단마다 나란히 놓고, 한 번에 맞댈 만한 조각으로 나누어 나란히/에 적는다."""
    C = couples(source(a.unit)["text"], now(a.unit))
    tot = sum(len(x[2]) for x in C)
    k, parts, pos = max(1, round(tot / a.chars)), [], 0
    for i, x in enumerate(C, 1):
        if not parts or len(parts) < k and pos >= tot / k * len(parts) and not x[1]:          # 주는 그 쪽의 글과 떼지 않는다
            parts.append([])
        parts[-1].append((i, *x))
        pos += len(x[2])
    for f, p in names("나란히").items():
        if re.fullmatch(a.unit + r"_\d+\.md", f):
            os.remove(p)
    for j, part in enumerate(parts, 1):
        labs = [x[1] for x in part if x[1]]
        L = [f"# {a.unit} 조각 {j}/{len(parts)}" + (f"({labs[0]}–{labs[-1]}쪽)" if labs else "") + "\n\n문단마다 원문 아래에 번역을 두었다. ⟨ ⟩는 쪽이 바뀌는 자리를 알리는 말이고 글에는 없다.\n"]
        for i, lab, n, b, d in part:
            L.append(f"■ {i}. {lab + '쪽' if lab else '첫머리'}{' 주 ' + n if n else ''}\n원문: {b or '(원문에 없다)'}\n번역: {d or '(번역이 없다)'}\n")
        write(f"나란히/{a.unit}_{j}.md", "\n".join(L))
    print(f"나란히/{a.unit}_1.md부터 {len(parts)}조각. 원문 {tot:,}자, 문단과 주 {len(C)}개를 빠짐없이 실었다." if len(parts) > 1 else f"나란히/{a.unit}_1.md 한 조각. 원문 {tot:,}자, 문단과 주 {len(C)}개를 빠짐없이 실었다.")


# ───────── 두 검수 견주기 ─────────
SIDES = ("갑", "을")


# ───────── 통독의 길잡이 ─────────
def paging():
    """원서의 쪽을 책에 나오는 차례로 늘어놓은 것과, 단위마다 그 안에서 시작하는 쪽의 자리들, 쪽 가운데서 시작하는 단위면 앞 단위의 마지막 쪽까지 넣은 자리들"""
    order, own, span = [], {}, {}
    for u in source_units():
        labs, i = [p for p, _ in pages(source(u)["text"])], len(order)
        order += [p for p in labs if p]
        own[u] = set(range(i, len(order)))
        span[u] = own[u] | ({i - 1} if i and not labs[0] else set())
    return order, own, span


def seats(text, order):
    """‘15–27, 203’처럼 적은 쪽 → (책 안의 자리들, 원서에 없는 쪽). 쪽 번호가 책에서 되풀이되면 모두 짚는다."""
    at, got, lost = {}, set(), []
    for i, p in enumerate(order):
        at.setdefault(p, []).append(i)
    for x in filter(None, (y.strip() for y in text.replace("쪽", "").split(","))):
        R, m = [(i, i) for i in at.get(x, [])], re.fullmatch(r"(.+?)\s*[–—~-]\s*(.+)", x)
        if not R and m:          # 앞 단위의 마지막 쪽 표시를 되풀이한 단위는 뒤의 것에서 시작한다
            R = [(i, j) for i in at.get(m[1], []) if order[i + 1:i + 2] != [m[1]] for j in [next((k for k in at.get(m[2], []) if k >= i), None)] if j is not None]
        lost += [] if R else [x]
        for i, j in R:
            got.update(range(i, j + 1))
    return got, lost


def guides():
    """작업/의 통독 기록 → 길잡이 [(쪽, 글)], 장을 넘어 이어지는 것 [(쪽, 줄)], 그 절에서 쪽을 적지 않은 줄, 책 전체의 것을 적었는가"""
    G, L, odd, N = [], [], [], names(WORK)
    for f in sorted(n for n in N if re.fullmatch(r"통독(_\d+)?\.md", n)):
        for b in re.split(r"^(?=###? )", read(N[f]), flags=re.M):
            h, _, body = b.partition("\n")
            m = re.fullmatch(r"### (.+?)\s*쪽?\s*", h)
            if m:
                G.append((m[1], body.strip()))
            elif h.startswith("## 장을 넘어"):
                for l in filter(None, (x.strip() for x in body.split("\n"))):
                    m = re.match(r"[-*] (.+?)\s*쪽\s*\|", l)
                    L += [(m[1], l)] if m else []
                    odd += [] if m or l.strip("-* .") == "없음" else [l]
    return G, L, odd, "통독.md" in N


def cmd_hints(a):
    """단위를 적으면 그 단위에 걸린 길잡이만 보인다(번역자). 적지 않으면 어디까지 읽었고 무엇이 빠졌는지 짚는다(통독하는 사람)."""
    order, own, span = paging()
    G, L, odd, whole = guides()
    R = [(p, seats(p, order), b) for p, b in G]
    if a.unit:
        if a.unit not in own:
            sys.exit(f"원문/{a.unit}.txt가 없다.")
        pick = lambda mine: [(p, b) for p, (s, _), b in R if p == a.unit or s & mine]          # 단위를 다시 나누었을 수 있으니 이름이 아니라 쪽으로 찾는다
        S, X = pick(own[a.unit]) or pick(span[a.unit]), [l for p, l in L if seats(p, order)[0] & span[a.unit]]
        if not S and not X:
            return print("이 단위의 길잡이가 없다." if G else "통독 기록이 없다. 통독하지 않고 시작한 책이면 그냥 옮긴다.")
        print("책을 미리 다 읽은 사람이 적은 것이다. 원문과 부딪치면 원문을 따르고 ‘흔들린 곳’에 적는다.")
        for p, b in S:
            print(f"[{p}{'' if p in own else '쪽'}]\n{b}")
        return print("[장을 넘어 이어지는 것]\n" + "\n".join(X) if X else "", end="\n" if X else "")
    cover, done, left = set().union(*(s for _, (s, _), _ in R)), set(originals()), []
    size = lambda u: f"{order[min(own[u])]}–{order[max(own[u])]}쪽".replace(f"{order[min(own[u])]}–{order[min(own[u])]}쪽", f"{order[min(own[u])]}쪽") if own[u] else "쪽이 없다. 제목을 ### " + u + "로 적는다"
    for n, name, us in chapters():
        gone = [u for u in us if u not in {p for p, _ in G} and len(own[u] - cover) * 2 >= max(1, len(own[u]))]
        now_ = [u for u in gone if u not in done]
        left += now_
        print(f"작업/통독_{n:02d}.md | {name} | 길잡이 {len(us) - len(gone)}/{len(us)}" + (" | 아직: " + " ".join(f"{u}({size(u)})" for u in now_) if now_ else "") + (f" | 이미 옮겨서 뺀 것 {len(gone) - len(now_)}" if len(gone) > len(now_) else ""))
    print(f"다음에 읽을 것: {left[0]}. 괄호 안의 쪽을 길잡이의 제목으로 쓴다(### {size(left[0])})." if left and own[left[0]] else f"다음에 읽을 것: {left[0]}." if left
          else "빠진 단위가 없다." + ("" if whole else " 작업/통독.md를 쓴다."))
    for p, (_, lost), b in R:
        if lost and p not in own:
            print(f"- 원서에 없는 쪽을 적었다: ### {p}쪽")
        if len(b) > 1200:
            print(f"- 길다({len(b):,}자). 다섯 줄 안팎으로 줄인다: ### {p}쪽")
        for l in b.split("\n"):
            if re.match(r"\s*[-*]\s*배경", l) and not re.search(r"본 곳|짐작", l):
                print(f"- 본 곳도 (짐작)도 적지 않은 배경: ### {p}쪽 {l.strip()[:80]}")
    for p, l in L:
        if seats(p, order)[1]:
            print(f"- 원서에 없는 쪽을 적었다: {l[:80]}")
    for l in odd:
        print(f"- 쪽을 적지 않아 번역자에게 보일 수 없는 줄: {l[:80]}")


def sentence(t, at):
    """at이 든 문장의 처음과 끝"""
    x, y = t.index(at), t.index(at) + len(at)
    a = max([m.end() for m in re.finditer(r"[.?!][”’)\]" + SUPS + r"]*\s+|\n", t[:x])] or [0])
    h = re.match(r"\[\^[^\]]+\]:\s*|[>#@!]+ ", t[a:])          # 주 번호와 제목 표시는 문장이 아니다
    a = min(a + h.end(), x) if h else a
    m = None if t[y - 1] in ".?!\n" else re.search(r"[.?!][”’)\]" + SUPS + r"]*(?=\s)|\n", t[y:])
    return a, y + m.end() if m else y


def places(u):
    """같은 초고에 낸 두 검수의 고침을 문장마다 모은다: [(초고의 자리, {갑: [고침], 을: [고침]})]. 겹치는 문장은 한 자리로 본다."""
    t, L, lost = originals()[u], [], []
    for who in SIDES:
        p = f"검수/{u}_{who}.json"
        if not os.path.exists(p):
            sys.exit(f"{p}가 없다.")
        for i, it in enumerate(load_fixes(p), 1):
            old = it.get("old") or ""
            at = old if old and t.count(old) == 1 else loose(t, old)
            if at is None:
                lost.append(f"{p} {i}번째: {old[:60]!r}")
                continue
            L.append((*sentence(t, at), who, dict({k: v for k, v in it.items() if k not in ("unit", "출처", "차례")}, old=at)))
    if lost:
        sys.exit("초고에서 자리를 하나로 찾지 못한 고침이 있다. old를 초고에 꼭 한 번 나오는 구절로 바로잡고 다시 돌린다:\n" + "\n".join(lost))
    G = []
    for x, y, who, it in sorted(L, key=lambda r: r[:2]):
        if not G or x >= G[-1][1]:
            G.append([x, y, {k: [] for k in SIDES}])
        G[-1][1] = max(G[-1][1], y)
        G[-1][2][who].append(it)
    return t, G


def cmd_duel(a):
    """두 검수를 누가 한 것인지 가린 채 심판에게 보일 글을 만든다. --score면 심판의 답을 세고, 고른 고침을 한 파일로 모은다."""
    u = a.unit
    t, G = places(u)
    first = [SIDES[random.Random(f"{u}/{n}").random() < .5] for n in range(1, len(G) + 1)]          # 자리마다 앞에 놓을 쪽. 순서로 누구인지 알 수 없게 한다
    order = [(f, SIDES[f == SIDES[0]]) for f in first]
    if not a.score:
        L = [f"# {u} 견주기: {len(G)}자리\n"]
        for n, ((x, y, by), who) in enumerate(zip(G, order), 1):
            lab, fn, src, ko = around(u, t[:x] + "\x03" + t[x:], "\x03" + t[x:y].rstrip("\n"))
            L.append(f"■ {n}. {lab or '첫머리'}쪽{' 주 ' + fn if fn else ''}\n원문: {src or '(원문에서 그 쪽을 찾지 못했다)'}\n초고: {re.sub(chr(3), '', ko).replace(chr(1), '【').replace(chr(2), '】')}")
            for k, w in enumerate(who, 1):
                L += [f"고침 {k}: {it['old']!r} → {it.get('new') or '(지운다)'!r}" + (f" | 까닭: {it['why']}" if it.get("why") else "") for it in by[w]] or [f"고침 {k}: 없음"]
            L.append("")
        write(f"견주기/{u}.md", "\n".join(L) + "\n")
        return print(f"견주기/{u}.md에 {len(G)}자리를 적었다. 심판에게 이 파일을 주고 견주기/{u}_답.json을 받는다.")
    p = f"견주기/{u}_답.json"
    if not os.path.exists(p):
        sys.exit(f"{p}가 없다.")
    A = {x.get("자리"): x for x in json.loads(read(p) or "[]")}
    bad = [str(n) for n in range(1, len(G) + 1) if n not in A or any(k not in (1, 2) for e in A[n].get("뜻 잘못", []) for k in e.get("바로잡은 고침", [])) or any(k not in (1, 2) for k in A[n].get("틀린 고침", []) + A[n].get("쓸 고침", []))]
    if bad:
        sys.exit(f"답이 없거나 1과 2가 아닌 수가 적힌 자리: {', '.join(bad)}. 심판에게 돌려보낸다.")
    C, use = {"둘 다": 0, "갑만": 0, "을만": 0, "둘 다 놓침": 0, "갑이 틀리게 고침": 0, "을이 틀리게 고침": 0}, []
    for n, ((x, y, by), who) in enumerate(zip(G, order), 1):
        r, good = A[n], set()
        for e in r.get("뜻 잘못", []):
            w = {who[k - 1] for k in e.get("바로잡은 고침", [])}
            good |= w
            C["둘 다" if len(w) == 2 else f"{min(w)}만" if w else "둘 다 놓침"] += 1
        for k in set(r.get("틀린 고침", [])):
            C[f"{who[k - 1]}이 틀리게 고침"] += 1
        use += [dict(it, meaning=who[k - 1] in good) for k in sorted(set(r.get("쓸 고침", []))) for it in by[who[k - 1]]] + r.get("새로 쓴 고침", [])
    seen = [it for k in SIDES if os.path.exists(f"검수/{u}_{k}.json") for it in looked(f"검수/{u}_{k}.json")]          # 찾아본 결과는 겨루는 것이 아니니 둘의 것을 합친다
    use += seen
    write(f"검수/{u}_모음.json", json.dumps(use, ensure_ascii=False, indent=1) + "\n")
    R = json.loads(read("견주기/결과.json")) if os.path.exists("견주기/결과.json") else {}
    R[u] = dict(C, 글자=len(source(u)["text"]))
    write("견주기/결과.json", json.dumps(R, ensure_ascii=False, indent=1) + "\n")
    print(f"{u}: " + ", ".join(f"{k} {v}" for k, v in C.items()) + f"\n고른 고침 {len(use) - len(seen)}곳을 검수/{u}_모음.json에 적었다. 다음: python3 tool.py fixes 검수/{u}_모음.json --out 작업/검토/{u}.json")


# ───────── 번역어의 일관성 ─────────
BEND = re.compile(r"(?:하게|하|되|시키|한|할|된|될|스러운|스럽|로운|롭)$")       # ‘-적’은 떼지 않는다. ‘구성적’을 ‘구성’으로 줄이면 다른 말까지 있는 것으로 친다


MERGED = 4          # 이만큼은 뭉쳐야 후보로 낸다


def forms(r):
    """번역어가 글에 나타날 수 있는 꼴. 이름은 두 번째부터 성만 적으므로 끝마디를, 활용하는 말은 줄기를 더한다.
    ‘정치적인 것’처럼 ‘것’으로 끝나는 말은 그 꼴이 곧 개념이라 줄이지 않는다. ‘정치’만 있어도 있다고 치면 둘이 섞인 것을 놓친다."""
    ko = korean(r)
    if r.get("종류") == "이름":
        more = [k.split()[-1] for k in ko if " " in k]
    elif (r.get("종류") or "용어") == "용어":
        more = [BEND.sub("", k) for k in ko if not k.endswith("것")]
    else:
        more = []
    return ko + [k for k in more if len(k) > 1]


def cmd_consistency(a):
    U, S, P, n = texts()[0], {}, {}, 0
    for r in glossary()[1]:
        ko = forms(r)
        if not ko or r.get("종류") == "문장":
            continue
        miss = []
        for u, t in U.items():
            if u not in S:
                S[u], P[u] = [(lab, plain(seg)) for lab, seg in pages(source(u)["text"])], plain(t)
            if any(hit(k, "\n".join(x for _, x in S[u])) for k in keys(r)) and not any(k in P[u] for k in ko):
                miss.append(u)
        if miss and (not a.units or set(miss) & set(a.units)):
            n += 1
            where = lambda u: [lab for lab, x in S[u] if lab and any(hit(k, x) for k in keys(r))]
            print(f"{keys(r)[0]} → {r['번역어']}: 원문에는 나오는데 번역어가 보이지 않는 단위 "
                  + " ".join(u + (f"({'·'.join(w[:3])}{'…' if len(w) > 3 else ''}쪽)" if (w := where(u)) else "") for u in miss))
    print(f"후보 {n}개. 그 자리의 원문을 보고, 뜻이 같은데 다르게 옮겼으면 맞춘다. 문맥이 달라 다르게 옮긴 것은 둔다.")
    # 장마다 따로 센다. 책 전체로 세면 한 장에서 뭉친 말이, 그 말을 달리 옮긴 다른 장들에 묻힌다
    B = [x for _, _, us in chapters() if not a.units or set(us) & set(a.units) for x in blends({u: U[u] for u in us if u in U}) if not a.units or {u for u, _ in x[5]} & set(a.units)]
    for ko, own, w, k, m, at in B:
        here = list(dict.fromkeys(f"{u} {p}" for u, p in at if not a.units or u in a.units))
        print(f"뭉친 번역어 ‘{ko}’: {own}에 쓰는 말인데 " + (f"{w}에도 쓰인 듯하다({w} {m}번 가운데 {k}번쯤)" if k else f"용어집에서 {w}에도 쓴다") + ". 두 말이 함께 나오는 데 " + ", ".join(here[:8]) + (f" 밖에 {len(here) - 8}곳" if len(here) > 8 else ""))
    print(f"뭉친 번역어의 후보 {len(B)}개." + (" 적힌 자리에서 저자가 두 말을 가르는지 본다. 가르는데 우리말이 하나면 나누어 옮기고, 뜻의 차이 없이 번갈아 쓴 말이면 둔다." if B else ""))


def blends(U):
    """서로 다른 원어가 우리말 하나로 뭉친 후보: [(번역어, 본디 원어, 뭉친 원어, 뭉친 수, 그 말의 수, [(단위, 자리)])].
    번역어가 제 원어보다 많이 나온 문단을 모으고, 그 남는 수를 함께 오르내리며 채우는 다른 원어를 찾는다. 두 말이 한 문단에 함께 나온 적이 없으면 헷갈릴 일이 적어 뺀다."""
    base = lambda w: w[:-3] + "y" if w.endswith("ies") and len(w) > 4 else re.sub(r"(?<=[^sui])s$", "", w)
    words = lambda t: [base(w) for w in re.findall(r"[^\W\d_]{3,}", t.lower()) if w not in STOP]
    near4 = lambda w, k: w[:n] == k[:n] if (n := min(5, len(w) - 1, len(k) - 1)) >= 4 else False
    kin = lambda w, K: w in K or any(near4(w, k) for k in K)          # culture와 cultural, argue와 argument는 한 말로 센다
    P = [(u, at, words(plain(b)), plain(re.sub(r"\([^()]*\)", "", TN.sub("", d)))) for u in U for at, b, d in aligned(source(u)["text"], U[u])]
    raw = [plain(b) for u in U for _, b, _ in aligned(source(u)["text"], U[u])]
    W, by, out = [Counter(p[2]) for p in P], {}, []
    tot = sum(W, Counter())
    rows = {}
    for r in glossary()[1]:
        if (r.get("종류") or "용어") == "용어":
            for ko in korean(r):
                rows.setdefault(ko, []).append(keys(r))
                if re.fullmatch(r"[가-힣]{2,}", ko):
                    by.setdefault(ko, []).extend(keys(r))
    for ko, R in rows.items():          # 용어집이 처음부터 한 번역어를 나누어 준 말
        for x, y in itertools.combinations(R, 2):
            at = [p[:2] for p, b in zip(P, raw) if any(hit(k, b) for k in x) and any(hit(k, b) for k in y)] if x and y and not set(x) & set(y) else []
            if at:
                out.append((ko, x[0], y[0], 0, 0, at))
    for ko, K in by.items():
        one, near = {base(k.lower()) for k in K if re.fullmatch(r"[^\W\d_]{3,}", k)}, {w for k in K for w in words(k)}
        if not one:
            continue
        mine = {w for w in tot if kin(w, one)}
        own = [sum(x[w] for w in mine if w in x) for x in W]
        over = [max(0, len(re.findall(r"(?<![가-힣])" + ko, p[3])) - n) for p, n in zip(P, own)]          # ‘탈근대적’ 속의 ‘근대적’은 세지 않는다
        need = sum(over)
        while sum(over) >= MERGED:
            best = None
            hot = [(x, e) for x, e in zip(W, over) if e]
            for w in {w for x, _ in hot for w in x}:
                got = sum(min(e, x[w]) for x, e in hot if w in x)
                if got < max(MERGED, need / 5) or 2 * got < tot[w] or kin(w, near) or best and got <= best[0]:
                    continue
                at = [i for i, e in enumerate(over) if e and W[i][w] and own[i]]
                if at and together(over, [x[w] for x in W]) >= 0.5:
                    best = got, w, at
            if not best:
                break
            got, w, at = best
            out.append((ko, "·".join(sorted(one)), w, got, tot[w], [P[i][:2] for i in at]))
            over = [max(0, e - x[w]) for e, x in zip(over, W)]          # 남은 것이 있으면 또 다른 말을 찾는다
            near.add(w)
    return sorted(out, key=lambda x: -x[3])


def together(x, y):
    """두 수가 함께 오르내리는 정도(상관계수)"""
    a, b = sum(x) / len(x), sum(y) / len(y)
    s = (sum((i - a) ** 2 for i in x) * sum((j - b) ** 2 for j in y)) ** 0.5
    return sum((i - a) * (j - b) for i, j in zip(x, y)) / s if s else 0


# ───────── 확인하지 않은 것 ─────────
RESULT = ("맞다", "틀리다", "찾지 못했다")


def doubts(t):
    """요약에서 ‘## 확인하지 않은 것’ 아래의 항목. 들여 쓴 줄은 앞 항목에 잇는다."""
    m, out = re.search(r"^##\s*확인하지 않은 것[^\n]*\n(.*?)(?=^#|\Z)", t, re.M | re.S), []
    for l in (m.group(1) if m else "").split("\n"):
        x = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", l).strip()
        if not x or re.fullmatch(r"[(]?없(?:음|다)[).]*", x):
            continue
        if out and re.match(r"\s+(?![-*•]|\d+[.)])", l):
            out[-1] += " " + x
        else:
            out.append(x)
    return out


def cmd_unsure(a):
    """번호는 요약에 적힌 차례다. 요약은 한 번 올리면 바뀌지 않으므로 번호도 바뀌지 않는다."""
    N, R = names(os.path.join(WORK, "요약")), {}
    for f, p in sorted(names(REV).items()):
        if f.endswith(".json"):
            for it in looked(p):
                if it.get("결과") not in RESULT:
                    print(f"{f}: {it['확인']}의 결과는 {', '.join(RESULT)} 가운데 하나로 적는다(지금 {it.get('결과')!r}). 세지 않았다")
                elif R.get(it["확인"], {}).get("결과") in (None, "찾지 못했다"):          # 뒤에서 찾아냈으면 그것을 따른다
                    R[it["확인"]] = it
    U = [u for u in sorted((f[:-3] for f in N if re.fullmatch(UNIT + r"\.md", f)), key=unum) if not a.units or u in a.units]
    L = [(f"{u}-{i}", x) for u in U for i, x in enumerate(doubts(read(N[u + ".md"])), 1)]
    left, lost = [x for x in L if x[0] not in R], [x for x in L if R.get(x[0], {}).get("결과") == "찾지 못했다"]
    for k, x in left:
        print(f"{k} {x}")
    if lost:
        print("찾지 못한 것(이것에 기댄 역주는 뺀다): " + " / ".join(f"{k} {x[:60]}" for k, x in lost))
    print(f"확인하지 않은 것 {len(L)}개 가운데 남은 것 {len(left)}개, 찾지 못한 것 {len(lost)}개, 확인한 것 {len(L) - len(left) - len(lost)}개.")


# ───────── 출간 판정의 표본 ─────────
def cmd_sample(a):
    """무작위로 뽑은 쪽과, 골라 준 쪽을 원문과 번역으로 나란히 적는다. 장마다 한 쪽은 넣는다."""
    U, R, pick, used = texts()[0], random.Random(a.seed), [], 0
    S = {u: dict(pages(source(u)["text"])) for u in U}
    both = [(u, p) for u in U for p in S[u] if p and p in dict(pages(U[u]))]
    for x in a.add or []:
        u, _, p = x.partition(":")
        if (u, p) not in both:
            sys.exit(f"{x}: 그런 자리가 없다. 단위:쪽(u05:87)으로 적는다.")
        pick.append((u, p))
    given, chosen, seeds = list(pick), [], sow(a, U) if a.plant else []
    home = [x for x in dict.fromkeys((it["unit"], it["쪽"]) for it in seeds) if x not in given]          # 심으려고 넣은 쪽은 표본의 크기에 치지 않는다. 치면 새로 보는 글이 그만큼 준다
    pick += home
    old = set(re.findall(r"^■ (\S+:\S+)", read(a.out), re.M)) if os.path.exists(a.out) else set()       # 앞에서 뽑은 자리는 피한다
    more = set(a.skip or [])
    pool = [x for x in both if len(S[x[0]][x[1]]) > 300 and x not in pick and ":".join(x) not in old | more]
    R.shuffle(pool)
    for _, _, us in chapters():
        x = next((x for x in pool if x[0] in us), None)
        if x and not any(y[0] in us for y in pick if y not in home):
            pick.append(x)
            chosen.append(x)
    for x in pool:
        used = sum(len(S[u][p]) for u, p in pick if (u, p) not in home)
        if used >= a.chars:
            break
        if x not in pick:
            pick.append(x)
    pick.sort(key=lambda x: (unum(x[0]), list(S[x[0]]).index(x[1])))
    def planted(seg, u, p):
        for it in seeds:
            if (it["unit"], it["쪽"]) == (u, p):
                seg = seg.replace(it["바른 글"], it["심은 글"], 1)
        return seg
    size, more, L = lambda z: f"{len(z)}쪽 {sum(len(S[u][p]) for u, p in z):,}자", {u: spill(source(u)["text"]) for u in U}, []
    for u, p in pick:
        lab = list(S[u])
        came = lab.index(p) and more[u].get(lab[lab.index(p) - 1])
        L.append(f"■ {u}:{p}\n\n[원문]\n" + ("⟨첫 문장은 앞쪽에서 넘어온 것이라 번역이 앞쪽에 있다⟩\n" if came else "") + S[u][p].strip()
                 + (f"\n⟨마지막 문장은 다음 쪽으로 이어진다: {more[u][p]}⟩" if p in more[u] else "") + f"\n\n[번역]\n{planted(dict(pages(U[u]))[p], u, p).strip()}")
    top = "쪽마다 원문과 번역을 나란히 두었다. ⟨ ⟩는 쪽을 넘는 문장을 이어 보이려고 붙인 말이고 책에는 없다.\n\n"
    write(a.out, (read(a.out).rstrip("\n") + "\n\n" if old else top) + "\n\n".join(L) + "\n")
    mine = "{0}_{2}{1}".format(*os.path.splitext(a.out), a.seed)          # 앞 차수의 표본에는 그때 심은 잘못이 남아 있다. 검수자가 그것까지 찾으면 책에 없는 잘못으로 떨어진다
    write(mine, top + "\n\n".join(L) + "\n")
    print(f"{a.out}: 원문 {size(pick)}. 검수자에게는 이번에 뽑은 것만 담은 {mine}를 준다")
    for k, z in (("골라 준 것", given), ("장마다 넣은 것", chosen), ("무작위로 뽑은 것", [x for x in pick if x not in given + chosen + home])):
        print(f"- {k} {size(z)}" + (": " + " ".join(":".join(x) for x in z) if z else ""))
    if a.plant:
        write(KEY, json.dumps([it for it in json.loads(read(KEY) if os.path.exists(KEY) else "[]") if it["차수"] != a.seed] + seeds, ensure_ascii=False, indent=1) + "\n")
        print(f"- 심은 잘못 {len(seeds)}곳({len(home)}쪽 {size(home).split()[1]}): 이 책에서 고친 잘못을 고치기 전으로 되돌려 표본에만 넣었다. 원고는 그대로다. 정답은 {KEY}에 있다. 검수자에게 잘못을 심었다는 것도, 이 파일도 알리지 않는다"
              + (f". 되돌릴 수 있는 고침이 모자라 {a.plant}곳을 다 심지 못했다" if len(seeds) < a.plant else ""))
    print("어느 쪽을 왜 넣었는지는 검수자에게 알리지 않는다.")


# ───────── 심은 잘못 ─────────
KEY = ".표본_정답.json"          # 폴더 목록에 보이지 않게 점으로 시작한다. 검수자가 보면 시험이 되지 않는다


def sow(a, U):
    """뜻이 달라진다고 고친 것 가운데 지금 글에 그대로 남은 것을 골라, 고치기 전의 말로 되돌릴 자리를 정한다: [{unit, 쪽, 심은 글, 바른 글, …}].
    한 번 잡힌 잘못이라 새 잘못보다 눈에 띄기 쉽다. 그래서 앞 단계가 놓쳐 뒤에서 잡힌 것부터 쓰고, 번역지침에 보기로 실린 것은 검수자가 이미 답을 아는 셈이라 쓰지 않는다."""
    told = read("번역지침.md") if os.path.exists("번역지침.md") else ""
    used = {(it["unit"], it["바른 글"]) for it in (json.loads(read(KEY)) if os.path.exists(KEY) else []) if it["차수"] != a.seed}
    out = set(re.findall(r"^■ (\S+:\S+)", read(a.out), re.M)) if os.path.exists(a.out) else set()
    L, R = [], random.Random(f"심기/{a.seed}")
    for it in all_fixes():
        u, old, new = it["unit"], it.get("old") or "", it.get("new") or ""
        if it.get("meaning") is not True or it.get("kind") in ("역주", "인용") or not old or not new or (u, new) in used or U.get(u, "").count(new) != 1 or old in new:
            continue
        if any(old[i:i + 12] in told for i in range(len(old) - 11)):
            continue
        p = next((lab for lab, seg in pages(U[u]) if new in seg), None)
        if p and p in dict(pages(source(u)["text"])) and f"{u}:{p}" not in out | set(a.skip or []):
            L.append(dict(unit=u, 쪽=p, **{"심은 글": old, "바른 글": new}, source=it.get("source") or "", kind=it.get("kind") or "", why=it.get("why") or "", 단계=re.match(r"[^\d_.]+|2교", it["출처"]).group(0), 차수=a.seed))
    R.shuffle(L)
    L.sort(key=lambda it: it["단계"] == "u")
    pick, k = [], min(a.plant // 2, sum(it["단계"] != "u" for it in L))          # 절반까지는 검수가 놓친 것으로 하고, 나머지는 다음 차수에 남긴다
    for it in L[:k] + sorted(L[k:], key=lambda it: it["단계"] != "u"):
        if len(pick) < a.plant and all((it["unit"], it["쪽"]) != (x["unit"], x["쪽"]) for x in pick):          # 한 쪽에 하나만 심는다
            pick.append(it)
    return pick


def cmd_planted(a):
    """검수자가 심은 잘못을 몇 곳 찾았는지 세고, 심은 자리의 고침을 뺀 나머지를 따로 적는다. 심은 글은 책에 없으므로 그 고침은 버린다."""
    if not os.path.exists(KEY):
        sys.exit(f"{KEY}이 없다. sample --plant로 뽑은 표본이 아니다.")
    K = [it for it in json.loads(read(KEY)) if it["차수"] == a.seed]
    L = [it for f in a.files for it in json.loads(read(f) or "[]") if isinstance(it, dict)]
    cut = {}
    for n, k in enumerate(K):          # 심은 글과 바른 글에서 서로 다른 데만 가려, 같은 문장의 다른 곳을 고친 것과 가른다
        x, y = k["심은 글"], k["바른 글"]
        i = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
        j = next((j for j, (p, q) in enumerate(zip(x[::-1], y[::-1])) if p != q or len(x) - j <= i or len(y) - j <= i), 0)
        cut[n] = i, max(i + 1, len(x) - j)
    got, left = {}, []
    for it in L:
        old, new = it.get("old") or "", it.get("new")
        n = None
        for m, k in enumerate(K):
            x = k["심은 글"]
            if not old or new is None:
                continue
            z = difflib.SequenceMatcher(None, x, old, autojunk=False).find_longest_match(0, len(x), 0, len(old))
            if z.size >= min(len(x), len(old), 12) and z.a < cut[m][1] and z.a + z.size > cut[m][0]:
                n = m
                break
        if n is None:
            left.append(it)
        else:
            got.setdefault(n, []).append(it)
    for n, k in enumerate(K):
        say = " / ".join(f"{it.get('new')!r}(뜻 {'달라짐' if it.get('meaning') is True else '그대로'}) {it.get('why') or ''}" for it in got.get(n, []))
        print(f"{'○' if n in got else '×'} {k['unit']}:{k['쪽']} {k['kind']}\n   심은 글: {k['심은 글']}\n   바른 글: {k['바른 글']}" + (f"\n   검수자: {say}" if say else ""))
    by = Counter(k["kind"] or "적지 않음" for k in K)
    hit_ = Counter(K[n]["kind"] or "적지 않음" for n in got)
    print(f"심은 잘못 {len(K)}곳 가운데 {len(got)}곳의 자리를 고쳤다({', '.join(f'{k} {hit_[k]}/{v}' for k, v in by.items())}). ○마다 바로 그 잘못을 짚었는지 보고, 아니면 빼고 센다.")
    out = os.path.splitext(a.files[0])[0] + "_남은것.json"
    write(out, json.dumps(left, ensure_ascii=False, indent=1) + "\n")
    print(f"심은 자리의 고침을 뺀 {len(left)}곳을 {out}에 적었다. 판정은 이것으로 한다.")
