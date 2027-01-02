#!/usr/bin/env python3
"""檢查、比較、查詢與簽章 tw_payroll_rates.json 與 tw_payroll_brackets.json（只用 Python 標準程式庫；簽章另需 cryptography）。

  python3 tools/tw_payroll_tables.py check  tw_payroll_rates.json    [--previous 上一版.json]
  python3 tools/tw_payroll_tables.py check  tw_payroll_brackets.json [--previous 上一版.json]
  python3 tools/tw_payroll_tables.py diff   上一版.json 新版.json
  python3 tools/tw_payroll_tables.py lookup tw_payroll_brackets.json li_grade 2027-01-31 32000
  python3 tools/tw_payroll_tables.py sign   tw_payroll_brackets.json private.key   -> tw_payroll_brackets.json.sig

檔案種類依最外層欄位判斷：有 parameters 的是費率檔，有 tables 的是級距檔。
已發布的生效日那一筆不可修改或刪除，法規異動時新增一筆新的生效日。
"""
import argparse
import base64
import json
import re
import sys
import unicodedata
from datetime import date

MAX_BYTES = 1024 * 1024
NOTE_MAX = 200

# 費率檔：代碼 -> (允許範圍, 說明)
RATE_LIMITS = {
    "li_rate": ((0, 15), "勞保普通事故保險費率（%，含就保 1%）"),
    "li_employee_share": ((0, 100), "勞保被保險人負擔比率（%）"),
    "li_employer_share": ((0, 100), "勞保投保單位負擔比率（%）"),
    "ei_rate": ((0, 5), "就業保險費率（%）"),
    "ei_employee_share": ((0, 100), "就保被保險人負擔比率（%）"),
    "ei_employer_share": ((0, 100), "就保投保單位負擔比率（%）"),
    "oai_employer_share": ((0, 100), "職災保險投保單位負擔比率（%）"),
    "lp_employer_min_rate": ((0, 20), "勞退雇主最低提繳率（%）"),
    "lp_voluntary_max_rate": ((0, 20), "勞退勞工自願提繳上限（%）"),
    "min_wage_hourly": ((0, 2000), "每小時最低工資（元）"),
    "nhi_employer_share": ((0, 100), "健保投保單位負擔比率（%）"),
    "nhi_avg_dependents": ((0, 5), "健保投保單位負擔之平均眷口數"),
    "wt_flat_rate": ((0, 30), "薪資按全月給付總額扣繳率（%）"),
    "wt_nonmonthly_rate": ((0, 30), "兼職及非每月給付薪資扣繳率（%）"),
    "wt_monthly_exempt_tax": ((0, 100000), "按月給付薪資免扣繳之稅額上限（元）"),
    "wt_start_single": ((0, 1000000), "扣繳稅額表無配偶及受扶養親屬者起扣點（元）"),
    "wt_nonresident_rate": ((0, 30), "非居住者薪資扣繳率（%）"),
    "wt_nonresident_low_rate": ((0, 30), "非居住者低薪扣繳率（%）"),
    "wt_nonresident_low_multiple": ((0, 5), "非居住者低薪門檻（每月最低工資的倍數）"),
}

# 級距檔：代碼 -> 說明
TABLE_CODES = {
    "li_grade": "勞保投保薪資分級表",
    "li_grade_trainee": "勞保：職業訓練機構受訓者",
    "li_grade_parttime": "勞保：部分工時",
    "li_grade_sheltered": "勞保：庇護性就業身心障礙者",
    "ei_grade": "就保投保薪資分級表",
    "ei_grade_parttime": "就保：部分工時",
    "ei_grade_sheltered": "就保：庇護性就業身心障礙者",
    "oai_grade": "職災保險投保薪資分級表",
    "lp_grade": "勞退月提繳分級表",
    "nhi_grade": "健保投保金額分級表",
}
WAGE_MAX = 10_000_000
MAX_BRACKETS = 100

RATE_TOP = ("schema_version", "data_date", "parameters")
RATE_FIELDS = ("code", "effective_date", "value", "note", "source")
TABLE_TOP = ("schema_version", "data_date", "tables")
TABLE_FIELDS = ("code", "effective_date", "continues_with", "note", "source", "brackets")
RATE_SOURCE = ("url", "date", "ref")
TABLE_SOURCE = ("provider", "title", "url", "ref", "date")
BRACKET = ("level", "min", "max", "insured")


class Invalid(Exception):
    pass


def need(ok, message):
    if not ok:
        raise Invalid(message)


def no_duplicate_keys(pairs):
    need(len({k for k, _ in pairs}) == len(pairs), "JSON 有重複的欄位")
    return dict(pairs)


def load(path):
    with open(path, "rb") as f:
        raw = f.read(MAX_BYTES + 1)
    need(len(raw) <= MAX_BYTES, "檔案太大")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=no_duplicate_keys)


