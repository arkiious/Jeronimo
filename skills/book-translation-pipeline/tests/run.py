#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""이 스킬을 고친 뒤에 돌리는 시험. 작은 책을 지어내 도구에 넣고, 직전판과 지금 판의 결과를 나란히 보인다.

  python3 tests/run.py                               지금 판만
  python3 tests/run.py --old <직전판 스킬 폴더>        직전판과 견준다. 직전판이 되던 것을 지금 판이 못 하면 ‘나빠졌다’로 알린다
  python3 tests/run.py --only 용어집                  이름에 그 말이 든 시험만

새로 찾은 잘못은 고치기 전에 여기에 시험으로 더한다. 시험은 @case를 단 함수 하나이고, 맞으면 True, 틀리면 까닭(글)을 돌려준다.
합본 시험에는 weasyprint, pymupdf, lxml이, 견적 시험에는 거기에 poppler까지 있어야 한다. 없으면 건너뛴다.
"""
import argparse
import difflib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
E = ["The argument of this chapter turns on a distinction that the author draws slowly and with great care.",
     "He does not claim that the older tradition was mistaken, only that it asked the wrong question.",
     "What follows from this is not a refutation but a change of place, and the change matters.",
     "Readers who look for a thesis in the opening pages will be disappointed, and they are meant to be.",
     "The word is borrowed from an earlier debate, and it carries that debate with it wherever it goes.",
     "Nothing in the text requires us to choose between the two readings before the last page."]
K = ["이 장의 논증은 저자가 천천히 아주 조심스럽게 긋는 하나의 구별에 걸려 있다.",
     "저자는 옛 전통이 틀렸다고 주장하지 않고, 다만 잘못된 물음을 던졌다고 주장할 뿐이다.",
     "여기서 나오는 것은 논박이 아니라 자리의 변화이며, 그 변화가 중요하다.",
     "첫머리에서 논제를 찾는 독자는 실망하게 되는데, 저자는 바로 그러기를 바란 것이다.",
     "이 낱말은 앞선 논쟁에서 빌려 온 것이며, 어디로 가든 그 논쟁을 함께 끌고 간다.",
     "본문의 어느 대목도 마지막 쪽에 이르기 전에 두 읽기 가운데 하나를 고르라고 요구하지 않는다."]
HEAD = "원어\t원서의 말\t번역어\t종류\t뜻\t상태\t역주 근거\t역주 달림\n"
YES, NO = "저자는 그 결론을 받아들인다.", "저자는 그 결론을 받아들이지 않는다."
CASES = []


def case(name):
    def add(f):
        CASES.append((name, f))
        return f
    return add


class Skip(Exception):
    pass


class Book:
    """지어낸 작은 책. units는 [(원문, 우리말)]이고, 우리말이 None이면 아직 옮기지 않은 단위다."""
    def __init__(self, skill, units, chapters=None, summary=True):
        self.skill, self.dir = skill, os.path.join(tempfile.mkdtemp(prefix="skilltest_"), "책")
        subprocess.run([sys.executable, os.path.join(skill, "scripts", "tool.py"), "start", self.dir], capture_output=True, check=True)
        for i, (src, ko) in enumerate(units, 1):
            self.write(f"원문/u{i:02d}.txt", f"# u{i:02d} | {(chapters or ['1장'] * len(units))[i - 1]}\n[원문]\n{src}\n")
            if ko is not None:
                self.write(f"작업/u{i:02d}.md", ko + "\n")
                if summary:
                    self.write(f"작업/요약/u{i:02d}.md", f"# u{i:02d}\n")
        self.write("작업/용어집_00.tsv", HEAD + "argument\t\t논증\t용어\t\t관용\t\t\n")
        self.run("tool.py init --title 시험 --author 지은이 --source 서지")

    def write(self, p, s):
        p = os.path.join(self.dir, p)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(s)

    def read(self, p):
        with open(os.path.join(self.dir, p), encoding="utf-8") as f:
            return f.read()

    def fix(self, name, *fixes):
        self.write(f"작업/검토/{name}.json", json.dumps({"fixes": list(fixes)}, ensure_ascii=False))

    def run(self, cmd):
        r = subprocess.run([sys.executable, *cmd.split()], cwd=self.dir, capture_output=True, text=True)
        self.code = r.returncode
        return r.stdout + r.stderr

    def final(self, u="u01"):
        self.run("tool.py apply")
        return self.read(f"원고/{u}.md")


def para(n, a=0, k=None):
    """(원문 문단, 우리말 문단). n문장이고, 우리말은 k문장만 옮긴 것처럼 만들 수 있다."""
    return " ".join(E[(a + i) % 6] for i in range(n)), " ".join(K[(a + i) % 6] for i in range(n if k is None else k))


def unit(paras, page=1):
    """문단마다 한 쪽"""
    return tuple("\n\n".join(f"[p. {page + i}]\n\n{p[z]}" for i, p in enumerate(paras)) for z in (0, 1))


def hurt(out, good):
    return True if good else "나온 것: " + " / ".join(l for l in out.strip().split("\n") if l)[:200]


# ───────── 통독 ─────────
def toured(s, done=5):
    """다섯 단위에 길잡이를 단 책"""
    b = five(s, done)
    for n, L in ((1, (("1–2", "첫째"), ("3–4", "둘째"))), (2, (("5–6", "셋째"),)), (3, (("7–8", "넷째"),)), (4, (("9–10", "다섯째"),))):
        b.write(f"작업/통독_{n:02d}.md", "".join(f"### {p}쪽\n- 하는 일: {w} 대목이다.\n- 배경: 앞선 논쟁을 겨눈다 (본 곳: 백과사전)\n" for p, w in L))
    b.write("작업/통독.md", "## 책의 흐름\n- 1장: 구별을 세운다.\n\n## 장을 넘어 이어지는 것\n- 2, 9쪽 | debate: 9쪽에서 뜻을 좁힌다.\n\n## 원서검토와 다른 것\n없음\n")
    return b


@case("통독: 번역자에게 제 단위의 길잡이만 보이고, 장을 넘어 이어지는 것은 걸린 쪽마다 보인다")
def _(s):
    b = toured(s)
    x, y = b.run("tool.py before u05"), b.run("tool.py before u02")
    return hurt(x + y, "다섯째 대목" in x and "넷째" not in x and "뜻을 좁힌다" in x and "둘째 대목" in y and "첫째" not in y and "셋째" not in y and "뜻을 좁힌다" not in y and "구별을 세운다" not in x)


@case("통독: 시험 번역 뒤에 단위를 다시 나누어도 길잡이를 쪽으로 찾아 잇는다")
def _(s):
    b = toured(s, 3)
    t = b.read("원문/u05.txt")
    b.write("원문/u04.txt", b.read("원문/u04.txt").split("[p. 8]")[0])          # 7쪽 | 8–9쪽 | 10쪽
    b.write("원문/u05.txt", "# u05 | 4장\n[원문]\n[p. 8]\n\n" + para(3, 5)[0] + "\n\n" + t[t.index("[p. 9]"):].split("[p. 10]")[0])
    b.write("원문/u06.txt", "# u06 | 4장\n[원문]\n[p. 10]" + t.split("[p. 10]")[1])
    b.run("tool.py init --title 시험 --author 지은이 --source 서지")
    x, y = b.run("tool.py hints u05"), b.run("tool.py hints u06")
    return hurt(x + y, "넷째 대목" in x and "다섯째 대목" in x and "뜻을 좁힌다" in x and "다섯째 대목" in y and "넷째" not in y)


@case("통독: 쪽 가운데서 갈린 단위, 되풀이된 쪽 표시, 로마 숫자 쪽에서도 옆 단위의 길잡이가 섞이지 않는다")
def _(s):
    P = [para(2, i)[0] for i in range(6)]
    b = Book(s, [(f"[p. ix]\n\n{P[0]}\n\n[p. x]\n\n{P[1]}", None), (f"{P[2]}\n\n[p. xi]\n\n{P[3]}", None), (f"[p. xi]\n\n{P[4]}\n\n[p. 1]\n\n{P[5]}", None)], ["서문", "서문", "1장"])
    b.write("작업/통독_01.md", "### ix–x쪽\n- 하는 일: 첫째 대목이다.\n### xi쪽\n- 하는 일: 둘째 대목이다.\n")
    b.write("작업/통독_02.md", "### xi–1쪽\n- 하는 일: 셋째 대목이다.\n")
    b.write("작업/통독.md", "## 장을 넘어 이어지는 것\n- x쪽 | 이 말은 뒤에서 바뀐다.\n")
    x, y, z, out = (b.run("tool.py hints " + u) for u in ("u01", "u02", "u03", ""))
    return hurt(x + y + z + out, "첫째" in x and "둘째" not in x and "바뀐다" in x and "둘째" in y and "첫째" not in y and "셋째" not in y and "바뀐다" in y
                and "셋째" in z and "첫째" not in z and "바뀐다" not in z and "빠진 단위가 없다" in out)


@case("통독: 어디까지 읽었는지와 적을 파일을 보이고, 본 곳이 없는 배경, 원서에 없는 쪽, 쪽이 없는 줄을 짚는다")
def _(s):
    b = five(s, 0)
    new = b.run("tool.py hints")
    b.write("작업/통독_01.md", "### 1–2쪽\n- 하는 일: 첫째 대목이다.\n- 배경: 어느 논쟁을 겨눈 듯하다.\n### 3–40쪽\n- 하는 일: 둘째 대목이다.\n")
    half = b.run("tool.py hints")
    b.write("작업/통독.md", "## 장을 넘어 이어지는 것\n- debate는 뒤에서 뜻이 바뀐다.\n")
    odd = b.run("tool.py hints")
    for f in ("통독.md", "통독_01.md"):
        os.remove(os.path.join(b.dir, "작업", f))
    full = toured(s, 0).run("tool.py hints")
    return hurt(new + half + odd + full, "작업/통독_02.md" in new and "u03(5–6쪽)" in new and "0/2" in new and "1/2" in half and "u02(3–4쪽)" in half and "3–40" in half and "본 곳" in half and "겨눈 듯하다" in half
                and "debate는" in odd and "빠진 단위가 없다" in full and "본 곳" not in full.split("빠진 단위가 없다")[1])


@case("통독: 다 읽었는데 책 전체에 걸친 것을 적지 않았으면 적으라고 한다")
def _(s):
    b = toured(s, 0)
    os.remove(os.path.join(b.dir, "작업/통독.md"))
    out = b.run("tool.py hints")
    return hurt(out, "작업/통독.md를 쓴다" in out)


@case("통독: 번역 회차는 그 장의 길잡이만 받고, 받은 것만으로 길잡이가 보인다")
def _(s):
    far, todo = away(toured(s, 4))
    get = re.search(r"^받을 것: (.*)$", todo, re.M).group(1)
    out = far.run("tool.py before u05")
    return hurt(get[-200:] + out, "통독.md" in get and "통독_04.md" in get and "통독_01.md" not in get and "다섯째 대목" in out and "뜻을 좁힌다" in out)


@case("통독: 통독하지 않고 시작한 옛 책도 그대로 돈다")
def _(s):
    b = five(s, 4)
    out, todo = b.run("tool.py before u05"), b.run("tool.py todo")
    return hurt(out + todo, not b.code and "Traceback" not in out and "통독 기록이 없다" in out and "논증" in out and "할 일: 번역 | u05" in todo)


@case("그림: 설명문을 그림과 맞대고 그림 안의 글을 옮기라는 말이, 번역자와 검수자가 받는 글에 들어 있다")
def _(s):
    t = open(os.path.join(s, "assets/run.md"), encoding="utf-8").read()
    tr, rv, step = t[t.index("### 번역자"):t.index("### 검수자")], t[t.index("(가) 문장 대조"):t.index("(나) 논증 되짚기")], t[t.index("4. 검수자를 띄운다"):t.index("5. 고침을 모은다")]
    return hurt(f"번역자 {'그림 안에 글이 있으면' in tr}, 검수자 {'그림 안의 글' in rv}, 꺼내기 {'그림/' in step}", "그림 안에 글이 있으면" in tr and "‘! ’" in rv and "그림/" in rv and "그림 안의 글" in rv and "그림/" in step)


@case("그림: 설명문에 단 역주가 그 쪽 아래로 내려가고, 검수자의 조각에 그림 줄이 원문과 나란히 들어 있다")
def _(s):
    lib("weasyprint", "pymupdf", "lxml")
    import pymupdf
    from PIL import Image
    en = f"[p. 1]\n\n{para(4)[0]}\n\n! Figure 1.1 Plan of the stage\n\n{para(4, 2)[0]}"
    ko = f"[p. 1]\n\n{para(4)[1]}\n\n! Figure 1.1 무대의 평면도 [역주: 그림 안의 글은 ‘audience’(객석)다.]\n\n{para(4, 2)[1]}"
    b = Book(s, [(en, ko)])
    os.makedirs(os.path.join(b.dir, "그림"), exist_ok=True)
    Image.new("RGB", (400, 200), (200, 200, 200)).save(os.path.join(b.dir, "그림", "a.png"))
    b.write("그림/목록.tsv", "번호\t파일\t쪽\t너비\t앞글\t뒷글\t설명문\nFigure 1.1\ta.png\t1\t60\t\t\tPlan\n")
    chk, out = b.run("tool.py check u01"), b.run("typeset.py 합본.pdf --names 아무개")
    if b.code:
        return out[-200:]
    b.run("tool.py side u01")
    side = "".join(b.read("나란히/" + f) for f in os.listdir(os.path.join(b.dir, "나란히")))
    d = pymupdf.open(os.path.join(b.dir, "합본.pdf"))
    pg = next(p for p in d if "평면도" in p.get_text())
    y = {w: pg.search_for(w)[0].y0 for w in ("평면도", "객석")}
    return hurt(chk + out + str(y), "걸리는 데가 없다" in chk and "역주 1개" in out and y["객석"] > y["평면도"] + 60 and "[역주" not in pg.get_text() and side.count("! Figure 1.1") == 2)


@case("통독: 길잡이는 번역자만 본다. 검수자의 조각과 지시문에는 나오지 않는다")
def _(s):
    b = toured(s)
    b.run("tool.py side u05")
    t = "".join(b.read("나란히/" + f) for f in os.listdir(os.path.join(b.dir, "나란히")))
    run, edit = b.read("실행_지시문.md"), b.read("절차_편집.md")
    who = lambda a, z: run[run.index(a):run.index(z)] if z else run[run.index(a):]
    return hurt(t[:200], "다섯째 대목" not in t and "길잡이" in who("### 번역자", "### 검수자") and "길잡이" not in who("### 검수자", "") and "길잡이" not in edit)


@case("통독: 노력 단계가 정해져 있고, 준비 절차의 번호를 다른 글이 맞게 가리킨다")
def _(s):
    r = lambda f: open(os.path.join(s, f), encoding="utf-8").read()
    t = r("references/setup.md")
    H = {m[2]: int(m[1]) for m in re.finditer(r"^## (\d+)\. (.+)$", t, re.M)}
    if "통독" not in H:
        return "준비 절차에 통독이 없다"
    a, b, c = H["통독"], H["번역어 조사"], H["올리기"]
    good = (H["원문 만들기"] < a < H["번역지침과 용어집"] < b and '"통독": "max"' in r("assets/environment.md") and "환경.md의 ‘통독’" in t
            and f"setup.md` 1–{b}" in r("SKILL.md") and f"setup.md` {c}–{H['예약']}" in r("SKILL.md") and re.search(rf"`setup\.md`의 1–{b}[을를]", r("references/estimate.md")) and f"`setup.md`의 {c}–{H['예약']}로" in r("references/estimate.md")
            and f"차례는 1–{b}," in t and f"({b}의 2)" in t and f"{H['예약']}은 하지 않는다" in t and f"{b}에서 이 저자의 뜻으로" in t and f"{c}에서 올리기 전까지는" in t)
    return hurt(str(H), bool(good))


# ───────── 용례 ─────────
@case("용례: 옮기기 전에 핵심어가 쓰인 문단을 책 전체에서 모으고, 두 말이 함께 나오는 문단을 먼저 보인다")
def _(s):
    b = Book(s, [unit([para(2, 0), para(2, 4)], 1 + 2 * i) for i in range(3)], ["1장", "2장", "3장"])       # 아직 옮기지 않아도 된다
    if "uses" not in b.read("tool.py"):
        return "그 명령이 없다"
    out = b.run("tool.py uses argument debate tradition")
    if os.path.exists(os.path.join(b.dir, "용례.md")):
        return "책 폴더 맨 위에 적는다. 회차마다 받는 파일에 끼게 된다"
    t = b.read("용례/argument.md")
    both = t.find("함께 나오는")
    return hurt(out + t, not b.code and "u01" in out and "u03" in out and 0 <= both < t.find("## argument") and "tradition" in t[both:t.find("## argument")] and "u03" in t and "나오지 않는다" not in out)


@case("용례: 한 말의 여러 꼴을 ;로 묶어 주면 한 말로 세고, 많이 나오는 말은 책 끝까지 고르게 뽑는다")
def _(s):
    b = Book(s, [unit([para(2, 0), para(2, 4)], 1 + 2 * i) for i in range(6)], ["1장"] * 6)
    if "uses" not in b.read("tool.py"):
        return "그 명령이 없다"
    one = b.run("tool.py uses argument;debate reading --max 2")           # argument는 문단마다 번갈아, debate는 그 사이 문단에 나온다
    t = b.read("용례/argument.md")
    solo = b.run("tool.py uses argument --max 1")
    return hurt(one + t + solo, not b.code and "argument;debate: 12문단" in one and "u06" in t.split("## argument;debate")[1].split("## ")[0] and "u06" in t.split("## 함께 나오는 문단")[1].split("## ")[0])


# ───────── 고침 ─────────
@case("고침: 편집이 되돌린 것을 2교가 다시 고치면 2교의 것이 남는다")
def _(s):
    b = Book(s, [("[p. 1]\n\nThe author does not accept the conclusion.", "[p. 1]\n\n" + YES)])
    b.fix("u01", {"old": YES, "new": NO})
    b.fix("편집_01", {"file": "u01.md", "old": NO, "new": YES})
    b.fix("2교_01", {"file": "u01.md", "old": YES, "new": NO})
    t = b.final()
    return hurt(t, NO in t)


@case("고침: 교열이 고친 문장을 뒤 장의 2교가 다시 고친 것도 적용된다")
def _(s):
    b = Book(s, [("[p. 1]\n\nA.", "[p. 1]\n\n첫 문장이다. 그리고 셋째 문장이다.")])          # 고친 말이 글의 다른 데에 이미 있어도 지나치지 않는다
    b.fix("교열_01", {"file": "u01.md", "old": "첫 문장이다.", "new": "둘째 문장이다."})
    b.fix("2교_02", {"file": "u01.md", "old": "둘째 문장이다.", "new": "셋째 문장이다."})
    t = b.final()
    return hurt(t, t.count("셋째 문장이다.") == 2)


@case("고침: 역주를 다는 고침이 두 번 들어와도 역주는 하나다")
def _(s):
    b = Book(s, [("[p. 1]\n\nA.", "[p. 1]\n\n마주침이 일어난다.")])
    f = {"file": "u01.md", "old": "마주침이", "new": "마주침[역주: encounter다.]이"}
    b.fix("편집_01", f)
    b.fix("편집_02", f)
    out, t = b.run("tool.py apply"), b.read("원고/u01.md")
    return hurt(t + out, t.count("[역주:") == 1 and "편집_02" not in out)


@case("고침: 단위를 적지 않은 판정 고침을 조용히 버리지 않는다")
def _(s):
    b = Book(s, [("[p. 1]\n\nThe author does not accept the conclusion.", "[p. 1]\n\n" + YES)])
    b.write("작업/검토/판정.json", json.dumps([{"old": YES, "new": NO, "kind": "부정과 유보", "meaning": True}], ensure_ascii=False))
    out = b.run("tool.py apply")
    return hurt(out, "판정.json" in out or NO in b.read("원고/u01.md"))


@case("고침: 자리를 찾지 못한 것은 알린다")
def _(s):
    b = Book(s, [("[p. 1]\n\nA.", "[p. 1]\n\n있는 말이다.")])
    b.fix("편집_01", {"file": "u01.md", "old": "없는 말", "new": "다른 말"})
    out = b.run("tool.py apply")
    return hurt(out, "편집_01" in out)


# ───────── 용어집 ─────────
@case("용어집: 원서의 말이 같아도 원어가 다르면 따로 둔다(esse, ens)")
def _(s):
    b = Book(s, [("[p. 1]\n\nA being has being.", None)])
    b.write("작업/용어집_00.tsv", HEAD + "esse\tbeing\t존재\t용어\t\t관용\t\t\n")
    b.write("추가.tsv", HEAD + "ens\tbeing\t존재자\t용어\tesse와 구별\t관용\t\t\n")
    b.run("tool.py glossary 추가.tsv")
    t = b.run("tool.py terms u01")
    return hurt(t, re.search(r"esse\b.*→ 존재(?!자)", t) and re.search(r"ens\b.*→ 존재자", t))


@case("용어집: 한 원어를 원서가 두 말로 옮겼으면 둘 다 남는다")
def _(s):
    b = Book(s, [("[p. 1]\n\nIts being is hidden.", None), ("[p. 2]\n\nIts existence is hidden.", None)])
    b.write("작업/용어집_00.tsv", HEAD + "esse\tbeing\t존재\t용어\t\t관용\t\t\n")
    b.write("추가.tsv", HEAD + "esse\texistence\t존재\t용어\t\t관용\t\t\n")
    b.run("tool.py glossary 추가.tsv")
    t = b.run("tool.py terms u01") + b.run("tool.py terms u02")
    return hurt(t, t.count("→ 존재") == 2)


@case("용어집: 있던 말을 고치면 그 행이 바뀐다")
def _(s):
    b = Book(s, [("[p. 1]\n\nThe void opens.", None)])
    b.write("작업/용어집_00.tsv", HEAD + "void ; voids\t\t빈자리\t용어\t\t관용\t\t\n")
    b.write("추가.tsv", HEAD + "void\t\t공백\t용어\t\t수정\t\t\n")
    b.run("tool.py glossary 추가.tsv")
    t = b.run("tool.py terms u01")
    return hurt(t, "→ 공백" in t and "빈자리" not in t)


@case("용어집: 조각을 올리다 끊겨도 앞의 온전한 판으로 이어 간다")
def _(s):
    b = Book(s, [("[p. 1]\n\nThe argument.", "[p. 1]\n\n논증."), ("[p. 2]\n\nThe argument.", None)])
    b.write("작업/용어집_01_1of2.tsv", HEAD + "argument\t\t논변\t용어\t\t관용\t\t\n")
    t, todo = b.run("tool.py terms u02"), b.run("tool.py todo")
    b.write("추가.tsv", HEAD + "place\t\t자리\t용어\t\t관용\t\t\n")
    new = b.run("tool.py glossary 추가.tsv")
    return hurt(t + todo + new, "→ 논증" in t and "용어집_00.tsv" in todo and "용어집_02" in new)


# ───────── 점검 ─────────
def loss(n, cut, s, sent=7):
    """n쪽짜리 단위의 둘째 쪽에서 문장을 cut개 뺀다"""
    b = Book(s, [unit([para(sent, i, sent - cut if i == 1 else None) for i in range(n)])])
    return b.run("tool.py check u01")


@case("점검: 문단이 다섯뿐인 단위에서도 큰 누락을 짚는다")
def _(s):
    out = loss(5, 6, s)
    return hurt(out, "짧은" in out and "2" in out)


@case("점검: 문단이 여섯인 단위의 큰 누락을 짚는다")
def _(s):
    out = loss(6, 6, s)
    return hurt(out, "짧은" in out)


@case("점검: 문단이 열인 단위에서 문장 둘이 빠진 것을 짚는다")
def _(s):
    out = loss(10, 2, s)
    return hurt(out, "짧은" in out)


@case("점검: 멀쩡한 원고에는 걸리지 않는다")
def _(s):
    out = "".join(Book(s, [unit([para(m, i) for i in range(n)])]).run("tool.py check u01") for n, m in ((1, 3), (3, 7), (5, 4), (12, 6)))
    return hurt(out, out.count("걸리는 데가 없다") == 4)


@case("점검: 쪽, 문단, 주, 숫자, 옮기지 않은 문장, 깨진 역주를 짚는다")
def _(s):
    src = "[p. 1]\n\n" + para(3)[0] + "\n\n" + para(3, 1)[0] + "¹\n\n[^1]: See the edition of 1927.\n\n[p. 2]\n\n" + para(3, 2)[0]
    ko = "[p. 1]\n\n" + para(3)[1] + "\n\n" + para(3, 1)[1] + "¹\n\n[^1]: 1927년 판 참조.\n\n[p. 2]\n\n" + para(3, 2)[1]
    bad = {"쪽": ko.replace("[p. 2]\n\n", ""), "문단 수": ko.replace(K[2] + "\n\n", K[2] + " "), "주": ko.replace("\n\n[^1]: 1927년 판 참조.", ""),
           "숫자": ko.replace("1927년", "그해"), "옮기지 않은": ko.replace(K[4], E[4]), "역주": ko.replace(K[4], K[4] + "[역주: 닫지 않았다")}
    out = {k: Book(s, [(src, v)]).run("tool.py check u01") for k, v in {"없다": ko, **bad}.items()}
    miss = [k for k, v in out.items() if k not in v]
    return True if not miss else "짚지 못한 것: " + ", ".join(miss)


# ───────── 쪽을 넘는 문장 ─────────
def crossing(s, ko=NO):
    src, k = para(5)
    return Book(s, [(f"[p. 15]\n\n{src}\n\nThe author does\n\n[p. 16]\n\nnot accept the conclusion.\n\n[p. 17]\n\n{src}", f"[p. 15]\n\n{k}\n\n{ko}\n\n[p. 16]\n\n[p. 17]\n\n{k}")])


@case("쪽 경계: 고침을 맞대어 볼 때 다음 쪽의 not이 보인다")
def _(s):
    b = crossing(s)
    b.fix("2교_01", {"file": "u01.md", "old": NO, "new": YES})
    out = b.run("tool.py compare 작업/검토/2교_01.json")
    return hurt(out, "does not accept" in re.sub(r"[^A-Za-z ]+", " ", out).replace("  ", " ") or "not accept" in out)


@case("쪽 경계: 출간 판정의 표본에서 다음 쪽의 not이 보인다")
def _(s):
    b = crossing(s, YES)
    out = b.run("tool.py sample --chars 100 --add u01:15")
    t = b.read("표본.md") if b.code == 0 else ""
    return hurt(out + t, "not accept" in t)


@case("쪽 경계: 글이 적은 쪽도 표본으로 골라 줄 수 있다")
def _(s):
    b = crossing(s)
    out = b.run("tool.py sample --chars 100 --add u01:16")
    return hurt(out, b.code == 0)


# ───────── 표본과 유형 ─────────
@case("표본: 같은 씨앗이면 같은 쪽이 나오고, 다음 차수는 앞에서 뽑은 쪽을 피한다")
def _(s):
    b = Book(s, [unit([para(5, i) for i in range(12)])])
    b.run("tool.py sample --chars 1500 --out a.md"), b.run("tool.py sample --chars 1500 --out b.md")
    a = b.read("a.md")
    b.run("tool.py sample --chars 1500 --seed 2 --out a.md")
    P = re.findall(r"^■ (\S+)", b.read("a.md"), re.M)
    return hurt(" ".join(P), a == b.read("b.md") and len(P) == len(set(P)) > a.count("■ "))


@case("표본: 책 전체에 남은 수를 셈해 보이지 않는다")
def _(s):
    b = Book(s, [unit([para(5, i) for i in range(4)])])
    out = b.run("tool.py risk --random 500")
    return hurt(out, "남아 있을 수 있다" not in out)


def has(b, *cmds):
    """직전판에 없는 명령을 부르는 시험이 도움말만 받고 지나가지 않게 한다."""
    lack = [c for c in cmds if "cmd_" + c not in b.read("tool.py")]
    return None if not lack else "그 명령이 없다: " + ", ".join(lack)


@case("나란히: 문단과 제목, 주를 하나도 빠뜨리지 않고 짝지어 조각으로 나누고, 글은 원고 그대로 둔다")
def _(s):
    P = [para(5, i) for i in range(12)]
    P[4] = P[4][0], P[4][1] + " 여기에만 나오는 말이다."
    src, ko = unit(P)
    src, ko = src.replace("[p. 3]\n\n", "[p. 3]\n\n## On *Being*\n\n") + "\n\n[^1]: See *Being*, 12.", ko.replace("[p. 3]\n\n", "[p. 3]\n\n## *있음*에 대하여 (On Being)\n\n") + "\n\n[^1]: *Being*, 12 참조.[역주: 덧붙인 말]"
    b = Book(s, [(src, ko)])
    if has(b, "side"):
        return has(b, "side")
    b.fix("u01", {"old": "여기에만 나오는 말이다.", "new": "여기에만 나오는 고친 말이다.", "kind": "오역", "meaning": True, "why": ""})
    out = b.run("tool.py side u01 --chars 1500")
    fs = sorted(os.listdir(os.path.join(b.dir, "나란히")), key=lambda f: int(re.search(r"_(\d+)", f).group(1)))
    T = [b.read("나란히/" + f) for f in fs]
    whole = "".join(T)
    lost = [l for t in (src, b.final()) for l in t.split("\n") if l and not l.startswith("[p. ") and re.sub(r"^\[\^1\]: ", "", l) not in whole]
    pairs = re.findall(r"^■ (\d+)\. .*\n원문: (.*)\n번역: (.*)", whole, re.M)
    good = all(E.index(x.split(". ")[0].rstrip(".") + ".") == K.index(y.split(". ")[0].rstrip(".") + ".") for _, x, y in pairs if x.split(". ")[0].rstrip(".") + "." in E)
    b.run("tool.py side u01 --chars 100000")                       # 다시 나누면 앞의 조각은 남지 않는다
    return hurt(f"{out} {fs} 빠진 줄 {lost}", not b.code and len(T) > 2 and not lost and good and "고친 말이다" in whole and [int(n) for n, *_ in pairs] == list(range(1, len(pairs) + 1)) and os.listdir(os.path.join(b.dir, "나란히")) == ["u01_1.md"])


@case("나란히: 쪽을 넘는 문장은 잇고, 문단 수가 다른 쪽은 통째로 보이고, 옮기지 않은 문단은 없다고 적는다")
def _(s):
    b = crossing(s)
    if has(b, "side"):
        return has(b, "side")
    b.run("tool.py side u01")
    one = b.read("나란히/u01_1.md")
    c = Book(s, [("[p. 1]\n\n" + "\n\n".join(E[:3]) + "\n\n[p. 2]\n\n" + E[3], "[p. 1]\n\n" + K[0] + "\n\n" + K[2] + "\n\n[p. 2]\n\n")])
    c.run("tool.py side u01")
    two = c.read("나란히/u01_1.md")
    return hurt(one + two, "The author does\n⟨16쪽⟩ not accept" in one and one.count("■") == 3 and all(x in two for x in (*E[:4], K[0], K[2])) and "(번역이 없다)" in two)


def sowed(s):
    """검수와 편집이 뜻이 달라지는 잘못을 여덟 곳 고친 책"""
    b = Book(s, [unit([para(5, i) for i in range(20)], 1 + 20 * k) for k in range(3)], ["1장", "2장", "3장"])
    for u in ("u01", "u02", "u03"):
        P = b.read(f"작업/{u}.md").strip().split("\n\n")          # 쪽 표시와 문단이 번갈아 나온다
        for i, x in ((2, "저자는 이것을 받아들인다."), (9, "저자는 그것을 물리친다."), (12, "말맛이 떫다.")):
            P[2 * i + 1] += f" {u}의 {x}"
        b.write(f"작업/{u}.md", "\n\n".join(P) + "\n")
        b.fix(u, {"old": f"{u}의 저자는 이것을 받아들인다.", "new": f"{u}의 저자는 이것을 받아들이지 않는다.", "kind": "부정과 유보", "meaning": True, "why": ""}, {"old": f"{u}의 말맛이 떫다.", "new": f"{u}의 말맛이 달다.", "kind": "우리말", "meaning": False, "why": ""})
        b.fix("편집_" + u[1:], {"file": f"{u}.md", "old": f"{u}의 저자는 그것을 물리친다.", "new": f"{u}의 저자는 그것을 물리치는 듯이 보인다.", "kind": "관계", "meaning": True, "why": ""})
    return b


@case("심은 잘못: 이 책에서 고친 잘못을 표본에만 되돌려 넣는다. 원고는 그대로이고, 뜻과 상관없는 고침은 쓰지 않는다")
def _(s):
    b = sowed(s)
    if has(b, "planted"):
        return has(b, "planted")
    before = b.final("u01") + b.final("u02") + b.final("u03")
    out = b.run("tool.py sample --chars 9000 --plant 4")
    t, K_ = b.read("표본.md"), json.loads(b.read(".표본_정답.json"))
    after = b.final("u01") + b.final("u02") + b.final("u03")
    late = sum(k["단계"] == "편집" for k in K_)
    fresh = sum(int(x.replace(",", "")) for x in re.findall(r"^- (?:장마다|무작위로).*?쪽 ([\d,]+)자", out, re.M))          # 심은 쪽이 새로 보는 글을 밀어내지 않는다
    tell = "심은" in t or "정답" in t
    return hurt(out, not b.code and before == after and len(K_) == 4 and late == 2 and fresh >= 9000 and not tell and all(k["심은 글"] in t and k["바른 글"] not in t and k["바른 글"] in after for k in K_) and "떫다" not in t and "알리지 않는다" in out)


@case("심은 잘못: 찾은 수를 세고, 심은 자리의 고침은 판정에서 뺀다. 같은 문장의 다른 말을 고친 것은 찾은 것으로 치지 않는다")
def _(s):
    b = sowed(s)
    if has(b, "planted"):
        return has(b, "planted")
    b.run("tool.py sample --chars 9000 --plant 4")
    K_ = json.loads(b.read(".표본_정답.json"))
    u = K_[2]["unit"]
    b.write("검수/판정_1.json", json.dumps([{"unit": K_[0]["unit"], "old": K_[0]["심은 글"], "new": K_[0]["바른 글"], "kind": "관계", "meaning": True, "why": ""},
                                      {"unit": u, "old": u + "의 저자는", "new": u + "의 필자는", "kind": "우리말", "meaning": False, "why": ""},
                                      {"unit": "u01", "old": K[1], "new": "정말로 남은 잘못.", "kind": "오역", "meaning": True, "why": ""}], ensure_ascii=False))
    out = b.run("tool.py planted 검수/판정_1.json")
    left = json.loads(b.read("검수/판정_1_남은것.json"))
    b.run("tool.py sample --chars 9000 --plant 2 --seed 2")
    two = json.loads(b.read(".표본_정답.json"))
    fresh = {(k["unit"], k["바른 글"]) for k in two if k["차수"] == 2} & {(k["unit"], k["바른 글"]) for k in two if k["차수"] == 1}
    return hurt(out + str(left), "4곳 가운데 1곳" in out and len(left) == 2 and any(x["new"] == "정말로 남은 잘못." for x in left) and len(two) > 4 and not fresh)


@case("유형: 검수가 고친 자리를 단위의 앞에서 뒤까지 나누어 센다. 달라고 할 때만 보인다")
def _(s):
    b = sowed(s)
    out, quiet = b.run("tool.py kinds --where"), b.run("tool.py kinds")
    return hurt(out, "검수가 고친 자리" in out and "3·0·0·3·0" in out and "3·0·0·0·0" in out and "검수가 고친 자리" not in quiet)


@case("이어하기: 클라우드 없이 묶은 파일만으로 새 폴더에서 이어진다. 원고와 고침, 늘린 지침이 그대로이고 도구는 스킬의 것이다")
def _(s):
    import zipfile
    b = five(s)
    if not os.path.exists(os.path.join(b.dir, "share.py")):
        return "그 도구가 없다"
    b.run("round.py begin")
    b.write("번역지침.md", "# 이 책에서 늘린 지침\n")
    b.write("원서.pdf", "가짜")
    out = b.run("share.py pack")
    z = next(f for f in os.listdir(b.dir) if f.endswith("_이어하기.zip"))
    names = [unicodedata.normalize("NFC", n) for n in zipfile.ZipFile(os.path.join(b.dir, z)).namelist()]
    new = b.dir + "_새"
    shutil.rmtree(new, ignore_errors=True)
    r = lambda *c, at=new: subprocess.run([sys.executable, *c], cwd=at, capture_output=True, text=True)
    un = r(os.path.join(s, "scripts", "share.py"), "unpack", os.path.join(b.dir, z), new, at=b.dir)
    same = all(open(os.path.join(b.dir, f), encoding="utf-8").read() == open(os.path.join(new, f), encoding="utf-8").read() for f in ("작업/u05.md", "작업/검토/u05.json", "번역지침.md", "책.json"))
    begin = r("round.py", "begin", "--force")
    todo = [x.stdout.split("할 일", 1)[-1] for x in (r("tool.py", "todo"), r("tool.py", "todo", at=b.dir))]
    shutil.rmtree(new, ignore_errors=True)
    return hurt(out + un.stdout + un.stderr + begin.stdout + begin.stderr, un.returncode == 0 and same and "R002" in begin.stdout and todo[0] == todo[1] and not any(n.endswith((".py", ".pdf")) for n in names))


@case("이어하기: 받은 묶음 속의 코드와 폴더 밖을 가리키는 파일은 꺼내지 않는다")
def _(s):
    import zipfile
    b = five(s)
    if not os.path.exists(os.path.join(b.dir, "share.py")):
        return "그 도구가 없다"
    z, new = os.path.join(b.dir, "남의것.zip"), b.dir + "_남"
    shutil.rmtree(new, ignore_errors=True)
    with zipfile.ZipFile(z, "w") as f:
        for n in ("실행_지시문.md", "tool.py", "../밖.md", "작업/../../밖2.md", ".숨김.json", "작업/u01.md"):
            f.writestr(n, "나쁜 것" if n != "실행_지시문.md" else "책 폴더: 번역/책\n")
    r = subprocess.run([sys.executable, os.path.join(s, "scripts", "share.py"), "unpack", z, new], cwd=b.dir, capture_output=True, text=True)
    up = os.path.dirname(new)
    good = "나쁜 것" not in open(os.path.join(new, "tool.py"), encoding="utf-8").read() and os.path.exists(os.path.join(new, "작업/u01.md"))
    out = [f for f in ("밖.md", "밖2.md") if os.path.exists(os.path.join(up, f))] + [f for f in os.listdir(new) if f.startswith(".")]
    shutil.rmtree(new, ignore_errors=True)
    return hurt(r.stdout + r.stderr + str(out), r.returncode == 0 and good and not out and "4개는 꺼내지 않았다" in r.stdout)


@case("의견쓰기: 고침까지 들어간 글을 원문과 문단마다 나란히 보이고, 글 속의 꺾쇠를 태그로 읽지 않는다")
def _(s):
    src, ko = unit([para(3, 0), para(3, 1)])
    b = Book(s, [(src.replace(E[0], "A <b>bold</b> claim. " + E[0], 1), ko + "\n\n한 단위의 끝 말이다.")])
    if not os.path.exists(os.path.join(b.dir, "share.py")):
        return "그 도구가 없다"
    b.fix("u01", {"old": "한 단위의 끝 말이다.", "new": "고친 끝 말이다.", "kind": "오역", "meaning": True, "why": ""})
    out = b.run("share.py review u01")
    t = b.read("의견쓰기.html")
    bad = b.run("share.py review u09")
    return hurt(out + bad, "고친 끝 말이다." in t and "한 단위의 끝 말이다." not in t and "&lt;b&gt;bold" in t and all(x in t for x in (E[0], K[0], K[1])) and "아직 옮기지 않은" in bad and b.code == 1)


@case("유형: 고침을 유형별로 세고, 원문에 없는 낱말은 되풀이로 치지 않는다")
def _(s):
    b = Book(s, [unit([para(4, i) for i in range(12)] + [("An indigenous critique begins on this page and it is the critic who speaks.", "원주민의 비판이 이 쪽에서 시작한다.")])])
    b.fix("편집_01", *({"file": "u01.md", "old": f"없{i}", "new": f"x{i}", "kind": "관계", "meaning": i == 0, "why": "indigenous critique를 glossary와 맞춘다"} for i in range(3)))
    out = b.run("tool.py kinds")
    return hurt(out, "관계 3건" in out and "glossary" not in out and "indigenous 3건" in out)


@case("유형: 두 검수자가 똑같이 고쳤으면, 어느 차례로 넣어도 뜻이 달라진다는 표시가 남는다")
def _(s):
    r = []
    for x, y in ((False, True), (True, False)):
        b = Book(s, [("[p. 1]\n\nA.", "[p. 1]\n\n" + YES)])
        for k, m in (("가", x), ("나", y)):
            b.write(f"검수/u01_{k}.json", json.dumps([{"old": YES, "new": NO, "kind": "부정과 유보", "meaning": m}], ensure_ascii=False))
        b.run("tool.py fixes 검수/u01_가.json 검수/u01_나.json --out 작업/검토/u01.json")
        r.append([f.get("meaning") for f in json.loads(b.read("작업/검토/u01.json"))["fixes"]])
    return hurt(str(r), r == [[True], [True]])


# ───────── 회차 ─────────
@case("회차: 번역부터 합본까지 할 일이 차례대로 나온다(교정 다음에 출간 판정)")
def _(s):
    b, got = Book(s, [("[p. 1]\n\nA.", None)]), []
    for step in (None, ("작업/u01.md", "[p. 1]\n\n가.\n"), "u01", "편집_01", "2교_01", "교열_01", "교정", ("작업/출간판정.md", "통과\n")):
        if isinstance(step, tuple):
            b.write(*step)
            b.write("작업/요약/u01.md", "# u01\n")
        elif step:
            b.fix(step)
        got.append(re.search(r"할 일: ([^|]+?) \|", b.run("tool.py todo")).group(1))
    return hurt(" → ".join(got), got == ["번역", "검수", "편집", "편집 2교", "교열", "교정", "출간 판정", "합본"])


@case("회차: 원고만 올라가고 끊긴 단위를 알아챈다")
def _(s):
    b = Book(s, [("[p. 1]\n\nA.", "[p. 1]\n\n가."), ("[p. 2]\n\nB.", None)], summary=False)
    out = b.run("tool.py todo")
    return hurt(out, "빠진 것" in out)


RUN = {"unit_chars": 20000, "reviews": 1, "units_per_run": 1, "every_hours": 4, "edit_batch_units": 2, "edit_passes": 2}
SAME, SAID = "The image of the Child polices the horizon of every politics that we are now able to imagine.", "아이의 이미지가 지금 우리가 떠올릴 수 있는 모든 정치의 지평을 단속한다."


COUNT = json.dumps({"volumes": [{"file": "원서.pdf", "pages": 187, "lang": "en", "body_pages": 187, "chars": 359788, "chars_per_page": 1924, "skipped_index_pages": 0, "skipped_bibliography_chars": 0, "scan": False}], "chars": 359788, "body_pages": 187, "lang": "en",
                    "small_share": 0.123, "other_share": 0.003, "sentence_words": 32.1, "read_quality": 0.93, "rescan": False, "notes": [], "samples": [], "when": "2026-12-27 04:51"}, ensure_ascii=False)
CONF = json.dumps({"state": "확정", "plan": "pro", "reserve": 25, "every_wish": 4, "points": 3, "points_by": {"논증 밀도": 2}, "unit": 20000, "reviews": 1, "passes": 2, "choice": "권장", "remarks": [], "when": "2026-12-27 04:51",
                   "per_unit_measured": 6.2, "scale": 1.0, "every_fixed": 4, "done_chars": 60000}, ensure_ascii=False)


def five(s, done=5):
    """네 장, 다섯 단위인 책. 첫 단위와 마지막 단위에 같은 문장이 나온다. done단위까지 옮기고 검수했고, 앞의 세 장은 편집까지 마쳤다."""
    U = [tuple(x + " " + y if i in (0, 4) else x for x, y in zip(unit([para(4, i), para(3, i + 2)], 1 + 2 * i), (SAME, SAID))) for i in range(5)]
    b = Book(s, [(x, y if i < done else None) for i, (x, y) in enumerate(U)], ["1장", "1장", "2장", "3장", "4장"])
    for i in range(done):
        b.fix(f"u{i + 1:02d}", {"old": K[(i + 2) % 6], "new": K[(i + 2) % 6][:-1] + "고 한다.", "source": E[(i + 2) % 6], "kind": "관계", "meaning": True, "why": "남의 말이다"})
    for n in (1, 2, 3):
        b.fix(f"편집_{n:02d}")
    b.write("견적/설정_01.json", json.dumps({"run": RUN}))
    b.write("견적/설정_02.json", json.dumps(dict(json.loads(CONF), run=RUN), ensure_ascii=False))             # 번호가 가장 큰 것
    b.write("견적/세기.json", COUNT)
    return b


def away(b):
    """드롭박스 회차처럼, 지시문과 todo가 받으라고 한 파일만 빈 환경에 옮긴다. (새 환경의 책, todo가 낸 글)"""
    say, far = re.search(r"^2\. 책 폴더 맨 위의 파일.*$", b.read("실행_지시문.md"), re.M).group(0), Book.__new__(Book)
    far.skill, far.dir = b.skill, os.path.join(tempfile.mkdtemp(prefix="skilltest_"), "새 환경")

    def bring(files):
        for f in files:
            if os.path.isfile(os.path.join(b.dir, f)):
                os.makedirs(os.path.dirname(os.path.join(far.dir, f)), exist_ok=True)
                shutil.copyfile(os.path.join(b.dir, f), os.path.join(far.dir, f))
    bring([f for f in os.listdir(b.dir) if not f.endswith(".pdf")] + ["견적/" + f for f in sorted(os.listdir(os.path.join(b.dir, "견적"))) if f.startswith("설정_")][-1:]
          + [f for f in ("견적/세기.json", "그림/목록.tsv") if os.path.basename(f) in say])
    L = [os.path.join(d, f) for d, _, fs in os.walk(os.path.join(b.dir, "작업")) for f in fs]
    far.write("목록.json", json.dumps({"entries": [{"path_display": "/책 번역/시험/" + os.path.relpath(p, b.dir)} for p in L]}, ensure_ascii=False))
    todo = far.run("tool.py todo 목록.json")
    for line in re.findall(r"^받을 것: (.*)$", todo, re.M):
        bring([part.split()[0] + f for part in line.split(" | ") for f in part.split()[1:]])
    return far, todo


def runs(b, *cmds):
    """명령을 차례로 돌려 탈이 난 것만 모은다. 그 판에 없는 명령은 지시문도 부르지 않으니 건너뛴다."""
    bad = []
    for c in (c for c in cmds if re.search(rf"\b{c.split()[1]}\b", b.read(c.split()[0]))):
        out = b.run(c)
        if b.code or "Traceback" in out:
            bad.append(f"{c}: {out.strip()[-110:]}")
    return bad


@case("회차: 지시문이 받으라고 한 파일만으로 번역 회차가 돈다")
def _(s):
    b = five(s, 4)
    far, todo = away(b)
    far.write("작업/u05.md", unit([para(4, 4), para(3, 6)], 9)[1] + "\n")
    bad = runs(far, "estimate.py turn --index 1", "tool.py terms u05", "tool.py repeats u05", "tool.py check u05", "tool.py flags u05")
    return hurt(" / ".join(bad) or todo, "할 일: 번역" in todo and not bad)


@case("회차: 번역자가 읽으라고 한 작업/의 글을 todo가 모두 받으라고 한다. 원서검토가 없는 책도 돈다")
def _(s):
    run = open(os.path.join(s, "assets/run.md"), encoding="utf-8").read()
    want = [f for f in re.findall(r"작업/([^\s/<>(),]+\.md)", re.search(r"^읽는 차례: .*$", run, re.M).group(0))]
    b = five(s, 4)
    none = away(b)[1]                          # 원서검토도 브리핑도 없는 책
    for f in ("원서검토.md", "브리핑.md"):
        b.write("작업/" + f, f + "\n")
    todo = away(b)[1]
    get = re.search(r"^받을 것: (.*)$", todo, re.M).group(1)
    return hurt(f"{want} / {get[-160:]}", "원서검토.md" in want and all(f in get for f in want) and "할 일: 번역" in none and "원서검토" not in none)


@case("노력 단계: 지시문이 이름으로 부르는 일은 환경.md에 값이 있고, 심판은 검수보다 낮지 않다")
def _(s):
    r = lambda f: open(os.path.join(s, f), encoding="utf-8").read()
    E = json.loads(re.search(r"^```json\n(.*?)^```", r("assets/environment.md"), re.M | re.S).group(1))["노력 단계"]
    L = ["low", "medium", "high", "xhigh", "max"]
    call = {(f, k) for d in ("assets", "references") for f in sorted(os.listdir(os.path.join(s, d))) for k in re.findall(r"노력 단계[는은] (?:모두 )?(?:환경\.md의 )?‘([^’]+)’", r(f"{d}/{f}"))}
    bad = [f"{f}가 부르는 ‘{k}’가 없다" for f, k in sorted(call) if k not in E] + ([] if len(call) > 6 else ["지시문에서 부르는 이름을 찾지 못했다"])
    bad += [k for k, v in E.items() if v not in L] + ([] if L.index(E["심판"]) >= L.index(E["검수"]) else ["심판이 검수보다 낮다"])
    bad += [] if "번역" not in E or "넷만 ‘번역’" in r("assets/settle.md") else ["결산의 시험이 번역자와 다른 단계다"]
    return True if not bad else ", ".join(bad)


@case("회차: 덜 받은 파일이 있으면 todo를 다시 돌렸을 때 알려 준다")
def _(s):
    far, _ = away(five(s, 4))
    full = far.run("tool.py todo 목록.json")
    os.remove(os.path.join(far.dir, "작업/u02.md")) if os.path.exists(os.path.join(far.dir, "작업/u02.md")) else None
    less = far.run("tool.py todo 목록.json")
    return hurt(full.strip().split("\n")[-1] + " / " + less.strip().split("\n")[-1], "받을 것: 없음" in full and re.search(r"받을 것: 작업/ u02\.md$", less, re.M))


@case("회차: 번역 회차에서 책 앞쪽에 이미 나온 구절의 번역이 보인다")
def _(s):
    far, _ = away(five(s, 4))
    out = far.run("tool.py repeats u05")
    return hurt(out, SAID[:12] in out)


@case("회차: 번역 회차에서 지금까지의 고침을 모두 센다")
def _(s):
    far, _ = away(five(s, 4))
    out = far.run("tool.py kinds")
    return hurt(out, "관계 4건" in out)


@case("회차: 편집 회차에서 이미 편집한 장의 문장도 고칠 수 있다")
def _(s):
    far, todo = away(five(s))
    far.fix("편집_04", {"file": "u01.md", "old": "정치의 지평을 단속한다", "new": "정치의 지평을 감시한다", "kind": "용어", "why": "넷째 장과 맞춘다"})
    out = far.run("tool.py fixes 작업/검토/편집_04.json")
    return hurt(todo + out, "4장(u05)" in todo and not far.code)


@case("회차: 단계마다 지시문이 받으라고 한 파일만으로 그 단계의 명령이 모두 돈다")
def _(s):
    b, bad = five(s), []
    fix = {"file": "u05.md", "old": "정치의 지평을 단속한다", "new": "정치의 지평을 감시한다", "kind": "용어", "source": SAME, "why": "앞 장과 맞춘다"}

    def stage(name, *cmds, ready=()):
        far, todo = away(b)
        for f, x in ready:
            far.write(f, x)
        bad.extend([f"[{name}] {todo[:120]}"] if f"할 일: {name} |" not in todo else [f"[{name}] {x}" for x in runs(far, *cmds)])
    J, more = lambda *L: json.dumps({"fixes": list(L)}, ensure_ascii=False), HEAD + "horizon\t\t지평\t용어\t\t관용\t\t\n"
    edit = ("tool.py chapter 4", "tool.py repeats u05", "tool.py consistency", "tool.py units", "tool.py kinds", "tool.py glossary 추가.tsv",
            "estimate.py recheck --name 4장 --chars 900 --units 1 --escaped 1")
    stage("편집", *edit, "tool.py fixes 작업/검토/편집_04.json", ready=[("작업/검토/편집_04.json", J(fix)), ("추가.tsv", more)])
    b.fix("편집_04")
    for n in (1, 2, 3):
        b.fix(f"2교_{n:02d}")
        b.fix(f"교열_{n:02d}")
    stage("편집 2교", *edit, "tool.py fixes 작업/검토/2교_04.json", "tool.py compare 작업/검토/2교_04.json", ready=[("작업/검토/2교_04.json", J(fix)), ("추가.tsv", more)])
    b.fix("2교_04")
    stage("교열", "tool.py chapter 4", "tool.py terms u05", "tool.py compare 교열/04.json", "tool.py fixes 작업/검토/교열_04.json", ready=[("교열/04.json", json.dumps([fix], ensure_ascii=False)), ("작업/검토/교열_04.json", J(fix))])
    b.fix("교열_04")
    stage("교정", "tool.py apply", "tool.py proof", "tool.py glossary 추가.tsv", "tool.py fixes 작업/검토/교정.json", ready=[("작업/검토/교정.json", J(fix)), ("추가.tsv", more)])
    b.fix("교정")
    stage("출간 판정", "tool.py sample --chars 500 --add u05:9", "tool.py fixes 작업/검토/판정.json", "tool.py kinds", ready=[("작업/검토/판정.json", J(fix))])
    b.fix("판정", fix)
    b.write("작업/출간판정.md", "통과\n")
    stage("합본", "tool.py compare 작업/검토/판정.json", "tool.py apply")
    return True if not bad else " / ".join(bad)


@case("회차: 그림이 있는 책이면 바로잡아 둔 그림 목록도 받는다")
def _(s):
    b = five(s, 4)
    b.write("그림/목록.tsv", "번호\t쪽\n")
    far, _ = away(b)
    return os.path.exists(os.path.join(far.dir, "그림/목록.tsv")) or "그림/목록.tsv를 받지 않는다"


@case("회차: 교정에서 시험 삼아 짤 때도 참고문헌을 받으라고 한다")
def _(s):
    b = five(s)
    for n in (1, 2, 3, 4):
        for k in ("편집", "2교", "교열"):
            b.fix(f"{k}_{n:02d}")
    _, todo = away(b)
    return hurt(todo, "할 일: 교정" in todo and "참고문헌" in todo)


@case("회차: 두 조각으로 올라간 원고를 하나로 이어 검수자에게 줄 수 있다")
def _(s):
    b = Book(s, [("[p. 1]\n\nA.\n\n[p. 2]\n\nB.", None)])
    b.write("작업/u01_1.md", "[p. 1]\n\n가.\n")
    b.write("작업/u01_2.md", "[p. 2]\n\n나.\n")
    t = b.final()
    return hurt(t, "가." in t and "나." in t and "원고/uNN.md" in b.read("실행_지시문.md"))


@case("회차: 요약은 용어집 뒤에 쓴다(요약이 있으면 단위가 끝난 것이다)")
def _(s):
    t = Book(s, [("[p. 1]\n\nA.", None)]).read("실행_지시문.md")
    up = re.search(r"^\d\. (?:원고를 )?올린다\. (.*)$", t, re.M).group(1)
    return hurt(up, t.index("glossary 추가.tsv로") < t.index("요약/<uNN>.md를 쓴다") and up.index("용어집") < up.index("요약/"))


# ───────── 새는 곳: 같은 일을 두 번 하거나, 볼 까닭이 없는 것을 보게 하지 않는다 ─────────
@case("고침 대조: 한 문단에 고침이 여럿이면 문단은 한 번만 보이고, 고침과 까닭은 하나도 빠지지 않는다")
def _(s):
    src, ko = para(4)
    b = Book(s, [(f"[p. 1]\n\n{src}\n\nA short one.", f"[p. 1]\n\n{ko}\n\n짧은 문단이다.")])
    b.write("교열/01.json", json.dumps([{"file": "u01.md", "old": o, "new": n, "why": w} for o, n, w in
            (("천천히 아주 조심스럽게", "천천히, 조심스럽게", "까닭하나"), ("잘못된 물음을 던졌다고", "물음을 잘못 던졌다고", "까닭둘"), ("짧은 문단이다", "문단이 짧다", "까닭셋"), ("아주 조심스럽게 긋는", "조심스레 긋는", "까닭넷"))], ensure_ascii=False))
    out = b.run("tool.py compare 교열/01.json")
    all_in = all(x in out for x in ("천천히, 조심스럽게", "물음을 잘못 던졌다고", "문단이 짧다", "조심스레 긋는", "까닭하나", "까닭둘", "까닭셋", "까닭넷", "4곳을 보였다"))
    return hurt(out, all_in and out.count(E[3]) == 2)          # 넷째는 첫째와 자리가 겹쳐 문단을 따로 보인다


@case("고침 대조: 이미 적용한 고침도 묶어서 보이고, 주에 든 고침은 그 주와 맞댄다")
def _(s):
    b = Book(s, [("[p. 1]\n\nOne thing.¹ Another thing.\n\n[^1]: The note says so.", "[p. 1]\n\n한 가지다.¹ 다른 것이다.\n\n[^1]: 주가 그렇게 말한다.")])
    b.fix("u01", {"old": "한 가지다", "new": "하나의 일이다"}, {"old": "다른 것이다", "new": "그것과는 딴판이다"}, {"old": "주가 그렇게 말한다", "new": "주에 그렇게 적혀 있다"})
    out = b.run("tool.py compare 작업/검토/u01.json")
    return hurt(out, "3곳을 보였다" in out and "주 1" in out and "The note says so." in out and out.count("고치기 전: ") == 3)


@case("화면: 화면 한도를 넘는 출력은 잘리지 않게 파일로 적고 그 자리를 알린다")
def _(s):
    U = [unit([para(5, i) for i in range(6)], 1 + 6 * j) for j in range(4)]
    b = Book(s, U)
    b.write("교열/01.json", json.dumps([{"file": f"u{j + 1:02d}.md", "old": "X" * 60, "new": "Y", "why": "자리 없음"} for j in range(4) for _ in range(150)], ensure_ascii=False))
    out = b.run("tool.py compare 교열/01.json")
    if len(out.encode()) > 30000:
        return f"출력이 {len(out.encode()):,}바이트다. 뒤가 잘린다"
    m = re.search(r"(출력/\S+\.txt)", out)
    return hurt(out, m and b.read(m.group(1)).count("→ 'Y'") == 600)


@case("일관성: 성만 적은 이름과 활용한 말은 걸리지 않는다")
def _(s):
    b = Book(s, [("[p. 1]\n\nMartin Fenwick was forced to disavow it.", "[p. 1]\n\n펜윅은 그것을 부인할 수밖에 없었다.")])
    b.write("작업/용어집_01.tsv", HEAD + "Martin Fenwick\t\t마틴 펜윅\t이름\t\t관용\t\t\ndisavow\t\t부인하다\t용어\t\t관용\t\t\n")
    out = b.run("tool.py consistency")
    return hurt(out, "후보 0개" in out)


@case("일관성: 정말 다르게 옮긴 말은 잡는다(다른 이름, 다른 말, ‘정치적인 것’과 ‘정치’, ‘구성적’과 ‘구성’)")
def _(s):
    b = Book(s, [("[p. 1]\n\nMartin Fenwick says the ritual and the political are constitutive.", "[p. 1]\n\n펜위크는 의식과 정치가 그 구성에서 본질을 이룬다고 말한다.")])
    b.write("작업/용어집_01.tsv", HEAD + "Martin Fenwick\t\t마틴 펜윅\t이름\t\t관용\t\t\nritual\t\t의례\t용어\t\t관용\t\t\nthe political\t\t정치적인 것\t용어\t\t관용\t\t\nconstitutive\t\t구성적\t용어\t\t관용\t\t\n")
    out = b.run("tool.py consistency")
    return hurt(out, "후보 4개" in out and "u01" in out)


@case("교열: 앞뒤가 안 맞는 문장을 고치지 않고 넘기면, 편집자가 원문과 나란히 본다. 제안만 있는 예전 꼴도 읽는다")
def _(s):
    b = Book(s, [("[p. 1]\n\n" + E[1] + "\n\n" + E[2], "[p. 1]\n\n" + K[1].replace("주장하지 않고", "주장하고") + "\n\n" + K[2])])
    bad = K[1].replace("주장하지 않고", "주장하고")
    b.write("작업/부분/교열제안_01.json", json.dumps({"fixes": [{"file": "u01.md", "old": "자리의 변화이며", "new": "자리가 바뀐 것이며", "why": "까닭하나"}], "앞뒤가 안 맞는 곳": [{"file": "u01.md", "문장": bad, "까닭": "바로 뒤에서 논박이 아니라고 한다"}]}, ensure_ascii=False))
    out = b.run("tool.py compare 작업/부분/교열제안_01.json")
    b.write("옛꼴.json", json.dumps([{"file": "u01.md", "old": "자리의 변화이며", "new": "자리가 바뀐 것이며", "why": "까닭하나"}], ensure_ascii=False))
    old = b.run("tool.py compare 옛꼴.json")
    say = b.read("절차_편집.md")
    return hurt(out + old, E[1] in out and "앞뒤가 안 맞는 곳" in out and "바로 뒤에서 논박이 아니라고 한다" in out and "자리가 바뀐 것이며" in out and "2곳을 보였다" in out and "1곳을 보였다" in old and "고치지 말고 따로 적는다" in say)


@case("한 번에 보기: before와 after가 따로 부르던 명령과 똑같은 것을 보인다")
def _(s):
    b = five(s)
    if "before" not in b.read("tool.py"):
        return "그 명령이 없다"
    one, two = b.run("tool.py before u05"), b.run("tool.py after u05")
    parts = [(one, x) for x in ("terms u05", "repeats u05", "kinds")] + [(two, x) for x in ("flags u05", "check u05")]
    lost = [x for whole, x in parts if b.run("tool.py " + x).strip() not in whole]
    return True if not lost else "빠진 것: " + ", ".join(lost)


@case("끊김: 원고는 검수를 기다리지 않고 올린다. 검수하다 끊기면 다음 회차는 검수부터 한다")
def _(s):
    b = five(s)
    os.remove(os.path.join(b.dir, "작업/검토/u05.json"))
    _, todo = away(b)
    t = b.read("실행_지시문.md")
    t = t[t.index("## 2. 번역과 검수"):]
    up, rev = re.search(r"^\d\. (?:원고를 )?올린다", t, re.M), re.search(r"^\d\. 검수자를 띄운다", t, re.M)
    return hurt(todo, "할 일: 검수 | u05" in todo) if up.start() < rev.start() else "지시문이 검수가 끝난 뒤에야 원고를 올리라고 한다"


@case("끊김: 편집은 장마다 돌아와 올린다")
def _(s):
    t = Book(s, [("[p. 1]\n\nA.", None)]).read("절차_편집.md")
    return True if "돌아올 때마다" in t and "한 장을 끝낼 때마다 멈추고 알린다" in t else "맡은 장을 다 끝내야 올린다"


@case("끊김: 교열자의 제안이 올라가 있으면 다음 회차가 그것을 받아 이어서 한다")
def _(s):
    b = five(s)
    for n in (1, 2, 3, 4):
        b.fix(f"편집_{n:02d}")
        b.fix(f"2교_{n:02d}")
    b.write("작업/부분/교열제안_01.json", "[]")
    far, todo = away(b)
    return hurt(todo, "할 일: 교열" in todo and "교열제안_01.json" in todo and os.path.exists(os.path.join(far.dir, "작업/부분/교열제안_01.json")))


@case("쉬는 회차: 옮길 차례가 아니면 아무것도 받지 않는다. 편집이나 검수가 밀려 있으면 그것은 한다")
def _(s):
    b = five(s, 4)
    if "--units" not in b.read("tool.py"):
        return "쉬는 회차에도 파일을 모두 받는다"
    rest = b.run("tool.py todo --units 0")
    one = b.run("tool.py todo --units 1")
    os.remove(os.path.join(b.dir, "작업/검토/u04.json"))
    owe = b.run("tool.py todo --units 0")
    return hurt(rest + one + owe, "쉬는 차례" in rest and "받을 것: 없음" in rest and "할 일: 번역 | u05" in one and "할 일: 검수 | u04" in owe and "할 일: 번역" not in owe)


# ───────── 구글 드라이브 ─────────
def cloud(b, more=(), drop=(), token=""):
    """책 폴더를 드라이브에 올린 것처럼 목록을 지어낸다. more는 [(자리, 바이트, 올라간 차례)]. ID는 자리에서 만든다."""
    if not os.path.exists(os.path.join(b.dir, "drive.py")):
        raise RuntimeError("드라이브를 쓰는 도구가 없다")
    F = [(os.path.relpath(os.path.join(d, f), b.dir), os.path.getsize(os.path.join(d, f)), 0) for d, _, fs in os.walk(b.dir) for f in fs if not f.startswith(".") and f != "목록.json"]
    F = [x for x in F if x[0] not in drop] + list(more)
    D = sorted({"/".join(p.split("/")[:i]) for p, _, _ in F for i in range(1, p.count("/") + 1)})
    t = lambda k: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 86400 + k))
    up = lambda p: "폴더:" + os.path.dirname(p) if "/" in p else "ROOT"
    L = [{"id": "폴더:" + p, "title": os.path.basename(p), "mimeType": "application/vnd.google-apps.folder", "parentId": up(p), "createdTime": t(0)} for p in D]
    L += [{"id": f"{p}#{k}", "title": unicodedata.normalize("NFD", os.path.basename(p)), "mimeType": "text/plain", "fileSize": str(n), "parentId": up(p), "createdTime": t(k)} for p, n, k in F]
    b.write("../목록_1.json", json.dumps({"files": L, **({"nextPageToken": token} if token else {})}, ensure_ascii=False))
    return b.run("drive.py list ../목록_1.json")


def fresh(b):
    """새 대화가 빈 폴더에서 시작한다. 도구만 있다."""
    c = object.__new__(Book)
    c.skill, c.dir = b.skill, os.path.join(tempfile.mkdtemp(prefix="skilltest_"), "새 대화")
    os.makedirs(c.dir)
    for f in ("tool.py", "proof.py", "round.py", "drive.py", "목록.json", ".드라이브.json"):
        shutil.copyfile(os.path.join(b.dir, f), os.path.join(c.dir, f))
    return c


def fetch(b, c, out, tell=True):
    """need가 적은 ID대로 받는다. 이름은 받은 차례의 번호뿐이다. tell이면 크기가 같아 가리지 못한 것을 짝지어 다시 준다."""
    d = os.path.join(os.path.dirname(c.dir), "받은 것")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    P = re.findall(r"^(\S+)#\d+  ", out, re.M)
    for i, p in enumerate(P):
        shutil.copyfile(os.path.join(b.dir, p), os.path.join(d, f"blob-{i}.txt"))
    r = subprocess.run([sys.executable, "drive.py", "get", d], cwd=c.dir, capture_output=True, text=True)
    vague = [f"{d}/blob-{i}.txt={p}" for i, p in enumerate(P) if f"{p}: 크기" in r.stdout]
    if tell and vague:
        r = subprocess.run([sys.executable, "drive.py", "get", *vague], cwd=c.dir, capture_output=True, text=True)
    return r.stdout + r.stderr


@case("드라이브: 목록을 읽어 회차를 열고, 빈 폴더에서 받은 파일만으로 이번에 할 일을 시작한다")
def _(s):
    b = five(s, 4)
    one = cloud(b)
    c = fresh(b)
    top = c.run("drive.py need --top")
    got = fetch(b, c, top)
    r = c.run("round.py begin 목록.json")
    todo = c.run("tool.py todo 목록.json --units 1")
    got += fetch(b, c, todo)
    again = c.run("tool.py todo 목록.json --units 1")
    same = all(c.read(p) == b.read(p) for p in ("작업/u04.md", "원문/u05.txt", "작업/용어집_00.tsv", "책.json"))
    return hurt(one + top + got + r + todo + again, "R001" in r and "할 일: 번역 | u05" in todo and "작업/u04.md#0  작업/u04.md" in todo and "받을 것: 없음" in again and same)


@case("드라이브: 목록을 끝까지 받지 않았으면 멈추고, 이어 받을 값을 알려 준다")
def _(s):
    b = five(s, 4)
    cut = cloud(b, token="다음쪽")
    code = b.code
    b.write("../목록_2.json", json.dumps({"files": []}))
    whole = b.run("drive.py list ../목록_1.json ../목록_2.json")
    return hurt(cut + whole, code and "pageToken: 다음쪽" in cut and not b.code and "목록.json" in whole)


@case("드라이브: 같은 이름이 둘이면 먼저 올라간 것을 쓰고, 나중에 연 대화는 비켜난다")
def _(s):
    b = five(s, 4)
    out = cloud(b, [("작업/진행/R001_시작.json", 17, 5), ("작업/진행/R001_시작.json", 17, 9), ("작업/u04.md", 99999, 7)])
    a, z = b.run("drive.py won 작업/진행/R001_시작.json#5 ../목록_1.json"), None
    ok = not b.code
    z = b.run("drive.py won 작업/진행/R001_시작.json#9 ../목록_1.json")
    os.remove(os.path.join(b.dir, "작업/u04.md"))
    need = b.run("drive.py need 작업/u04.md")
    return hurt(out + a + z + need, "이름이 겹친" in out and ok and b.code == 0 and z.startswith("비켜난다") and "작업/u04.md#0" in need)


@case("드라이브: 옛판 폴더와 구글 문서로 바뀐 파일은 책의 파일로 세지 않는다")
def _(s):
    b = five(s, 3)
    out = cloud(b, [("옛판/작업/u05.md", 500, 3), ("옛판/tool.py", 500, 3)])
    d = json.loads(open(os.path.join(os.path.dirname(b.dir), "목록_1.json"), encoding="utf-8").read())
    d["files"].append({"id": "문서", "title": "u04.md", "mimeType": "application/vnd.google-apps.document", "parentId": "폴더:작업", "createdTime": "2026-01-01T00:00:00Z"})
    b.write("../목록_1.json", json.dumps(d, ensure_ascii=False))
    out += b.run("drive.py list ../목록_1.json")
    todo = b.run("tool.py todo 목록.json --units 1")
    return hurt(out + todo, "구글 문서로 바뀌어" in out and "작업/u04.md" in out and "번역 3/5단위" in todo and "할 일: 번역 | u04" in todo)


@case("드라이브: 크기가 같은 파일이 여럿이면 짐작하지 않고 묻고, 모자라게 온 파일은 넣지 않는다")
def _(s):
    b = five(s, 4)
    b.write("작업/요약/u01.md", "# u01\n가\n")
    b.write("작업/요약/u02.md", "# u02\n나\n")
    cloud(b)
    c = fresh(b)
    out = fetch(b, c, c.run("drive.py need 작업/요약/u01.md 작업/요약/u02.md"), tell=False)
    asked = "여럿이다" in out and not os.path.exists(os.path.join(c.dir, "작업/요약/u01.md"))
    d = os.path.join(os.path.dirname(c.dir), "u01")
    shutil.copyfile(os.path.join(b.dir, "작업/요약/u01.md"), d)
    out += c.run(f"drive.py get {d}=작업/요약/u01.md")
    with open(d, "a") as f:
        f.write("더")
    out += c.run(f"drive.py get {d}=작업/요약/u02.md")
    return hurt(out, asked and c.read("작업/요약/u01.md") == b.read("작업/요약/u01.md") and not os.path.exists(os.path.join(c.dir, "작업/요약/u02.md")) and c.code)


@case("드라이브: 묶음에서 드라이브에 있는 것만 꺼내고, 그 뒤에 생긴 것은 따로 받는다. 받은 파일을 덮지 않는다")
def _(s):
    b = five(s, 4)
    b.write("작업/올리지 못한 것.md", "끊긴 글")
    cloud(b)
    p = b.run("drive.py pack R001")
    z = re.search(r"묶음/\S+\.zip", p).group(0)
    b.write("작업/검토/교열_09.json", '{"fixes": []}')
    cloud(b, drop=("작업/올리지 못한 것.md",))
    few = b.run("drive.py pack R002")
    c = fresh(b)
    c.write("책.json", b.read("책.json"))
    top = c.run("drive.py need --top")
    got = fetch(b, c, top)
    rest = c.run("drive.py need 작업/u01.md 작업/검토/교열_09.json")
    return hurt(p + few + top + got + rest, z in top and top.count("#") == 1 and "올릴 것이 없다" in few and c.read("작업/u01.md") == b.read("작업/u01.md") and not os.path.exists(os.path.join(c.dir, "작업/올리지 못한 것.md"))
                and "작업/u01.md" not in rest and "교열_09.json#0" in rest)


@case("드라이브: 올릴 값을 폴더마다 적고, 이미 있는 것은 올리지 않게 한다")
def _(s):
    b = five(s, 4)
    cloud(b)
    b.write("작업/검토/교열_09.json", '{"fixes": []}')
    b.write("합본.pdf", "%PDF")
    out = b.run("drive.py put 작업/검토/교열_09.json 합본.pdf 작업/u01.md")
    miss = b.run("drive.py put 그림/목록.tsv") if not b.write("그림/목록.tsv", "x") else ""
    return hurt(out + miss, "parentId: 폴더:작업/검토" in out and "parentId: ROOT" in out and "application/pdf" in out and "작업/u01.md: 이미 있다" in out and "폴더 그림/가 없다" in miss)


@case("할 일: 도구가 가리키는 검수의 단계 번호가 지시문의 번호와 같다")
def _(s):
    b = five(s, 4)
    os.remove(os.path.join(b.dir, "작업/검토/u04.json"))
    m = re.search(r"의 2에서 (\d)–(\d)", b.run("tool.py todo --units 0"))
    t = b.read("실행_지시문.md").split("## 2. 번역과 검수")[1]
    return m and t.split(f"\n{m.group(1)}. ")[1].startswith("검수자를 띄운다") and "올린다" in t.split(f"\n{m.group(2)}. ")[1].split("\n")[0] or f"번호가 어긋난다: {m and m.group(0)}"


@case("드라이브: 지시문이 드라이브의 목록과 받기, 겹침 막기를 말하고, 드롭박스로 하던 책의 길도 남아 있다")
def _(s):
    env, sch = (open(os.path.join(s, "assets", f), encoding="utf-8").read() for f in ("environment.md", "schedule.md"))
    return all(w in env for w in ("구글 드라이브로 시작할 때", "드롭박스로 시작할 때", "drive.py won", "tool.py get", "disableConversionToGoogleType")) and all(w in sch for w in ("in ancestors", "drive.py won")) or "안내가 없다"


# ───────── 회차를 열고 닫기 ─────────
def rounds(s):
    b = five(s)
    if not os.path.exists(os.path.join(b.dir, "round.py")):
        raise RuntimeError("회차를 여는 도구가 없다")
    return b


def seen(b, files):
    """커넥터의 목록. files는 {작업/ 아래의 경로: 몇 분 전에 올렸나}"""
    T = lambda m: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - m * 60))
    b.write("목록.json", json.dumps({"entries": [{"object_type": "file", "path_display": "/번역/책/작업/" + f, "modified_time": T(m)} for f, m in files.items()]}, ensure_ascii=False))
    return b.run("round.py begin 목록.json")


@case("겹침: 앞 회차가 아직 돌고 있으면 비켜나고, 끊긴 지 오래면 이어받는다")
def _(s):
    b = rounds(s)
    busy = seen(b, {"진행/R001_시작.json": 200, "u05.md": 20})           # 시작한 지는 오래여도 방금 원고를 올렸다
    code = b.code
    cut = seen(b, {"진행/R001_시작.json": 300, "u05.md": 200})
    return hurt(busy + cut, code and busy.startswith("비켜난다") and not b.code and "R002" in cut and "끊긴 회차: R001" in cut)


@case("겹침: 닫은 회차 뒤에는 곧바로 다음 회차를 연다. 끝난 책이면 비켜난다")
def _(s):
    b = rounds(s)
    one = b.run("round.py begin") + b.run("round.py end")
    two = b.run("round.py begin")
    ok = not b.code and "R002" in two and "R001_끝.json" in one
    done = b.run("round.py end --done")
    last = b.run("round.py begin")
    return hurt(one + two + done + last, ok and "끝남.json" in done and b.code and last.startswith("비켜난다"))


@case("막힘: 아무것도 올리지 못하고 끊긴 회차가 셋 잇달으면 한 번만 알리고 멈춘다. 조금이라도 나아갔으면 멈추지 않는다")
def _(s):
    b = rounds(s)
    F = {"진행/R001_시작.json": 900, "진행/R002_시작.json": 600, "진행/R003_시작.json": 300}
    moved = seen(b, dict(F, **{"부분/u05_1.md": 500}))                  # R002가 부분 파일을 올렸다
    ok = not b.code
    stuck = seen(b, dict(F, **{"u04.md": 1000}))
    again = seen(b, dict(F, **{"u04.md": 1000, "진행/막힘_R003.json": 100}))
    b.run("round.py begin 목록.json --force")
    return hurt(moved + stuck + again, ok and stuck.startswith("막혔다") and again.startswith("비켜난다") and not b.code)


@case("지침 보강: 규칙은 더할 수만 있고, 다음 회차는 마지막 판을 받아 쓴다")
def _(s):
    b = five(s, 4)
    if "guide" not in b.read("tool.py"):
        return "그 명령이 없다"
    law = b.read("번역지침.md")
    b.write("새지침.md", law.replace("11. some,", "11. only,", 1))
    no = b.run("tool.py guide 새지침.md")
    code = b.code
    line = next(l for l in law.split("\n") if l.startswith("11. some,"))
    b.write("새지침.md", law.replace(line, line + " nothing도 그렇다(u04 뒤에 넣었다, 2026-12-28).", 1))
    yes = b.run("tool.py guide 새지침.md")
    b.write("번역지침.md", law)                                     # 새 환경은 맨 위의 처음 판을 받는다
    far, todo = away(b)
    again = far.run("tool.py todo 목록.json")
    return hurt(no + yes + todo, code and "고치거나 뺐다" in no and "번역지침_02.md" in yes and b.read("작업/번역지침_01.md") == law and "번역지침_02.md" in todo and "nothing도 그렇다" in far.read("번역지침.md"))


@case("하나의 파이프라인: 하던 책을 스킬의 판으로 맞추면 도구와 지시문은 같아지고, 채운 제목과 번역지침은 남는다")
def _(s):
    b = five(s, 4)
    b.run("tool.py init --title 시험 --author 지은이 --source 서지 --folder /번역/책")
    b.write("번역지침.md", b.read("번역지침.md") + "\n- 이 책의 규칙\n")
    b.write("절차_편집.md", "옛 절차\n")
    r = subprocess.run([sys.executable, os.path.join(s, "scripts", "tool.py"), "start", b.dir, "--update"], capture_output=True, text=True)
    if r.returncode:
        return "맞추는 방법이 없다"
    say = re.search(r"파이프라인 (\S+)판", b.run("tool.py todo"))
    head = re.search(r"^판: (\S+)$", open(os.path.join(s, "SKILL.md"), encoding="utf-8").read(), re.M)
    return hurt(r.stdout, "옛 절차" not in b.read("절차_편집.md") and "이 책의 규칙" in b.read("번역지침.md") and "책 폴더: /번역/책" in b.read("실행_지시문.md") and "『시험』" in b.read("실행_지시문.md") and say and head and say.group(1) == head.group(1))


@case("검수: 문장 대조와 논증 되짚기를 모두 하고, 몇 명이 볼지는 시험 번역으로 잰 값을 따른다")
def _(s):
    t, e = (open(os.path.join(s, f), encoding="utf-8").read() for f in ("assets/run.md", "references/estimate.md"))
    return True if all(x in t for x in ("(가) 문장 대조", "(나) 논증 되짚기", "`reviews`가 1이면 한 명이 (나)를 먼저, (가)를 나중에 하고, 2면 두 명을 동시에", "통설과 갈리는 주장")) and "놓친 잘못" in e else "검수 방법이 바뀌었다"


@case("2교: 1교를 되풀이하지 않고 책 전체를 원문과 맞댄다. todo는 요약을 모두 받게 하고, 1교는 맡은 장의 것만 받게 한다")
def _(s):
    t = open(os.path.join(s, "assets/edit.md"), encoding="utf-8").read()
    two = t[t.index("## 편집 2교"):t.index("## 교열")]
    b = Book(s, [unit([para(2, i)], i) for i in (1, 2)], ["1장", "2장"])
    F = ["작업/u01.md", "작업/u02.md", "작업/용어집_00.tsv", "작업/요약/u01.md", "작업/요약/u02.md", "작업/검토/u01.json", "작업/검토/u02.json", "작업/검토/편집_01.json"]
    b.write("견적/설정_01.json", json.dumps({"run": {"edit_batch_units": 1, "edit_passes": 2}}))
    def todo(more):
        d = tempfile.mkdtemp()
        shutil.copytree(b.dir, d + "/책")                      # 원고와 요약을 아직 받지 않은 회차
        shutil.rmtree(d + "/책/작업")
        os.makedirs(d + "/책/작업")
        with open(d + "/목록.json", "w", encoding="utf-8") as f:
            json.dump({"entries": [{"path_display": "/책/" + x} for x in F + more]}, f, ensure_ascii=False)
        r = subprocess.run([sys.executable, "tool.py", "todo", d + "/목록.json"], cwd=d + "/책", capture_output=True, text=True)
        return r.stdout + r.stderr
    one, last = todo([]), todo(["작업/검토/편집_02.json"])
    need = lambda x: re.search(r"작업/요약/ ([^|\n]*)", x)
    got = [need(x) and need(x).group(1).split() for x in (one, last)]
    return hurt(str(got) + one + last, "똑같이 하되" not in two and "처음부터 끝까지 문단마다 맞댄다" in two and "할 일: 편집 |" in one and "할 일: 편집 2교 |" in last and got == [["u02.md"], ["u01.md", "u02.md"]])


@case("가벼움: 회차마다 토큰이나 시간을 재라고 하지 않는다")
def _(s):
    t = "".join(open(os.path.join(s, "assets", f), encoding="utf-8").read() for f in ("run.md", "edit.md", "finish.md", "schedule.md"))
    return True if "토큰 네 수" not in t and "--tokens" not in t and "record.py" not in t else "회차마다 재는 일이 남아 있다"


@case("노력 단계: 환경.md 한 곳에서 정하고, 지시문은 스스로 가장 높은 것을 고르라고 하지 않는다")
def _(s):
    t = "".join(open(os.path.join(d, f), encoding="utf-8").read() for d, _, fs in os.walk(s) for f in fs if f.endswith(".md"))
    env = open(os.path.join(s, "assets/environment.md"), encoding="utf-8").read()
    return hurt(env[:300], '"노력 단계": ' in env and "가장 높은 것으로 한다" not in t)


@case("노력 단계: 일마다 달리 정하고, todo가 보여 준다. 예전처럼 하나만 적어도 된다")
def _(s):
    b = Book(s, [("[p. 1]\n\nA.", None)])
    z = b.run("tool.py todo")                  # 사용자가 정한 값
    if not all(x in z for x in ("기본 high", "원서 검토 max", "통독 max", "번역어 조사 max", "심판 xhigh", "번역 high", "검수 xhigh", "편집 2교 max", "원문 확인 xhigh", "출간 판정 max", "합본 medium", "결산 xhigh")):
        return "정한 값과 다르다: " + z
    b.write("환경.md", b.read("환경.md").replace('"검수": "xhigh"', '"검수": ["xhigh", "max"]'))
    a = b.run("tool.py todo")
    b.write("견적/설정_01.json", json.dumps({"run": {"review_effort": "max"}}))
    c = b.run("tool.py todo")
    b.write("환경.md", re.sub(r'"노력 단계": .*,\n', '"노력 단계": "high",\n', b.read("환경.md")))
    os.remove(os.path.join(b.dir, "견적/설정_01.json"))
    d = b.run("tool.py todo")
    return hurt(a + c + d, "검수 xhigh와 max 가운데" in a and "출간 판정 max" in a and "검수 max" in c and "기본 high, 검수 high" in d)


DUEL = [K[1].replace("주장하지 않고", "주장하고"), K[2].replace("논박이 아니라", "논박이며")]          # 초고에 심은 잘못 둘


def duel(s):
    src = "[p. 1]\n\n# One\n\n" + E[0] + " " + E[1] + "\n\n" + E[2] + " " + E[3] + "¹\n\n[^1]: " + E[4]
    ko = "[p. 1]\n\n# 하나\n\n" + K[0] + " " + DUEL[0] + "\n\n" + DUEL[1] + " " + K[3] + "¹\n\n[^1]: " + K[4]
    b = Book(s, [(src, ko)])
    f = lambda old, new: {"old": old, "new": new, "source": "", "kind": "오역", "meaning": True, "why": "까닭"}
    b.write("검수/u01_갑.json", json.dumps([f("주장하고", "주장하지 않고"), f("앞선 논쟁에서", "이전 논쟁에서")], ensure_ascii=False))
    b.write("검수/u01_을.json", json.dumps([f("틀렸다고 주장하고", "틀렸다고 주장하지 않고"), f("논박이며", "논박이 아니라")], ensure_ascii=False))
    return b


@case("견주기: 두 검수의 고침을 문장마다 모으고, 누가 한 것인지 가리고, 고른 것을 하나로 모은다")
def _(s):
    b = duel(s)
    if "duel" not in b.read("tool.py"):
        return "그 명령이 없다"
    out = b.run("tool.py duel u01")
    t = b.read("견주기/u01.md") if "3자리" in out else ""
    if not t or re.search("갑|을:|xhigh|max", t) or E[4] not in t or "주 1" not in t or "【[^" in t:
        return "나온 글: " + out + t[-300:]
    part = re.split(r"■ \d+\. ", t)[1:]
    side = lambda i, w: next(k for k in (1, 2) if re.search(rf"고침 {k}: '{w}'", part[i]))
    A = [{"자리": 1, "뜻 잘못": [{"무엇": "부정", "바로잡은 고침": [1, 2]}], "틀린 고침": [], "쓸 고침": [side(0, "주장하고")]},
         {"자리": 2, "뜻 잘못": [{"무엇": "부정", "바로잡은 고침": [side(1, "논박이며")]}], "틀린 고침": [], "쓸 고침": [side(1, "논박이며")]}]
    b.write("견주기/u01_답.json", json.dumps(A, ensure_ascii=False))
    miss = b.run("tool.py duel u01 --score")
    b.write("견주기/u01_답.json", json.dumps(A + [{"자리": 3, "뜻 잘못": [], "틀린 고침": [side(2, "앞선 논쟁에서")], "쓸 고침": []}], ensure_ascii=False))
    out = b.run("tool.py duel u01 --score") + b.run("tool.py fixes 검수/u01_모음.json --out 작업/검토/u01.json")
    end = b.final()
    return hurt(miss + out + end, "자리: 3" in miss and "둘 다 1, 갑만 0, 을만 1" in out and "갑이 틀리게 고침 1, 을이 틀리게 고침 0" in out and K[1] in end and K[2] in end and K[4] in end)


@case("견주기: 센 것으로 검수의 노력 단계를 정한다. 크게 다르면 높은 것, 아니면 낮은 것, 사이면 세 단위를 더 본다")
def _(s):
    b = duel(s)
    if "duel" not in b.read("tool.py"):
        return "그 명령이 없다"
    vol = dict(file="x", pages=1, mode="", lang="en", body_pages=100, chars=200000, skipped_index_pages=0, skipped_bibliography_chars=0)
    b.write("견적/세기.json", json.dumps(dict(volumes=[vol], chars=200000, body_pages=100, lang="en", small_share=0, other_share=0, sentence_words=20, read_quality=1, rescan=False, notes=[])))
    b.run("estimate.py plan --density 2 --plan pro")
    env, R = b.read("환경.md"), {f"u0{i}": {"둘 다": 2, "갑만": 1, "을만": 1, "둘 다 놓침": 0, "갑이 틀리게 고침": 0, "을이 틀리게 고침": 0, "글자": 20000} for i in (1, 2, 3)}
    b.write("견주기/결과.json", json.dumps(R, ensure_ascii=False))
    out = b.run("estimate.py pilot --duel")                      # 하나로 정해 두었으면 그대로 두고, 검수 횟수와 단위만 정한다
    x = json.loads(b.read("견적/설정_02.json"))
    if (x["run"]["review_effort"], x["pilot"]["second"]) != ("xhigh", 3):
        return "정해 둔 단계가 바뀐다: " + str(x["run"])
    os.remove(os.path.join(b.dir, "견적/설정_02.json"))
    b.write("환경.md", env.replace('"검수": "xhigh"', '"검수": ["xhigh", "max"]'))
    got = []
    for one, two, wrong, n in ((1, 5, 0, 3), (2, 2, 0, 3), (1, 3, 0, 3), (2, 4, 0, 6), (1, 4, 2, 3)):
        R = {f"u{i:02d}": {"둘 다": 0, "갑만": 0, "을만": 0, "둘 다 놓침": 0, "갑이 틀리게 고침": 0, "을이 틀리게 고침": 0, "글자": 20000} for i in range(1, n + 1)}
        R["u01"].update({"둘 다": 4, "갑만": one, "을만": two, "을이 틀리게 고침": wrong})
        b.write("견주기/결과.json", json.dumps(R, ensure_ascii=False))
        out = b.run("estimate.py pilot --duel")
        p = os.path.join(b.dir, "견적/설정_02.json")
        if os.path.exists(p):
            x = json.loads(b.read("견적/설정_02.json"))
            got.append((x["run"]["review_effort"], x["pilot"]["first"], x["pilot"]["second"]))
            shows = b.run("tool.py todo")
            if f"검수 {got[-1][0]}" not in shows:
                return "todo에 나오지 않는다: " + shows
            os.remove(p)
        else:
            got.append("더 본다" if "가르기 어렵다" in out else out[-200:])
    return hurt(str(got), got == [("max", 9, 1), ("xhigh", 6, 2), "더 본다", ("xhigh", 6, 4), "더 본다"])


# ───────── 파일과 지시문 ─────────
@case("파일: 책 폴더에 올리는 것이 모두 한 번에 올릴 수 있는 크기다(64,000바이트 안)")
def _(s):
    b = Book(s, [("[p. 1]\n\nA.", None)])
    big = {f: os.path.getsize(os.path.join(b.dir, f)) for f in os.listdir(b.dir) if os.path.isfile(os.path.join(b.dir, f))}
    big = {f: n for f, n in big.items() if n > 64000}
    return True if not big else f"넘는 것: {big}"


@case("파일: 환경.md만 고치면 요금제와 판권면의 이름이 바뀐다")
def _(s):
    b = Book(s, [("[p. 1]\n\nA.", None)])
    if not os.path.exists(os.path.join(b.dir, "환경.md")):
        return "환경.md가 없다"
    t = b.read("환경.md")
    m = re.search(r"^```json\n(.*?)^```", t, re.M | re.S)
    d = json.loads(m.group(1))
    d.update({"옮긴이": "다른 AI", "요금제": {"plus": ["플러스", 100.0, 7.0]}, "요금제 찾기": {**d["요금제 찾기"], "명령": []}})
    b.write("환경.md", t[:m.start(1)] + json.dumps(d, ensure_ascii=False) + "\n" + t[m.end(1):])
    out = b.run("estimate.py plan -h")
    code = open(os.path.join(b.dir, "typeset.py"), encoding="utf-8").read()
    return hurt(out, "{auto,plus}" in out and "Claude" not in code)


@case("파일: 무료 요금제라는 답을 프로로 넘기지 않고 견적서에 적는다")
def _(s):
    b = Book(s, [("[p. 1]\n\nA.", None)])
    if not os.path.exists(os.path.join(b.dir, "환경.md")):
        return "환경.md가 없다"
    b.write("환경.md", b.read("환경.md").replace('["claude", "auth", "status"]', json.dumps([sys.executable, "-c", "print('{\"subscriptionType\": \"free\"}')"])))
    vol = dict(file="x", pages=1, mode="", lang="en", body_pages=100, chars=200000, skipped_index_pages=0, skipped_bibliography_chars=0)
    b.write("견적/세기.json", json.dumps(dict(volumes=[vol], chars=200000, body_pages=100, lang="en", small_share=0, other_share=0, sentence_words=20, read_quality=1, rescan=False, notes=[])))
    out = b.run("estimate.py plan --density 2")
    return hurt(out, "‘free’" in out)


@case("지시문: 적힌 명령과 가리키는 파일이 모두 있다")
def _(s):
    docs, bad = {}, []
    for d, _, fs in os.walk(s):
        for f in fs:
            if f.endswith(".md") and "tests" not in d:
                docs[f] = open(os.path.join(d, f), encoding="utf-8").read()
    have = {t: set(re.findall(r"\{([^{}]*)\}", subprocess.run([sys.executable, os.path.join(s, "scripts", t + ".py"), "zzz"], capture_output=True, text=True).stderr)[0:1] or []) for t in ("tool", "estimate")}
    for f, t in docs.items():
        for tool, cmd in re.findall(r"python3 (?:<스킬 폴더>/scripts/)?(tool|estimate|round)\.py ([a-z]+)", t):
            r = subprocess.run([sys.executable, os.path.join(s, "scripts", tool + ".py"), cmd, "-h"], capture_output=True, text=True)
            if r.returncode:
                bad.append(f"{f}: {tool}.py {cmd}")
        bad += [f"{f}: {x}" for x in re.findall(r"`((?:references|assets|scripts)/[\w.]+)`", t) if not os.path.exists(os.path.join(s, x))]
        bad += [f"{f}: {x}" for x in re.findall(r"`((?:storage|figures|estimate|setup|scripture)\.md)`", t) if x not in docs]
        if "environment.md" in docs:
            bad += [f"{f}: 환경.md의 ‘{x}’" for x in re.findall(r"환경\.md(?:의|에서)?,? ?(?:그 )?‘([^’]+)’", t) if f"# {x}\n" not in docs["environment.md"] and f'"{x}":' not in docs["environment.md"]]          # 절의 제목이거나 ‘도구가 읽는 값’의 칸이다
    return True if not bad else "없는 것: " + ", ".join(sorted(set(bad))[:8])


# ───────── 견적과 합본 ─────────
def lib(*names):
    if [n for n in names if importlib.util.find_spec(n) is None]:
        raise Skip("weasyprint, pymupdf, lxml이 없다")


@case("견적: 세고, 어림하고, 확정하고, 다시 잰다")
def _(s):
    lib("weasyprint")
    if not shutil.which("pdftotext"):
        raise Skip("poppler가 없다")
    import weasyprint
    b = Book(s, [("[p. 1]\n\nA.", None)])
    weasyprint.HTML(string="<style>@page{size:152mm 225mm;margin:20mm}</style>" + "".join(f"<p>{para(9, i)[0]}</p>" for i in range(160))).write_pdf(os.path.join(b.dir, "원서.pdf"))
    for c in ("count 원서.pdf", "plan --density 2 --plan pro", "pilot --chars 51000 --first 9 --second 4 --minutes 200", "recheck --name 1장 --chars 88000 --units 5 --escaped 10", "turn --index 3"):
        out = b.run("estimate.py " + c)
        if b.code:
            return f"{c}: {out[-160:]}"
    r = json.loads(b.read("견적/설정_03.json"))["run"]
    return hurt(str(r), (r["unit_chars"], r["reviews"], r["edit_passes"]) == (18000, 2, 2))


@case("합본: 긴 주가 겹치고 이어져도 글자가 빠지지 않고, 판권면에 옮긴 이름이 찍힌다")
def _(s):
    lib("weasyprint", "pymupdf", "lxml")
    import pymupdf
    n, src, ko = 0, [], []
    for p in range(1, 9):
        a, k = para(6, p)
        n += 2
        x, y = para(14, p)[1], para(9, p + 1)[1]
        sup = [str(i).translate(str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")) for i in (n - 1, n)]
        src.append(f"[p. {p}]\n\n{a}{sup[0]}\n\n{a}{sup[1]}\n\n[^{n - 1}]: Note.\n[^{n}]: Note.")
        ko.append(f"[p. {p}]\n\n{k}{sup[0]}\n\n{k}{sup[1]}\n\n[^{n - 1}]: {x}\n[^{n}]: {y}")
    b = Book(s, [("# One\n\n" + "\n\n".join(src), "# 첫째 장 (One)\n\n" + "\n\n".join(ko))])
    out = b.run("typeset.py 합본.pdf --names 아무개")
    if b.code:
        return out[-200:]
    pdf = pymupdf.open(os.path.join(b.dir, "합본.pdf"))
    text = "".join(re.sub(r"[^가-힣]", "", "".join(z["text"] for l in d.get("lines", []) for z in l["spans"])) for p in pdf for d in p.get_text("dict")["blocks"])
    want = sum(len(re.findall("[가-힣]", re.sub(r"^\[p\..*$", "", t, flags=re.M))) for t in ko)
    return hurt(out, len(text) >= want and "번역·조판: " in "".join(p.get_text() for p in pdf) and "깨진" not in out and "겹친다" not in out)


# ───────── 본문 앞뒤의 쪽 ─────────
def around(s, toc=" --toc 3"):
    """책 소개, 속표지, 차례, 필자 소개, 본문 두 쪽, 색인, 책 끝의 저자 소개가 있는 원서와, 앞뒤 쪽까지 옮긴 책"""
    lib("weasyprint", "pymupdf", "lxml")
    import weasyprint
    at = lambda y, size, h, w=330: f'<div style="position:absolute;left:57pt;top:{y}pt;width:{w}pt;font-size:{size}pt;line-height:{size * 1.2}pt;text-align:justify">{h}</div>'
    P = [at(80, 18, "<b>A Small Book About Reading</b>", 200) + at(210, 10, " ".join(E[:5]) + "<br><br><b>Ann Author</b> teaches reading at a small college by the sea and is the author of <i>Another Book</i>, published in 1998."),
         at(80, 23, "<b>A Small Book About Reading</b>", 280) + at(170, 17, "<b>Ann Author</b>") + '<div style="position:absolute;left:57pt;top:560pt;width:60pt;height:20pt;background:#123"></div>',
         at(80, 17, "<b>Contents</b>") + at(200, 10, "The First Chapter and What It Argues for at Length"),
         at(80, 17, "<b>Contributors</b>") + at(210, 10, "<b>Ben Writer</b> is professor of letters at a distant university and has written a great deal about nothing in particular since 2001."),
         at(80, 10, E[0]), at(80, 10, E[1]), at(80, 10, "argument, turning of the, twelve and following; author, drawing slowly and with care, thirteen; tradition, older, fourteen"),
         at(80, 10, "<b>About the author</b><br>Ann Author was born in a village near the northern border and still lives there.")]
    b = Book(s, [(f"# One\n\n[p. 1]\n\n{E[0]}\n\n[p. 2]\n\n{E[1]}", f"# 첫째 장 (One)\n\n[p. 1]\n\n{K[0]}\n\n[p. 2]\n\n{K[1]}")])
    if not os.path.exists(os.path.join(b.dir, "front.py")):
        raise RuntimeError("앞뒤 쪽을 다루는 도구가 없다")
    weasyprint.HTML(string="<style>@page{size:442pt 663pt;margin:0}body{margin:0;font-family:'Noto Serif','DejaVu Serif',serif}section{break-after:page;position:relative;height:1px}</style>" + "".join(f"<section>{x}</section>" for x in P)).write_pdf(os.path.join(b.dir, "원서.pdf"))
    b.said = b.run(f"front.py pull 원서.pdf 1,2,4,8{toc}") + b.run("tool.py init --title 시험 --author 지은이 --source 서지 --pdf 원서.pdf")
    t = b.read("원문/앞뒤.txt")
    for x, y in (("A Small Book About Reading", "읽기에 관한 작은 책"), (" ".join(E[:5]), " ".join(K[:5])), ("**Ann Author** teaches reading at a small college by the sea and is the author of *Another Book*, published in 1998.", "**앤 오서**는 바닷가의 작은 대학에서 읽기를 가르치며 『또 다른 책』(*Another Book*, 1998)을 썼다."),
                 ("**Ann Author**", "**앤 오서**"), ("**Contributors**", "**필자 소개**"), ("[쪽 4]", "[쪽 4 | 필자 소개]"), ("**Ben Writer** is professor of letters at a distant university and has written a great deal about nothing in particular since 2001.", "**벤 라이터**(Ben Writer)는 먼 대학의 문학 교수로, 2001년부터 별것 아닌 것에 관해 많이 써 왔다."),
                 ("**About the author**", "**저자 소개**"), ("Ann Author was born in a village near the northern border and still lives there.", "앤 오서는 북쪽 국경 가까운 마을에서 태어나 지금도 거기 산다.")):
        t = t.replace(x, y)
    b.write("작업/앞뒤.md", t)
    return b


def baselines(pdf, n):
    """그 쪽의 글 덩이마다 첫 밑선과 왼쪽 자리"""
    import pymupdf
    return [(round(l["spans"][0]["origin"][0]), l["spans"][0]["origin"][1], "".join(x["text"] for x in l["spans"])) for d in pymupdf.open(pdf)[n].get_text("dict")["blocks"] for l in d.get("lines", [])]


@case("앞뒤: 원서의 앞뒤 쪽을 뽑아, 옮긴 글을 원서와 같은 자리에 앉힌다")
def _(s):
    b = around(s)
    out = b.said + b.run("front.py check") + b.run("front.py build 앞뒤.pdf")
    if b.code:
        return out[-200:]
    old, new = [[baselines(os.path.join(b.dir, f), n) for n in N] for f, N in (("원서.pdf", (0, 1, 3, 7)), ("앞뒤.pdf", (0, 1, 2, 3)))]
    off = [f"{i + 1}째 쪽 {x[0][2][:12]}" for i, (x, y) in enumerate(zip(old, new)) if abs(x[0][1] - y[0][1]) > 1 or abs(x[0][0] - y[0][0]) > 1]
    import pymupdf
    logo = pymupdf.open(os.path.join(b.dir, "앞뒤.pdf"))[1].get_image_info()
    return hurt(" ".join(off) or out, not off and "원문과 맞는다" in out and len(logo) == 1 and abs(logo[0]["bbox"][1] - 560) < 1.5)


@case("앞뒤: 책 소개처럼 이어지는 글은 문단 첫 줄을 들여 쓰고, 제목과 내어 쓴 목록은 들이지 않는다")
def _(s):
    b = around(s)
    b.run("front.py build 앞뒤.pdf")
    t = b.read("작업/앞뒤.md")
    X = [baselines(os.path.join(b.dir, "앞뒤.pdf"), 0)]
    b.write("작업/앞뒤.md", t.replace(" 맞춤", " 맞춤 들여=0"))
    b.run("front.py build 앞뒤.pdf")
    X.append(baselines(os.path.join(b.dir, "앞뒤.pdf"), 0))
    b.write("작업/앞뒤.md", t.replace(" 맞춤", " 맞춤 내어=12"))
    b.run("front.py build 앞뒤.pdf")
    X.append(baselines(os.path.join(b.dir, "앞뒤.pdf"), 0))
    at = [[x for x, _, w in L if w.startswith(("읽기에", K[0][:4]))] for L in X]
    return hurt(str(at), all(len(p) == 2 for p in at) and 6 <= at[0][1] - at[0][0] <= 13 and abs(at[1][1] - at[1][0]) <= 1 and abs(at[2][1] - at[2][0]) <= 1)


@case("앞뒤: 원서가 첫 줄을 들여 쓴 글도 문단이 제대로 나뉜다")
def _(s):
    lib("weasyprint", "pymupdf")
    import weasyprint
    b = Book(s, [(f"[p. 1]\n\n{E[0]}", None)])
    if not os.path.exists(os.path.join(b.dir, "front.py")):
        return "앞뒤 쪽을 다루는 도구가 없다"
    P = [" ".join(E[:4]), " ".join(E[2:6]) + " " + E[0], " ".join(E[1:5])]
    weasyprint.HTML(string="<style>@page{size:442pt 663pt;margin:80pt 57pt}body{margin:0;font:10pt/12pt 'Noto Serif','DejaVu Serif',serif}p{margin:0;text-indent:14pt;text-align:justify}</style>" + "".join(f"<p>{x}</p>" for x in P)).write_pdf(os.path.join(b.dir, "원서.pdf"))
    b.run("front.py pull 원서.pdf 1")
    got = [l for l in b.read("원문/앞뒤.txt").splitlines() if l and l[0] not in "#[@!"]
    return hurt(str([len(g) for g in got]), got == P)


@case("앞뒤: 옮기지 않은 문단과 빠진 문단, 짝이 맞지 않는 표시를 알린다")
def _(s):
    b = around(s)
    t = b.read("작업/앞뒤.md")
    b.write("작업/앞뒤.md", t.replace("**저자 소개**\n", "").replace("**벤 라이터**", "**벤 라이터"))
    a = b.run("front.py check")
    b.write("작업/앞뒤.md", t.replace("앤 오서는 북쪽 국경 가까운 마을에서 태어나 지금도 거기 산다.", "Ann Author was born in a village near the northern border and still lives there."))
    c = b.run("front.py check")
    return hurt(a + c, "문단 수가 다르다" in a and "짝이 맞지" in a and "옮기지 않은 문단" in c)


@case("앞뒤: 원문에 넣지 않은 쪽을 찾아낸다")
def _(s):
    b = around(s)
    out = b.run("front.py cover 원서.pdf")
    less = b.read("원문/앞뒤.txt")
    b.write("원문/앞뒤.txt", less[:less.index("[쪽 4]")])
    gone = b.run("front.py cover 원서.pdf --skip 3,7")
    return hurt(out + gone, "없다: 3, 7\n" in out and "없다: 4, 8\n" in gone)


@case("앞뒤: 본문이 끝나면 할 일로 나오고, 검수까지 올라와야 교정으로 넘어간다. 앞뒤 쪽이 없는 책은 바로 교정이다")
def _(s):
    b = around(s)
    for k in ("편집", "2교", "교열"):
        b.fix(f"{k}_01")
    b.fix("u01")
    ko = b.read("작업/앞뒤.md")
    os.remove(os.path.join(b.dir, "작업", "앞뒤.md"))
    far, one = away(b)
    if not os.path.exists(os.path.join(far.dir, "원문", "앞뒤.txt")):
        return "원문/앞뒤.txt를 받으라고 하지 않는다"
    b.write("작업/앞뒤.md", ko)
    far, two = away(b)
    has = os.path.exists(os.path.join(far.dir, "작업", "앞뒤.md"))
    b.fix("앞뒤")
    three = b.run("tool.py todo")
    c = json.loads(b.read("책.json"))
    c["앞뒤"] = False
    b.write("책.json", json.dumps(c, ensure_ascii=False))
    os.remove(os.path.join(b.dir, "작업", "검토", "앞뒤.json"))
    four = b.run("tool.py todo")
    return hurt(one + two + three + four, "할 일: 앞뒤" in one and "할 일: 앞뒤" in two and "검수부터" in two and has and "할 일: 교정" in three and "할 일: 교정" in four)


@case("앞뒤: 합본에 원서의 차례대로 실리고 차례에 오르며, 고침이 적용되고, 옮긴 책의 판권면은 책 끝에 온다")
def _(s):
    b = around(s)
    b.fix("앞뒤", {"file": "앞뒤.md", "old": "먼 대학의", "new": "멀리 있는 대학의"})
    out = b.run("typeset.py 합본.pdf --names 아무개")
    if b.code:
        return out[-200:]
    import pymupdf
    T = [re.sub(r"\s+", "", p.get_text()) for p in pymupdf.open(os.path.join(b.dir, "합본.pdf"))]
    at = lambda w: next((i for i, x in enumerate(T) if w in x), -1)
    order = [at("바닷가의작은"), at("차례"), at("멀리있는대학의"), at("첫째장One") if at("첫째장One") > 0 else at(re.sub(r"\s+", "", K[0])[:12]), at("북쪽국경"), at("번역·조판")]
    return hurt(f"{order} {out}", order == sorted(set(order)) and -1 not in order and "필자소개" in T[at("차례")] and "자리를 찾지 못한" not in out)


@case("합본: 원서에 없는 장별 요지나 해제를 넣지도, 쓰라고 하지도 않는다")
def _(s):
    lib("weasyprint", "pymupdf", "lxml")
    b = Book(s, [(f"# One\n\n[p. 1]\n\n{E[0]}", f"# 첫째 장 (One)\n\n[p. 1]\n\n{K[0]}")])
    b.write("작업/요지_01.md", "## 첫째 장\n\n논지를 간추린 글이다.\n")
    out = b.run("typeset.py 합본.pdf --names 아무개")
    if b.code:
        return out[-200:]
    import pymupdf
    asks = [f for f in ("절차_편집.md", "절차_합본.md", "실행_지시문.md") if "요지_" in b.read(f)]
    return hurt(f"{asks} {out}", "간추린" not in "".join(p.get_text() for p in pymupdf.open(os.path.join(b.dir, "합본.pdf"))) and "요지" not in out and not asks)


# ───────── 돌리기 ─────────
# ───────── 8판에서 더한 것 ─────────
def bare(b):
    """예약이 막 연 빈 환경. 예약_지시문.md가 받으라는 파일만 그 차례대로 넣는다: (새 환경, begin이 낸 글)"""
    say = {n: re.search(rf"^{n}\. .*$", b.read("예약_지시문.md"), re.M).group(0) for n in "12"}
    far = Book.__new__(Book)
    far.skill, far.dir = b.skill, os.path.join(tempfile.mkdtemp(prefix="skilltest_"), "빈 환경")

    def bring(files):
        for f in files:
            if os.path.isfile(os.path.join(b.dir, f)):
                far.write(f, b.read(f))
    bring(re.findall(r"[\w가-힣]+\.(?:py|md)", say["1"]))
    L = [os.path.join(d, f) for d, _, fs in os.walk(os.path.join(b.dir, "작업")) for f in fs]
    far.write("목록.json", json.dumps({"entries": [{"path_display": "/번역/시험/" + os.path.relpath(p, b.dir)} for p in L]}, ensure_ascii=False))
    out = far.run("round.py begin 목록.json")
    bring(re.findall(r"[\w가-힣]+\.(?:py|md)", say["2"]))
    if "1의 2부터" in say["2"]:
        bring([f for f in os.listdir(b.dir) if not f.endswith(".pdf")] + ["견적/세기.json", "견적/" + max(f for f in os.listdir(os.path.join(b.dir, "견적")) if f.startswith("설정_"))])
    return far, out


@case("예약: 빈 환경에서 예약 지시문이 받으라는 것만으로 회차를 열고 할 일까지 본다")
def _(s):
    far, out = bare(five(s, 4))
    turn = far.run("estimate.py turn")
    code = far.code
    todo = far.run("tool.py todo 목록.json --units 1")
    return hurt(out + turn + todo, "R001 회차를 열었다" in out and not code and not far.code and "할 일: 번역 | u05" in todo)


@case("겹침: 두 대화가 같은 순간에 열어도 하나만 연다")
def _(s):
    both = 0
    for _ in range(3):
        b = Book(s, [unit([para(3)])])
        b.write("느린.py", "import sys, runpy, time\nold = time.strftime\ntime.strftime = lambda *a: (time.sleep(0.7), old(*a))[1]\nsys.argv = sys.argv[1:]\nrunpy.run_path(sys.argv[0], run_name='__main__')\n")          # 목록을 읽고 적기까지의 틈을 벌려, 함께 여는 일이 꼭 생기게 한다
        P = [subprocess.Popen([sys.executable, "느린.py", "round.py", "begin"], cwd=b.dir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for _ in range(3)]
        n = sum("회차를 열었다" in p.communicate()[0] for p in P)
        if n == 0:
            return "아무도 열지 못했다"
        both += n > 1
    return True if not both else f"세 번 가운데 {both}번은 둘이 넘게 함께 열었다"


@case("겹침: 커넥터로 올릴 때는 같은 이름이 있으면 비켜나라고 그 자리에서 알린다")
def _(s):
    b = rounds(s)
    out = seen(b, {"u04.md": 500})
    return hurt(out, not b.code and "같은 이름이 이미 있다" in out and "같은 이름이 이미 있다" in b.read("예약_지시문.md"))


@case("겹침: 큰일을 하는 회차는 두 시간 조용해도 끊긴 것으로 보지 않는다. 세 시간이 넘으면 이어받는다")
def _(s):
    b = rounds(s)
    F = {"진행/R001_시작.json": 400, "u05.md": 300}
    big, late, plain = (seen(b, dict(F, **x)) for x in ({"진행/R001_큰일_01.json": 130}, {"진행/R001_큰일_01.json": 200}, {"진행/R001_큰일_01.json": 200, "검토/교정.json": 130}))
    return hurt(big + late + plain, big.startswith("비켜난다") and "R002" in late and "R002" in plain)


@case("겹침: 늦게 끝난 대화가 남의 회차를 닫지 않는다")
def _(s):
    b = rounds(s)
    b.run("round.py begin")
    b.run("round.py begin --force")
    vague = b.run("round.py end")
    code = b.code
    mine = b.run("round.py end R001")
    N = os.listdir(os.path.join(b.dir, "작업", "진행"))
    return hurt(vague + mine, code and "R001_끝.json" in N and "R002_끝.json" not in N)


@case("막힘: 멀쩡히 닫혔어도 아무것도 올리지 못한 회차가 셋 잇달으면 멈춘다. 쉬는 차례는 세지 않는다")
def _(s):
    b = rounds(s)
    F = {"u04.md": 2000}
    for i, t in enumerate((900, 800, 700), 1):
        F.update({f"진행/R{i:03d}_시작.json": t, f"진행/R{i:03d}_끝.json": t - 30})
    stuck = seen(b, F)
    moved = seen(b, dict(F, **{"검토/합본.json": 690}))
    again = seen(b, dict(F, **{"진행/막힘_R003.json": 600}))
    rest = {k.replace("끝", "쉼"): v for k, v in F.items()}
    calm = seen(b, rest)
    after = seen(b, dict(F, **{"진행/막힘_R003.json": 600, "진행/R004_시작.json": 500, "진행/R004_쉼.json": 499}))          # 사용자가 풀렸다고 해서 연 회차가 마침 쉬는 차례였다
    return hurt(stuck + moved + again + calm + after, stuck.startswith("막혔다") and "R004" in moved and again.startswith("비켜난다") and "R004" in calm and "R005" in after)


@case("2교: 빠르게 하는 안에도 2교가 있다. 예전에 빠르게로 시작한 책도 다음에 잴 때 2교가 들어간다")
def _(s):
    b = five(s, 4)
    os.remove(os.path.join(b.dir, "견적/설정_02.json"))
    out = b.run("estimate.py plan --density 2 --plan pro --choose 빠르게")
    x = json.loads(b.read("견적/설정_02.json"))
    b.write("견적/설정_03.json", json.dumps(dict(json.loads(CONF), choice="빠르게", passes=1, run=dict(RUN, edit_passes=1)), ensure_ascii=False))
    out += b.run("estimate.py recheck --name 1장 --chars 20000 --units 1 --escaped 0")
    y = json.loads(b.read("견적/설정_04.json"))
    return hurt(f"{x['run']} {y['run']}", x["run"]["edit_passes"] == 2 and x["run"]["reviews"] == 1 and y["run"]["edit_passes"] == 2 and "2교는 없다" not in b.read("절차_편집.md"))


TONGUE = {
    "es": "El autor distingue tres momentos de la memoria, y a cada uno de ellos hace corresponder una forma del relato. El primero pertenece a la familia y a la casa; el segundo, más lento, a la ciudad y a sus fiestas; el tercero nace cuando el historiador empieza a dudar de lo que le contaron.",
    "it": "L'autore distingue tre momenti della memoria, e a ciascuno di essi fa corrispondere una forma del racconto. Il primo appartiene alla famiglia e alla casa; il secondo, più lento, alla città e alle sue feste; il terzo nasce quando lo storico comincia a dubitare di ciò che gli è stato raccontato.",
    "pt": "O autor distingue três momentos da memória, e a cada um deles faz corresponder uma forma da narrativa. O primeiro pertence à família e à casa; o segundo, mais lento, à cidade e às suas festas; o terceiro nasce quando o historiador começa a duvidar daquilo que lhe contaram.",
    "nl": "De auteur onderscheidt drie momenten van het geheugen, en bij elk daarvan hoort een vorm van het verhaal. Het eerste behoort tot het gezin en het huis; het tweede, trager, tot de stad en haar feesten; het derde ontstaat wanneer de historicus begint te twijfelen aan wat hem werd verteld.",
    "de": "Der Verfasser unterscheidet drei Momente des Gedächtnisses und ordnet jedem von ihnen eine Form der Erzählung zu. Das erste gehört der Familie und dem Haus; das zweite, langsamere, der Stadt und ihren Festen; das dritte entsteht erst, wenn der Historiker vor den Dokumenten zu zweifeln beginnt.",
    "fr": "L'auteur distingue trois moments de la mémoire, et à chacun d'eux il fait correspondre une forme du récit. Le premier appartient à la famille et à la maison; le deuxième, plus lent, à la ville et à ses fêtes; le troisième ne naît que lorsque l'historien commence à douter de ce qu'on lui a raconté.",
    "en": " ".join(E)}


def printed(b, name, html):
    import weasyprint
    weasyprint.HTML(string="<style>@page{size:152mm 225mm;margin:18mm}body{font:11pt 'DejaVu Serif',serif;line-height:1.4}</style>" + html).write_pdf(os.path.join(b.dir, name))
    return os.path.join(b.dir, name)


def scanned(src, out, dpi=200):
    """글자 층이 없는 스캔본으로 만든다."""
    import pymupdf
    d, q = pymupdf.open(src), pymupdf.open()
    for p in d:
        n = q.new_page(width=p.rect.width, height=p.rect.height)
        n.insert_image(n.rect, stream=p.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY).tobytes("jpeg"))
    q.save(out)


@case("견적: 여덟 말을 가려 세고, 모르는 말이면 짐작하지 않고 묻는다")
def _(s):
    lib("weasyprint", "pymupdf")
    if not shutil.which("pdftotext") or not shutil.which("tesseract"):
        raise Skip("poppler나 tesseract가 없다")
    b, bad = Book(s, [("[p. 1]\n\nA.", None)]), []
    for k, t in TONGUE.items():
        printed(b, f"{k}.pdf", f"<p>{t} {t} {t}</p>" * 24)
        out = b.run(f"estimate.py count {k}.pdf --ocr-pages 3")
        got = json.loads(b.read("견적/세기.json"))["lang"] if not b.code else out.strip()[-60:]
        bad += [f"{k}→{got}"] if got != k else []
    x = "Nie można zrozumieć filozofii Tomasza bez uwzględnienia sposobu, w jaki czyta on Arystotelesa. Nauka o bycie, którą wielu chciało sprowadzić do prostego powtórzenia, jest głębokim przekształceniem tego, co przekazała mu tradycja."
    printed(b, "pl.pdf", f"<p>{x} {x} {x}</p>" * 24)
    out = b.run("estimate.py count pl.pdf --ocr-pages 3")
    return True if not bad and b.code and "가리지 못했다" in out else " ".join(bad) + " / 폴란드어: " + out.strip()[-90:]


@case("견적: 스캔본을 한 쪽만 읽어 세거나 마지막 쪽이 표본으로 뽑혀도 멈추지 않는다")
def _(s):
    lib("weasyprint", "pymupdf")
    if not shutil.which("pdftotext") or not shutil.which("tesseract"):
        raise Skip("poppler나 tesseract가 없다")
    b = Book(s, [("[p. 1]\n\nA.", None)])
    scanned(printed(b, "글.pdf", f"<p>{' '.join(E)}</p>" * 9), os.path.join(b.dir, "원서.pdf"))
    for n in (1, 2, 3):
        out = b.run(f"estimate.py count 원서.pdf --lang en --ocr-pages {n}")
        if b.code:
            return f"--ocr-pages {n}: {out.strip()[-150:]}"
    return True


@case("원문: 스캔본의 OCR이 빠뜨린 부정과 틀린 숫자, 빠진 줄을 찾고, 맞는 원문에는 거의 걸리지 않는다")
def _(s):
    lib("weasyprint", "pymupdf")
    if not shutil.which("tesseract"):
        raise Skip("tesseract가 없다")
    if not os.path.exists(os.path.join(s, "scripts", "ocr.py")):
        return "그 도구가 없다"
    more = ["In 1274 the council met for the second time, and the author does not accept the date given by later chroniclers.", "The letter was copied only once, by a monk who never left the island where he was born.",
            "Without that copy the whole chapter would rest on 37 lines quoted by an enemy of the school.", "The second witness agrees with the first in every point except the name of the bishop.",
            "It is a small book, written quickly in the winter of 1931 and revised many years afterwards."]
    P = [" ".join(more[:3]), " ".join(E[:4]), " ".join(more[3:]), " ".join(E[2:])]
    good = "\n\n".join(f"[p. {i + 1}]\n\n{x}" for i, x in enumerate(P))
    b = Book(s, [(good, None)])
    scanned(printed(b, "글.pdf", "".join(f'<p style="break-after:page">{x}</p>' for x in P)), os.path.join(b.dir, "원서.pdf"))
    clean = b.run("ocr.py check 원서.pdf --lang en")
    n = len(b.read("확인/목록.tsv").strip().split("\n")) - 1
    text = good.replace("does not accept", "does accept").replace("in 1274", "in 1214").replace("In 1274", "In 1214").replace("copied only once", "copied once").replace(E[1] + " ", "")
    b.write("원문/u01.txt", f"# u01 | 1장\n[원문]\n{text}\n")
    out = b.run("ocr.py check 원서.pdf --lang en")
    t = b.read("확인/목록.tsv")
    b.run("ocr.py left")
    wait = b.code
    b.write("확인/목록.tsv", "\n".join(l if i == 0 else l + "고쳤다" for i, l in enumerate(t.rstrip("\n").split("\n"))) + "\n")
    b.run("ocr.py left")
    return hurt(clean + out + t, n <= 1 and all(x in t for x in ("【not】", "【1274】", "【only】")) and "빠진 글" in t and "mistaken" in t and wait and not b.code and os.path.exists(os.path.join(b.dir, "확인/01.png")))


@case("원문: 같은 구절이 책의 다른 데에 멀쩡히 있어도 그 쪽의 잘못을 찾는다")
def _(s):
    lib("weasyprint", "pymupdf")
    if not shutil.which("tesseract"):
        raise Skip("tesseract가 없다")
    if not os.path.exists(os.path.join(s, "scripts", "ocr.py")):
        return "그 도구가 없다"
    x = "You may ask for the book again within 30 days after your receipt of the notice."
    P = [E[0] + " " + E[1] + " " + x + " " + E[2]] + [" ".join(TONGUE["de"].split()[i:] + TONGUE["fr"].split() + TONGUE["it"].split()) for i in range(4)] + [E[3] + " " + E[4] + " " + x + " " + E[5]]
    text = [P[0].replace("30 days", "80 days")] + P[1:]
    b = Book(s, [("\n\n".join(f"[p. {i + 1}]\n\n{x}" for i, x in enumerate(text)), None)])
    scanned(printed(b, "글.pdf", "".join(f'<p style="break-after:page">{x}</p>' for x in P)), os.path.join(b.dir, "원서.pdf"))
    b.run("ocr.py check 원서.pdf --lang en --pages 1")
    return hurt(b.read("확인/목록.tsv"), "【80】" in b.read("확인/목록.tsv"))


@case("원문: 스캔한 책인데 쪽 그림과 맞대지 않았으면 책을 만들 때 알린다")
def _(s):
    b, c = Book(s, [unit([para(3)])]), json.loads(COUNT)
    c["volumes"][0]["scan"] = True
    b.write("견적/세기.json", json.dumps(c, ensure_ascii=False))
    out = b.run("tool.py init --title 시험 --author 지은이 --source 서지")
    b.write("견적/세기.json", COUNT)
    calm = b.run("tool.py init --title 시험 --author 지은이 --source 서지")
    return hurt(out, "ocr.py check" in out and "ocr.py" not in calm)


@case("확인: ‘확인하지 않은 것’에 번호를 붙여 모으고, 검수자가 찾아본 결과와 맞대어 남은 것을 보인다")
def _(s):
    b = Book(s, [unit([para(3)]), unit([para(3, 1)], 2)])
    b.write("작업/요약/u01.md", "# u01\n논지\n\n## 흔들린 곳\n- 12쪽 word\n\n## 확인하지 않은 것\n- 12쪽: 공의회는 1274년에 열렸다\n- 13쪽: 이 책은\n  두 번 나왔다\n\n## 다음 단위에\n- 없음\n")
    b.write("작업/요약/u02.md", "# u02\n\n## 확인하지 않은 것\n없음\n")
    one = b.run("tool.py unsure")
    b.write("검수/u01_나.json", json.dumps([{"old": K[0], "new": K[0][:-1] + "고 한다.", "source": E[0], "kind": "관계", "meaning": True, "why": "남의 말"}, {"확인": "u01-1", "결과": "맞다", "근거": "공의회 문헌"}, {"확인": "u01-2", "결과": "찾지 못했다", "근거": ""}], ensure_ascii=False))
    fix = b.run("tool.py fixes 검수/u01_나.json --out 작업/검토/u01.json")
    code = b.code
    two = b.run("tool.py unsure")
    b.write("작업/검토/교정_2.json", json.dumps({"fixes": [], "확인": [{"확인": "u01-2", "결과": "틀리다", "근거": "초판 서지"}]}, ensure_ascii=False))
    end = b.run("tool.py unsure")
    return hurt(one + fix + two + end, "u01-2 13쪽: 이 책은 두 번 나왔다" in one and "2개 가운데 남은 것 2개" in one and not code and "고침 1곳 가운데 1곳" in fix and "남은 것 0개, 찾지 못한 것 1개" in two and "남은 것 0개, 찾지 못한 것 0개, 확인한 것 2개" in end and "고 한다" in b.final())


@case("확인: 시험 번역에서 두 검수자가 찾아본 결과도 사라지지 않는다")
def _(s):
    b = duel(s)
    b.write("작업/요약/u01.md", "# u01\n\n## 확인하지 않은 것\n- 1쪽: 하나\n- 1쪽: 둘\n")
    for w, k in (("갑", 1), ("을", 2)):
        L = json.loads(b.read(f"검수/u01_{w}.json"))
        b.write(f"검수/u01_{w}.json", json.dumps(L + [{"확인": f"u01-{k}", "결과": "맞다", "근거": "본 곳"}], ensure_ascii=False))
    out = b.run("tool.py duel u01")
    n = len(re.findall(r"^■", b.read("견주기/u01.md"), re.M)) if os.path.exists(os.path.join(b.dir, "견주기/u01.md")) else 0
    b.write("견주기/u01_답.json", json.dumps([{"자리": i + 1, "뜻 잘못": [], "틀린 고침": [], "쓸 고침": []} for i in range(n)], ensure_ascii=False))
    out += b.run("tool.py duel u01 --score") + b.run("tool.py fixes 검수/u01_모음.json --out 작업/검토/u01.json") + b.run("tool.py unsure")
    return hurt(out, n == 3 and "고른 고침 0곳" in out and "남은 것 0개" in out and "확인한 것 2개" in out)


def plates(s, where, caption=True, size=(300, 200)):
    """where의 쪽마다 같은 그림이 놓인 여덟 쪽짜리 원서"""
    lib("pymupdf")
    import pymupdf
    b = Book(s, [unit([para(3)])])
    px = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, *size), False)
    px.clear_with(230)
    px.set_rect(pymupdf.IRect(20, 20, 140, 180), (40, 60, 160))
    d, x = pymupdf.open(), 0
    for i in range(1, 9):
        p = d.new_page()
        p.insert_textbox((72, 72, 520, 250), " ".join(E), fontsize=11)
        if i in where:
            x = p.insert_image((120, 270, 420, 470), **({"xref": x} if x else {"pixmap": px}))
            if caption:
                p.insert_text((150, 490), f"Figure {i}. The diagram of the two powers", fontsize=9)
        p.insert_textbox((72, 530, 520, 720), " ".join(E), fontsize=11)
    d.save(os.path.join(b.dir, "원서.pdf"))
    return b


@case("그림: 두 쪽에 다시 나온 그림은 설명문이 없어도 목록에 넣고, 여러 쪽에 되풀이된 장식은 뺀다")
def _(s):
    b = plates(s, (3, 6), caption=False)
    out = b.run("figures.py pull 원서.pdf")
    deco = plates(s, (2, 3, 4, 5, 6), caption=False)
    say = deco.run("figures.py pull 원서.pdf")
    return hurt(out + say, "그림 2개를" in out and "그림 0개를" in say and "PDF 2, 3, 4, 5, 6쪽" in say)


@case("그림: 설명문이 없는 그림이 합본에서 빠지면 검사를 통과시키지 않고, 실렸으면 통과시킨다")
def _(s):
    lib("pymupdf")
    import pymupdf
    b = plates(s, (3,), caption=False)
    b.run("figures.py pull 원서.pdf")
    no = "쪽3-1"
    for f, put in (("없음.pdf", False), ("있음.pdf", True)):
        d = pymupdf.open()
        for i in range(3):
            p = d.new_page()
            p.insert_textbox((72, 72, 520, 250), " ".join(E), fontsize=11)
            if i == 1 and put:
                p.insert_image((120, 270, 420, 470), filename=os.path.join(b.dir, "그림", next(x for x in os.listdir(os.path.join(b.dir, "그림")) if not x.endswith(".tsv"))))
        d.save(os.path.join(b.dir, f))
    miss = b.run("figures.py check 그림 없음.pdf")
    code = b.code
    ok = b.run("figures.py check 그림 있음.pdf")
    return hurt(miss + ok, code == 1 and f"빠짐: {no}" in miss and b.code == 0 and f"있음: {no}" in ok)


@case("합본: 주 번호가 쪽마다 1부터 다시 시작해도, 한 단위 안의 주가 모두 제 쪽에 실린다")
def _(s):
    lib("weasyprint", "pymupdf", "lxml")
    import pymupdf
    src, ko, say = [], [], "가나다라마바사아자차카타파하거너더러머버"
    for p in range(1, 21):
        a, k = para(3, p)
        src.append(f"[p. {p}]\n\n{a}¹ {a}²\n\n[^1]: Note.\n[^2]: Note.")
        ko.append(f"[p. {p}]\n\n{k}¹ {k}²\n\n[^1]: 첫주{say[p - 1]}표시다.\n[^2]: 둘주{say[p - 1]}표시다.")
    b = Book(s, [("# One\n\n" + "\n\n".join(src), "# 첫째 장 (One)\n\n" + "\n\n".join(ko))])
    chk, out = b.run("tool.py check u01"), b.run("typeset.py 합본.pdf --names 아무개")
    if b.code:
        return out[-200:]
    t = re.sub(r"\s", "", "".join(q.get_text() for q in pymupdf.open(os.path.join(b.dir, "합본.pdf"))))
    lost = [w + c for c in say for w in ("첫주", "둘주") if t.count(w + c + "표시다.") != 1]
    return hurt(chk + out + str(lost), not lost)


@case("합본: --names는 이름을 찾아 알리기만 하고 PDF에 찍지 않으며, 절차에도 그렇게 적혀 있다")
def _(s):
    lib("weasyprint", "pymupdf", "lxml")
    import pymupdf
    b = Book(s, [("[p. 1]\n\n" + para(4)[0], "[p. 1]\n\n" + para(4)[1])])
    out = b.run("typeset.py 합본.pdf --names 홍길동")
    if b.code:
        return out[-200:]
    d = pymupdf.open(os.path.join(b.dir, "합본.pdf"))
    t = "".join(q.get_text() for q in d) + str(d.metadata)
    return hurt(out, "홍길동" not in t and "PDF에 찍지 않는다" in b.read("절차_합본.md"))


@case("판정: 표본을 맡기는 말이 따로 있어, 표본이 아닌 원고나 조각을 열라고 하지 않는다")
def _(s):
    t = open(os.path.join(s, "assets/finish.md"), encoding="utf-8").read()
    t = t[t.index("## 출간 판정"):t.index("\n## 합본")]
    m = re.search(r"```text\n(너는 번역 검수자다.*?)```", t, re.S)
    if not m:
        return "판정 검수자에게 맡기는 말이 없다"
    w = m[1]
    return hurt(w[:200], all(x in w for x in ("<표본_1.md>", "번역지침.md", "<검수/판정_1.json>", '"file"', "■")) and not any(x in w for x in ("표본.md", "작업/", "나란히/", "심은", "심었", "출간")))


@case("판정: 문장을 맞대는 법은 단위를 검수할 때와 같은 글이다. 한쪽만 고치면 여기서 걸린다")
def _(s):
    r = lambda f: open(os.path.join(s, "assets", f), encoding="utf-8").read()
    cut = lambda t: re.search(r"문단마다 원문을 먼저 읽고.*?주와 인용도 본문과 똑같이 본다\.", t, re.S)
    a, b = cut(r("run.md")), cut(r("finish.md"))
    return hurt("finish.md에 그 글이 없다" if not b else "두 글이 다르다", bool(a and b) and a[0] == b[0])


@case("판정: 두 번째 표본을 보는 검수자에게는 이번에 뽑은 쪽만 담긴 파일을 준다. 첫 표본에 심은 잘못이 책의 잘못으로 세어지지 않는다")
def _(s):
    bad = [("교회는 이 결정을 끝내 거두어들였다.", "교회는 이 결정을 끝내 거두어들이지 않았다."), ("로마의 주교만이 그 글을 읽었다.", "로마의 주교조차 그 글을 읽었다."),
           ("세례는 죄를 모두 없앤다고 했다.", "세례는 지난 죄만 없앤다고 했다."), ("그 신조는 공의회보다 먼저 나왔다.", "그 신조는 공의회보다 나중에 나왔다.")]
    U = [unit([(a, k + (" " + x if j == 2 else "")) for j, (a, k) in enumerate(para(6, i + j) for j in range(5))], 5 * i + 1) for i, (x, _) in enumerate(bad)]
    b = Book(s, U, ["1장", "2장", "3장", "4장"])
    for i, (x, y) in enumerate(bad, 1):
        b.fix(f"u{i:02d}", {"old": x, "new": y, "kind": "부정과 유보", "meaning": True, "source": "", "why": ""})
    b.run("tool.py sample --chars 1500 --plant 2")
    spots = lambda f: re.findall(r"^■ (\S+)", b.read(f), re.M)
    one = spots("표본.md")
    out = b.run("tool.py sample --chars 1500 --plant 2 --seed 2")
    if not os.path.exists(os.path.join(b.dir, "표본_2.md")):
        return "이번에 뽑은 것만 담은 파일이 없다: " + out[:80]
    K_, t = json.loads(b.read(".표본_정답.json")), b.read("표본_2.md")
    return hurt(out, spots("표본.md") == one + spots("표본_2.md") and spots("표본_1.md") == one and all((k["심은 글"] in t) == (k["차수"] == 2) for k in K_) and len(K_) == 4
                and "표본_2.md" in out and "심은" not in t and "표본_2.md" in b.read("절차_합본.md"))


@case("판정: 검수자가 file을 함께 적으면 심은 것을 뺀 뒤에도 남는다")
def _(s):
    b = Book(s, [unit([para(6), para(6, 1)])])
    b.fix("u01", {"old": K[1], "new": K[1].replace("주장할 뿐이다", "말할 뿐이다"), "kind": "부정과 유보", "meaning": True, "source": "x", "why": "x"})
    b.run("tool.py sample --chars 500 --plant 1")
    b.write("검수/판정_1.json", json.dumps([{"file": "u01.md", "old": K[2], "new": K[2] + " ", "meaning": True}], ensure_ascii=False))
    out = b.run("tool.py planted 검수/판정_1.json")
    return hurt(out, '"file": "u01.md"' in b.read("검수/판정_1_남은것.json"))


@case("노력 단계: 한도가 모자란다는 말만으로 낮추지 않고, 2교와 판정은 맨 나중에 낮춘다")
def _(s):
    t = open(os.path.join(s, "assets/environment.md"), encoding="utf-8").read()
    return hurt("아끼고 싶다고 하면 max를 모두 xhigh로 바꾼다", "max를 모두 xhigh로 바꾼다" not in t and "시간을 늘린다" in t and "편집 2교와 출간 판정은 맨 나중에" in t)


@case("검수: 한 문장을 둘로 끊은 자리의 뒤 문장을 따로 보라고 한다")
def _(s):
    t = open(os.path.join(s, "assets/run.md"), encoding="utf-8").read()
    return hurt("(가)에 없다", "뒤 문장" in t[t.index("(가) 문장 대조"):t.index("(나) 논증 되짚기")])


@case("2교: 다른 회차가 이어받아도 앞 장에서 자주 고친 유형과 낱말을 보고 시작한다")
def _(s):
    b = Book(s, [unit([para(6)]), unit([para(6, 1)])], ["1장", "2장"])
    b.fix("2교_01", *[{"file": "u01.md", "old": K[i], "new": K[i] + " 아마", "source": "es ist wohl so", "kind": "부정과 유보", "meaning": True, "why": "x"} for i in (0, 1, 2)])
    t = b.read("절차_편집.md")
    return hurt(b.run("tool.py kinds"), "부정과 유보 3건(2교 3)" in b.run("tool.py kinds") and "tool.py kinds" in t[t.index("너는 『시험』의 2교 편집자다"):t.index("## 교열")])


@case("지침: 독일어 접속법이 남의 말을 나타낸다는 것을 적어 두었다")
def _(s):
    return hurt("없다", "접속법" in open(os.path.join(s, "assets/guidelines.md"), encoding="utf-8").read())


def greekbook(s, greek=True):
    """그리스어가 섞인 본문과 주. 글꼴은 fonts.py로 만든다."""
    lib("weasyprint", "pymupdf", "lxml")
    if not shutil.which("npm"):
        raise Skip("npm이 없다")
    g = ["τὸ θεῖον καὶ ἡ ψυχή", "ζῷον ἀθάνατον", "ὡς τὰ ἐν ἀνθρώποις", "μελετᾷ εἶναι θεός"] if greek else ["τὸ θεῖον".translate({ord(c): "가" for c in "τὸ θεῖον"})] * 4
    src, ko = [], []
    for p in range(1, 9):
        a, k = para(5, p)
        x = f"{k} {g[p % 4]}을 말한다. *Dasein*과 *현존재*를 가른다. {k} {g[(p + 1) % 4]}도 나온다. {k}"
        src.append(f"[p. {p}]\n\n{a}¹\n\n[^1]: Note.")
        ko.append(f"[p. {p}]\n\n{x}¹\n\n[^1]: {k} {g[p % 4]}을 말한다. {k}")
    b = Book(s, [("# One\n\n" + "\n\n".join(src), "# 첫째 장 (One)\n\n" + "\n\n".join(ko))])
    out = b.run("fonts.py")
    if "받지 못했다" in out:
        raise Skip("npm에서 글꼴을 받지 못했다")
    return b, out


@case("글꼴: 강세 붙은 그리스어가 한 글꼴로 찍히고, 글자가 뒤바뀌지 않으며, 그 줄의 간격과 양끝이 흐트러지지 않는다")
def _(s):
    b, out = greekbook(s)
    if not os.path.exists(os.path.join(b.dir, "글꼴", "BmGreek-400.ttf")):
        return "그리스어 글꼴을 만들지 않는다"
    import pymupdf
    from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat
    say = b.run("typeset.py 합본.pdf --names 아무개")
    if b.code:
        return say[-200:]
    d, font, seen, gaps, edge = pymupdf.open(os.path.join(b.dir, "합본.pdf")), set(), {}, set(), []
    for n, pg in enumerate(d):
        L = {}
        for c in (c for k in pg.get_text("dict")["blocks"] for l in k.get("lines", []) for c in l["spans"]):
            if re.search("[\u0370-\u03ff\u1f00-\u1fff]", c["text"]):
                font.add(c["font"].split("-")[0])
            if abs(c["size"] - 9.9) < 0.1:
                L.setdefault(round(c["origin"][1], 1), []).append(c["bbox"][2])
        ys = sorted(L)
        gaps |= {round(y2 - y1, 1) for y1, y2 in zip(ys, ys[1:]) if 14 < y2 - y1 < 22}
        edge += [max(L[y]) for y, z in zip(ys, ys[1:]) if 14 < z - y < 22]          # 문단의 마지막 줄은 짧아도 된다
        for c in (c for k in pg.get_text("rawdict")["blocks"] for l in k.get("lines", []) for x in l["spans"] if abs(x["size"] - 9.9) < 0.1 for c in x["chars"]):
            if "\u1f00" <= c["c"] <= "\u1fff" and c["c"] not in seen:
                seen[c["c"]] = pg.get_pixmap(dpi=900, clip=pymupdf.Rect(c["bbox"]), colorspace="gray")
    F, off = ImageFont.truetype(os.path.join(b.dir, "글꼴", "BmGreek-400.ttf"), 124), []          # 9.9pt를 900dpi로 뜬 크기
    ink = lambda i: ImageStat.Stat(i).sum[0]
    for c, x in seen.items():          # 찍힌 모양을, 글꼴에서 그 글자를 바로 꺼내 같은 자리에 그린 것과 견준다
        a, z = ImageChops.invert(Image.frombytes("L", (x.width, x.height), x.samples)), Image.new("L", (x.width, x.height))
        ImageDraw.Draw(z).text((0, round(x.height * 1151 / 1437)), c, font=F, fill=255, anchor="ls")
        if ink(ImageChops.difference(a, z)) > 0.5 * (ink(a) + ink(z)) / 2:
            off.append(c)
    top = max(edge)
    short = [e for e in edge if top - e > 6]
    return hurt(f"{font} 간격 {gaps} 짧은 줄 {len(short)}/{len(edge)} 뒤바뀐 글자 {off} {say}", font == {"BmGreek"} and len(seen) > 8 and not off and max(gaps) - min(gaps) < 0.2 and len(short) <= 9 and "얼룩진다" not in say)


@case("글꼴: 그리스어가 없는 책은 그리스어 글꼴이 있으나 없으나 한 점도 다르지 않게 찍힌다")
def _(s):
    b, out = greekbook(s, False)
    import pymupdf
    gr = [f for f in os.listdir(os.path.join(b.dir, "글꼴")) if f.startswith("BmGreek")]
    if not gr:
        return "그리스어 글꼴을 만들지 않는다"
    look = lambda: [p.get_pixmap(dpi=80).samples for p in pymupdf.open(os.path.join(b.dir, "합본.pdf"))]
    b.run("typeset.py 합본.pdf --names 아무개")
    one = look()
    for f in gr:
        os.remove(os.path.join(b.dir, "글꼴", f))
    say = b.run("typeset.py 합본.pdf --names 아무개")
    return hurt(say, len(one) > 6 and one == look() and "얼룩진다" not in say)


@case("조판: 강세 붙은 그리스어가 나오는데 그리스어 글꼴을 만들지 않았으면 알린다")
def _(s):
    lib("weasyprint", "pymupdf", "lxml")
    b = Book(s, [("[p. 1]\n\nA.", "[p. 1]\n\n그는 ζῷον을 말한다.")])
    a = b.run("typeset.py 합본.pdf --names 아무개")
    b.write("작업/u01.md", "[p. 1]\n\n그는 λογος를 말한다.")
    return hurt(a, "fonts.py를 돌리고" in a and "fonts.py를 돌리고" not in b.run("typeset.py 합본.pdf --names 아무개"))


@case("합본: 긴 주를 나누지 못하는 WeasyPrint면 멈추고, 그래도 짜야 할 때는 볼 데를 알린다")
def _(s):
    lib("weasyprint", "pymupdf", "lxml")
    b = Book(s, [unit([para(4), para(4, 2)])])
    b.write("다른판.py", "import sys, runpy, inspect\nold = inspect.getsource\ninspect.getsource = lambda o: old(o).replace('last_child_bottom', 'another_name')\nsys.argv = sys.argv[1:]\nrunpy.run_path(sys.argv[0], run_name='__main__')\n")
    out = b.run("다른판.py typeset.py 합본.pdf --names 아무개")
    stop = b.code and not os.path.exists(os.path.join(b.dir, "합본.pdf"))
    go = b.run("다른판.py typeset.py 합본.pdf --names 아무개 --any-engine")
    return hurt(out + go, stop and "70.0" in out and not b.code and "확인할 것: WeasyPrint" in go and os.path.exists(os.path.join(b.dir, "합본.pdf")))


# ───────── 9판에서 더한 것 ─────────
SEVEN = ["펜윅은 계시가 역사의 술어라는 견해를 끝까지 물리쳤다.", "그가 겨눈 것은 신학자들이 아니라 그들이 빌려 온 역사학의 방법이었다.",
         "이 비판은 콜턴에게까지 거슬러 올라간다.", "다만 그는 앞선 세대의 물음이 헛되었다고 말하지는 않는다.",
         "성서의 낱말 하나하나가 오류 없이 받아 적은 것이라는 주장도 그에게는 똑같이 낯설었다.", "그렇지 않다면 교회의 선포는 제 근거를 잃을 것이다.",
         "뒤의 세 장은 이 긴장을 푸는 대신 더 팽팽하게 당긴다."]


def long_book(s, n=3):
    """단위마다 일곱 문장짜리 문단과 주가 있는 책. 문장이 저마다 달라 하나가 빠지면 어디서도 채워지지 않는다"""
    src = "[p. {0}]\n\n" + " ".join(E + ["The last three chapters tighten this tension instead of resolving it."]) + "¹\n\n[^1]: Cf. supra, n. 14; contra Smith (1998), who rejects this reading of the older debate."
    ko = "[p. {0}]\n\n" + " ".join(SEVEN) + "¹\n\n[^1]: 앞의 주 14 참조. 옛 논쟁을 이렇게 읽는 데 반대하는 Smith (1998)와는 갈린다."
    return Book(s, [(src.format(i + 1), ko.format(i + 1)) for i in range(n)])


@case("누락: 뒤의 고침이 지운 문장, 주, 주 번호, 숫자를 책 전체에서 한 번에 짚는다")
def _(s):
    said = {}
    for k, (f, old, new, want) in {
            "문장 하나": ("교열_01", " " + SEVEN[4], "", SEVEN[4][:12]), "짧은 문장": ("2교_01", SEVEN[2] + " ", "", SEVEN[2][:8]),
            "주의 뒷부분": ("교정", " 옛 논쟁을 이렇게 읽는 데 반대하는 Smith (1998)와는 갈린다.", "", "1998"),
            "주 전체": ("편집_01", "\n\n[^1]: 앞의 주 14 참조. 옛 논쟁을 이렇게 읽는 데 반대하는 Smith (1998)와는 갈린다.", "", "주가 다르다"),
            "주 번호": ("판정", SEVEN[6] + "¹", SEVEN[6], "본문의 주 번호와 주가 맞지 않는다"),
            "지우며 다른 문장을 늘림": ("교열_01", SEVEN[4] + " " + SEVEN[5], "그렇지 않다면 교회가 하는 선포는 마침내 제가 딛고 선 근거를 모두 잃고 말 것이다.", SEVEN[4][:12])}.items():
        b = long_book(s)
        b.fix(f, {"file": "u02.md", "old": old, "new": new, "why": ""})
        out = b.run("tool.py check")
        said[k] = True if want in out and "■ u02" in out and "■ u01" not in out and "■ u03" not in out else out.strip()[-120:]
    bad = {k: v for k, v in said.items() if v is not True}
    return hurt(str(bad), not bad)


@case("누락: 짚은 문장을 뒤의 고침으로 되살리면 글에 돌아오고 더 짚지 않는다")
def _(s):
    b = long_book(s)
    b.fix("교열_01", {"file": "u02.md", "old": " " + SEVEN[4], "new": "", "why": ""})
    was = b.run("tool.py check")
    b.fix("교정_2", {"file": "u02.md", "old": SEVEN[3], "new": SEVEN[3] + " " + SEVEN[4], "why": "교열에서 빠졌다"})
    fits, out = b.run("tool.py fixes 작업/검토/교정_2.json"), b.run("tool.py check")
    return hurt(was + fits + out, "사라진 글" in was and "1곳이 제자리" in fits and "걸리는 데가 없다" in out and SEVEN[4] in b.final("u02"))


@case("누락: 문장을 고쳐 쓰거나 합친 것과, 번역할 때 이미 본 후보는 다시 묻지 않는다")
def _(s):
    b = long_book(s)
    b.fix("교열_01", {"file": "u01.md", "old": SEVEN[0], "new": "펜윅은 계시를 역사의 술어로 보는 견해를 끝까지 거부했다.", "why": ""},
          {"file": "u01.md", "old": SEVEN[5], "new": "그것이 아니면 교회는 무엇에 기대어 선포하겠는가.", "why": ""},
          {"file": "u02.md", "old": SEVEN[2] + " " + SEVEN[3], "new": "이 비판은 콜턴에게까지 거슬러 올라가지만, 그는 앞선 세대의 물음이 헛되었다고 말하지는 않는다.", "why": ""})
    calm = b.run("tool.py check")
    b.write("작업/u03.md", b.read("작업/u03.md").replace(" (1998)", ""))          # 번역자가 원고를 낼 때 이미 짚은 후보
    seen, one = b.run("tool.py check"), b.run("tool.py check u03")
    return hurt(calm + seen, not b.code and "걸리는 데가 없다" in calm and "■" not in seen and "1곳" in seen and "1998" in one)


@case("누락: 원문이나 원고를 덜 받았으면 다 본 것처럼 말하지 않는다")
def _(s):
    b = long_book(s)
    os.remove(os.path.join(b.dir, "원문/u02.txt"))
    os.remove(os.path.join(b.dir, "작업/u03.md"))
    out = b.run("tool.py check")
    return hurt(out, b.code == 1 and "u02" in out and "u03" in out and "걸리는 데가 없다" not in out)


@case("누락: 교정, 출간 판정, 합본에서 todo가 받으라고 한 파일만으로 책 전체를 맞댄다")
def _(s):
    b, bad = long_book(s), []
    for f in [f"{u}" for u in ("u01", "u02", "u03")] + ["편집_01", "2교_01", "교열_01"]:
        b.fix(f)
    text = b.read("절차_합본.md")
    for step, name in (("교정", "교정"), ("출간 판정", "출간 판정"), ("합본", "합본")):
        part = re.search(rf"^## {step}\n(.*?)(?=^## |\Z)", text, re.M | re.S).group(1)
        if "`python3 tool.py check`" not in part:
            bad.append(f"‘{step}’에 책 전체를 맞대라는 말이 없다")
        far, todo = away(b)
        out = far.run("tool.py check")
        if f"할 일: {name}" not in todo or far.code or "걸리는 데가 없다" not in out:
            bad.append(f"{step}: {todo[-80:]} {out[-80:]}")
        b.fix("교정") if step == "교정" else b.write("작업/출간판정.md", "통과\n")
    return hurt(" / ".join(bad), not bad)


@case("번역어: 판정에서 고친 문장을 용어집과 나란히 보이고, 그 문단에 없는 번역어를 짚는다")
def _(s):
    b = Book(s, [unit([para(3), para(3, 1)])])
    b.write("작업/용어집_01.tsv", HEAD + "argument\t\t논증\t용어\t\t관용\t\t\nauthor\t\t저자\t용어\t\t관용\t\t\ndebate\t\t논쟁\t용어\t\t관용\t\t\n")
    b.fix("판정", {"file": "u01.md", "old": K[0], "new": K[0].replace("논증", "주장"), "kind": "오역", "meaning": True, "why": ""})
    out, plain_ = b.run("tool.py compare 작업/검토/판정.json --terms"), b.run("tool.py compare 작업/검토/판정.json")
    line = next((l for l in out.split("\n") if l.startswith("번역어:")), "")
    asks = re.search(r"compare 작업/검토/판정\*?\.json --terms", b.read("절차_합본.md"))
    return hurt(f"{asks} {out}", asks and "argument → 논증(이 문단에 없다)" in line and "author → 저자" in line and "저자(이 문단에 없다)" not in line and "debate" not in line and "번역어:" not in plain_)


# ───────── 10판에서 더한 것 ─────────
def part_of(b, doc, title):
    return re.search(rf"^##+ {title}\n(.*?)(?=^## |\Z)", b.read(doc), re.M | re.S).group(1)


def to_second(s):
    """2교를 할 차례인 책"""
    b = long_book(s)
    for f in ("u01", "u02", "u03", "편집_01"):
        b.fix(f)
    return b


@case("2교: 확인을 기다리던 고침은 끊겨도 남아, 다음 회차가 그 장을 확인부터 한다")
def _(s):
    b = to_second(s)
    b.write("작업/부분/2교제안_01.json", json.dumps({"fixes": [{"file": "u01.md", "old": SEVEN[0], "new": SEVEN[0].replace("끝까지", "마침내"), "kind": "오역", "meaning": True, "why": ""}]}, ensure_ascii=False))
    far, todo = away(b)
    got = os.path.exists(os.path.join(far.dir, "작업/부분/2교제안_01.json"))
    seen = far.run("tool.py compare 작업/부분/2교제안_01.json") if got else ""
    raw = "마침내" not in far.final("u01")          # 확인하지 않은 고침은 책에 들어가지 않는다
    line = next((l for l in todo.split("\n") if l.startswith("할 일: 편집 2교")), "")
    return hurt(todo, got and raw and "2교제안_01.json" in line and "확인부터" in line and "마침내" in seen)


@case("2교: 한 단위만 보고 끊긴 장을 끝난 것으로 알지 않는다. 편집자는 작업/ 밖에 적고, 다 본 뒤에 제안으로 올린다")
def _(s):
    b = to_second(s)
    part = part_of(b, "절차_편집.md", "편집 2교")
    ask, say = part.split("```text", 1)[1], part.split("```text", 1)[0]
    where = re.search(r"(\S*/<[^>]*NN[^>]*>\.json)에 적는다", ask).group(1)          # 편집자가 단위마다 적는 자리
    b.write(re.sub(r"<([^>]*)>", lambda m: m.group(1).replace("NN", "01"), where), '{"fixes": []}')
    todo = b.run("tool.py todo")
    order = [say.find(x) for x in ("작업/부분/2교제안_NN.json", "tool.py compare", "작업/검토/2교_NN.json")]
    return hurt(f"{where} {order} {todo}", "할 일: 편집 2교" in todo and -1 not in order and order == sorted(order))


@case("교정: 교정자가 막 적은 것을 다 끝난 교정으로 알지 않는다. 남은 확인을 마친 뒤에 끝난 표시를 한다")
def _(s):
    b = to_second(s)
    for f in ("2교_01", "교열_01"):
        b.fix(f)
    part = part_of(b, "절차_합본.md", "교정")
    ask, say = part.split("```text", 1)[1], part.split("```text", 1)[0]
    name = re.search(r"작업/검토/(\S+)\.json에 적는다\. \{", ask).group(1)
    b.fix(name, {"file": "u01.md", "old": SEVEN[0], "new": SEVEN[0].replace("끝까지", "마침내"), "why": ""})
    far, todo = away(b)
    fixed = far.final("u01")
    b.fix("교정", {"file": "u01.md", "old": SEVEN[0], "new": SEVEN[0].replace("끝까지", "마침내"), "why": ""})
    done, last = b.run("tool.py todo"), b.run("tool.py apply")
    return hurt(f"{name} {todo[-200:]} {last}", "할 일: 교정" in todo and "2부터" in todo and "마침내" in fixed and "할 일: 출간 판정" in done and "0곳은 자리를" in last and "맨 나중에" in say)


@case("검수: 검수자가 하나면 파일 하나로 모으고, 있어야 할 파일이 없으면 까닭을 말하고 멈춘다")
def _(s):
    b = long_book(s)
    b.write("검수/u01_가.json", json.dumps([{"old": SEVEN[0], "new": SEVEN[0].replace("끝까지", "마침내"), "kind": "오역", "meaning": True, "why": ""}], ensure_ascii=False))
    miss = b.run("tool.py fixes 검수/u01_가.json 검수/u01_나.json --out 작업/검토/u01.json")
    stop = b.code == 1 and "Traceback" not in miss and "검수/u01_나.json" in miss and not os.path.exists(os.path.join(b.dir, "작업/검토/u01.json"))
    one = b.run("tool.py fixes 검수/u01_가.json --out 작업/검토/u01.json")
    text = b.read("실행_지시문.md")
    says = re.search(r"한 명이면[^.]*검수/uNN_가\.json", text) and "하나였으면" in text
    return hurt(f"{bool(says)} {miss[-160:]} {one}", stop and not b.code and "마침내" in b.final() and says)


@case("요약: 원고가 조각으로 나뉜 단위도 이은 글로 요약을 되살리게 하고, 뒤쪽을 이어 옮길 때 있는 조각을 덮지 않는다")
def _(s):
    b = long_book(s)
    t = b.read("작업/u02.md")
    for f in ("작업/u02.md", "작업/요약/u02.md"):
        os.remove(os.path.join(b.dir, f))
    k = t.index(SEVEN[2])
    b.write("작업/u02_1.md", t[:k])
    b.write("작업/u02_2.md", t[k:t.index("\n\n[^1]")])
    b.write("작업/u02_3.md", t[t.index("[^1]"):])
    todo, part, whole = b.run("tool.py todo"), part_of(b, "실행_지시문.md", "요약이 없는 단위"), b.final("u02")
    asks = "tool.py apply" in part and "원고/uNN.md" in part and "다음 번호" in part
    return hurt(f"{asks} {todo}", asks and "빠진 것 채우기 | u02" in todo and all(x in whole for x in SEVEN) and "[^1]" in whole)


@case("판정: 다시 검수한 장의 고침을 새 번호로 모으면 단위가 저절로 적히고, 앞의 검수와 판정을 덮지 않는다")
def _(s):
    b = long_book(s)
    b.fix("u01", {"old": SEVEN[1], "new": SEVEN[1].replace("빌려 온", "빌린"), "kind": "우리말", "why": ""})
    b.fix("판정", {"file": "u03.md", "old": SEVEN[2], "new": SEVEN[2].replace("이 비판", "그 비판"), "kind": "오역", "meaning": True, "why": ""})
    keep = b.read("작업/검토/u01.json"), b.read("작업/검토/판정.json")
    for u, i in (("u01", 0), ("u02", 5)):
        b.write(f"검수/{u}_가.json", json.dumps([{"old": SEVEN[i], "new": SEVEN[i].replace("끝까지", "마침내").replace("제 근거", "그 근거"), "kind": "오역", "meaning": True, "why": ""}], ensure_ascii=False))
    text = part_of(b, "절차_합본.md", "출간 판정")
    m = re.search(r"`python3 (tool\.py fixes 검수/u05_가\.json …? ?--out 작업/검토/판정_2\.json)`", text)
    if not m:
        return "다시 검수한 고침을 어디에 어떻게 모으는지 적혀 있지 않다"
    if "작업/uNN.md 대신" not in text or "원고/uNN.md" not in text:
        return "다시 검수할 때 초고를 보게 한다"
    out = b.run("tool.py fixes 검수/u01_가.json 검수/u02_가.json --out 작업/검토/판정_2.json")
    ends = b.final("u01") + b.final("u02") + b.final("u03")
    return hurt(out, not b.code and keep == (b.read("작업/검토/u01.json"), b.read("작업/검토/판정.json")) and all(x in ends for x in ("마침내", "그 근거", "그 비판", "빌린")))


@case("판정: 새 대화가 이어받아도 앞에서 뽑은 자리를 피해 다음 표본을 뽑는다")
def _(s):
    b = Book(s, [unit([para(5, i) for i in range(30)], 1 + 30 * k) for k in range(4)], ["1장", "1장", "2장", "2장"])
    spots = lambda: set(re.findall(r"^■ (\S+:\S+)", b.read("표본.md"), re.M))
    b.run("tool.py sample --chars 6000")
    one = spots()
    b.run("tool.py sample --chars 6000 --seed 2")
    two = spots()
    os.remove(os.path.join(b.dir, "표본.md"))          # 새 환경에는 표본.md가 없다
    out = b.run("tool.py sample --chars 6000 --seed 3 --skip " + " ".join(sorted(two)))
    text = part_of(b, "절차_합본.md", "출간 판정")
    return hurt(out, not b.code and len(two) > len(one) and spots() and not spots() & two and "--seed 3" in text and "--skip" in text)


@case("합본: 판정의 고침 파일이 여럿이면 모두 용어집과 나란히 보인다")
def _(s):
    b = long_book(s)
    b.fix("판정", {"file": "u01.md", "old": SEVEN[0], "new": SEVEN[0].replace("끝까지", "마침내"), "why": ""})
    b.fix("판정_2", {"file": "u02.md", "old": SEVEN[1], "new": SEVEN[1].replace("빌려 온", "빌린"), "why": ""})
    out = b.run("tool.py compare 작업/검토/판정.json 작업/검토/판정_2.json --terms")
    asks = "작업/검토/판정*.json" in part_of(b, "절차_합본.md", "합본")
    return hurt(f"{asks} {out}", asks and not b.code and "【" in out and "마침내" in out and "빌린" in out and out.count("번역어:") == 2)


@case("지침: 두 가지로 읽히는 not … because, 독일어와 라틴어의 작은 말, 특정 역본에 기댄 논증을 다룬다")
def _(s):
    g, b = open(os.path.join(s, "assets", "guidelines.md"), encoding="utf-8").read(), open(os.path.join(s, "references", "scripture.md"), encoding="utf-8").read()
    lack = [w for w in ("not … because", "weil", "non quia", "wohl", "doch", "quidem") if w not in g] + [w for w in ("특정 역본",) if w not in b]
    return True if not lack else "없는 것: " + ", ".join(lack)


@case("지침: 책마다 따로 정한 규칙이 일반 규칙보다 먼저라고 적혀 있고, 성서 인용이 그 예외임을 밝힌다")
def _(s):
    b = Book(s, [("[p. 1]\n\nA.", None)])
    g = b.read("번역지침.md")
    own = g[g.index("## 이 책에만 있는 규칙"):].split("{{")[0]          # 채울 자리({{ }}) 밖에 있어야 채운 뒤에도 남는다
    t = open(os.path.join(s, "references", "scripture.md"), encoding="utf-8").read()
    l = next((x for x in t.split("\n") if x.startswith("- 인용과 암시는")), "")
    return hurt(f"{own!r} {l}", "위의 규칙과 다르면" in own and "예외다" in l and "‘인용문은 이 책의 문장에서 옮긴다’" in l and "인용문은 이 책의 문장에서 옮긴다" in g)


@case("조판: 라틴어와 그리스어 인용 뒤의 [우리말]은 주로 바뀌지 않고 그대로 찍히며, 누가 붙였는지 일러두기로 알린다")
def _(s):
    lib("weasyprint", "pymupdf", "lxml")
    import pymupdf
    la, gr, say = "credis in remissionem peccatorum et vitam aeternam per sanctam ecclesiam", "ἡ ψυχὴ μελετᾷ εἶναι θεός", "라틴어와 그리스어 인용 바로 뒤의 [ ]는 옮기면서 붙인 우리말이다."
    en = f"[p. 1]\n\n{para(3)[0]} “{la}” (2).¹\n\n{para(3, 3)[0]} {gr} (3).\n\n[^1]: Cf. {gr}."
    ko = f"[p. 1]\n\n{para(3)[1]} “{la}” [죄의 용서를 네가 믿느냐](2).¹\n\n{para(3, 3)[1]} {gr} [영혼은 애써 닮으려 한다](3).\n\n[^1]: {gr} [영혼은 애써 닮으려 한다] 참조."
    b = Book(s, [(en, ko)])
    chk = b.run("tool.py check u01")
    k = json.loads(b.read("책.json"))
    k["일러두기"] = [say]
    b.write("책.json", json.dumps(k, ensure_ascii=False))
    out = b.run("typeset.py 합본.pdf --names 아무개")
    if b.code:
        return out[-200:]
    t = re.sub(r"\s", "", "".join(q.get_text() for q in pymupdf.open(os.path.join(b.dir, "합본.pdf"))))
    told = open(os.path.join(s, "references", "scripture.md"), encoding="utf-8").read()
    return hurt(chk + out, "걸리는 데가 없다" in chk and "역주 0개" in out and t.count("[죄의용서를네가믿느냐]") == 1 and t.count("[영혼은애써닮으려한다]") == 2 and re.sub(r"\s", "", say) in t and say in told and "책.json의 ‘일러두기’" in told)


@case("소제목: 아래 단계 소제목(###)이 빠지면 짚고, 합본에는 # 없이 윗단계보다 작게 찍힌다")
def _(s):
    lib("weasyprint", "pymupdf")
    import pymupdf
    ko = f"[p. 1]\n\n# 첫 장 (One)\n\n{para(4)[1]}\n\n## 큰 갈래 (Big)\n\n{para(4, 1)[1]}\n\n### 작은 갈래 (Small)\n\n{para(4, 2)[1]}"
    en = f"[p. 1]\n\n# One\n\n{para(4)[0]}\n\n## Big\n\n{para(4, 1)[0]}\n\n### Small\n\n{para(4, 2)[0]}"
    b = Book(s, [(en, ko.replace("### 작은 갈래 (Small)\n\n", ""))])
    lost = b.run("tool.py check u01")
    b.write("작업/u01.md", ko)
    fine = b.run("tool.py check u01")
    out = b.run("typeset.py 합본.pdf --partial")
    f = os.path.join(b.dir, "합본.pdf")
    if not os.path.exists(f):
        return out[-200:]
    S = [(x["text"], x["size"]) for g in pymupdf.open(f) for k in g.get_text("dict")["blocks"] for l in k.get("lines", []) for x in l["spans"]]
    big, small = (max((z for x, z in S if w in x), default=0) for w in ("큰 갈래", "작은 갈래"))
    return hurt(f"{lost} {fine} {big} {small}", "아래 단계 소제목" in lost and "소제목" not in fine and big > small > 0 and not any("#" in x for x, _ in S))


@case("앞뒤: 검은 띠 위의 흰 글을 가운데로 모아 앉힌다")
def _(s):
    b = around(s)
    b.write("작업/앞뒤.md", re.sub(r"(\[쪽 2\]\n\n)", r"\1! 띠 x=40 y=300 w=300 h=40\n\n@ x=40 y=325 w=300 글=14/18 가운데 흰글\n띠 위의 글\n\n", b.read("작업/앞뒤.md"), count=1))
    out = b.run("front.py build 앞뒤.pdf")
    if b.code:
        return out[-200:]
    import pymupdf
    for g in pymupdf.open(os.path.join(b.dir, "앞뒤.pdf")):
        for k in g.get_text("dict")["blocks"]:
            for l in k.get("lines", []):
                for x in l["spans"]:
                    if "띠 위의" in x["text"]:
                        bar = [d["rect"] for d in g.get_drawings() if d.get("fill") and max(d["fill"]) < 0.4 and d["rect"].width > 100]
                        mid = (x["bbox"][0] + x["bbox"][2]) / 2
                        return hurt(f"{x['color']:x} {bar} {mid}", x["color"] == 0xFFFFFF and any(r.y0 < x["bbox"][1] + 3 and r.y1 > x["bbox"][3] - 3 and abs((r.x0 + r.x1) / 2 - mid) < 3 for r in bar))
    return "띠 위의 글이 없다"


# ───────── 결산 ─────────
SENT = ["The first group claims that practice comes before belief in every one of the cases it studies here.", "The second group often holds that belief shapes the practices which are found in everyday social life.",
        "A third view, competence or ruled use, is formed only in the community that argues about it openly.", "Neither side denies that the boundary is drawn anew whenever the two communities meet and trade."]


MINI = """# 『{{제목}}』 번역 지침

