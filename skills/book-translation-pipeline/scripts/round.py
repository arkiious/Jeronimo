#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""round.py: 회차를 열고 닫는다. 두 대화가 같은 단위를 겹쳐 옮기지 않게 하고, 끊기거나 헛도는 회차를 알아챈다. 책 폴더에서 돌린다.

  begin  [목록.json …] [--force]     회차를 연다. 다른 대화가 하고 있거나, 끝난 책이거나, 되풀이해 막혔으면 비켜난다
  mark   [R007]                     오래 걸리는 에이전트를 띄우기 전에 남긴다. 그 뒤로 세 시간은 조용해도 끊긴 것으로 보지 않는다
  end    [R007] [--rest] [--sent] [--done]    회차를 닫는다. --rest는 쉬는 차례였을 때, --sent는 합본을 보냈을 때, --done은 결산까지 마쳐 책이 끝났을 때 붙인다

작업/진행/에 R007_시작.json, R007_큰일_01.json, R007_끝.json(쉬었으면 R007_쉼.json)이 쌓인다. 시작은 있는데 끝이 없으면 끊긴 회차다.
"""
import argparse
import calendar
import importlib.util
import json
import os
import re
import sys
import time

sys.dont_write_bytecode = True
_s = importlib.util.spec_from_file_location("tool", os.path.join(os.path.dirname(os.path.abspath(__file__)), "tool.py"))
T = importlib.util.module_from_spec(_s)
_s.loader.exec_module(T)

LOG = os.path.join("작업", "진행")
QUIET = 90          # 끝나지 않은 회차가 이만큼(분) 안에 무엇이든 올렸으면 아직 돌고 있는 것으로 본다
LONG = 180          # 큰일 표시(mark)가 맨 나중에 올라온 것이면 이만큼 기다린다. 교정이나 출간 판정은 책 한 권을 다 보고서야 올리므로 QUIET로는 짧다
STUCK = 3           # 아무것도 올리지 못한 회차가 이만큼 잇달으면 멈춘다. 끊겼든 멀쩡히 닫혔든 같다. 매시간 깨우는 책에서 같은 실패를 되풀이하면 한도만 든다


def times(files):
    """작업/에 있는 파일마다 생긴 시각: [(경로, 초)]. 커넥터의 목록이나 이 폴더에서 읽는다."""
    if not files:
        return [(os.path.join(d, f), os.path.getmtime(os.path.join(d, f))) for d, _, fs in os.walk(T.WORK) for f in fs]
    out = []
    for f in files:
        for e in json.loads(T.read(f)).get("entries", []):
            m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", e.get("modified_time") or e.get("client_modified") or "")
            if m and e.get("object_type", "file") == "file":
                out.append((e.get("path_display") or e.get("path") or e.get("name") or "", calendar.timegm(time.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S"))))
    return out


def save(f, d, once=False):
    """once면 이미 있는 파일을 덮지 않고 비켜난다. 두 대화가 같은 순간에 열어도 하나만 이기게 하려는 것이다."""
    p = os.path.join(LOG, f)
    if once:
        os.makedirs(LOG, exist_ok=True)
        try:
            os.close(os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            sys.exit(f"비켜난다. 다른 대화가 방금 {f.split('_')[0]} 회차를 열었다. 아무것도 하지 않고 끝낸다.")
    T.write(p, json.dumps(dict(d, 때=time.strftime("%Y-%m-%d %H:%M %z")), ensure_ascii=False) + "\n")
    return "작업/진행/" + f


def log(names):
    """{시작·끝·쉼: 회차 번호들}"""
    return {k: {int(m.group(1)) for f in names if (m := re.fullmatch(rf"R(\d+)_{k}\.json", f))} for k in ("시작", "끝", "쉼")}


def idle(F, R):
    """맨 나중 회차부터 거슬러, 진행/ 밖에 아무것도 올리지 못한 회차가 몇 번 잇달았나: [번호]. 쉬는 차례는 세지 않고, 맨 나중이 쉬는 차례였으면 막힌 것이 아니다."""
    at = {int(m.group(1)): t for p, t in F if (m := re.search(r"R(\d+)_시작\.json$", T.nfc(p)))}
    done = [t for p, t in F if "/진행/" not in "/" + T.nfc(p).replace(os.sep, "/")]
    out, till = [], 9e18
    for r in sorted(at, reverse=True):
        if r in R["쉼"]:
            if not out:
                return []
        elif any(at[r] <= t < till for t in done):
            break
        else:
            out.append(r)
        till = at[r]
    return out


def cmd_begin(a):
    names = T.listing(a.files)["진행"]
    if "끝남.json" in names:
        sys.exit("비켜난다. 다 끝난 책이다. 이 예약 작업을 끄고, 끌 수 없으면 그대로 두고 끝낸다.")
    R = log(names)
    last = max(R["끝"] | R["쉼"], default=0)
    cut = sorted(r for r in R["시작"] if r > last)
    if not a.force:
        F = times(a.files)
        if cut:
            t, p = max(((t, T.nfc(p)) for p, t in F), default=(0, ""))
            quiet = (time.time() - t) / 60
            if quiet < (LONG if re.search(rf"R0*{cut[-1]}_큰일_\d+\.json$", p) else QUIET):
                sys.exit(f"비켜난다. R{cut[-1]:03d} 회차가 아직 끝나지 않았고 {max(0, quiet):.0f}분 전에 파일을 올렸다. 다른 대화가 하고 있을 수 있으니 아무것도 하지 않고 끝낸다. "
                         "그 대화가 멈춘 것을 사용자가 확인해 주었으면 --force를 붙인다.")
        bare = idle(F, R)
        if len(bare) >= STUCK:
            f = f"막힘_R{bare[0]:03d}.json"
            if f in names:
                sys.exit("비켜난다. 되풀이해 막혀 이미 알려 둔 상태다. 아무것도 하지 않고 끝낸다.")
            sys.exit(f"막혔다. {', '.join(f'R{r:03d}' for r in sorted(bare[:STUCK]))} 회차가 잇달아 아무것도 올리지 못했다(끊긴 것과 빈손으로 닫은 것을 함께 셌다). {save(f, {})}을 올리고, 무엇이 막혔는지 알 수 있는 만큼 사용자에게 알린 뒤 끝낸다. "
                     "사용자가 풀렸다고 하면 --force로 연다.")
    n = f"R{max(R['시작'] | R['끝'] | R['쉼'], default=0) + 1:03d}"
    print(f"{n} 회차를 열었다. 올릴 것: {save(n + '_시작.json', {}, once=not a.files)}"
          + ("\n올릴 때 같은 이름이 이미 있다고 하면 다른 대화가 막 연 것이다. 아무것도 하지 않고 끝낸다." if a.files else "")
          + f"\n닫을 때는 python3 round.py end {n}"
          + (f"\n끊긴 회차: {' '.join(f'R{r:03d}' for r in cut)}. 어디까지 했는지는 todo가 안다." if cut else ""))


def mine(a):
    """닫거나 표시할 회차. 번호를 주지 않았는데 열린 것이 여럿이면 묻는다. 남의 회차를 닫으면 셋째 대화가 끼어든다."""
    R = log(T.names(LOG))
    open_ = sorted(R["시작"] - R["끝"] - R["쉼"])
    n = int(re.sub(r"\D", "", a.round) or 0) if a.round else open_[-1] if len(open_) == 1 else 0
    if not open_ or a.round and n not in open_:
        sys.exit("열린 회차가 없다. round.py begin부터 한다." if not open_ else f"그 회차는 열려 있지 않다. 열린 것: {' '.join(f'R{r:03d}' for r in open_)}")
    if not n:
        sys.exit(f"끝나지 않은 회차가 여럿이다({' '.join(f'R{r:03d}' for r in open_)}). begin이 알려 준 제 번호를 붙인다: round.py {a.cmd} R{open_[-1]:03d}")
    return n


def cmd_mark(a):
    n = mine(a)
    k = sum(f.startswith(f"R{n:03d}_큰일_") for f in T.names(LOG)) + 1
    print("에이전트를 띄우기 전에 올릴 것: " + save(f"R{n:03d}_큰일_{k:02d}.json", {}))


def cmd_end(a):
    n = mine(a)
    print("올릴 것: " + " ".join([save(f"R{n:03d}_{'쉼' if a.rest else '끝'}.json", {})] + ([save("보냄.json", {})] if a.sent else []) + ([save("끝남.json", {})] if a.done else [])))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    q = p.add_subparsers(dest="cmd", required=True, metavar="명령")
    x = q.add_parser("begin")
    x.add_argument("files", nargs="*")
    x.add_argument("--force", action="store_true", help="앞 회차가 멈춘 것을 알 때")
    q.add_parser("mark").add_argument("round", nargs="?")
    x = q.add_parser("end")
    x.add_argument("round", nargs="?", help="begin이 알려 준 번호(R007)")
    x.add_argument("--rest", action="store_true", help="쉬는 차례라 아무것도 하지 않았다")
    x.add_argument("--sent", action="store_true", help="합본을 사용자에게 보냈다. 다음 회차는 결산을 한다")
    x.add_argument("--done", action="store_true", help="결산까지 마쳐 책이 끝났다")
    a = p.parse_args()
    globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    main()
