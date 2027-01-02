#!/usr/bin/env python3
"""財政部「全國營業(稅籍)登記資料集」轉檔與查詢工具（只用 Python 標準程式庫）。

資料量太大（百萬筆以上、每天更新），所以不放進本程式庫。
這支工具把官方檔案轉成本機的 SQLite，供 Odoo 模組或人工用統一編號查公司名稱與地址。

  python3 tools/tw_taxreg.py vat 22099131 12345678          # 檢查統一編號的檢查碼
  python3 tools/tw_taxreg.py convert BGMOPEN1.zip --date 2027-01-05 --out taxreg.sqlite
  python3 tools/tw_taxreg.py lookup taxreg.sqlite 22099131
  python3 tools/tw_taxreg.py stats  taxreg.sqlite

官方檔案：https://eip.fia.gov.tw/data/BGMOPEN1.zip（或 .csv），說明頁 https://data.gov.tw/dataset/9400
"""
import argparse
import csv
import io
import json
import os
import re
import sqlite3
import sys
import unicodedata
import zipfile
from datetime import date

LICENSE = "政府資料開放授權條款－第1版 https://data.gov.tw/license"
DATASET = "https://data.gov.tw/dataset/9400"
DOWNLOAD = "https://eip.fia.gov.tw/data/BGMOPEN1.zip"
# 官方欄位名稱 -> 資料表欄位。行業代號與名稱依出現順序配對（主行業＋最多 3 個其他行業）
COLUMNS = {"統一編號": "vat", "總機構統一編號": "hq_vat", "營業人名稱": "name", "營業地址": "address",
           "資本額": "capital", "設立日期": "founded", "組織別名稱": "org_type", "使用統一發票": "uses_invoice"}
