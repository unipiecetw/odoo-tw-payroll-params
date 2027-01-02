"""python3 -m unittest discover -s tools"""
import copy
import os
import tempfile
import unittest

import tw_postal_codes as T

HERE = os.path.dirname(os.path.abspath(__file__))


def sample(n=320):
    src = dict(zip(T.SOURCE, ("機關", "資料", "https://data.gov.tw/", "2027-01-02", "郵遞區號")))
    rows = [dict(zip(T.FIELDS, (str(100 + i), T.COUNTIES[i % 22], "測試" + "一二三四五六七八九十"[i // 22 % 10] + "甲乙丙丁戊"[i // 220] + "區", 121.5, 25.0))) for i in range(n)]
    return dict(zip(T.TOP, (1, "2027-01-02", T.LICENSE, [src], rows)))


class TestCheck(unittest.TestCase):
    def bad(self, change, message=""):
        d = copy.deepcopy(sample())
        change(d)
        with self.assertRaisesRegex(T.Invalid, message):
            T.check(d)

    def row(self, **kw):
        return lambda d: d["districts"][0].update(kw)

    def test_good(self):
        d = sample()
        T.check(d, T.dumps(d), sample())

    def test_values(self):
        for kw in ({"code": "10"}, {"code": "0100"}, {"code": 100}, {"code": "099"}, {"county": "台北市"}, {"county": "火星市"},
                   {"district": ""}, {"district": "中正區 "}, {"district": "<b>"}, {"lng": 130}, {"lat": True}, {"lat": "25"}):
            self.bad(self.row(**kw))
        self.bad(self.row(備註="x"), "多餘的欄位")
        self.bad(lambda d: d["districts"].reverse(), "排列")
        self.bad(lambda d: d["districts"][1].update(county=d["districts"][0]["county"], district=d["districts"][0]["district"]), "行政區重複")
        self.bad(lambda d: d.update(districts=d["districts"][:100]), "筆數")

    def test_previous(self):
        with self.assertRaisesRegex(T.Invalid, "消失"):
            T.check(sample(310), None, sample(320))

    def test_split(self):
        self.assertEqual(T.split_name("臺北市中正區"), ("臺北市", "中正區"))
        self.assertEqual(T.split_name("台東縣台東市"), ("臺東縣", "臺東市"))
        self.assertEqual(T.split_name("南海諸島東沙"), ("南海諸島", "東沙"))
        with self.assertRaises(T.Invalid):
            T.split_name("火星市一區")

    def test_build(self):
        s = sample()
        tag = "_x0031_050429_行政區經緯度_x0028_toPost_x0029_"
        recs = "".join(
            f"<{tag}><行政區名>{r['county']}{r['district']}</行政區名><_x0033_碼郵遞區號>{r['code']}</_x0033_碼郵遞區號>"
            f"<中心點經度>121.5</中心點經度><中心點緯度>25.0</中心點緯度><TGOS_URL>https://example.invalid/</TGOS_URL></{tag}>"
            for r in s["districts"])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "zip.xml")
            with open(path, "w", encoding="utf-8") as f:
                f.write(f'<?xml version="1.0" encoding="utf-8"?><NewDataSet>{recs}</NewDataSet>')
            data, notes = T.build(path, "2027-01-05", s)
            T.check(data, T.dumps(data), s)
            self.assertEqual(data["districts"], s["districts"])
            with open(path, "w", encoding="utf-8") as f:
                f.write('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x/>')
            with self.assertRaises(T.Invalid):
                T.build(path, "2027-01-05", None)

    def test_repo_file(self):
        path = os.path.join(HERE, "..", "tw_postal_codes.json")
        if os.path.exists(path):
            data, text = T.load(path)
            T.check(data, text)


if __name__ == "__main__":
    unittest.main()
