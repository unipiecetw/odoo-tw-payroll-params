#!/usr/bin/env python3
"""產生與檢查 tw_tax_calendar.json（國稅申報、繳納期限）。只用 Python 標準程式庫；簽章另需 cryptography。

期限規則寫在檔案的 rules；每年的實際期限（deadlines）由規則加上 tw_calendar.json 算出：
期限末日遇放假日，順延到下一個上班日；政府公告的補行上班日算上班日，不順延。

  python3 tools/tw_tax_calendar.py build --year 2027 --calendar tw_calendar.json --date 2027-01-02 \\
                                         --previous tw_tax_calendar.json --out 新版.json
  python3 tools/tw_tax_calendar.py check tw_tax_calendar.json --calendar tw_calendar.json
  python3 tools/tw_tax_calendar.py diff  上一版.json tw_tax_calendar.json
  python3 tools/tw_tax_calendar.py sign  tw_tax_calendar.json private.key --calendar tw_calendar.json
"""
import argparse
import base64
import collections
import json
import re
import sys
import unicodedata
from datetime import date, timedelta

import tw_calendar as C

TOP = ("schema_version", "data_date", "license", "sources", "rules", "years", "deadlines")
SOURCE = ("provider", "title", "url", "retrieved", "used_for")
RULE = ("code", "name", "windows", "january_extension", "basis")
YEAR = ("year", "calendar_status")
DEADLINE = ("code", "start", "original_due", "due")
LICENSE = "依著作權法第9條，法令與公文不得為著作權之標的；本檔由攲器依財政部公開資訊整理"
MAX_BYTES = 1024 * 1024
MMDD = re.compile(r"(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])")

RULES = [
    {"code": "vat_return", "name": "營業稅銷售額與稅額申報（每二個月一期，申報上一期）",
     "windows": [[f"{m:02d}-01", f"{m:02d}-15"] for m in (1, 3, 5, 7, 9, 11)], "january_extension": None,
     "basis": "加值型及非加值型營業稅法第35條"},
    {"code": "withholding_payment", "name": "各類所得扣繳稅款繳納（上一月扣繳的稅款）",
     "windows": [[f"{m:02d}-01", f"{m:02d}-10"] for m in range(1, 13)], "january_extension": None,
     "basis": "所得稅法第92條"},
    {"code": "withholding_statement", "name": "各類所得扣繳暨免扣繳憑單、股利憑單申報（上一年度）",
     "windows": [["01-01", "01-31"]], "january_extension": "02-05", "basis": "所得稅法第92條"},
    {"code": "withholding_slip", "name": "扣繳憑單、股利憑單寄發給納稅義務人",
     "windows": [["01-01", "02-10"]], "january_extension": "02-15", "basis": "所得稅法第92條"},
    {"code": "cit_final", "name": "營利事業所得稅結算申報及未分配盈餘申報（上一年度，曆年制）",
     "windows": [["05-01", "05-31"]], "january_extension": None, "basis": "所得稅法第71條、第102條之2"},
    {"code": "cit_provisional", "name": "營利事業所得稅暫繳申報（曆年制）",
     "windows": [["09-01", "09-30"]], "january_extension": None, "basis": "所得稅法第67條"},
]

SOURCES = [
    ("財政部", "現行國稅申報、申請時間及受理單位一覽表", "https://www.etax.nat.gov.tw/etwmain/tax-info/understanding/tax-introduction/VPogwlP", "申報期間、1 月連假延長規定"),
    ("財政部", "國稅稅務工作行事曆", "https://www.etax.nat.gov.tw/etwmain/tax-info/understanding/tax-knowledge/rjG7O2p", "申報期間"),
    ("法務部", "所得稅法第92條（全國法規資料庫）", "https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=G0340003&flno=92", "扣繳稅款每月10日前繳清、憑單申報與寄發期限"),
    ("行政院人事行政總處", "中華民國政府行政機關辦公日曆表", C.DATASET, "放假日與補行上班日，用來順延期限"),
]


class Invalid(Exception):
    pass


def need(ok, message):
    if not ok:
        raise Invalid(message)


def dumps(data):
    head = json.dumps({k: data[k] for k in TOP[:4]}, ensure_ascii=False, indent=2)
    def block(key, fields):
        return ",\n".join("    " + json.dumps({f: r[f] for f in fields}, ensure_ascii=False) for r in data[key])
    return (head[:-2] + ',\n  "rules": [\n' + block("rules", RULE) + '\n  ],\n  "years": [\n' + block("years", YEAR)
            + '\n  ],\n  "deadlines": [\n' + block("deadlines", DEADLINE) + "\n  ]\n}\n")