def is_date(value):
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def plain_text(v, limit, label):
    need(isinstance(v, str) and 0 < len(v) <= limit and v == v.strip(), f"{label} 必須是 1～{limit} 字的文字")
    need(not re.search(r"[<>]", v) and not any(unicodedata.category(c)[0] == "C" for c in v), f"{label} 有不允許的字元")


def check_source(s, fields, label):
    need(isinstance(s, dict) and tuple(s) == fields, f"{label} 的 source 欄位必須依序是 {', '.join(fields)}")
    need(isinstance(s["url"], str) and re.fullmatch(r"https://[A-Za-z0-9.-]+\.gov\.tw/\S*", s["url"]), f"{label} 的來源必須是 https 的政府網址（.gov.tw）")
    need(is_date(s["date"]), f"{label} 的 source.date 必須是 YYYY-MM-DD")
    for k in fields:
        if k not in ("url", "date"):
            plain_text(s[k], 120, f"{label} 的 source.{k}")


def kind(data):
    need(isinstance(data, dict), "最外層必須是物件")
    if "parameters" in data:
        return "rates"
    if "tables" in data:
        return "brackets"
    raise Invalid("看不出是費率檔或級距檔")


def check_head(data, top):
    need(tuple(data) == top, f"最外層欄位必須依序是 {', '.join(top)}")
    need(is_int(data["schema_version"]) and data["schema_version"] == 1, "schema_version 必須是 1")
    need(is_date(data["data_date"]), "data_date 必須是 YYYY-MM-DD")


def check_rates(data):
    check_head(data, RATE_TOP)
    need(isinstance(data["parameters"], list) and data["parameters"], "沒有任何參數")
    seen = set()
    for i, e in enumerate(data["parameters"], 1):
        need(isinstance(e, dict) and tuple(e) == RATE_FIELDS, f"第 {i} 筆的欄位必須依序是 {', '.join(RATE_FIELDS)}")
        code = e["code"]
        need(code in RATE_LIMITS, f"第 {i} 筆的代碼不認得：{code}")
        need(is_date(e["effective_date"]), f"第 {i} 筆的 effective_date 格式不符")
        key = (code, e["effective_date"])
        need(key not in seen, f"第 {i} 筆重複：{code} {e['effective_date']}")
        seen.add(key)
        lo, hi = RATE_LIMITS[code][0]
        need(is_num(e["value"]) and lo <= e["value"] <= hi, f"第 {i} 筆 {code} 的數值超出範圍 {lo}～{hi}")
        plain_text(e["note"], NOTE_MAX, f"第 {i} 筆的 note")
        check_source(e["source"], RATE_SOURCE, f"第 {i} 筆")
    return len(seen)


def check_brackets(data):
    check_head(data, TABLE_TOP)
    need(isinstance(data["tables"], list) and data["tables"], "沒有任何級距表")
    seen = set()
    for i, t in enumerate(data["tables"], 1):
        need(isinstance(t, dict) and tuple(t) == TABLE_FIELDS, f"第 {i} 張表的欄位必須依序是 {', '.join(TABLE_FIELDS)}")
        code = t["code"]
        need(code in TABLE_CODES, f"第 {i} 張表的代碼不認得：{code}")
        need(is_date(t["effective_date"]), f"{code} 的 effective_date 格式不符")
        key = (code, t["effective_date"])
        need(key not in seen, f"級距表重複：{code} {t['effective_date']}")
        seen.add(key)
        label = f"{code} {t['effective_date']}"
        cont = t["continues_with"]
        need(cont is None or (cont in TABLE_CODES and cont != code), f"{label} 的 continues_with 不符")
        plain_text(t["note"], NOTE_MAX, f"{label} 的 note")
        check_source(t["source"], TABLE_SOURCE, label)
        rows = t["brackets"]
        need(isinstance(rows, list) and 0 < len(rows) <= MAX_BRACKETS, f"{label} 的級距數不符")
        expect_min = 0
        for n, r in enumerate(rows, 1):
            last = n == len(rows)
            fields = BRACKET + (("group",) if code == "lp_grade" else ())
            need(isinstance(r, dict) and tuple(r) == fields, f"{label} 第 {n} 級的欄位必須依序是 {', '.join(fields)}")
            need(is_int(r["level"]) and r["level"] == n, f"{label} 第 {n} 級的 level 必須從 1 起連續")
            need(is_int(r["min"]) and r["min"] == expect_min, f"{label} 第 {n} 級的下限必須是 {expect_min}（與上一級相接）")
            need(is_int(r["insured"]) and 0 < r["insured"] <= WAGE_MAX, f"{label} 第 {n} 級的投保金額不符")
            if r["max"] is None:
                need(last and cont is None, f"{label} 只有最後一級、且沒有 continues_with 時，上限才可以是 null")
                need(r["insured"] >= r["min"], f"{label} 第 {n} 級的投保金額低於下限")
            else:
                need(is_int(r["max"]) and r["min"] <= r["max"] <= WAGE_MAX, f"{label} 第 {n} 級的上限不符")
                need(r["insured"] == r["max"], f"{label} 第 {n} 級的投保金額必須等於上限")
                need(not last or cont is not None, f"{label} 最後一級必須是「以上」（上限 null），或填 continues_with")
                expect_min = r["max"] + 1
            if n > 1:
                need(r["insured"] > rows[n - 2]["insured"], f"{label} 第 {n} 級的投保金額沒有遞增")
            if code == "lp_grade":
                need(is_int(r["group"]) and 1 <= r["group"] <= 20, f"{label} 第 {n} 級的 group 不符")
                need(n == 1 or rows[n - 2]["group"] <= r["group"] <= rows[n - 2]["group"] + 1, f"{label} 第 {n} 級的 group 沒有依序")
    for t in data["tables"]:
        if t["continues_with"]:
            need(any(c == t["continues_with"] and d == t["effective_date"] for c, d in seen),
                 f"{t['code']} {t['effective_date']} 接續的 {t['continues_with']} 沒有同一生效日的表")
    return len(seen)


