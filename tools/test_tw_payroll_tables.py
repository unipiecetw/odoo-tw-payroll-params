"""python3 -m unittest discover -s tools"""
import copy
import json
import os
import unittest
from decimal import ROUND_HALF_UP, Decimal

import tw_payroll_tables as T

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RATES = T.load(os.path.join(ROOT, "tw_payroll_rates.json"))
BRACKETS = T.load(os.path.join(ROOT, "tw_payroll_brackets.json"))
with open(os.path.join(ROOT, "tw_payroll_params.json"), encoding="utf-8") as f:
    NHI_RATE = Decimal(str(next(e["value"] for e in json.load(f)["parameters"] if e["code"] == "nhi_general_rate"))) / 100


def rate(code, day):
    found = [e for e in RATES["parameters"] if e["code"] == code and e["effective_date"] <= day]
    return Decimal(str(max(found, key=lambda e: e["effective_date"])["value"]))


def money(x):
    return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))


class TestFiles(unittest.TestCase):
    def test_current_files(self):
        self.assertEqual(T.check(RATES), ("rates", len(RATES["parameters"])))
        self.assertEqual(T.check(BRACKETS, BRACKETS), ("brackets", len(BRACKETS["tables"])))

    def test_lookup(self):
        day = "2027-01-31"
        self.assertEqual(T.lookup(BRACKETS, "li_grade", day, 0), ("li_grade", 1, 30900))
        self.assertEqual(T.lookup(BRACKETS, "li_grade", day, 30901), ("li_grade", 2, 31800))
        self.assertEqual(T.lookup(BRACKETS, "li_grade", day, 999999), ("li_grade", 10, 45800))
        self.assertEqual(T.lookup(BRACKETS, "ei_grade", day, 999999), ("ei_grade", 12, 50600))
        self.assertEqual(T.lookup(BRACKETS, "oai_grade", day, 999999), ("oai_grade", 20, 72800))
        self.assertEqual(T.lookup(BRACKETS, "lp_grade", day, 1), ("lp_grade", 1, 1500))
        self.assertEqual(T.lookup(BRACKETS, "lp_grade", day, 999999), ("lp_grade", 62, 150000))
        self.assertEqual(T.lookup(BRACKETS, "nhi_grade", day, 999999), ("nhi_grade", 57, 313000))
        # 特殊級距超過上限時接續下一張表
        self.assertEqual(T.lookup(BRACKETS, "li_grade_parttime", day, 12541), ("li_grade_trainee", 1, 13500))
        self.assertEqual(T.lookup(BRACKETS, "li_grade_parttime", day, 29501), ("li_grade", 1, 30900))
        self.assertEqual(T.lookup(BRACKETS, "ei_grade_sheltered", day, 11101), ("ei_grade_parttime", 2, 12540))
        with self.assertRaises(T.Invalid):
            T.lookup(BRACKETS, "li_grade", "2026-12-31", 30000)

    def test_official_premiums(self):
        """與勞保局、健保署 116 年 1 月 1 日起負擔金額表上的金額相同（30 日）。"""
        day = "2027-01-01"
        li, ei = rate("li_rate", day), rate("ei_rate", day)
        emp, er = rate("li_employee_share", day) / 100, rate("li_employer_share", day) / 100
        for insured, (e1, r1), (e2, r2) in ((30900, (804, 2812), (742, 2596)), (45800, (1191, 4168), (1099, 3847))):
            # 適用就保：勞保 (費率 − 1%) 與就保 1% 分開計算、各自四捨五入再相加
            part_li, part_ei = Decimal(insured) * (li - 1) / 100, Decimal(insured) * ei / 100
            self.assertEqual((money(part_li * emp) + money(part_ei * emp), money(part_li * er) + money(part_ei * er)), (e1, r1))
            # 不適用就保：勞保費率同樣調降 1%
            only_li = Decimal(insured) * (li - 1) / 100
            self.assertEqual((money(only_li * emp), money(only_li * er)), (e2, r2))
        nhi = NHI_RATE
        share = rate("nhi_employer_share", day) / 100
        dep = 1 + rate("nhi_avg_dependents", day)
        for insured, own, employer in ((30900, 479, 1495), (313000, 4855, 15146)):
            self.assertEqual(money(Decimal(insured) * nhi * Decimal("0.3")), own)
            self.assertEqual(money(Decimal(insured) * nhi * share * dep), employer)


class TestRules(unittest.TestCase):
    def bad(self, data, change, message="", previous=None):
        d = copy.deepcopy(data)
        change(d)
        with self.assertRaisesRegex(T.Invalid, message):
            T.check(d, previous)

    def test_rates(self):
        p = lambda **kw: (lambda d: d["parameters"][0].update(kw))
        self.bad(RATES, p(code="x"), "不認得")
        self.bad(RATES, p(value=99), "超出範圍")
        self.bad(RATES, p(value=True), "超出範圍")
        self.bad(RATES, p(effective_date="2027-1-1"), "格式")
        self.bad(RATES, p(note=""), "note")
        self.bad(RATES, p(note="<script>"), "字元")
        self.bad(RATES, lambda d: d["parameters"][0]["source"].update(url="https://example.com/"), "政府網址")
        self.bad(RATES, lambda d: d["parameters"].append(dict(d["parameters"][0])), "重複")
        self.bad(RATES, lambda d: d["parameters"][0].pop("source"), "欄位")
        self.bad(RATES, lambda d: d.update(schema_version=2), "schema_version")

    def test_brackets(self):
        row = lambda i, **kw: (lambda d: d["tables"][0]["brackets"][i].update(kw))
        self.bad(BRACKETS, row(1, min=30902), "下限")
        self.bad(BRACKETS, row(1, insured=31000), "等於上限")
        self.bad(BRACKETS, row(0, max=None), "最後一級")
        self.bad(BRACKETS, row(-1, max=50000, insured=50000), "最後一級")
        self.bad(BRACKETS, row(2, level=9), "level")
        self.bad(BRACKETS, lambda d: d["tables"][0]["brackets"].reverse())
        self.bad(BRACKETS, lambda d: d["tables"][0].update(code="x"), "不認得")
        self.bad(BRACKETS, lambda d: d["tables"][1].update(effective_date="2028-01-01"), "同一生效日")
        self.bad(BRACKETS, lambda d: d["tables"].append(copy.deepcopy(d["tables"][0])), "重複")

    def test_previous(self):
        self.bad(BRACKETS, lambda d: d["tables"][0]["brackets"][0].update(insured=30900, max=30900, min=0) or d["tables"][0].update(note="改過"),
                 "不可以修改", BRACKETS)
        self.bad(RATES, lambda d: d["parameters"].pop(0), "不可以刪除", RATES)
        self.bad(RATES, lambda d: d.update(data_date="2026-01-01"), "比上一版舊", RATES)
        newer = copy.deepcopy(RATES)
        newer["parameters"].append(dict(newer["parameters"][0], effective_date="2028-01-01"))
        T.check(newer, RATES)
        self.assertEqual(T.diff(RATES, newer), [("新增", "li_rate", "2028-01-01")])


if __name__ == "__main__":
    unittest.main()