class Calendar:
    """依 tw_calendar.json 判斷某天是否上班。"""

    def __init__(self, data):
        self.kind = {r["date"]: r["kind"] for r in data["days"]}
        self.years = {y["year"]: y["status"] for y in data["years"]}

    def is_workday(self, d):
        k = self.kind.get(d.isoformat())
        if k == "workday":
            return True
        if k in ("holiday", "makeup"):
            return False
        return d.weekday() < 5

    def is_national_holiday(self, d):
        return self.kind.get(d.isoformat()) in ("holiday", "makeup")

    def next_workday(self, d):
        for _ in range(30):
            if self.is_workday(d):
                return d
            need(d.year in self.years, f"{d.year} 年的辦公日曆還沒有資料，無法順延 {d}")
            d += timedelta(days=1)
        raise Invalid(f"{d} 之後 30 天都沒有上班日，辦公日曆可能有誤")

    def january_long_holiday(self, year):
        """1 月有沒有連續 3 天以上的國定假日（含補假）。"""
        run, d = 0, date(year, 1, 1)
        while d.month == 1:
            run = run + 1 if self.is_national_holiday(d) else 0
            if run >= 3:
                return True
            d += timedelta(days=1)
        return False


def deadlines(rules, year, cal):
    need(year in cal.years, f"辦公日曆沒有 {year} 年")
    out = []
    long_jan = cal.january_long_holiday(year)
    for r in rules:
        for start, due in r["windows"]:
            s, d = (date.fromisoformat(f"{year}-{x}") for x in (start, due))
            if long_jan and r["january_extension"]:
                d = date.fromisoformat(f"{year}-{r['january_extension']}")
            out.append({"code": r["code"], "start": s.isoformat(), "original_due": d.isoformat(), "due": cal.next_workday(d).isoformat()})
    return sorted(out, key=lambda x: (x["due"], x["code"]))


def check_rules(rules):
    need(isinstance(rules, list) and rules, "沒有任何規則")
    seen = set()
    for r in rules:
        need(isinstance(r, dict) and tuple(r) == RULE, f"規則欄位必須依序是 {', '.join(RULE)}")
        need(isinstance(r["code"], str) and re.fullmatch(r"[a-z][a-z0-9_]{2,40}", r["code"]) and r["code"] not in seen, f"規則代碼不符或重複：{r['code']}")
        seen.add(r["code"])
        for k in ("name", "basis"):
            v = r[k]
            need(isinstance(v, str) and 0 < len(v) <= 80 and v == v.strip() and not re.search(r"[<>&]", v)
                 and not any(unicodedata.category(c)[0] == "C" for c in v), f"{r['code']} 的 {k} 格式不符")
        need(isinstance(r["windows"], list) and r["windows"], f"{r['code']} 沒有期間")
        for w in r["windows"]:
            need(isinstance(w, list) and len(w) == 2 and all(isinstance(x, str) and MMDD.fullmatch(x) for x in w) and w[0] <= w[1], f"{r['code']} 的期間不符：{w}")
        ext = r["january_extension"]
        need(ext is None or (isinstance(ext, str) and MMDD.fullmatch(ext) and ext > r["windows"][0][1]), f"{r['code']} 的 january_extension 不符")


def check(data, cal_data, text=None, previous=None):
    need(isinstance(data, dict) and tuple(data) == TOP, f"最外層欄位必須依序是 {', '.join(TOP)}")
    need(data["schema_version"] == 1 and not isinstance(data["schema_version"], bool), "schema_version 必須是 1")
    need(C.is_date(data["data_date"]), "data_date 必須是 YYYY-MM-DD")
    need(data["license"] == LICENSE, "授權說明不符")
    need(isinstance(data["sources"], list) and data["sources"], "沒有標示資料來源")
    for s in data["sources"]:
        need(isinstance(s, dict) and tuple(s) == SOURCE and all(isinstance(v, str) and v for v in s.values()), "資料來源欄位不符")
        need(s["url"].startswith("https://") and C.is_date(s["retrieved"]), "資料來源的網址或日期不符")
    check_rules(data["rules"])
    need(isinstance(data["years"], list) and data["years"], "沒有任何年度")
    cal = Calendar(cal_data)
    expect, last = [], 0
    for y in data["years"]:
        need(isinstance(y, dict) and tuple(y) == YEAR and C.is_int(y["year"]) and y["year"] > last, f"年度欄位不符：{y}")
        last = y["year"]
        need(y["calendar_status"] == cal.years.get(y["year"]), f"{y['year']} 的 calendar_status 和辦公日曆不同，請重新 build")
        expect += deadlines(data["rules"], y["year"], cal)
    need(data["deadlines"] == sorted(expect, key=lambda x: (x["due"], x["code"])),
         "deadlines 和依規則、辦公日曆算出的結果不同，請重新 build（辦公日曆更新後也要重新 build）")
    if text is not None:
        need(text == dumps(data), "排版不符（每筆一行、UTF-8、結尾換行），請用 build 產生")
    if previous is not None:
        need(data["data_date"] >= previous["data_date"], "資料日期比上一版舊")
        gone = {y["year"] for y in previous["years"]} - {y["year"] for y in data["years"]}
        need(not gone, f"不可以刪除年度：{'、'.join(map(str, sorted(gone)))}")


