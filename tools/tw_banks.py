#!/usr/bin/env python3
"""檢查、比較、簽章與重新整理 tw_banks.json（只用 Python 標準程式庫；簽章另需 cryptography）。

  python3 tools/tw_banks.py check tw_banks.json [--previous 上一版.json]
  python3 tools/tw_banks.py diff  上一版.json tw_banks.json
  python3 tools/tw_banks.py build --fisc R2_Location.csv --fsc bankno.xls --fsc-closed bnx.xls \\
                                  --date 2027-02-01 --previous tw_banks.json --out 新版.json
  python3 tools/tw_banks.py sign  tw_banks.json private.key      -> tw_banks.json.sig
"""
import argparse
import base64
import collections
import csv
import json
import re
import sys
import unicodedata
from datetime import date

FIELDS = ("code", "name", "address", "phone", "active")
TOP = ("schema_version", "data_date", "license", "sources", "banks")
SOURCE = ("provider", "title", "url", "retrieved", "used_for")
LIMITS = {"name": 80, "address": 150, "phone": 20}
PHONE = re.compile(r"0\d{1,3}-\d{5,8}")
MAX_SHRINK = 0.05
MAX_BYTES = 3 * 1024 * 1024
LICENSE = "政府資料開放授權條款－第1版 https://data.gov.tw/license"


class Invalid(Exception):
    pass


def need(ok, message):
    if not ok:
        raise Invalid(message)


def dumps(data):
    """固定格式：每筆銀行一行，方便看出每月差異。"""
    head = json.dumps({k: data[k] for k in TOP if k != "banks"}, ensure_ascii=False, indent=2)
    rows = ",\n".join("    " + json.dumps({f: r[f] for f in FIELDS}, ensure_ascii=False) for r in data["banks"])
    return head[:-2] + ',\n  "banks": [\n' + rows + "\n  ]\n}\n"


def no_duplicate_keys(pairs):
    need(len({k for k, _ in pairs}) == len(pairs), "JSON 有重複的欄位")
    return dict(pairs)


def load(path):
    with open(path, "rb") as f:
        raw = f.read(MAX_BYTES + 1)
    need(len(raw) <= MAX_BYTES, "檔案太大")
    text = raw.decode("utf-8")
    return json.loads(text, object_pairs_hook=no_duplicate_keys), text


def is_date(value):
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def check(data, text=None, previous=None):
    need(isinstance(data, dict) and tuple(data) == TOP, f"最外層欄位必須依序是 {', '.join(TOP)}")
    need(data["schema_version"] == 1 and not isinstance(data["schema_version"], bool), "schema_version 必須是 1")
    need(is_date(data["data_date"]), "data_date 必須是 YYYY-MM-DD")
    need(data["license"] == LICENSE, "授權說明不符")
    need(isinstance(data["sources"], list) and data["sources"], "沒有標示資料來源")
    for s in data["sources"]:
        need(isinstance(s, dict) and tuple(s) == SOURCE and all(isinstance(v, str) and v for v in s.values()), "資料來源欄位不符")
        need(s["url"].startswith("https://") and is_date(s["retrieved"]), "資料來源的網址或日期不符")
    need(isinstance(data["banks"], list) and data["banks"], "沒有任何銀行")
    last = ""
    for i, r in enumerate(data["banks"], 1):
        need(isinstance(r, dict), f"第 {i} 筆不是物件")
        extra = set(r) - set(FIELDS)
        need(not extra, f"第 {i} 筆有多餘的欄位：{'、'.join(sorted(extra))}")
        need(tuple(r) == FIELDS, f"第 {i} 筆的欄位必須依序是 {', '.join(FIELDS)}")
        code = r["code"]
        need(isinstance(code, str) and re.fullmatch(r"[0-9]{7}", code), f"第 {i} 筆的代號不是 7 位數字")
        need(code != last, f"代號重複：{code}")
        need(code > last, f"代號沒有由小到大排列：{code}")
        last = code
        for f, limit in LIMITS.items():
            v = r[f]
            need(isinstance(v, str) and len(v) <= limit and v == v.strip(), f"{code} 的 {f} 格式不符")
            need(not re.search(r"[<>&]", v) and not any(unicodedata.category(c)[0] == "C" for c in v), f"{code} 的 {f} 有不允許的字元")
        need(r["name"], f"{code} 的名稱空白")
        need(not r["phone"] or PHONE.fullmatch(r["phone"]), f"{code} 的電話格式不符")
        need(isinstance(r["active"], bool), f"{code} 的 active 必須是 true 或 false")
    if text is not None:
        need(text == dumps(data), "排版不符（每筆一行、UTF-8、結尾換行），請用 build 產生")
    if previous is not None:
        need(data["data_date"] >= previous["data_date"], "資料日期比上一版舊")
        for label, pick in (("總筆數", lambda r: True), ("啟用中的筆數", lambda r: r["active"])):
            old, new = (sum(map(pick, d["banks"])) for d in (previous, data))
            need(new >= old * (1 - MAX_SHRINK), f"{label}由 {old} 變成 {new}，減少超過 5%，請確認來源是否正確")
        gone = {r["code"] for r in previous["banks"]} - {r["code"] for r in data["banks"]}
        need(not gone, f"不可以刪除，請改成 active=false：{'、'.join(sorted(gone)[:5])}")


