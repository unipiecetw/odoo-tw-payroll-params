"""python3 -m unittest discover -s tools"""
import os
import tempfile
import unittest
import zipfile

import tw_taxreg as T

HEAD = "營業地址,統一編號,總機構統一編號,營業人名稱,資本額,設立日期,組織別名稱,使用統一發票,行業代號,名稱,行業代號1,名稱1,行業代號2,名稱2,行業代號3,名稱3"
# 測試資料，非真實營業人
ROWS = [
    "臺北市測試區測試路1號,04595257,,測試甲有限公司,1000000,1050301,有限公司,Y,474111,電腦零售,620100,電腦程式設計,,,,",
    "新北市測試區測試路2號,22099131,04595257,測試甲有限公司測試分公司,,20160301,有限公司,N,474111,電腦零售,,,,,,",
    "臺中市測試區測試路3號,4595257,,重複的統編,,,,Y,,,,,,,,",
    "臺中市測試區測試路4號,ABC,,格式錯誤,,,,,,,,,,,,",
]


class TestVat(unittest.TestCase):
    def test_checksum(self):
        for v in ("04595257", "22099131", "10458575"):
            self.assertTrue(T.vat_ok(v), v)
        for v in ("04595258", "1234567", "123456789", "0459525A", 4595257, None):
            self.assertFalse(T.vat_ok(v), v)

    def test_dates(self):
        self.assertEqual(T.roc_date("1050301"), "2016-03-01")
        self.assertEqual(T.roc_date("0991231"), "2010-12-31")
        self.assertEqual(T.roc_date("20160301"), "2016-03-01")
        for s in ("", "1051301", "105/03/01", None):
            self.assertIsNone(T.roc_date(s))


class TestConvert(unittest.TestCase):
    def run_convert(self, as_zip, title_line=False):
        with tempfile.TemporaryDirectory() as tmp:
            csv_text = ("全國營業(稅籍)登記資料集\n" if title_line else "") + HEAD + "\n" + "\n".join(ROWS) + "\n"
            src = os.path.join(tmp, "BGMOPEN1.csv")
            with open(src, "w", encoding="utf-8-sig") as f:
                f.write(csv_text)
            if as_zip:
                z = os.path.join(tmp, "BGMOPEN1.zip")
                with zipfile.ZipFile(z, "w") as zf:
                    zf.write(src, "BGMOPEN1.csv")
                src = z
            out = os.path.join(tmp, "taxreg.sqlite")
            stats = T.convert(src, out, "2027-01-05")
            with self.assertRaises(T.Invalid):
                T.convert(src, out, "2027-01-05")
            return stats, T.lookup(out, "04595257"), T.lookup(out, "22099131"), T.lookup(out, "11111111")

    def test_csv_and_zip(self):
        for as_zip in (False, True):
            stats, a, b, none = self.run_convert(as_zip, title_line=as_zip)
            self.assertEqual(stats["rows"], 2)
            self.assertEqual(stats["duplicate"], 1)
            self.assertEqual(stats["bad_vat"], 1)
            self.assertEqual(a["name"], "測試甲有限公司")
            self.assertEqual(a["founded"], "2016-03-01")
            self.assertEqual(a["capital"], 1000000)
            self.assertEqual(a["uses_invoice"], 1)
            self.assertEqual(a["industry_code"], "474111")
            self.assertEqual(a["other_industries"], '[["620100", "電腦程式設計"]]')
            self.assertEqual(b["hq_vat"], "04595257")
            self.assertEqual(b["uses_invoice"], 0)
            self.assertIsNone(b["capital"])
            self.assertIsNone(none)


if __name__ == "__main__":
    unittest.main()
