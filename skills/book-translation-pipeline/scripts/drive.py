#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""drive.py: 책 폴더를 구글 드라이브에 둘 때 목록을 읽고, 받고, 올릴 것을 적는다. 드라이브를 부르는 것은 커넥터이고 이 도구는 그 앞뒤만 맡는다.

  list <저장된 목록…> [--root ID]   드라이브의 목록을 목록.json(tool.py와 round.py가 읽는 꼴)으로 바꾼다. 여러 쪽이면 모두 준다
  need [자리…] [--top]             받을 파일의 ID를 적는다. 자리는 작업/u01.md나 *.pdf. --top은 책 폴더 맨 위의 파일과 설정
  get  <저장된 곳> [파일=자리 …]      받은 파일을 제자리에 둔다. 저장된 곳은 받은 파일이 쌓인 폴더. 크기로 짝을 찾는다
  put  <자리…>                     올릴 때 넣을 값을 적는다
  won  <ID> <저장된 목록…>           방금 올린 시작 파일이 맨 먼저 올라간 것인가
  pack <회차 번호>                  지금까지 받고 만든 글을 묶음/ 하나로 묶는다. 다음 대화가 파일을 하나씩 받지 않게 하려는 것이다
"""
import argparse
import fnmatch
import hashlib
import importlib.util
import json
import os
import re
import sys
import time
import zipfile

sys.dont_write_bytecode = True
_s = importlib.util.spec_from_file_location("tool", os.path.join(os.path.dirname(os.path.abspath(__file__)), "tool.py"))
T = importlib.util.module_from_spec(_s)
_s.loader.exec_module(T)

NOTE = ".드라이브.json"          # 마지막으로 본 목록: 자리마다 ID와 크기
FOLDER = "application/vnd.google-apps.folder"
OURS = ("원문", "작업", "견적", "그림", "묶음")
TOP = {*T.COPY.values(), "책.json"}
FEW = 8          # 새 글이 이보다 적으면 다시 묶지 않고, 받을 것이 이보다 적으면 묶음을 받지 않는다


def pages(files):
    """저장된 목록들을 하나로. 끝까지 받지 않았으면 멈춘다. 모자란 목록으로 일하면 이미 한 일을 다시 한다."""
    out, more = {}, []
    for f in files:
        d = json.loads(T.read(f))
        if "files" not in d:
            sys.exit(f"{f}: 구글 드라이브의 목록이 아니다.")
        out.update({e["id"]: e for e in d["files"]})
        more.append(d.get("nextPageToken") or "")
    if all(more):
        sys.exit(f"목록이 더 있다. search_files를 같은 값에 pageToken만 더해 한 번 더 부르고, 받은 것을 모두 함께 준다.\npageToken: {more[-1]}")
    if len([m for m in more if not m]) > 1:
        sys.exit("서로 다른 때에 받은 목록이 섞였다. 한 번에 이어 받은 것만 준다.")
    return list(out.values())


def first(e):
    return (e.get("createdTime") or "", e["id"])


def tree(L, root=""):
    """(맨 위 폴더의 ID, {폴더 자리: ID}, {파일 자리: 항목}, 이름이 겹친 자리들, 구글 문서로 바뀐 것들)"""
    D = {e["id"]: e for e in L if e.get("mimeType") == FOLDER}
    up = {e.get("parentId") for e in L} - set(D)
    if not root:
        if len(up) != 1:
            sys.exit("맨 위 폴더를 가리지 못했다. --root에 책 폴더의 ID를 준다." if not L or not up else f"목록에 빠진 폴더가 있다(ID {' '.join(sorted(map(str, up)))}). 책 폴더의 ID로 ancestors를 찾은 목록인지 본다.")
        root = up.pop()

    def path(e):
        p, seen = [T.nfc(e["title"])], set()
        while e.get("parentId") != root:
            e = D.get(e.get("parentId"))
            if e is None or e["id"] in seen:
                return None
            seen.add(e["id"])
            p.insert(0, T.nfc(e["title"]))
        return "/".join(p)

    dirs, files, twice, docs = {}, {}, [], []
    for e in sorted(L, key=first):          # 드라이브는 같은 이름을 둘 다 받아 준다. 먼저 올라간 것이 책의 파일이다
        p = path(e)
        if p is None or "/" in p and p.split("/")[0] not in OURS:
            continue
        if e["id"] in D:
            dirs.setdefault(p, e["id"])
        elif e.get("mimeType", "").startswith("application/vnd.google-apps"):
            docs.append(p)
        elif p in files:
            twice.append(p)
        else:
            files[p] = e
    return root, dirs, files, twice, docs


def note():
    if not os.path.exists(NOTE):
        sys.exit("드라이브의 목록을 아직 읽지 않았다. drive.py list부터 한다.")
    return json.loads(T.read(NOTE))


def cmd_list(a):
    root, dirs, files, twice, docs = tree(pages(a.files), a.root or os.path.exists(NOTE) and json.loads(T.read(NOTE))["맨 위"])
    was = json.loads(T.read(NOTE)).get("묶음") if os.path.exists(NOTE) else None          # 이미 푼 묶음을 또 받지 않는다
    T.write(NOTE, json.dumps({"묶음": was, "맨 위": root, "폴더": dirs, "파일": {p: {"id": e["id"], "크기": int(e.get("fileSize") or 0)} for p, e in files.items()}}, ensure_ascii=False))
    # 작업/의 것만 넘긴다. 다른 폴더의 파일까지 세면 아무것도 하지 못한 회차가 일한 것처럼 보인다
    T.write("목록.json", json.dumps({"entries": [{"object_type": "file", "path_display": "/" + p, "id": e["id"], "size": int(e.get("fileSize") or 0), "modified_time": (e.get("createdTime") or "")[:19] + "Z"} for p, e in sorted(files.items()) if p.startswith("작업/")]}, ensure_ascii=False))
    print(f"파일 {len(files)}개, 폴더 {len(dirs)}개를 읽어 목록.json에 적었다.")
    if twice:
        print("이름이 겹친 파일(먼저 올라간 것을 쓴다): " + " ".join(sorted(set(twice))[:10]))
    if docs:
        print("구글 문서로 바뀌어 올라간 파일. 쓰지 못하니 disableConversionToGoogleType을 true로 하여 다시 올린다: " + " ".join(docs[:10]))


def cmd_need(a):
    N = note()
    F, want, lost = N["파일"], [], []
    ask = [T.nfc(x) for x in a.places]
    if a.top:
        last = max((p for p in F if re.fullmatch(r"견적/설정_\d+\.json", p)), key=lambda p: int(re.search(r"\d+", p).group()), default="")
        ask += [p for p in F if "/" not in p and p.endswith((".md", ".py", ".json"))] + [p for p in ("견적/세기.json", last, "그림/목록.tsv") if p in F]
    for x in ask:
        hit = [p for p in F if fnmatch.fnmatchcase(p, x)] if set(x) & set("*?") else [x] if x in F else []
        want += [p for p in hit if p not in want]
        lost += [] if hit else [x]
    want = [p for p in want if not os.path.exists(p)]
    B = sorted((p for p in F if BUNDLE.fullmatch(p)), key=lambda p: int(BUNDLE.fullmatch(p).group(2)))
    if B and len(want) > FEW and B[-1] != N.get("묶음"):
        print("받을 것이 많다. 이 묶음 하나를 먼저 받아 get으로 풀고, 같은 명령을 다시 돌려 남은 것만 받는다.")
        want = B[-1:]
    N.update({"받을 것": want, "때": time.time()})
    T.write(NOTE, json.dumps(N, ensure_ascii=False))
    print("\n".join(f"{F[p]['id']}  {p}" for p in want) or "받을 ID: 없음")
    if want:
        print("download_file_content로 하나씩, 한 번에 여럿을 함께 부른다. 다 받으면 python3 drive.py get <저장된 폴더>")
    if lost:
        print("드라이브에 없다: " + " ".join(lost))
        sys.exit(1)


BUNDLE = re.compile(r"묶음/묶음_R(\d+)_(\d+)\.zip")


def spread(b, F):
    """묶음을 푼다. 드라이브에 있는 것과 크기가 같고 여기에 아직 없는 파일만 꺼낸다. 올리지 못한 채 묶인 글이 책에 섞이지 않게 하려는 것이다."""
    n = 0
    with zipfile.ZipFile(b) as z:
        for i in z.infolist():
            p = T.nfc(i.filename)
            if i.is_dir() or p not in F or F[p]["크기"] != i.file_size or os.path.exists(p) or ".." in p.split("/") or p.startswith("/"):
                continue
            os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
            with open(p, "wb") as f:
                f.write(z.read(i))
            n += 1
    return n


def cmd_get(a):
    N = note()
    F, want = N["파일"], [p for p in N.get("받을 것", []) if not os.path.exists(p)]
    pair, blobs, bad = {}, [], []
    for x in a.files:
        f, _, p = x.rpartition("=")
        if f and os.path.isfile(f):
            pair[T.nfc(p)] = f
        elif os.path.isdir(x):
            blobs += [q for n in os.listdir(x) if os.path.isfile(q := os.path.join(x, n)) and os.path.getmtime(q) >= N.get("때", 0) - 2]
        elif os.path.isfile(x):
            blobs.append(x)
        else:
            bad.append(f"{x}: 없는 파일이다")
    left = [p for p in want if p not in pair]
    for p in left:
        same = [f for f in blobs if os.path.getsize(f) == F[p]["크기"]]
        twin = [q for q in left if F[q]["크기"] == F[p]["크기"]]
        if len({open(f, "rb").read() for f in same}) == 1 and len(twin) <= len(same):
            pair[p] = same[0]
        else:
            bad.append(f"{p}: " + ("받은 파일이 없다" if not same else f"크기({F[p]['크기']}바이트)가 같은 것이 여럿이다. 받을 때 나온 이름을 보고 ‘저장된 파일={p}’로 준다"))
    n = m = 0
    for p, f in pair.items():
        size = os.path.getsize(f)
        if p not in F or size != F[p]["크기"]:
            bad.append(f"{p}: {size}바이트만 왔다(원래 {F[p]['크기']})" if p in F else f"{p}: 드라이브에 없는 자리다")
        elif BUNDLE.fullmatch(p):
            m += spread(f, F)
            N["묶음"] = p
        elif not os.path.exists(p):
            os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
            with open(f, "rb") as r, open(p, "wb") as w:
                w.write(r.read())
            n += 1
    T.write(NOTE, json.dumps(N, ensure_ascii=False))
    print(f"받은 파일 {n}" + (f", 묶음에서 꺼낸 파일 {m}. need나 todo를 다시 돌려 남은 것을 받는다" if m or BUNDLE.search(" ".join(pair)) else ""))
    if bad:
        print("\n".join(bad))
        sys.exit(1)


def cmd_put(a):
    N, stop = note(), False
    print("create_file에 넣는다. 모두 disableConversionToGoogleType: true. 돌아온 fileSize가 여기 적힌 바이트와 같은지 본다.")
    for x in a.places:
        p = T.nfc(x).replace(os.sep, "/")
        p = p[2:] if p.startswith("./") else p
        d, name = os.path.split(p)
        if not os.path.isfile(x):
            print(f"- {p}: 없는 파일이다")
        elif p in N["파일"]:
            print(f"- {p}: 이미 있다. 올리지 않는다" + ("" if N["파일"][p]["크기"] == os.path.getsize(x) else ". 크기가 다르다. 바뀐 것이면 다음 번호로 적는다"))
        elif d and d not in N["폴더"]:
            stop = True
            print(f"- {p}: 폴더 {d}/가 없다. 폴더를 만들고 목록을 새로 받아 list부터 다시 한다")
        else:
            b = open(x, "rb").read()
            kind = {".pdf": "application/pdf", ".zip": "application/zip", ".png": "image/png", ".jpg": "image/jpeg"}.get(os.path.splitext(name)[1].lower(), "text/plain")
            print(f"- {p} ({len(b)}바이트)\n  title: {name}\n  parentId: {N['폴더'][d] if d else N['맨 위']}\n  contentMimeType: {kind}\n  base64Content: sha256:{hashlib.sha256(b).hexdigest()}:{os.path.abspath(x)}")
    if stop:
        sys.exit(1)


def cmd_won(a):
    L = pages(a.files)
    me = next((e for e in L if e["id"] == a.id), None)
    if me is None:
        sys.exit("방금 올린 파일이 목록에 없다. 10초 뒤에 목록을 새로 받아 다시 한다.")
    top = min((e for e in L if e["title"] == me["title"] and e.get("parentId") == me.get("parentId")), key=first)
    if top is not me:
        sys.exit(f"비켜난다. 다른 대화가 {me['title']}을 먼저 올렸다. 아무것도 하지 않고 끝낸다.")
    print("맨 먼저 올라갔다. 이어 간다. 목록.json도 이 목록으로 바꾸었으니 그대로 쓴다.")
    a.root = ""
    cmd_list(a)


def cmd_pack(a):
    r = int(re.sub(r"\D", "", a.round) or 0)
    L = sorted(T.nfc(os.path.relpath(os.path.join(d, f), ".")).replace(os.sep, "/") for d, _, fs in os.walk(".") for f in fs if not f.startswith("."))
    L = [p for p in L if p.endswith((".md", ".json", ".tsv", ".txt", ".py")) and not p.startswith("작업/진행/") and (p in TOP or "/" in p and p.split("/")[0] in ("원문", "작업", "견적") or p == "그림/목록.tsv")]
    was = max([int(m.group(2)) for p in note()["파일"] if (m := BUNDLE.fullmatch(p))] + [int(m.group(2)) for f in T.names("묶음") if (m := BUNDLE.fullmatch("묶음/" + f))], default=0)
    if len(L) - was < FEW:
        return print(f"묶을 것이 아직 적다(지난번 {was}개, 지금 {len(L)}개). 올릴 것이 없다.")
    os.makedirs("묶음", exist_ok=True)
    out = f"묶음/묶음_R{r:03d}_{len(L)}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in L:
            z.write(p, p)
    print(f"올릴 것: {out} ({os.path.getsize(out):,}바이트, 파일 {len(L)}개)")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    q = p.add_subparsers(dest="cmd", required=True, metavar="명령")
    x = q.add_parser("list")
    x.add_argument("files", nargs="+")
    x.add_argument("--root", default="", help="책 폴더의 ID. 폴더가 비어 있거나 맨 위를 가리지 못할 때만")
    x = q.add_parser("need")
    x.add_argument("places", nargs="*")
    x.add_argument("--top", action="store_true")
    q.add_parser("get").add_argument("files", nargs="+")
    q.add_parser("put").add_argument("places", nargs="+")
    x = q.add_parser("won")
    x.add_argument("id")
    x.add_argument("files", nargs="+")
    q.add_parser("pack").add_argument("round")
    a = p.parse_args()
    globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    main()
