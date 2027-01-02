#!/usr/bin/env python3
"""檢查、比較、簽章與重新整理 tw_postal_codes.json（3 碼郵遞區號與行政區）。只用 Python 標準程式庫；簽章另需 cryptography。

資料來源：中華郵政「縣市鄉鎮中英對照檔」（https://data.gov.tw/dataset/5949，XML，
https://www.post.gov.tw/post/download/County_h_10906.xml）。每筆：欄位1 郵遞區號、欄位2 縣市加行政區、欄位3 英文名。

注意：同一個 3 碼郵遞區號可以對應多個行政區（新竹市東區、北區、香山區都是 300；嘉義市東區、西區都是 600），
所以唯一的是「縣市＋行政區」，不是郵遞區號。來源的「釣魚台」沒有縣市，依中華郵政郵遞區號一覽表列在宜蘭縣下，
寫成宜蘭縣釣魚臺。

  python3 tools/tw_postal_codes.py check tw_postal_codes.json [--previous 上一版.json]
  python3 tools/tw_postal_codes.py diff  上一版.json tw_postal_codes.json
  python3 tools/tw_postal_codes.py build --xml County_h_10906.xml --date 2020-06-12 --retrieved 2027-01-02 \\
                                         --previous tw_postal_codes.json --out 新版.json
  python3 tools/tw_postal_codes.py sign  tw_postal_codes.json private.key  -> tw_postal_codes.json.sig
"""
import argparse
import base64
import collections
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from datetime import date

TOP = ("schema_version", "data_date", "license", "sources", "districts")
SOURCE = ("provider", "title", "url", "retrieved", "used_for")
FIELDS = ("code", "county", "district", "name_en")
# 22 個直轄市、縣市。東沙群島、南沙群島在來源裡列在高雄市下
COUNTIES = ("臺北市", "新北市", "桃園市", "臺中市", "臺南市", "高雄市", "基隆市", "新竹市", "嘉義市",
            "新竹縣", "苗栗縣", "彰化縣", "南投縣", "雲林縣", "嘉義縣", "屏東縣", "宜蘭縣", "花蓮縣",
            "臺東縣", "澎湖縣", "金門縣", "連江縣")
# 來源裡沒有縣市的名稱，改列到哪個縣市之下
NO_COUNTY = {"釣魚臺": "宜蘭縣"}
MIN_ROWS, MAX_ROWS = 300, 450
MAX_BYTES = 2 * 1024 * 1024
LICENSE = "政府資料開放授權條款－第1版 https://data.gov.tw/license"
DATASET = "https://data.gov.tw/dataset/5949"
SOURCE_XML = "https://www.post.gov.tw/post/download/County_h_10906.xml"
EN = re.compile(r"[A-Z][A-Za-z ,.’'-]{1,79}")


class Invalid(Exception):
    pass


def need(ok, message):
    if not ok:
        raise Invalid(message)


def dumps(data):
    head = json.dumps({k: data[k] for k in TOP[:4]}, ensure_ascii=False, indent=2)
    rows = ",\n".join("    " + json.dumps({f: r[f] for f in FIELDS}, ensure_ascii=False) for r in data["districts"])
    return head[:-2] + ',\n  "districts": [\n' + rows + "\n  ]\n}\n"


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
    rows = data["districts"]
    need(isinstance(rows, list) and MIN_ROWS <= len(rows) <= MAX_ROWS, f"行政區筆數應在 {MIN_ROWS}～{MAX_ROWS} 之間")
    last, names = "", set()
    for i, r in enumerate(rows, 1):
        need(isinstance(r, dict), f"第 {i} 筆不是物件")
        extra = set(r) - set(FIELDS)
        need(not extra, f"第 {i} 筆有多餘的欄位：{'、'.join(sorted(extra))}")
        need(tuple(r) == FIELDS, f"第 {i} 筆的欄位必須依序是 {', '.join(FIELDS)}")
        code = r["code"]
        need(isinstance(code, str) and re.fullmatch(r"[1-9][0-9]{2}", code), f"第 {i} 筆的郵遞區號不是 3 位數字")
        need(code >= last, f"郵遞區號沒有由小到大排列：{code}")
        last = code
        need(r["county"] in COUNTIES, f"{code} 的縣市不在清單：{r['county']}")
        d = r["district"]
        need(isinstance(d, str) and 1 <= len(d) <= 10 and re.fullmatch(r"[\u4e00-\u9fff]+", d), f"{code} 的行政區名稱格式不符")
        need((r["county"], d) not in names, f"行政區重複：{r['county']}{d}")
        names.add((r["county"], d))
        need(isinstance(r["name_en"], str) and EN.fullmatch(r["name_en"]), f"{code} 的英文名稱格式不符")
    need(not (set(COUNTIES[:22]) - {r["county"] for r in rows}), "有縣市沒有任何行政區")
    if text is not None:
        need(text == dumps(data), "排版不符（每筆一行、UTF-8、結尾換行），請用 build 產生")
    if previous is not None:
        need(data["data_date"] >= previous["data_date"], "資料日期比上一版舊")
        gone = {(r["county"], r["district"]) for r in previous["districts"]} - names
        need(not gone, f"行政區消失，請先確認官方公告：{'、'.join(c + d for c, d in sorted(gone))}")


