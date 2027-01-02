"""python3 -m unittest discover -s tools"""
import copy
import os
import unittest

import tw_calendar as C
import tw_tax_calendar as T

HERE = os.path.dirname(os.path.abspath(__file__))


def calendar(days, status="unverified"):
    rows = [dict(zip(C.DAY, r)) for r in days]
    y = dict(zip(C.YEAR, (2027, "2026-05-21", C.days_off(2027, rows), status)))
    return dict(zip(C.TOP, (1, "2027-01-02", C.LICENSE, [dict(zip(C.SOURCE, ("機關", "資料", "https://data.gov.tw/", "2027-01-02", "放假日")))], [y], rows)))


def due(data, code, start):
    return next(r["due"] for r in data["deadlines"] if r["code"] == code and r["start"] == start)


class TestTaxCalendar(unittest.TestCase):
    def test_postpone(self):
        cal = calendar([("2027-09-15", "holiday", "中秋節"), ("2027-09-16", "makeup", "測試補假"), ("2027-04-10", "workday", "補行上班")])
        data = T.build(2027, cal, "2027-01-02", None)
        T.check(data, cal, T.dumps(data))
        self.assertEqual(due(data, "vat_return", "2027-09-01"), "2027-09-17")    # 放假、補假連續順延
        self.assertEqual(due(data, "vat_return", "2027-05-01"), "2027-05-17")    # 星期六順延到星期一
        self.assertEqual(due(data, "withholding_payment", "2027-04-01"), "2027-04-10")  # 補行上班的星期六不順延
        self.assertEqual(due(data, "withholding_statement", "2027-01-01"), "2027-02-01")

    def test_january_extension(self):
        cal = calendar([("2027-01-27", "holiday", "春節"), ("2027-01-28", "holiday", "春節"), ("2027-01-29", "makeup", "春節補假")])
        data = T.build(2027, cal, "2027-01-02", None)
        self.assertEqual(due(data, "withholding_statement", "2027-01-01"), "2027-02-05")
        self.assertEqual(due(data, "withholding_slip", "2027-01-01"), "2027-02-15")

    def test_stale(self):
        cal = calendar([])
        data = T.build(2027, cal, "2027-01-02", None)
        newer = calendar([("2027-03-15", "holiday", "測試")])
        with self.assertRaisesRegex(T.Invalid, "重新 build"):
            T.check(data, newer)
        with self.assertRaisesRegex(T.Invalid, "calendar_status"):
            T.check(data, calendar([], "official"))
        bad = copy.deepcopy(data)
        bad["rules"][0]["windows"][0] = ["01-15", "01-01"]
        with self.assertRaises(T.Invalid):
            T.check(bad, cal)
        bad = copy.deepcopy(data)
        bad["rules"][1]["code"] = bad["rules"][0]["code"]
        with self.assertRaisesRegex(T.Invalid, "重複"):
            T.check(bad, cal)

    def test_repo_file(self):
        path, cal_path = (os.path.join(HERE, "..", n) for n in ("tw_tax_calendar.json", "tw_calendar.json"))
        if os.path.exists(path):
            data, text = C.load(path)
            T.check(data, C.load(cal_path)[0], text)


if __name__ == "__main__":
    unittest.main()