REQUIRED = ("統一編號", "營業人名稱", "營業地址")
SCHEMA = """
CREATE TABLE business (
  vat TEXT PRIMARY KEY,          -- 統一編號，8 位數字
  hq_vat TEXT,                   -- 總機構統一編號（分支機構才有）
  name TEXT NOT NULL,            -- 營業人名稱
  address TEXT NOT NULL,         -- 營業地址
  capital INTEGER,               -- 資本額（元）
  founded TEXT,                  -- 設立日期 YYYY-MM-DD；看不懂就留空
  org_type TEXT,                 -- 組織別名稱，例如 有限公司、獨資
  uses_invoice INTEGER,          -- 使用統一發票：1 是、0 否、NULL 不明
  industry_code TEXT,            -- 主行業代號
  industry_name TEXT,
  other_industries TEXT          -- 其他行業，JSON：[["代號","名稱"], ...]
) WITHOUT ROWID;
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
WEIGHTS = (1, 2, 1, 2, 1, 2, 4, 1)


class Invalid(Exception):
    pass


def need(ok, message):
    if not ok:
        raise Invalid(message)


def vat_ok(vat):
    """統一編號檢查碼。財政部自 2023 年起改為「加總可被 5 整除」（原本是 10，舊號碼仍然符合）；
    第 7 碼是 7 時，加總或加總＋1 可被 5 整除即可。"""
    if not (isinstance(vat, str) and re.fullmatch(r"\d{8}", vat)):
        return False
    total = sum(p // 10 + p % 10 for p in (int(d) * w for d, w in zip(vat, WEIGHTS)))
    return total % 5 == 0 or (vat[6] == "7" and (total + 1) % 5 == 0)


def text(s):
    s = unicodedata.normalize("NFKC", s or "").strip()
    return "".join(c for c in s if unicodedata.category(c)[0] != "C")


def roc_date(s):
    """設立日期：民國 7 碼（1050301）或西元 8 碼（20160301），都轉成 YYYY-MM-DD；其他格式回傳 None。"""
    s = (s or "").strip()
    try:
        if re.fullmatch(r"\d{7}", s):
            return date(int(s[:3]) + 1911, int(s[3:5]), int(s[5:])).isoformat()
        if re.fullmatch(r"\d{8}", s):
            return date(int(s[:4]), int(s[4:6]), int(s[6:])).isoformat()
    except ValueError:
        pass
    return None


def open_source(path):
    """接受官方的 .zip（取裡面第一個 .csv）或 .csv。編碼依官方說明是 UTF-8；不是就試 Big5。"""
    if zipfile.is_zipfile(path):
        z = zipfile.ZipFile(path)
        names = [n for n in z.namelist() if n.lower().endswith(".csv")]
        need(names, "壓縮檔裡沒有 CSV")
        raw = z.open(names[0])
    else:
        raw = open(path, "rb")
    head = raw.read(4096)
    try:
        head.decode("utf-8")
        enc = "utf-8-sig"
    except UnicodeDecodeError:
        enc = "cp950"
    stream = io.BufferedReader(_Prepend(head, raw))
    return io.TextIOWrapper(stream, encoding=enc, newline="")


class _Prepend(io.RawIOBase):
    def __init__(self, head, rest):
        self.head, self.rest = head, rest

    def readable(self):
        return True

    def readinto(self, b):
        if self.head:
            n = min(len(b), len(self.head))
            b[:n], self.head = self.head[:n], self.head[n:]
            return n
        data = self.rest.read(len(b))
        b[:len(data)] = data
        return len(data)


def rows_of(f):
    """跳過表頭前的說明列：找到同時有「統一編號」與「營業人名稱」的那一列當表頭。"""
    reader = csv.reader(f)
    for _ in range(5):
        head = [text(c) for c in next(reader, [])]
        if "統一編號" in head and "營業人名稱" in head:
            break
    else:
        raise Invalid("前 5 列找不到表頭，官方檔案格式可能改變了")
    missing = [c for c in REQUIRED if c not in head]
    need(not missing, f"缺少欄位：{'、'.join(missing)}")
    return head, reader


def convert(src, out, day):
    need(not os.path.exists(out), f"{out} 已存在，請換一個檔名，避免蓋掉正在使用的資料")
    stats = {"rows": 0, "bad_vat": 0, "checksum_warn": 0, "duplicate": 0, "bad_date": 0}
    db = sqlite3.connect(out)
    db.executescript(SCHEMA)
    with open_source(src) as f:
        head, reader = rows_of(f)
        idx = {COLUMNS[h]: i for i, h in enumerate(head) if h in COLUMNS}
        ind = [i for i, h in enumerate(head) if h.startswith("行業代號")]
        batch = []
        for r in reader:
            get = lambda k: text(r[idx[k]]) if k in idx and idx[k] < len(r) else ""
            vat = get("vat")
            if vat.isdigit() and len(vat) < 8:
                vat = vat.zfill(8)  # 試算表開過的檔案常把前面的 0 吃掉
            if not re.fullmatch(r"\d{8}", vat) or not get("name"):
                stats["bad_vat"] += 1
                continue
            stats["checksum_warn"] += not vat_ok(vat)  # 只計數，不剔除：官方資料為準
            inds = [(text(r[i]), text(r[i + 1]) if i + 1 < len(r) else "") for i in ind if i < len(r) and text(r[i])]
            founded = roc_date(get("founded"))
            stats["bad_date"] += bool(get("founded")) and founded is None
            cap = get("capital").replace(",", "")
            inv = get("uses_invoice").upper()
            batch.append((vat, get("hq_vat") or None, get("name"), get("address"),
                          int(cap) if cap.isdigit() else None, founded, get("org_type") or None,
                          1 if inv in ("Y", "是", "1") else 0 if inv in ("N", "否", "0") else None,
                          inds[0][0] if inds else None, inds[0][1] if inds else None,
                          json.dumps(inds[1:], ensure_ascii=False) if len(inds) > 1 else None))
            if len(batch) >= 20000:
                stats["duplicate"] += _insert(db, batch)
                batch = []
        stats["duplicate"] += _insert(db, batch)
    stats["rows"] = db.execute("SELECT count(*) FROM business").fetchone()[0]
    need(stats["rows"] > 0, "沒有任何有效資料")
    meta = {"source": DATASET, "download": DOWNLOAD, "license": LICENSE, "data_date": day,
            "provider": "財政部財政資訊中心", "title": "全國營業(稅籍)登記資料集（營業中）", **{k: str(v) for k, v in stats.items()}}
    db.executemany("INSERT INTO meta VALUES (?, ?)", meta.items())
    db.commit()
    db.close()
    return stats


def _insert(db, batch):
    before = db.total_changes
    db.executemany("INSERT OR IGNORE INTO business VALUES (?,?,?,?,?,?,?,?,?,?,?)", batch)
    return len(batch) - (db.total_changes - before)


def lookup(db_path, vat):
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    row = db.execute("SELECT * FROM business WHERE vat = ?", (vat,)).fetchone()
    return dict(row) if row else None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("vat"); c.add_argument("vat", nargs="+")
    c = sub.add_parser("convert"); c.add_argument("source"); c.add_argument("--out", required=True); c.add_argument("--date", required=True)
    c = sub.add_parser("lookup"); c.add_argument("db"); c.add_argument("vat")
    c = sub.add_parser("stats"); c.add_argument("db")
    a = p.parse_args(argv)
    try:
        if a.cmd == "vat":
            bad = [v for v in a.vat if not vat_ok(v)]
            for v in a.vat:
                print(v, "OK" if v not in bad else "檢查碼不符")
            return 1 if bad else 0
        if a.cmd == "convert":
            need(re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.date), "--date 必須是 YYYY-MM-DD")
            print(json.dumps(convert(a.source, a.out, a.date), ensure_ascii=False))
        elif a.cmd == "lookup":
            need(vat_ok(a.vat), "統一編號格式或檢查碼不符")
            row = lookup(a.db, a.vat)
            print(json.dumps(row, ensure_ascii=False, indent=2) if row else "查無資料（可能已停業、歇業，或不在營業中名單）")
            return 0 if row else 2
        else:
            db = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
            print(json.dumps(dict(db.execute("SELECT key, value FROM meta")), ensure_ascii=False, indent=2))
    except (Invalid, ValueError, KeyError, csv.Error, sqlite3.Error, zipfile.BadZipFile) as e:
        print("錯誤：", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
