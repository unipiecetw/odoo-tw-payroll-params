"""python3 -m unittest discover -s tools"""
import copy
import unittest

import tw_banks as T


def sample(n=40):
    src = dict(zip(T.SOURCE, ("機關", "資料", "https://data.gov.tw/", "2027-01-01", "代號")))
    banks = [dict(zip(T.FIELDS, (f"{9990000 + i}", f"測試銀行第{i}分行", "台北市測試路1號", "02-12345678", True))) for i in range(n)]
    return dict(zip(T.TOP, (1, "2027-01-01", T.LICENSE, [src], banks)))


class TestCheck(unittest.TestCase):
    def bad(self, change, previous=None, message=""):
        d = copy.deepcopy(sample())
        change(d)
        with self.assertRaisesRegex(T.Invalid, message):
            T.check(d, None, previous)

    def row(self, **kw):
        return lambda d: d["banks"][0].update(kw)

    def test_good(self):
        d = sample()
        T.check(d, T.dumps(d), sample())

    def test_codes(self):
        for c in ("999000", "99900000", "999000A", "９９９００００", 9990000, None, ""):
            self.bad(self.row(code=c), message="7 位數字")
        self.bad(lambda d: d["banks"].insert(0, dict(d["banks"][0])), message="重複")
        self.bad(lambda d: d["banks"].reverse(), message="排列")

    def test_values(self):
        for kw in ({"name": ""}, {"name": " 測試"}, {"name": "x" * 81}, {"name": "<b>"}, {"name": "a\u202eb"}, {"name": "a\nb"}, {"name": None},
                   {"address": 1}, {"address": "x" * 151}, {"phone": "+886 2 1234"}, {"phone": "02-123"}, {"active": 1}, {"active": "true"}):
            self.bad(self.row(**kw))

    def test_extra_fields(self):
        self.bad(self.row(負責人="測試員"), message="多餘的欄位：負責人")
        self.bad(lambda d: d.update(note="x"), message="最外層")
        self.bad(lambda d: d["banks"][0].pop("phone"), message="欄位")

    def test_head(self):
        for k, v in (("schema_version", 2), ("schema_version", True), ("data_date", "2027-1-1"), ("data_date", "2027-02-30"), ("sources", []), ("banks", []), ("license", "")):
            self.bad(lambda d: d.update({k: v}))

    def test_previous(self):
        d = sample(95)
        with self.assertRaisesRegex(T.Invalid, "不可以刪除"):
            T.check(d, None, sample(100))
        with self.assertRaisesRegex(T.Invalid, "超過 5%"):
            T.check(sample(94), None, sample(100))
        d = sample(100)
        for r in d["banks"][:5]:
            r["active"] = False
        T.check(d, None, sample(100))
        d["banks"][5]["active"] = False
        with self.assertRaisesRegex(T.Invalid, "啟用中.*超過 5%"):
            T.check(d, None, sample(100))
        d = sample()
        d["data_date"] = "2026-12-31"
        with self.assertRaisesRegex(T.Invalid, "比上一版舊"):
            T.check(d, None, sample())

    def test_layout_and_duplicate_keys(self):
        d = sample()
        with self.assertRaisesRegex(T.Invalid, "排版"):
            T.check(d, T.dumps(d).replace('", "name"', '","name"'))
        import json
        with self.assertRaisesRegex(T.Invalid, "重複的欄位"):
            json.loads('{"a":1,"a":2}', object_pairs_hook=T.no_duplicate_keys)
        self.assertEqual(T.dumps(d).count("\n"), len(d["banks"]) + T.dumps(dict(d, banks=[])).count("\n") - 1)

    def test_phone(self):
        for raw, want in {"02-23493456": "02-23493456", "(04)22240323": "04-22240323", "07-813-1168": "07-8131168", "02-25626151-9": "02-25626151", "05-5324116 -20": "05-5324116",
                          "089-324-351": "089-324351", "06-2551-236~8": "06-2551236", "(07)-3435700": "07-3435700", "０２－２３４９３４５６": "02-23493456", "02-2349-3456#12": "02-23493456",
                          "+86-28-62807777": "", "951-230-7348": "", "": "", "洽總行": ""}.items():
            self.assertEqual(T.phone(raw), want, raw)

    def test_diff(self):
        a, b = sample(), sample()
        b["banks"][0]["active"] = False
        b["banks"][1]["name"] = "新名稱"
        b["banks"].append(dict(b["banks"][0], code="9999999"))
        self.assertEqual([r[0] for r in T.diff(a, b)], ["停用", "變更", "新增"])


if __name__ == "__main__":
    unittest.main()