def diff(old, new):
    a, b = ({r["code"]: r for r in d["banks"]} for d in (old, new))
    out = []
    for c in sorted(set(a) | set(b)):
        if c not in a:
            out.append(("新增", c, b[c]["name"], ""))
        elif c not in b:
            out.append(("消失", c, a[c]["name"], ""))
        elif a[c] != b[c]:
            kind = "停用" if a[c]["active"] and not b[c]["active"] else "重新啟用" if b[c]["active"] and not a[c]["active"] else "變更"
            out.append((kind, c, b[c]["name"], "；".join(f"{f}：{a[c][f]} → {b[c][f]}" for f in FIELDS if a[c][f] != b[c][f])))
    return out


# ---- 由官方檔案整理 ----
def clean(s):
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", s))
    return s.replace("〈", "(").replace("〉", ")").replace("—", "-").replace("ㄧ", "一").replace("滙", "匯").replace(",", "、")


def phone(s):
    """整理成 區碼-號碼；連號只留第一個號碼，看不懂就留空白，不猜。"""
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", s))
    s = re.sub(r"^\((0\d{1,3})\)", r"\1-", s).strip("-")
    m = re.fullmatch(r"(0\d{1,3})-+(\d{5,8}|\d{3,4}-\d{3,4})(?:[-~]\d{1,4})?(?:[(#轉].*)?", s)
    s = f"{m[1]}-{m[2].replace('-', '')}" if m else ""
    return s if PHONE.fullmatch(s) else ""