def build(year, cal_data, day, previous):
    cal = Calendar(cal_data)
    rules = previous["rules"] if previous else RULES
    check_rules(rules)
    years = [y for y in (previous["years"] if previous else []) if y["year"] != year and y["year"] in cal.years]
    years = sorted(years + [{"year": year, "calendar_status": cal.years.get(year)}], key=lambda y: y["year"])
    rows = []
    for y in years:
        y["calendar_status"] = cal.years[y["year"]]
        rows += deadlines(rules, y["year"], cal)
    sources = [dict(zip(SOURCE, (p, t, u, day, f))) for p, t, u, f in SOURCES]
    return dict(zip(TOP, (1, day, LICENSE, sources, rules, years, sorted(rows, key=lambda x: (x["due"], x["code"])))))


def diff(old, new):
    key = lambda r: (r["code"], r["start"])
    a, b = ({key(r): r for r in d["deadlines"]} for d in (old, new))
    out = []
    for k in sorted(set(a) | set(b)):
        if k not in a:
            out.append(("新增", k[0], k[1], b[k]["due"]))
        elif k not in b:
            out.append(("移除", k[0], k[1], a[k]["due"]))
        elif a[k] != b[k]:
            out.append(("變更", k[0], k[1], f"{a[k]['due']} → {b[k]['due']}"))
    ra, rb = ({r["code"]: r for r in d["rules"]} for d in (old, new))
    out += [("規則", c, "", "變更") for c in sorted(set(ra) | set(rb)) if ra.get(c) != rb.get(c)]
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("file"); c.add_argument("--calendar", default="tw_calendar.json"); c.add_argument("--previous")
    c = sub.add_parser("diff"); c.add_argument("old"); c.add_argument("new")
    c = sub.add_parser("sign"); c.add_argument("file"); c.add_argument("key"); c.add_argument("--calendar", default="tw_calendar.json")
    c = sub.add_parser("build")
    for a in ("--calendar", "--date", "--out"):
        c.add_argument(a, required=True)
    c.add_argument("--year", type=int, required=True)
    c.add_argument("--previous")
    a = p.parse_args(argv)
    try:
        previous = C.load(a.previous)[0] if getattr(a, "previous", None) else None
        if a.cmd == "diff":
            rows = diff(C.load(a.old)[0], C.load(a.new)[0])
            for r in rows:
                print("\t".join(r))
            print("合計：", dict(collections.Counter(r[0] for r in rows)) or "沒有差異")
            return 0
        cal_data, cal_text = C.load(a.calendar)
        C.check(cal_data, cal_text)
        if a.cmd == "build":
            need(C.is_date(a.date), "--date 必須是 YYYY-MM-DD")
            data = build(a.year, cal_data, a.date, previous)
            text = dumps(data)
            check(data, cal_data, text, previous)
            with open(a.out, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        else:
            data, text = C.load(a.file)
            check(data, cal_data, text, previous)
        if a.cmd == "sign":
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            with open(a.key) as f:
                key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(f.read().strip()))
            with open(a.file + ".sig", "w") as f:
                f.write(base64.b64encode(key.sign(text.encode())).decode())
        moved = sum(r["due"] != r["original_due"] for r in data["deadlines"])
        print(f"OK: {len(data['rules'])} rules, {len(data['deadlines'])} deadlines ({moved} postponed), {data['data_date']}")
    except (Invalid, C.Invalid, ValueError, KeyError, TypeError) as e:
        print("錯誤：", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
