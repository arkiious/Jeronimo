#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""share.py: 클라우드도 내 컴퓨터의 폴더도 없이 이어 가기 위한 이어하기 파일과, 읽고 의견을 적는 대조 파일을 만든다.

  pack                         책 폴더에서. 지금까지 한 것을 <책>_이어하기.zip 하나로 묶는다. 원서 PDF와 도구는 넣지 않는다
  unpack  <zip> <새 폴더>        스킬 폴더의 share.py로. 묶은 것을 풀고 도구와 지시문을 이 스킬의 것으로 채운다
  review  [u01 …]              책 폴더에서. 원문과 번역을 문단마다 나란히 놓은 의견쓰기.html을 만든다
"""
import argparse
import calendar
import html
import importlib.util
import json
import os
import re
import sys
import time
import zipfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))


def load(name):
    s = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py"))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


T = load("tool")
TAKE = ("원문", "작업", "견적", "검수", "그림")          # 다시 만들 수 있는 것(원고, 나란히, 출력)은 넣지 않는다
ROOM = 300_000_000          # 풀었을 때 이보다 크면 책 폴더가 아니다


def book():
    if not os.path.exists("책.json") and not os.path.exists("실행_지시문.md"):
        sys.exit("책 폴더에서 돌린다. 책.json도 실행_지시문.md도 없다.")
    return json.loads(T.read("책.json")) if os.path.exists("책.json") else {}


def fits(p):
    """이어하기 파일에 넣고 꺼내는 것. 도구(.py)는 넣지 않는다. 남에게서 받은 파일 속의 코드를 돌리지 않으려는 것이다."""
    parts = p.split("/")
    return p.endswith((".md", ".json", ".tsv", ".txt")) and not any(x in ("", ".", "..") or x.startswith(".") for x in parts) and (len(parts) == 1 or parts[0] in TAKE)


def cmd_pack(a):
    b = book()
    name = re.sub(r"[^\w가-힣]+", "_", T.nfc(b.get("제목") or "번역")).strip("_")[:40] + "_이어하기.zip"
    L = sorted(os.path.relpath(os.path.join(d, f), ".").replace(os.sep, "/") for d, _, fs in os.walk(".") for f in fs)
    L = [p for p in L if fits(p)]
    with zipfile.ZipFile(name, "w", zipfile.ZIP_DEFLATED) as z:
        for p in L:
            i = zipfile.ZipInfo(T.nfc(p), time.gmtime(max(os.path.getmtime(p), 315619200))[:6])
            i.compress_type = zipfile.ZIP_DEFLATED
            with open(p, "rb") as f:
                z.writestr(i, f.read())
    print(f"{name}: 파일 {len(L)}개, {os.path.getsize(name):,}바이트. 사용자에게 보낸다. 새 대화에 이 파일과 원서 PDF를 올리고 ‘이어서 번역해 줘’라고 하면 이어진다고 알린다.")


def cmd_unpack(a):
    if os.path.exists(a.folder) and os.listdir(a.folder):
        sys.exit(f"{a.folder}가 비어 있지 않다. 새 폴더에 푼다.")
    try:
        z = zipfile.ZipFile(a.zip)
    except (OSError, zipfile.BadZipFile):
        sys.exit(f"{a.zip}을 열지 못했다. 이어하기 파일이 맞는지 본다.")
    with z:
        L = [i for i in z.infolist() if not i.is_dir()]
        good = [i for i in L if fits(T.nfc(i.filename))]
        if not any(T.nfc(i.filename) == "실행_지시문.md" for i in good) or sum(i.file_size for i in good) > ROOM:
            sys.exit("이어하기 파일이 아니다. 풀지 않았다.")
        for i in good:
            p = os.path.join(a.folder, *T.nfc(i.filename).split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as f:
                f.write(z.read(i))
            t = calendar.timegm(i.date_time + (0, 0, 0))          # 회차가 살아 있는지를 파일의 시각으로 가리므로 되살린다
            os.utime(p, (t, t))
    T.cmd_start(argparse.Namespace(folder=a.folder, update=True))
    odd = len(L) - len(good)
    print(f"{a.folder}에 {len(good)}개를 풀었다." + (f" 이어하기 파일에 있을 까닭이 없는 {odd}개는 꺼내지 않았다." if odd else "") + " 그 폴더에서 round.py begin --force로 회차를 연다.")


CSS = """:root{--ink:#22201c;--dim:#6d675d;--line:#ddd6c8;--bg:#faf8f3;--mark:#8a3b1e}
@media(prefers-color-scheme:dark){:root{--ink:#e9e4d8;--dim:#a49c8d;--line:#3d3930;--bg:#1b1a17;--mark:#e39a72}}
*{box-sizing:border-box}body{margin:0 auto;max-width:74rem;padding:2rem 1.2rem 7rem;background:var(--bg);color:var(--ink);font:1rem/1.75 "Noto Serif KR","Noto Serif CJK KR",AppleMyungjo,Batang,serif;word-break:keep-all;overflow-wrap:anywhere}
h1{font-size:1.6rem;line-height:1.35;margin:0 0 .5rem}h2{font-size:1.1rem;margin:3rem 0 .5rem}p{margin:0 0 .6rem}.dim{color:var(--dim);font-size:.92rem}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:0 2rem;padding:1.1rem 0;border-top:1px solid var(--line)}.pair>div{white-space:pre-line;min-width:0}.src{color:var(--dim)}
.act{grid-column:1/-1;margin-top:.5rem}button{font:inherit;font-size:.9rem;color:var(--mark);background:none;border:1px solid currentColor;border-radius:.3rem;padding:.3rem .8rem;min-height:2.4rem;cursor:pointer}
textarea{width:100%;min-height:5rem;margin-top:.5rem;font:inherit;padding:.6rem;color:inherit;background:transparent;border:1px solid var(--line);border-radius:.3rem}
footer{position:fixed;inset:auto 0 0;padding:.7rem 1.2rem;background:var(--bg);border-top:1px solid var(--line);display:flex;gap:1rem;align-items:center;justify-content:center;flex-wrap:wrap}
@media(max-width:46rem){.pair{grid-template-columns:1fr;gap:.7rem}}"""
JS = """const P=[...document.querySelectorAll('.pair')],n=document.getElementById('n'),out=document.getElementById('out');
const cut=s=>{s=s.trim().replace(/\\s+/g,' ');return s.length>300?s.slice(0,300)+' …':s};
const count=()=>{n.textContent='의견 '+P.filter(p=>p.querySelector('textarea')?.value.trim()).length+'곳'};
P.forEach(p=>p.querySelector('button').onclick=()=>{let t=p.querySelector('textarea');if(!t){const s=String(getSelection()),src=p.children[0],ko=p.children[1],a=getSelection().anchorNode;
if(s.trim()){if(src.contains(a))p.dataset.src=s;if(ko.contains(a))p.dataset.ko=s}
t=document.createElement('textarea');t.placeholder='무엇이 틀렸거나 걸리는지, 아시면 바른 번역도 적어 주세요.';t.setAttribute('aria-label','의견');t.oninput=count;p.querySelector('.act').append(t)}t.focus()});
document.getElementById('get').onclick=async()=>{const L=P.filter(p=>p.querySelector('textarea')?.value.trim()).map(p=>p.dataset.at+'\\n원문: '+cut(p.dataset.src||p.children[0].innerText)+'\\n번역: '+cut(p.dataset.ko||p.children[1].innerText)+'\\n의견: '+p.querySelector('textarea').value.trim());
if(!L.length){n.textContent='적은 의견이 아직 없습니다';return}
const s=document.body.dataset.head+'\\n\\n'+L.join('\\n\\n');out.hidden=false;out.value=s;try{await navigator.clipboard.writeText(s);n.textContent='복사했습니다. 붙여 넣어 보내 주세요'}catch{out.focus();out.select();n.textContent='아래 글을 복사해 주세요'}};
addEventListener('beforeunload',e=>{if(P.some(p=>p.querySelector('textarea')?.value.trim())&&out.hidden)e.preventDefault()});"""


def show(s):
    s = html.escape(re.sub(r"^#+ ", "", s, flags=re.M), quote=False)
    return re.sub(r"\*([^*\n]+)\*", r"<em>\1</em>", s)


def cmd_review(a):
    b, P = book(), load("proof")
    P.cmd_share = lambda _: None
    P.run(vars(T), argparse.Namespace(cmd="share"))
    done = [u for u in T.texts()[0]]
    us = a.units or done
    lack = [u for u in us if u not in done]
    if lack or not us:
        sys.exit("아직 옮기지 않은 단위다: " + " ".join(lack) if lack else "옮긴 단위가 없다.")
    title, H = b.get("제목") or "번역", []
    for u in us:
        H.append(f"<h2>{html.escape(T.source(u)['chapter'] or u)}</h2>")
        for lab, note, src, ko in P.couples(T.source(u)["text"], P.now(u)):
            at = f"{u} {lab + '쪽' if lab else '첫머리'}{' 주 ' + note if note else ''}"
            H.append(f'<section class="pair" data-at="{html.escape(at)}"><div class="src">{show(src) or "(원문에 없다)"}</div><div>{show(ko) or "(번역이 없다)"}</div><div class="act"><button type="button">이 문단에 의견</button> <span class="dim">{html.escape(at)}</span></div></section>')
    who = T.env().get("옮긴이", "AI")
    head = f"『{title}』({b.get('지은이') or ''}) | 파이프라인 {T.EDITION}판"
    T.write("의견쓰기.html", f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)} 번역에 의견 쓰기</title><style>{CSS}</style></head>
<body data-head="{html.escape(head)}"><h1>{html.escape(title)}</h1><p class="dim">{html.escape(b.get('원서') or '')}</p>
<p>왼쪽이 원문, 오른쪽이 {html.escape(who)}가 옮긴 글입니다. 틀렸거나 걸리는 데가 있으면 그 구절을 끌어서 고르고 ‘이 문단에 의견’을 누르세요. 다 적은 뒤 아래의 ‘의견 모아 복사’를 누르면 보낼 글이 만들어집니다. 적은 것은 이 창을 닫으면 사라집니다.</p>
<p class="dim">저작권이 살아 있는 책이면 이 파일을 다른 사람에게 돌리지 마세요. 의견에는 문제가 된 구절만 실립니다.</p>
{chr(10).join(H)}
<textarea id="out" aria-label="모은 의견" hidden readonly></textarea><footer><span id="n" role="status">의견 0곳</span><button type="button" id="get">의견 모아 복사</button></footer><script>{JS}</script></body></html>
""")
    print(f"의견쓰기.html: {len(us)}단위. 사용자에게 보낸다.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    q = p.add_subparsers(dest="cmd", required=True, metavar="명령")
    q.add_parser("pack")
    x = q.add_parser("unpack")
    x.add_argument("zip")
    x.add_argument("folder")
    q.add_parser("review").add_argument("units", nargs="*")
    a = p.parse_args()
    globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    main()
