#!/usr/bin/env python3
"""檢查、比較、簽章與重新整理 tw_calendar.json（只用 Python 標準程式庫；簽章另需 cryptography）。

資料來源：行政院人事行政總處「中華民國政府行政機關辦公日曆表」（https://data.gov.tw/dataset/14718）。

  python3 tools/tw_calendar.py check tw_calendar.json [--previous 上一版.json]
  python3 tools/tw_calendar.py diff  上一版.json tw_calendar.json
  python3 tools/tw_calendar.py build --csv 116年中華民國政府行政機關辦公日曆表.csv --year 2027 \\
                                     --announced 2026-05-21 --date 2027-01-05 \\
                                     --previous tw_calendar.json --out 新版.json
  python3 tools/tw_calendar.py sign  tw_calendar.json private.key      -> tw_calendar.json.sig

檔案只列「例外日」：平日放假（holiday、makeup）與週末補行上班（workday），
以及落在週末的紀念日與節日（holiday，方便判斷國定假日加倍工資）。其餘日子依星期判斷：
週一到週五上班、週六日放假。
"""
import argparse
import base64
import collections
import csv
import json
import re
import sys
import unicodedata
from datetime import date, timedelta

TOP = ("schema_version", "data_date", "license", "sources", "years", "days")
SOURCE = ("provider", "title", "url", "retrieved", "used_for")
YEAR = ("year", "announced", "days_off", "status")
DAY = ("date", "kind", "name")
KINDS = ("holiday", "makeup", "workday")
STATUS = ("official", "unverified")
MAX_BYTES = 1024 * 1024
LICENSE = "政府資料開放授權條款－第1版 https://data.gov.tw/license"
DATASET = "https://data.gov.tw/dataset/14718"
WEEKDAY = "一二三四五六日"


class Invalid(Exception):
    pass


def need(ok, message):
    if not ok:
        raise Invalid(message)


def dumps(data):
    """固定格式：每年、每天各一行，方便看出差異。"""
    head = json.dumps({k: data[k] for k in TOP[:4]}, ensure_ascii=False, indent=2)
    years = ",\n".join("    " + json.dumps({f: y[f] for f in YEAR}, ensure_ascii=False) for y in data["years"])
    days = ",\n".join("    " + json.dumps({f: d[f] for f in DAY}, ensure_ascii=False) for d in data["days"])
    return head[:-2] + ',\n  "years": [\n' + years + '\n  ],\n  "days": [\n' + days + "\n  ]\n}\n"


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


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def weekends(year):
    d, n = date(year, 1, 1), 0
    while d.year == year:
        n += d.weekday() >= 5
        d += timedelta(days=1)
    return n


def days_off(year, days):
    """週末天數 + 平日放假 − 週末補行上班。"""
    n = weekends(year)
    for r in days:
        d = date.fromisoformat(r["date"])
        if d.year == year:
            if r["kind"] in ("holiday", "makeup") and d.weekday() < 5:
                n += 1
            elif r["kind"] == "workday":
                n -= 1
    return n