def read_fisc(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    need(rows and [c.strip() for c in rows[0]] == ["銀行代號/總機構代碼", "分支機構代號", "金融機構名稱", "分支機構名稱", "地址"], "財金公司檔案的欄位改變了")
    return [r for r in rows[1:] if len(r) == 5 and r[1].strip()]


def read_fsc(path, first):
    """銀行局的「Excel」檔其實是 UTF-16 文字檔，每格寫成 ="內容"。"""
    with open(path, encoding="utf-16") as f:
        lines = [[re.sub(r'^="(.*)"$', r"\1", c.strip()).strip() for c in line.split("\t")] for line in f.read().splitlines()]
    return lines if first is None else lines[1:] if lines and lines[0][:len(first)] == first else need(False, "銀行局檔案的欄位改變了")


def build(fisc, fsc, closed, day, previous):
    # 只取代號、名稱、電話；負責人姓名不讀進來
    info = {c[1]: (c[2], c[4]) for c in read_fsc(fsc, ["總機構代號", "分支機構代號", "機構名稱", "地址", "電話"]) if len(c) >= 5 and re.fullmatch(r"\d{7}", c[1])}
    shut = {c[0]: c[1] for c in read_fsc(closed, None) if len(c) >= 2 and re.fullmatch(r"\d{7}", c[0])}
    banks, notes = {}, []
    for head, tail, bank, branch, address in read_fisc(fisc):
        code = (head + tail).strip()
        need(re.fullmatch(r"\d{7}", code) and code not in banks, f"財金公司檔案的代號有問題：{code}")
        bank, branch, moved = clean(bank), clean(branch), ""
        m = re.search(r"\(([^()]*(?:移撥|移轉|承接|保留僅)[^()]*)\)?$", branch)
        if m:
            branch, moved = branch[:m.start()], m[1]
        if bank.endswith("分行") and code in info:
            name = clean(info[code][0])  # 外國銀行：財金公司會重複寫「台北分行」，改用公司全名
        else:
            name = branch if branch.startswith(bank) else bank + branch
        active = not moved or "保留僅" in moved
        tel = phone(info[code][1]) if code in info else ""
        if code in info and info[code][1] and not tel:
            notes.append(f"電話看不懂，留空白：{code} {info[code][1]}")
        if active and code in shut:
            notes.append(f"銀行局已列裁撤、財金公司仍列可用：{code} {name}")
        banks[code] = {"code": code, "name": name.replace("一0一", "101"), "address": clean(address), "phone": tel, "active": active}
    for r in previous["banks"] if previous else []:
        if r["code"] not in banks:
            banks[r["code"]] = dict(r, active=False) if r["code"] in shut or not r["active"] else r
            if banks[r["code"]]["active"]:
                notes.append(f"來源已沒有、也查不到裁撤紀錄，保留原樣，請人工確認：{r['code']} {r['name']}")
    sources = [
        dict(zip(SOURCE, ("中央銀行／財金資訊股份有限公司", "「總分支機構位置」查詢一覽表", "https://data.gov.tw/dataset/24323", day, "代號、名稱、地址、啟用狀態"))),
        dict(zip(SOURCE, ("金融監督管理委員會銀行局", "金融機構基本資料查詢（機構代號檔、裁撤機構）", "https://www.banking.gov.tw/ch/home.jsp?id=60&parentpath=0,4", day, "電話、裁撤紀錄"))),
    ]
    return dict(zip(TOP, (1, day, LICENSE, sources, [banks[c] for c in sorted(banks)]))), notes


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("file"); c.add_argument("--previous")
    c = sub.add_parser("diff"); c.add_argument("old"); c.add_argument("new")
    c = sub.add_parser("sign"); c.add_argument("file"); c.add_argument("key")
    c = sub.add_parser("build")
    for a in ("--fisc", "--fsc", "--fsc-closed", "--date", "--out"):
        c.add_argument(a, required=True)
    c.add_argument("--previous")
    a = p.parse_args(argv)
    try:
        previous = load(a.previous)[0] if getattr(a, "previous", None) else None
        if a.cmd == "build":
            data, notes = build(a.fisc, a.fsc, a.fsc_closed, a.date, previous)
            text = dumps(data)
            check(data, text, previous)
            with open(a.out, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print("\n".join(notes))
        elif a.cmd == "diff":
            rows = diff(load(a.old)[0], load(a.new)[0])
            for r in rows:
                print("\t".join(r))
            print("合計：", dict(collections.Counter(r[0] for r in rows)) or "沒有差異")
            return 0
        else:
            data, text = load(a.file)
            check(data, text, previous)
        if a.cmd == "sign":
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            with open(a.key) as f:
                key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(f.read().strip()))
            with open(a.file + ".sig", "w") as f:
                f.write(base64.b64encode(key.sign(text.encode())).decode())
        print(f"OK: {len(data['banks'])} banks, {sum(r['active'] for r in data['banks'])} active, {data['data_date']}")
    except (Invalid, ValueError, KeyError, TypeError) as e:
        print("錯誤：", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