원서: {{원서}}

## 이 책
{{이 책의 주장}}

## 번역의 목표
저자의 사유를 옮긴다.

## 문장
했다체 직역이다.

1. 이름을 되풀이한다.
2. 꾸미는 말은 꾸밈받는 말 바로 앞에 둔다. ‘…의 …의 …의’가 세 번 겹치면 푼다.
3. 부정의 범위를 지킨다.

## 번역어
- 용어집을 따른다.

## 고침의 유형
- 관계: 걸리는 데가 틀어졌다.

## 원고 형식
단위 파일을 따른다.

## 이 책에만 있는 규칙
{{규칙}}
"""


def blank(s):
    """쌓인 것이 없고 지침이 짧은 스킬. 결산이 쌓이고 지침이 바뀌어도 아래 시험의 답이 달라지지 않게 한다."""
    if not os.path.exists(os.path.join(s, "scripts", "settle.py")):
        raise RuntimeError("결산이 없다")
    d = os.path.join(tempfile.mkdtemp(prefix="skilltest_"), "스킬")
    shutil.copytree(s, d, ignore=shutil.ignore_patterns("__pycache__"))
    for f, x in (("rules.tsv", None), ("terms.tsv", None), ("record.tsv", None), ("cases.json", "[]\n")):
        q = os.path.join(d, "knowledge", f)
        head = open(q, encoding="utf-8").readline() if x is None else x
        with open(q, "w", encoding="utf-8") as g:
            g.write(head)
    with open(os.path.join(d, "assets", "guidelines.md"), "w", encoding="utf-8") as g:
        g.write(MINI)
    return d


def settled(s, chapters=("1장", "2장", "3장"), heavy=(1, 2)):
    """장마다 단위 하나인 다 끝난 책. heavy에 든 장에서는 같은 갈래의 잘못이 뜻을 바꾸었다."""
    n = len(chapters)
    b = Book(s, [unit([(SENT[i % 4], f"틀린 문장 {i + 1}이다."), para(2, i)], i + 1) for i in range(n)], list(chapters))
    for i in range(1, n + 1):
        b.fix(f"u{i:02d}", {"old": f"틀린 문장 {i}이다.", "new": f"바른 문장 {i}이다.", "source": SENT[(i - 1) % 4], "kind": "관계", "meaning": i in heavy, "why": "앞말이 꾸미는 절에 걸린다"})
    b.write("작업/용어집_01.tsv", HEAD + "Martin Fenwick\t\t마틴 펜윅\t이름\t지어낸 신학자(12쪽)\t관용\t\t\npractice\t\t실천\t용어\t12–13쪽. 되풀이하는 행위\t관용\t\t\nbelief\t\t믿음\t용어\t\t미확인\t\t\nthe thesis\t\t그 논제\t문장\t\t관용\t\t\n")
    b.write("작업/진행/R001_시작.json", '{"때": "2026-12-29 10:00 +0900"}')
    b.write("작업/진행/R001_끝.json", '{"때": "2026-12-29 11:30 +0900"}')
    b.gather = b.run("settle.py gather")
    return b


def sorted_out(b, s, ground, text="", no="", name="앞말이 꾸미는 절에 걸린다"):
    """갈래 하나를 적고, text가 있으면 스킬 지침의 4번 규칙에 합친다."""
    b.write("결산/갈래.json", json.dumps([{"번호": no, "갈래": name, "보기": "A → B → C", "근거": ground, "어디": "문장 4" if text else "", "글": text, "방식": "합침" if text else ""}], ensure_ascii=False))
    out = b.run(f"settle.py weigh --skill {s}")
    if text:
        b.write("결산/지침.md", b.read("결산/옛지침.md").replace("‘…의 …의 …의’가 세 번 겹치면 푼다.", "‘…의 …의 …의’가 세 번 겹치면 푼다. " + text))
    b.write("결산/용어.tsv", b.read("결산/용어.tsv").replace("\n\t", "\n신학\t"))
    return out


def sat(b, s, bad=("옛",), other=()):
    """네 사람이 답하고 채점한다. bad에 든 쪽의 답은 모두 같은 잘못을 한다."""
    b.run(f"settle.py quiz --skill {s}")
    K = json.loads(b.read("결산/열쇠.json"))
    for d, k in K["벌"].items():
        b.write(f"시험/{d}/답.json", json.dumps([{"문제": i, "번역": f"{k}답{i}끝"} for i in range(1, len(K["문제"]) + 1)], ensure_ascii=False))
    b.run("settle.py sheet")
    G = []
    for block in b.read("시험/채점지.md").split("■ ")[1:]:
        i, who = int(block.split("\n")[0]), dict((int(n), k) for n, k in re.findall(r"^답 (\d): (옛|새)답", block, re.M))
        guard = K["문제"][i - 1]["지킴"]
        G.append({"문제": i, "같은 잘못": [n for n, k in who.items() if k in bad and not guard], "다른 잘못": [n for n, k in who.items() if k in other]})
    b.write("시험/채점.json", json.dumps(G, ensure_ascii=False))
    return b.run(f"settle.py grade --skill {s}")


def packed(b, s):
    out = b.run(f"settle.py pack --untested --skill {s}")
    d = os.path.join(b.dir, "결산", "스킬", "book-translation-pipeline")
    return out, d, lambda f: open(os.path.join(d, f), encoding="utf-8").read()


FIX4 = "조사가 붙은 말 바로 뒤에 다른 말을 꾸미는 절을 두지 않는다."


@case("결산: 합본을 보낸 뒤의 회차는 결산을 하고, 결산까지 마쳐야 책이 끝난다")
def _(s):
    b = Book(s, [unit([para(2)])])
    b.write("견적/설정_01.json", json.dumps({"run": {"edit_passes": 2}}))
    for f in ("u01", "편집_01", "2교_01", "교열_01", "교정"):
        b.fix(f)
    b.write("작업/출간판정.md", "통과\n")
    before = b.run("tool.py todo")
    b.run("round.py begin")
    b.run("round.py end R001 --sent")
    again = b.run("round.py begin")
    after = b.run("tool.py todo")
    b.write("작업/부분/결산_갈래_1.json", "[]")
    half = b.run("tool.py todo")
    b.write("작업/결산.md", "끝\n")
    close = b.run("tool.py todo")
    b.run("round.py end R002 --done")
    done = b.run("round.py begin")
    return hurt(before + again + after + half + close + done, "할 일: 합본" in before and "R002 회차를 열었다" in again and "할 일: 결산 |" in after and "하다 만" in half
                and "할 일: 결산 닫기" in close and done.startswith("비켜난다"))


@case("결산: 지시문이 합본 뒤에 예약을 끄지 않고 결산으로 넘기며, 노력 단계가 정해져 있다")
def _(s):
    r = lambda f: open(os.path.join(s, f), encoding="utf-8").read()
    t = r("assets/finish.md")
    return hurt(t[-600:], "--sent" in t and "--done" not in t and "--done" in r("assets/settle.md") and "결산" in r("assets/schedule.md") and '"결산": "xhigh"' in r("assets/environment.md") and "보낸 뒤에만 이 예약" not in r("assets/schedule.md"))


@case("결산: 고침, 일한 시간, 다른 책에서도 쓸 만한 용어를 모은다. 되풀이 문장과 미확인, 이 책의 쪽수는 빼 준다")
def _(s):
    s = blank(s)
    b = settled(s)
    t, w, r = b.read("결산/자료.md"), b.read("결산/용어.tsv"), b.read("결산/실적.tsv")
    return hurt(b.gather + w + r, "뜻이 달라지는 것 2건" in t and "틀린 문장 1이다." in t and "마틴 펜윅" in w and "실천" in w and "믿음" not in w and "그 논제" not in w and "쪽" not in w.split("\n", 1)[1] and "\t1.5\t" in r)


@case("결산: 두 장에서 뜻을 바꾸었거나 다른 책에서도 나온 갈래만 올릴 자격이 있다")
def _(s):
    s = blank(s)
    b = settled(s)
    two, one = sorted_out(b, s, [1, 2]), sorted_out(b, s, [1, 3])
    d = os.path.join(tempfile.mkdtemp(), "스킬")
    shutil.copytree(s, d)
    with open(os.path.join(d, "knowledge", "rules.tsv"), "a", encoding="utf-8") as f:
        f.write("E01\t앞말이 꾸미는 절에 걸린다\t\t앞 책: 1장 1건, 뜻 1장 1건\t대기\t\t\t2026-01-01\n")
    past = sorted_out(b, d, [3], no="E01")
    return hurt(two + one + past, two.startswith("자격 있음") and one.startswith("대기") and past.startswith("자격 있음") and "앞 책" in past)


@case("결산: 시험지는 어느 쪽이 옛 지침인지, 무엇을 보려는지 드러내지 않고, 같은 문제를 네 벌에 낸다")
def _(s):
    s = blank(s)
    b = settled(s, ("1장", "2장", "3장", "4장"), (1, 2, 3, 4))
    sorted_out(b, s, [1, 2], FIX4)
    b.run(f"settle.py quiz --skill {s}")
    Q, G = [b.read(f"시험/{d}/문제.md") for d in "가나다라"], [b.read(f"시험/{d}/지침.md") for d in "가나다라"]
    side = json.loads(b.read("결산/열쇠.json"))
    return hurt(Q[0], len(set(Q)) == 1 and "틀린 문장" not in Q[0] and "옛" not in Q[0] and SENT[0] in Q[0] and sum(FIX4 in g for g in G) == 2 and [FIX4 in g for g in G] == [side["벌"][d] == "새" for d in "가나다라"]
                and "{{" not in G[0] and sum(q["지킴"] for q in side["문제"]) == 2 and sorted(os.listdir(os.path.join(b.dir, "시험", "가"))) == ["문제.md", "지침.md"])


@case("결산: 시험에서 줄어든 갈래만 올린다. 줄지 않았거나 다른 잘못이 늘면 묶지 않는다")
def _(s):
    s = blank(s)
    got = []
    for bad, other in ((("옛",), ()), (("옛", "새"), ()), ((), ()), (("옛",), ("새",))):
        b = settled(s)
        sorted_out(b, s, [1, 2], FIX4)
        g = sat(b, s, bad, other)
        p, d, r = packed(b, s)
        got.append((g.split(" |")[0], b.code == 0, p.strip().split("\n")[-1][:80]))
    return hurt(str(got), [x[:2] for x in got] == [("올림", True), ("대기", False), ("대기", False), ("올림", False)])


@case("결산: 묶으면 판이 하나 오르고 지침, 장부, 용어, 문제, 실적이 들어간다. 스킬 폴더는 그대로 둔다")
def _(s):
    s = blank(s)
    b = settled(s)
    was = {f: open(os.path.join(s, f), encoding="utf-8").read() for f in ("SKILL.md", "assets/guidelines.md", "knowledge/rules.tsv", "knowledge/terms.tsv")}
    sorted_out(b, s, [1, 2], FIX4)
    sat(b, s)
    out, d, r = packed(b, s)
    if b.code:
        return out
    ed = lambda t: int(re.search(r"^판: \S+?\.(\d+)", t, re.M).group(1))
    z = [f for f in os.listdir(os.path.join(b.dir, "결산")) if f.endswith(".skill")]
    inside = zipfile.ZipFile(os.path.join(b.dir, "결산", z[0])).namelist() if z else []
    kept = all(open(os.path.join(s, f), encoding="utf-8").read() == t for f, t in was.items())
    ledger = r("knowledge/rules.tsv").strip().split("\n")[-1]
    return hurt(out + ledger, ed(r("SKILL.md")) == ed(was["SKILL.md"]) + 1 and re.search(r"^판: (\S+)", r("SKILL.md"), re.M).group(1) in r("scripts/tool.py") and FIX4 in r("assets/guidelines.md") and "합침\t문장 4" in ledger and "2장 2건, 뜻 2장 2건" in ledger
                and "마틴 펜윅" in r("knowledge/terms.tsv") and len(json.loads(r("knowledge/cases.json"))) >= 2 and "시험\t서지" in r("knowledge/record.tsv") and "book-translation-pipeline/SKILL.md" in inside and not any("__pycache__" in x for x in inside) and kept)


@case("결산: 규칙이 불어나는 지침은 묶지 않는다(크기, 새 번호의 수, 책의 표시, 빠진 절)")
def _(s):
    s = blank(s)
    got = []
    g = open(os.path.join(s, "assets/guidelines.md"), encoding="utf-8").read()
    more = "\n".join(f"{n}. 규칙이다." for n in range(4, 7))
    for t in (FIX4 + " 보기" * 3000, FIX4, FIX4 + " (u13 뒤에 넣었다, 2026-12-29)", FIX4):
        b = settled(s)
        sorted_out(b, s, [1, 2], t)
        if len(got) == 1:
            b.write("결산/지침.md", b.read("결산/지침.md").replace("\n\n## 번역어\n", "\n" + more + "\n\n## 번역어\n"))
        if len(got) == 3:
            b.write("결산/지침.md", b.read("결산/지침.md").replace("## 이 책에만 있는 규칙\n", ""))
        sat(b, s)
        got.append((packed(b, s)[0], b.code))
    return hurt(str([x[0][-150:] for x in got]), all(c for _, c in got) and all(w in x for w, (x, _) in zip(("한도", "개 늘었다", "책의 표시", "절의 이름"), got)))


@case("결산: 지침을 바꾸지 않아도 장부에는 남아, 다음 책에서 같은 잘못이 나오면 올릴 자격이 생긴다")
def _(s):
    s = blank(s)
    b = settled(s, heavy=(1,))
    sorted_out(b, s, [1])
    out, d, r = packed(b, s)
    if b.code or r("assets/guidelines.md") != open(os.path.join(s, "assets/guidelines.md"), encoding="utf-8").read():
        return out
    c = settled(d, heavy=(1,))
    c.write("책.json", c.read("책.json").replace('"제목": "시험"', '"제목": "둘째 책"'))
    c.run("settle.py gather")
    nxt = sorted_out(c, d, [1], no="E01")
    two = packed(c, d)
    return hurt(nxt + two[0], nxt.startswith("자격 있음") and "시험: " in two[2]("knowledge/rules.tsv") and "둘째 책: " in two[2]("knowledge/rules.tsv") and two[2]("knowledge/record.tsv").count("\n") == 3)


@case("결산: 같은 책을 두 번 결산해도 겹쳐 쌓이지 않는다")
def _(s):
    s = blank(s)
    b = settled(s)
    sorted_out(b, s, [1, 2])
    _o, d, r = packed(b, s)
    once = os.path.join(tempfile.mkdtemp(), "스킬")
    shutil.copytree(d, once)
    sorted_out(b, once, [1, 2], no="E01")
    out, d, r = packed(b, once)
    return hurt(out + r("knowledge/rules.tsv"), b.code == 0 and all(r(f"knowledge/{f}") .count("\n") == n for f, n in (("rules.tsv", 2), ("record.tsv", 2), ("terms.tsv", 3))) and r("knowledge/rules.tsv").count("시험: ") == 1)


@case("결산: 끊겨도 갈래와 지침, 시험 결과를 되살린다. 달라진 것만 다음 번호로 베낀다")
def _(s):
    s = blank(s)
    b = settled(s)
    sorted_out(b, s, [1, 2], FIX4)
    one, same = b.run("settle.py save"), b.run("settle.py save")
    b.write("결산/갈래.json", b.read("결산/갈래.json").replace("A → B", "가 → 나"))
    two = b.run("settle.py save")
    shutil.rmtree(os.path.join(b.dir, "결산"))
    back = b.run("settle.py gather")
    return hurt(one + same + two + back, "결산_갈래_1.json" in one and "없음" in same and two.split()[2:] == ["작업/부분/결산_갈래_2.json"] and "가 → 나" in b.read("결산/갈래.json") and FIX4 in b.read("결산/지침.md"))


@case("공용 용어집: 새 책의 원문에 나오는 말만 꺼내고, 이름은 그대로, 개념어는 다시 따지게 한다")
def _(s):
    s = blank(s)
    b = settled(s)
    d = os.path.join(tempfile.mkdtemp(), "스킬")
    shutil.copytree(s, d)
    with open(os.path.join(d, "knowledge", "terms.tsv"), "a", encoding="utf-8") as f:
        f.write("신학\tcommunity;communities\t공동체\t용어\t사회와 구별\t관용\t앞 책\n신학\tPaul Colton\t폴 콜턴\t이름\t\t관용\t앞 책\n철학\tpractice\t실천\t용어\t\t관용\t앞 책\n신학\tgroup\t집단\t이름\t\t관용\t앞 책\n")
    subprocess.run([sys.executable, os.path.join(d, "scripts", "settle.py"), "borrow", "신학"], cwd=b.dir, capture_output=True)
    t = b.read("후보.tsv")
    none = b.run(f"settle.py borrow 음악 --skill {d}")
    b.run("tool.py glossary 후보.tsv")
    return hurt(t + none, "공동체" in t and "콜턴" not in t and "실천" not in t and re.search("community.*미확인", t) and re.search("group.*관용", t) and "신학 3개" in none and "공동체" in b.read("작업/용어집_02.tsv"))


def trial(skill, only):
    R = {}
    for name, f in CASES:
        if only not in name:
            continue
        try:
            r = f(skill)
        except Skip as x:
            r = x
        except Exception as x:
            r = f"멈췄다: {type(x).__name__} {str(x)[:120]}"
        R[name] = r
        print(".", end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)
    return R


# ───────── 19.1판에서 더한 것 ─────────
def folk(s, both=True):
    """nation과 people이 모두 ‘민족’이 된 책"""
    EN = ["The nation guards its border with care.", "A people keeps its songs for a long time.", "The people of the valley speak slowly.", "Every people tells of its first winter.",
          "The scribe copied the letter twice.", "The river froze before the envoys came.", "No witness saw the seal."]
    KO = ["그 민족은 국경을 조심스레 지킨다.", "한 민족은 오래도록 제 노래를 간직한다.", "골짜기의 민족은 느리게 말한다.", "모든 민족이 저의 첫 겨울을 이야기한다.",
          "서기는 그 편지를 두 번 베꼈다.", "사신들이 오기 전에 강이 얼었다.", "그 인장을 본 증인은 없다."]
    if both:
        EN, KO = EN + ["For this author a nation has laws, while a people has only memory."], KO + ["이 저자에게 민족은 법이 있지만, 민족에게는 기억만 있다."]
    b = Book(s, [("[p. 1]\n\n" + "\n\n".join(EN), "[p. 1]\n\n" + "\n\n".join(KO))])
    b.write("작업/용어집_01.tsv", HEAD + "nation\t\t민족\t용어\t\t관용\t\t\n")
    return b


@case("일관성: 서로 다른 원어가 우리말 하나로 뭉친 것을 찾고, 함께 나오는 자리를 알린다")
def _(s):
    out = folk(s).run("tool.py consistency")
    hits = [l for l in out.split("\n") if l.startswith("뭉친 번역어 ")]
    return hurt(out, len(hits) == 1 and "‘민족’" in hits[0] and "people" in hits[0] and "u01 1쪽" in hits[0])


@case("일관성: 용어집이 두 말에 같은 번역어를 준 것도 알리되, 한 문단에 함께 나오지 않는 말은 내지 않는다")
def _(s):
    b = folk(s)
    b.write("작업/용어집_02.tsv", HEAD + "nation\t\t민족\t용어\t\t관용\t\t\npeople\t\t민족\t용어\t\t관용\t\t\n")
    one, two = b.run("tool.py consistency"), folk(s, False).run("tool.py consistency")
    return hurt(one + two, "용어집에서 people에도 쓴다" in one and "뭉친 번역어의 후보 0개" in two)


@case("일관성: 한 장에서 뭉친 말은, 다른 장들이 그 말을 달리 옮겼어도 찾는다")
def _(s):
    b = folk(s)
    one = (b.read("원문/u01.txt").split("[원문]\n")[-1], b.read("작업/u01.md"))
    far = ("[p. 9]\n\n" + "\n\n".join(f"Some people of town {i} sold bread." for i in range(12)), "[p. 9]\n\n" + "\n\n".join(f"{i}번 마을의 사람들 몇이 빵을 팔았다." for i in range(12)))
    c = Book(s, [(one[0][one[0].index("[p. 1]"):], one[1]), far], chapters=["1장", "2장"])
    c.write("작업/용어집_01.tsv", HEAD + "nation\t\t민족\t용어\t\t관용\t\t\n")
    out = c.run("tool.py consistency u01")
    return hurt(out, "뭉친 번역어 ‘민족’" in out and "people" in out)


def paced(s, *more, chars=600000):
    b = Book(s, [("[p. 1]\n\n" + E[1], "[p. 1]\n\n" + K[1])])
    vol = dict(file="x", pages=1, mode="", lang="en", body_pages=100, chars=chars, skipped_index_pages=0, skipped_bibliography_chars=0)
    b.write("견적/세기.json", json.dumps(dict(volumes=[vol], chars=chars, body_pages=100, lang="en", small_share=0, other_share=0, sentence_words=20, read_quality=1, rescan=False, notes=[])))
    b.run("estimate.py plan --density 2 --plan pro " + " ".join(more))
    return b, lambda: json.loads(b.read("견적/설정_%02d.json" % max(int(f[3:5]) for f in os.listdir(os.path.join(b.dir, "견적")) if re.fullmatch(r"설정_\d+\.json", unicodedata.normalize("NFC", f)))))


@case("간격: 기본은 5시간 간격이고, 한도가 모자라도 간격은 그대로 두고 옮기는 양만 줄인다")
def _(s):
    b, now = paced(s)
    first = now()
    b.run("estimate.py pilot --chars 60000 --second 9 --weekly 0 60")          # 세 단위에 한 주 치의 60%가 들었다
    x = now()
    n = x["run"]["units_per_run"]
    turns = [int(b.run(f"estimate.py turn --index {i}")) for i in range(16)]
    return hurt(str((first["run"], x["run"], turns)), first["mode"] == x["mode"] == "간격" and first["run"]["every_hours"] == x["run"]["every_hours"] == 5 and n < 0.5 and sum(turns) == 16 * n and "한 단위를" in b.read("견적/견적서.md"))


@case("간격: 말한 대로 8시간이나 쉬지 않는 것으로 시작하고, 하던 책도 바꾼다")
def _(s):
    b, now = paced(s, "--every", "8")
    got = [(now()["run"]["mode"], now()["run"]["every_hours"])]
    for more in ("--mode 이어서", "--every 6", "--every 12"):
        b.run("estimate.py pace " + more)
        got.append((now()["run"]["mode"], now()["run"]["every_hours"]))
    b.run("estimate.py recheck --chars 20000 --units 1 --escaped 0")
    got.append((now()["run"]["mode"], now()["run"]["every_hours"]))
    c, other = paced(s, "--mode", "이어서")
    got.append((other()["run"]["mode"], other()["run"]["every_hours"]))
    return hurt(str(got), got == [("간격", 8), ("이어서", 1), ("간격", 6), ("간격", 12), ("간격", 12), ("이어서", 1)])


@case("간격: 회차를 이어 갈지는 그 책의 설정을 따른다. 본보기의 기본값이 바뀌어도 하던 책은 그대로다")
def _(s):
    t = open(os.path.join(s, "assets", "run.md"), encoding="utf-8").read()
    part = t[t.index("## 4. 이어 가기"):t.index("## 맡기는 말")]
    return hurt(part, "`mode`" in part and "설정_NN.json" in part)


@case("검수: 맡기는 말에 실제로 틀렸던 보기가 둘 있고, 고침의 꼴이 도구가 읽는 꼴과 같다")
def _(s):
    t = open(os.path.join(s, "assets", "run.md"), encoding="utf-8").read()
    part = t[t.index("### 검수자"):]
    got = re.findall(r"원문: (.+)\n\s*원고: (.+)\n\s*(\{.+\})", part)
    ok = [x["old"] and o.count(x["old"]) == 1 and x["source"] in e and x["new"] != x["old"] and x["kind"] in ("누락", "관계", "부정과 유보", "오역", "용어", "인용", "역주", "우리말") and x["meaning"] is True for e, o, j in got for x in [json.loads(j)]]
    return hurt(str(got), len(ok) == 2 and all(ok))


@case("결산: 19판 다음도, 19.1판 다음도 20판이다")
def _(s):
    t = open(os.path.join(s, "scripts", "settle.py"), encoding="utf-8").read()
    m = re.search(r'nxt = (f"\{day\}[^\n#]*)', t)
    got = [eval(m.group(1), {"day": "2027-01-03", "now": x, "int": int}) for x in ("2027-01-02.19", "2027-01-02.19.1", "2027-01-02.19.2", "2027-01-02.19.3")] + [eval(m.group(1), {"day": "2027-01-04", "now": x, "int": int}) for x in ("2027-01-02.20", "2027-01-02.21")]
    return hurt(str(got), got == ["2027-01-03.20"] * 4 + ["2027-01-04.21", "2027-01-04.22"])


# ───────── 19.2판에서 더한 것 ─────────
@case("간격: 5시간 간격은 날이 바뀌어도 이어지고, 회차가 끊겨 예약을 옮기지 못해도 5시간 뒤가 이어받는다")
def _(s):
    b, _now = paced(s)
    at, gaps, spare = 3, [], []
    for _i in range(26):
        out = b.run(f"estimate.py next --hour {at % 24}")
        m = re.search(r"옮긴다: 17 ([\d,]+) \* \* \*", out)
        if not m:
            return out
        wait = sorted((int(x) - at - 1) % 24 + 1 for x in m.group(1).split(","))          # 몇 시간 뒤에 열리는가
        gaps.append(wait[0]); spare.append(wait); at += wait[0]
    b.run("estimate.py pace --every 8")
    fixed = b.run("estimate.py next")
    return hurt(str((gaps, spare[0], fixed)), set(gaps) == {5} and all(w == [5, 10, 15, 20] for w in spare) and "그대로 둔다: 17 */8 * * *" in fixed)


@case("간격: 회차마다 일을 시작하기 전에 예약을 옮기라고 지시문에 있고, 미리 승인받았다")
def _(s):
    r = lambda f: open(os.path.join(s, "assets", f), encoding="utf-8").read()
    t = r("run.md")
    return hurt(t[:200], 0 < t.find("estimate.py next") < t.find("estimate.py turn") and "시각을 다음 간격으로 옮기는 것" in r("schedule.md") and "estimate.py next" in open(os.path.join(s, "references", "setup.md"), encoding="utf-8").read())


# ───────── 19.3판에서 더한 것 ─────────
@case("누락: 글자 층이 있는 책에서 원문을 만들다 빠뜨린 문단, 문장, 낱말 하나를 쪽과 함께 알린다")
def _(s):
    try:
        import pymupdf
    except ImportError:
        raise Skip("pymupdf가 없다")
    b, d, P = Book(s, [("[p. 1]\n\n" + E[1], "[p. 1]\n\n" + K[1])]), pymupdf.open(), []
    for n in range(4):
        pg, y = d.new_page(width=431, height=638), 90
        pg.insert_text((50, 50), "A RUNNING HEAD OF THIS BOOK", fontsize=8)
        P.append([f"On page {'one two three four'.split()[n]} {w} does not grant this. {E[(n + i) % len(E)]} So {w} ends page {'one two three four'.split()[n]}." for i, w in enumerate(("Anselm", "Bernard", "Cyprian", "Damian", "Eusebius"))])
        for t in P[-1]:
            pg.insert_textbox((50, y, 380, y + 80), t, fontsize=10); y += 85
    d.save(os.path.join(b.dir, "원서.pdf"))
    def see(change):
        Q = [list(x) for x in P]
        change(Q)
        b.write("원문/u01.txt", "# u01 | 1장\n[원문]\n" + "\n\n".join(f"[p. {i}]\n\n" + "\n\n".join(x) for i, x in enumerate(Q, 1)) + "\n")
        return b.run("front.py cover 원서.pdf")
    whole = see(lambda Q: None)
    para_ = see(lambda Q: Q[2].pop(1))
    sent = see(lambda Q: Q[0].__setitem__(3, Q[0][3].replace(" So Damian ends page one.", "")))
    one = see(lambda Q: Q[1].__setitem__(2, Q[1][2].replace(" not ", " ", 1)))
    return hurt(whole + para_ + sent + one, "모든 쪽이 원문/에 들어 있다" in whole and "  3쪽:" in para_ and "  1쪽:" in sent and "  2쪽:" in one and not any("RUNNING" in x for x in (para_, sent, one)))


@case("원서 검토: 검토자는 PDF가 아니라 먼저 뽑아 둔 글을 읽는다")
def _(s):
    t = open(os.path.join(s, "references", "setup.md"), encoding="utf-8").read()
    part = t[t.index("## 2. 원서 검토"):t.index("## 3. 원문 만들기")]
    return hurt(part[:400], "확인/쪽글.txt" in part and "PDF를 열지 않고" in part and "3의 1을 먼저" in part)


# ───────── 20판에서 더한 것 ─────────
GREEKS = ["ἐν ἀρχῇ ἦν ὁ λόγος καὶ ὁ λόγος ἦν πρὸς τὸν θεόν", "πάντα δι’ αὐτοῦ ἐγένετο καὶ χωρὶς αὐτοῦ ἐγένετο οὐδὲν", "καὶ τὸ φῶς ἐν τῇ σκοτίᾳ φαίνει καὶ ἡ σκοτία αὐτὸ οὐ κατέλαβεν"]


def module(s, f):
    sp = importlib.util.spec_from_file_location(f, os.path.join(s, "scripts", f + ".py"))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def has_scan(s, grc=True):
    lib("weasyprint", "pymupdf", "numpy", "PIL")
    have = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout.split() if shutil.which("tesseract") else []
    if "eng" not in have or grc and "grc" not in have:
        raise Skip("tesseract나 그리스어 자료(grc)가 없다")
    return os.path.exists(os.path.join(s, "scripts", "scan.py"))


@case("쪽글: 스캔본에서 그리스어까지 읽어 쪽글을 만들고, 틀린 낱말은 모두 볼 자리에 들어간다")
def _(s):
    if not has_scan(s):
        return "그 도구가 없다"
    b = Book(s, [("[p. 1]\n\nA.", None)])
    P = [f"{E[i]} He quotes the words {g} in his letter. {E[i + 3]}" for i, g in enumerate(GREEKS)]
    scanned(printed(b, "글.pdf", "<style>p{font:13pt 'DejaVu Serif'}</style>" + "".join(f'<p style="break-after:page">{x}</p>' for x in P)), os.path.join(b.dir, "원서.pdf"))
    out = b.run("scan.py read 원서.pdf --lang en")
    t = b.read("확인/쪽글.txt")
    flat = lambda x: re.sub(r"[\W_]+", "", re.sub(r"[-‐]\n", "", unicodedata.normalize("NFC", x).replace("ϑ", "θ")).lower())
    sure = [flat(w) for w in re.sub(r"⟦[^⟧]*⟧", " ", re.sub(r"\[PDF \d+쪽\]", " ", re.sub(r"[-‐]\n", "", t))).split()]
    bad = [w for w in sure if w and w not in flat(" ".join(P))]
    if "⟦" in t:
        b.write("확인/답.tsv", "\n".join(f"{n}\t=" for n in re.findall(r"⟦(\d+):", t)))
    end = b.run("scan.py fix")
    return hurt(out + str(bad) + end + t, t.count("[PDF ") == 3 and len(re.findall(r"[\u0370-\u03ff\u1f00-\u1fff]{2,}", t)) >= 24 and not bad and "남은 자리 0곳" in end and not b.code)


@case("쪽글: 어느 읽기도 읽지 못한 줄을 남은 먹으로 찾는다")
def _(s):
    if not has_scan(s, False):
        return "그 도구가 없다"
    import pymupdf
    from PIL import Image
    M, b = module(s, "scan"), Book(s, [("[p. 1]\n\nA.", None)])
    p = scanned(printed(b, "글.pdf", f"<p>{' '.join(E)}</p>"), os.path.join(b.dir, "원서.pdf"))
    im = M.raw(os.path.join(b.dir, "원서.pdf"), 1)[0]
    L = M.boxes(M.tess(im, "eng", 4, M.DPI, "tsv"))
    W = [w for l in L for w in l]
    calm, gone = M.ink(im, W), [M.ink(im, [w for w in W if w not in l]) for l in L if len(l) > 4]
    lone = [M.ink(im, [v for v in W if v is not w]) for w in W if len(w[0]) > 4][:20]
    return hurt(str((calm, [len(g) for g in gone], [len(g) for g in lone])), len(L) > 5 and len(calm) <= 1 and all(gone) and all(lone))


@case("쪽글: 그림을 보고 적은 답이 읽은 것보다 짧거나, 여러 번 똑같이 읽힌 것과 다르면 되돌린다")
def _(s):
    if not os.path.exists(os.path.join(s, "scripts", "scan.py")):
        return "그 도구가 없다"
    b = Book(s, [("[p. 1]\n\nA.", None)])
    b.write("확인/쪽글.txt", "[PDF 7쪽]\nAlpha ⟦1:im Gegensatz⟧ beta ⟦2:συνάπτετθαι⟧ gamma ⟦3:χατὰ⟧ delta ⟦4:⟧ end ⟦5:IT,⟧ x ⟦6:abc⟧\n")
    b.write("확인/의심.tsv", "번호\t쪽\t까닭\t읽은 것\t모두 같게\t그림\n" + "".join(f"{n}\t7\tx\t{r}\t{k}\t의심_01.png\n" for n, r, k in ((1, "im Gegensatz", ""), (2, "συνάπτετθαι", "예"), (3, "χατὰ", "예"), (4, "", ""), (5, "IT,", ""), (6, "abc", ""))))
    b.write("확인/답.tsv", "1\tim\n2\tσυνάπτεσθαι\n3\tκατὰ\n4\t-\n5\tII,\n6\t?\n")
    out = b.run("scan.py fix")
    t, held = b.read("확인/쪽글.txt"), b.code
    b.write("확인/답.tsv", "1\t=\n2\t!συνάπτεσθαι\n")
    end = b.run("scan.py fix")
    return hurt(out + t + end, held and "⟦1:" in t and "⟦2:" in t and "gamma κατὰ delta end II, x abc(?)" in t and not b.code and "im Gegensatz beta συνάπτεσθαι" in b.read("확인/쪽글.txt"))


@case("누락: 스캔한 책도 원문을 쪽글과 줄마다 맞대어, 원문을 만들다 빠진 줄을 찾는다")
def _(s):
    lib("weasyprint", "pymupdf")
    if not os.path.exists(os.path.join(s, "scripts", "scan.py")):
        return "그 도구가 없다"
    b = Book(s, [("[p. 1]\n\n" + " ".join(x for i, x in enumerate(E) if i != 2), None)])
    scanned(printed(b, "글.pdf", f"<p>{' '.join(E)}</p>"), os.path.join(b.dir, "원서.pdf"))
    b.write("확인/쪽글.txt", "[PDF 1쪽]\n" + "\n".join(E) + "\n")
    out = b.run("front.py cover 원서.pdf")
    return hurt(out, "찾지 못한 줄 1개" in out and E[2][:30] in out)


@case("쪽글: 스캔한 책과 깨진 글자 층을 어떻게 읽을지 지시문이 말하고, 그리스어 자료가 없으면 말없이 지나가지 않는다")
def _(s):
    r = lambda f: open(os.path.join(s, f), encoding="utf-8").read()
    t = r("references/setup.md")
    return hurt(t[2000:2200], "scan.py read" in t and "scan.py fix" in t and "tesseract-ocr-grc" in t and "그대로 적는다" in t and os.path.exists(os.path.join(s, "scripts", "scan.py")) and "--no-greek" in r("scripts/scan.py") and "grc" in r("scripts/estimate.py").split("def count_one")[1])


# ───────── 21판에서 더한 것 ─────────
def shaped(b, f, css, body, change=None):
    """한 장짜리 PDF를 짜서 그림으로 떠 모양을 바꾼다: 바뀐 그림"""
    import pymupdf
    from PIL import Image
    d = pymupdf.open(printed(b, f, f"<style>p{{margin:0 0 4pt}}{css}</style>{body}"))
    I = []
    for p in d:
        x = p.get_pixmap(dpi=300, colorspace=pymupdf.csGRAY)
        I.append(Image.frombytes("L", (x.width, x.height), x.samples))
    return I


def pdf_of(I, out):
    import io
    import pymupdf
    d = pymupdf.open()
    for im in I:
        s = io.BytesIO()
        im.save(s, "PNG")
        p = d.new_page(width=im.width * 0.24, height=im.height * 0.24)
        p.insert_image(p.rect, stream=s.getvalue())
    d.save(out)


@case("쪽글: 펼친 면, 두 단, 기운 쪽을 바로 세워 옆 줄과 섞지 않고 차례대로 읽는다")
def _(s):
    if not has_scan(s):
        return "그 도구가 없다"
    from PIL import Image
    b = Book(s, [("[p. 1]\n\nA.", None)])
    left, right = [" ".join(E) + " " + E[i] for i in (0, 1)], [" ".join(reversed(E)) + " " + E[i] for i in (2, 3)]
    para_ = lambda X: "".join(f"<p>{x}</p>" for x in X)
    one, two = shaped(b, "a.pdf", "", para_(left))[0], shaped(b, "b.pdf", "", para_(right))[0]
    wide = Image.new("L", (one.width + two.width, one.height), 255)
    wide.paste(one, (0, 0))
    wide.paste(two, (one.width, 0))
    wide.paste(20, (one.width - 15, 0, one.width + 15, one.height))          # 책등의 검은 그늘
    cols = shaped(b, "c.pdf", ".c{column-count:2;column-gap:6mm;font-size:8pt}", f"<h3>{E[4]}</h3><div class=c>{para_(left + right[:1])}</div><p>{E[5]} {E[0]} {E[1]}</p>")[0]
    lean = one.rotate(2, resample=Image.BICUBIC, fillcolor=255)
    pdf_of([wide, cols, lean], os.path.join(b.dir, "원서.pdf"))
    out = b.run("scan.py read 원서.pdf --lang en")
    flat = lambda x: re.sub(r"[\W_]+", "", re.sub(r"\[나눈 데\]|⟦\d+:|⟧", " ", x)).lower()
    P = [flat(x) for x in re.split(r"\[PDF \d+쪽\]", b.read("확인/쪽글.txt"))[1:]]
    want = [flat(" ".join(left + right)), flat(" ".join([E[4]] + left + right[:1] + [E[5], E[0], E[1]])), flat(" ".join(left))]
    near = [difflib.SequenceMatcher(None, a, c, autojunk=False).ratio() for a, c in zip(want, P)]
    return hurt(str(near) + "".join(f" /{i}/ {a[:60]} <> {c[:60]} … {a[-60:]} <> {c[-60:]}" for i, (a, c) in enumerate(zip(want, P))), len(P) == 3 and min(near) > 0.97 and "PDF 1, 2쪽" in out)


@case("쪽글: 멀쩡한 한 단의 쪽은 나누지 않고, 새하얀 흑백 스캔의 글자를 건드리지 않는다")
def _(s):
    if not has_scan(s, False):
        return "그 도구가 없다"
    import numpy as np
    M, b = module(s, "scan"), Book(s, [("[p. 1]\n\nA.", None)])
    plain = shaped(b, "a.pdf", "p{font-weight:bold}", "".join(f"<p>{' '.join(E)}</p>" for _ in range(2)))[0]
    verse = shaped(b, "b.pdf", "", "".join(f"<p style='margin-left:{i % 5 * 6}mm'>{' '.join(E[i % len(E)].split()[:6])}</p>" for i in range(24)))[0]
    plain = plain.point(lambda v: 255 if v > 128 else 0)
    same = (np.asarray(M.flat(plain)) != np.asarray(plain)).mean()
    plans = [M.plan(M.flat(x)) for x in (plain, verse)]
    return hurt(f"{same} {plans}", same == 0 and plans == [[[]], [[]]])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--old", help="직전판 스킬 폴더")
    p.add_argument("--only", default="")
    a = p.parse_args()
    now, old = trial(HERE, a.only), trial(os.path.abspath(a.old), a.only) if a.old else {}
    mark = lambda r: "－" if isinstance(r, Skip) else "○" if r is True else "×"
    worse = [k for k in now if old.get(k) is True and now[k] is not True and not isinstance(now[k], Skip)]
    fail = [k for k in now if mark(now[k]) == "×"]
    print(("직전판 지금판  " if old else "지금판  ") + "시험")
    for k, r in now.items():
        print((f"  {mark(old[k])}     {mark(r)}    " if old else f"  {mark(r)}     ") + k + (f"\n               └ {r}" if r is not True else ""))
    print(f"\n지금 판: {len(now)}가지 가운데 {sum(r is True for r in now.values())}가지가 맞다." + (f" 직전판은 {sum(r is True for r in old.values())}가지." if old else "")
          + (f"\n나빠진 것 {len(worse)}가지: " + " / ".join(worse) if worse else "\n직전판이 되던 것 가운데 지금 판이 못 하는 것은 없다." if old else ""))
    sys.exit(1 if fail or worse else 0)


if __name__ == "__main__":
    main()