def check(data, text=None, previous=None):
    need(isinstance(data, dict) and tuple(data) == TOP, f"最外層欄位必須依序是 {', '.join(TOP)}")
    need(data["schema_version"] == 1 and is_int(data["schema_version"]), "schema_version 必須是 1")
    need(is_date(data["data_date"]), "data_date 必須是 YYYY-MM-DD")
    need(data["license"] == LICENSE, "授權說明不符")
    need(isinstance(data["sources"], list) and data["sources"], "沒有標示資料來源")
    for s in data["sources"]:
        need(isinstance(s, dict) and tuple(s) == SOURCE and all(isinstance(v, str) and v for v in s.values()), "資料來源欄位不符")
        need(s["url"].startswith("https://") and is_date(s["retrieved"]), "資料來源的網址或日期不符")
    need(isinstance(data["years"], list) and data["years"], "沒有任何年度")
    last = 0
    for y in data["years"]:
        need(isinstance(y, dict) and tuple(y) == YEAR, f"年度欄位必須依序是 {', '.join(YEAR)}")
        need(is_int(y["year"]) and 2000 <= y["year"] <= 2100, f"年度不符：{y['year']}")
        need(y["year"] > last, f"年度重複或沒有由小到大排列：{y['year']}")
        last = y["year"]
        need(is_date(y["announced"]), f"{y['year']} 的 announced 必須是 YYYY-MM-DD")
        need(is_int(y["days_off"]) and 0 <= y["days_off"] <= 366, f"{y['year']} 的 days_off 不符")
        need(y["status"] in STATUS, f"{y['year']} 的 status 必須是 {' 或 '.join(STATUS)}")
    years = {y["year"] for y in data["years"]}
    need(isinstance(data["days"], list), "days 必須是清單")
    last = ""
    for i, r in enumerate(data["days"], 1):
        need(isinstance(r, dict), f"第 {i} 天不是物件")
        extra = set(r) - set(DAY)
        need(not extra, f"第 {i} 天有多餘的欄位：{'、'.join(sorted(extra))}")
        need(tuple(r) == DAY, f"第 {i} 天的欄位必須依序是 {', '.join(DAY)}")
        need(is_date(r["date"]), f"第 {i} 天的日期不是 YYYY-MM-DD")
        need(r["date"] > last, f"日期重複或沒有由小到大排列：{r['date']}")
        last = r["date"]
        d = date.fromisoformat(r["date"])
        need(d.year in years, f"{r['date']} 不在 years 列出的年度裡")
        need(r["kind"] in KINDS, f"{r['date']} 的 kind 必須是 {'、'.join(KINDS)}")
        name = r["name"]
        need(isinstance(name, str) and name and len(name) <= 40 and name == name.strip(), f"{r['date']} 的名稱格式不符")
        need(not re.search(r"[<>&]", name) and not any(unicodedata.category(c)[0] == "C" for c in name), f"{r['date']} 的名稱有不允許的字元")
        if r["kind"] == "makeup":
            need(d.weekday() < 5, f"{r['date']} 是星期{WEEKDAY[d.weekday()]}，補假必須在週一到週五")
        if r["kind"] == "workday":
            need(d.weekday() >= 5, f"{r['date']} 是星期{WEEKDAY[d.weekday()]}，補行上班必須在週六或週日")
    for y in data["years"]:
        n = days_off(y["year"], data["days"])
        need(n == y["days_off"], f"{y['year']} 算出的放假日是 {n} 天，和 days_off 的 {y['days_off']} 天不同")
    if text is not None:
        need(text == dumps(data), "排版不符（每天一行、UTF-8、結尾換行），請用 build 產生")
    if previous is not None:
        need(data["data_date"] >= previous["data_date"], "資料日期比上一版舊")
        gone = {y["year"] for y in previous["years"]} - years
        need(not gone, f"不可以刪除年度：{'、'.join(map(str, sorted(gone)))}")


def diff(old, new):
    a, b = ({r["date"]: r for r in d["days"]} for d in (old, new))
    out = []
    for k in sorted(set(a) | set(b)):
        if k not in a:
            out.append(("新增", k, b[k]["kind"], b[k]["name"]))
        elif k not in b:
            out.append(("移除", k, a[k]["kind"], a[k]["name"]))
        elif a[k] != b[k]:
            out.append(("變更", k, b[k]["kind"], "；".join(f"{f}：{a[k][f]} → {b[k][f]}" for f in DAY if a[k][f] != b[k][f])))
    ya, yb = ({y["year"]: y for y in d["years"]} for d in (old, new))
    for y in sorted(set(ya) | set(yb)):
        if ya.get(y) != yb.get(y):
            out.append(("年度", str(y), "", f"{ya.get(y)} → {yb.get(y)}"))
    return out