def diff(old, new):
    a, b = ({(r["county"], r["district"]): r for r in d["districts"]} for d in (old, new))
    out = []
    for k in sorted(set(a) | set(b), key=lambda k: ((b.get(k) or a.get(k))["code"], k)):
        if k not in a:
            out.append(("新增", b[k]["code"], "".join(k), ""))
        elif k not in b:
            out.append(("消失", a[k]["code"], "".join(k), ""))
        elif a[k] != b[k]:
            out.append(("變更", b[k]["code"], "".join(k), "；".join(f"{f}：{a[k][f]} → {b[k][f]}" for f in FIELDS if a[k][f] != b[k][f])))
    return out


# ---- 由中華郵政的 XML 整理 ----
def split_name(name):
    name = re.sub(r"\s+", "", unicodedata.normalize("NFKC", name)).replace("台", "臺")
    if name in NO_COUNTY:
        return NO_COUNTY[name], name
    for c in sorted(COUNTIES, key=len, reverse=True):
        if name.startswith(c) and len(name) > len(c):
            return c, name[len(c):]
    raise Invalid(f"看不出縣市：{name}")


def read_xml(path):
    """每筆記錄的子元素：欄位1 郵遞區號、欄位2 縣市加行政區、欄位3 英文名。"""
    with open(path, "rb") as f:
        raw = f.read(MAX_BYTES + 1)
    need(len(raw) <= MAX_BYTES, "XML 檔案太大")
    need(b"<!DOCTYPE" not in raw and b"<!ENTITY" not in raw, "XML 不應含 DOCTYPE 或 ENTITY")
    root = ET.fromstring(raw)
    out = []
    for rec in root.iter():
        kids = {c.tag: (c.text or "").strip() for c in rec}
        if {"欄位1", "欄位2", "欄位3"} <= set(kids):
            out.append((kids["欄位1"], kids["欄位2"], re.sub(r"\s+", " ", unicodedata.normalize("NFKC", kids["欄位3"])).replace("\'", "’")))
    need(out, "XML 裡找不到任何郵遞區號，格式可能改變了")
    return out


def build(path, day, retrieved, previous):
    rows, notes = {}, []
    for code, name, en in read_xml(path):
        need(re.fullmatch(r"\d{3}", code), f"郵遞區號格式不符：{code} {name}")
        county, district = split_name(name)
        if (county, district) in rows:
            notes.append(f"同一個行政區出現兩次，保留第一筆：{code} {name}")
            continue
        if name != county + district:
            notes.append(f"名稱已整理：{name} → {county}{district}")
        rows[(county, district)] = {"code": code, "county": county, "district": district, "name_en": en}
    for r in previous["districts"] if previous else []:
        if (r["county"], r["district"]) not in rows:
            notes.append(f"來源已沒有這個行政區，請人工確認：{r['code']} {r['county']}{r['district']}")
    sources = [dict(zip(SOURCE, ("中華郵政股份有限公司", "縣市鄉鎮中英對照檔（County_h_10906.xml）", SOURCE_XML, retrieved, "郵遞區號、縣市、行政區、英文名"))),
               dict(zip(SOURCE, ("國家發展委員會 政府資料開放平臺", "縣市鄉鎮中英對照檔 資料集頁", DATASET, retrieved, "資料集說明與授權")))]
    ordered = sorted(rows.values(), key=lambda r: r["code"])  # 穩定排序：同一個郵遞區號保留來源的順序
    return dict(zip(TOP, (1, day, LICENSE, sources, ordered))), notes


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("file"); c.add_argument("--previous")
    c = sub.add_parser("diff"); c.add_argument("old"); c.add_argument("new")
    c = sub.add_parser("sign"); c.add_argument("file"); c.add_argument("key")
    c = sub.add_parser("build")
    for a in ("--xml", "--date", "--retrieved", "--out"):
        c.add_argument(a, required=True)
    c.add_argument("--previous")
    a = p.parse_args(argv)
    try:
        previous = load(a.previous)[0] if getattr(a, "previous", None) else None
        if a.cmd == "build":
            need(is_date(a.date) and is_date(a.retrieved), "--date、--retrieved 必須是 YYYY-MM-DD")
            data, notes = build(a.xml, a.date, a.retrieved, previous)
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
        print(f"OK: {len(data['districts'])} districts, {data['data_date']}")
    except (Invalid, ValueError, KeyError, TypeError, ET.ParseError) as e:
        print("錯誤：", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