def entries(data):
    """以 (代碼, 生效日) 為鍵的每一筆。"""
    items = data["parameters"] if kind(data) == "rates" else data["tables"]
    return {(e["code"], e["effective_date"]): e for e in items}


def check(data, previous=None):
    k = kind(data)
    count = check_rates(data) if k == "rates" else check_brackets(data)
    if previous is not None:
        need(kind(previous) == k, "上一版的檔案種類不同")
        need(data["data_date"] >= previous["data_date"], "資料日期比上一版舊")
        old, new = entries(previous), entries(data)
        for code, day in sorted(old):
            need((code, day) in new, f"不可以刪除已發布的一筆：{code} {day}")
            need(old[code, day] == new[code, day], f"不可以修改已發布的一筆，請新增新的生效日：{code} {day}")
    return k, count


def diff(old, new):
    a, b = entries(old), entries(new)
    out = []
    for key in sorted(set(a) | set(b)):
        if key not in a:
            out.append(("新增",) + key)
        elif key not in b:
            out.append(("消失",) + key)
        elif a[key] != b[key]:
            out.append(("變更",) + key)
    return out


def table_for(data, code, day):
    """取當天已生效的最新一張表。"""
    found = [t for t in data["tables"] if t["code"] == code and t["effective_date"] <= day]
    need(found, f"{day} 沒有已生效的 {code}")
    return max(found, key=lambda t: t["effective_date"])


def lookup(data, code, day, wage):
    """依月薪資總額找投保等級；超過特殊級距的上限時，接續 continues_with 指的表。回傳 (表代碼, 級, 投保金額)。"""
    need(is_int(wage) and wage >= 0, "薪資必須是 0 以上的整數")
    for _ in range(len(TABLE_CODES)):
        t = table_for(data, code, day)
        for r in t["brackets"]:
            if r["max"] is None or wage <= r["max"]:
                return t["code"], r["level"], r["insured"]
        code = t["continues_with"]
    raise Invalid("continues_with 形成循環")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("file"); c.add_argument("--previous")
    c = sub.add_parser("diff"); c.add_argument("old"); c.add_argument("new")
    c = sub.add_parser("lookup"); c.add_argument("file"); c.add_argument("code"); c.add_argument("day"); c.add_argument("wage", type=int)
    c = sub.add_parser("sign"); c.add_argument("file"); c.add_argument("key")
    a = p.parse_args(argv)
    try:
        if a.cmd == "diff":
            rows = diff(load(a.old), load(a.new))
            for r in rows:
                print("\t".join(r))
            print("合計：", len(rows) or "沒有差異")
            return 0
        data = load(a.file)
        if a.cmd == "lookup":
            check(data)
            need(is_date(a.day), "日期必須是 YYYY-MM-DD")
            print("%s 第 %d 級：%d 元" % lookup(data, a.code, a.day, a.wage))
            return 0
        k, count = check(data, load(a.previous) if getattr(a, "previous", None) else None)
        if a.cmd == "sign":
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            with open(a.key) as f:
                key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(f.read().strip()))
            with open(a.file, "rb") as f:
                sig = key.sign(f.read())
            with open(a.file + ".sig", "w") as f:
                f.write(base64.b64encode(sig).decode())
            print("wrote", a.file + ".sig")
        print(f"OK: {count} {'parameters' if k == 'rates' else 'tables'}, {data['data_date']}")
    except (Invalid, ValueError, KeyError, TypeError) as e:
        print("錯誤：", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