# ---- 由人事行政總處的 CSV 整理 ----
def read_csv(path):
    """官方 CSV：西元日期、星期、是否放假（0 上班、2 放假）、備註。舊年度可能是 Big5。"""
    with open(path, "rb") as f:
        raw = f.read(MAX_BYTES)
    for enc in ("utf-8-sig", "cp950"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise Invalid("CSV 不是 UTF-8 或 Big5")
    rows = list(csv.reader(text.splitlines()))
    need(rows, "CSV 是空的")
    head = [c.strip() for c in rows[0]]
    cols = {}
    for key in ("西元日期", "星期", "是否放假", "備註"):
        need(key in head, f"CSV 的欄位改變了，找不到「{key}」")
        cols[key] = head.index(key)
    return [{k: (r[i].strip() if i < len(r) else "") for k, i in cols.items()} for r in rows[1:] if any(c.strip() for c in r)]


def build(path, year, announced, day, previous):
    rows = read_csv(path)
    days, notes, off = [], [], 0
    expect = date(year, 1, 1)
    for r in rows:
        need(re.fullmatch(r"\d{8}", r["西元日期"]), f"日期格式不符：{r['西元日期']}")
        d = date(int(r["西元日期"][:4]), int(r["西元日期"][4:6]), int(r["西元日期"][6:]))
        need(d == expect, f"日期不連續或不是 {year} 年：{d}")
        expect += timedelta(days=1)
        need(r["星期"] in ("", WEEKDAY[d.weekday()]), f"{d} 的星期和日期對不上：{r['星期']}")
        need(r["是否放假"] in ("0", "2"), f"{d} 的是否放假不是 0 或 2：{r['是否放假']}")
        is_off, weekend, note = r["是否放假"] == "2", d.weekday() >= 5, clean(r["備註"])
        off += is_off
        if is_off and not weekend:
            days.append({"date": d.isoformat(), "kind": "makeup" if "補假" in note else "holiday", "name": note or "放假"})
        elif not is_off and weekend:
            days.append({"date": d.isoformat(), "kind": "workday", "name": note or "補行上班"})
        elif is_off and note:
            days.append({"date": d.isoformat(), "kind": "holiday", "name": note})
        elif note:
            notes.append(f"平日上班但有備註，沒有收進檔案：{d} {note}")
    need(expect == date(year + 1, 1, 1), f"CSV 沒有涵蓋 {year} 年全年")
    y = {"year": year, "announced": announced, "days_off": off, "status": "official"}
    old_years = [o for o in (previous["years"] if previous else []) if o["year"] != year]
    old_days = [o for o in (previous["days"] if previous else []) if not o["date"].startswith(f"{year}-")]
    sources = [s for s in (previous["sources"] if previous else []) if s["url"] != DATASET]
    sources.append(dict(zip(SOURCE, ("行政院人事行政總處", "中華民國政府行政機關辦公日曆表", DATASET, day, "放假日、補假、補行上班"))))
    data = dict(zip(TOP, (1, day, LICENSE, sources,
                          sorted(old_years + [y], key=lambda o: o["year"]),
                          sorted(old_days + days, key=lambda o: o["date"]))))
    return data, notes


def clean(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s)).replace("<", "(").replace(">", ")").replace("&", "及")[:40]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("file"); c.add_argument("--previous")
    c = sub.add_parser("diff"); c.add_argument("old"); c.add_argument("new")
    c = sub.add_parser("sign"); c.add_argument("file"); c.add_argument("key")
    c = sub.add_parser("build")
    for a in ("--csv", "--announced", "--date", "--out"):
        c.add_argument(a, required=True)
    c.add_argument("--year", type=int, required=True)
    c.add_argument("--previous")
    a = p.parse_args(argv)
    try:
        previous = load(a.previous)[0] if getattr(a, "previous", None) else None
        if a.cmd == "build":
            need(is_date(a.announced) and is_date(a.date), "--announced 與 --date 必須是 YYYY-MM-DD")
            data, notes = build(a.csv, a.year, a.announced, a.date, previous)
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
        print(f"OK: {len(data['years'])} years, {len(data['days'])} days, {data['data_date']}")
    except (Invalid, ValueError, KeyError, TypeError) as e:
        print("錯誤：", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
