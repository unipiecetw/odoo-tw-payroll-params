"""python3 -m unittest discover -s tools"""
import copy
import os
import tempfile
import unittest

import tw_calendar as T

HERE = os.path.dirname(os.path.abspath(__file__))


def sample():
    src = dict(zip(T.SOURCE, ("機關", "資料", "https://data.gov.tw/", "2027-01-02", "放假日")))
    days = [dict(zip(T.DAY, r)) for r in (
        ("2027-01-01", "holiday", "開國紀念日"),      # 星期五
        ("2027-02-06", "holiday", "春節"),            # 星期六
        ("2027-02-08", "makeup", "春節補假"),         # 星期一
        ("2027-02-20", "workday", "補行上班"),        # 星期六
    )]
    # 2027 年有 104 個週末日；平日放假 2 天，補行上班 1 天
    return dict(zip(T.TOP, (1, "2027-01-02", T.LICENSE, [src], [dict(zip(T.YEAR, (2027, "2026-05-21", 105, "unverified")))], days)))


class TestCheck(unittest.TestCase):
    def bad(self, change, message=""):
        d = copy.deepcopy(sample())
        change(d)
        with self.assertRaisesRegex(T.Invalid, message):
            T.check(d)

    def day(self, i, **kw):
        return lambda d: d["days"][i].update(kw)

    def test_good(self):
        d = sample()
        T.check(d, T.dumps(d), sample())

    def test_weekends(self):
        self.assertEqual(T.weekends(2027), 104)
        self.assertEqual(T.weekends(2028), 106)  # 閏年、1 月 1 日是星期六

    def test_kinds(self):
        self.bad(self.day(2, date="2027-02-06"), "排列")
        self.bad(self.day(3, date="2027-02-19"), "補行上班必須在週六或週日")
        self.bad(lambda d: d["days"][2].update(date="2027-02-07"), "補假必須在週一到週五")
        self.bad(self.day(0, kind="off"), "kind")

    def test_count(self):
        self.bad(lambda d: d["years"][0].update(days_off=121), "算出的放假日")
        self.bad(lambda d: d["days"].pop(2), "算出的放假日")

    def test_values(self):
        for kw in ({"name": ""}, {"name": " 春節"}, {"name": "x" * 41}, {"name": "<b>"}, {"name": "a\nb"}, {"date": "2027-2-1"}, {"date": "2026-12-31"}):
            self.bad(self.day(1, **kw))
        self.bad(self.day(0, 備註="x"), "多餘的欄位")
        for kw in ({"status": "ok"}, {"year": True}, {"announced": "2026/05/21"}, {"days_off": 400}):
            self.bad(lambda d, kw=kw: d["years"][0].update(kw))
        for k, v in (("schema_version", 2), ("data_date", "x"), ("sources", []), ("years", []), ("license", "")):
            self.bad(lambda d, k=k, v=v: d.update({k: v}))

    def test_previous(self):
        old = sample()
        new = copy.deepcopy(old)
        new["years"] = []
        with self.assertRaises(T.Invalid):
            T.check(new, None, old)
        new = copy.deepcopy(old)
        new["data_date"] = "2027-01-01"
        with self.assertRaisesRegex(T.Invalid, "比上一版舊"):
            T.check(new, None, old)

    def test_build(self):
        import datetime
        lines = ["西元日期,星期,是否放假,備註"]
        d = datetime.date(2027, 1, 1)
        special = {"20270101": ("2", "開國紀念日"), "20270208": ("2", "春節補假"), "20270220": ("0", "補行上班"), "20270206": ("2", "春節")}
        while d.year == 2027:
            k = d.strftime("%Y%m%d")
            off, note = special.get(k, ("2" if d.weekday() >= 5 else "0", ""))
            lines.append(f"{k},{T.WEEKDAY[d.weekday()]},{off},{note}")
            d += datetime.timedelta(days=1)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "cal.csv")
            with open(path, "w", encoding="utf-8-sig") as f:
                f.write("\n".join(lines) + "\n")
            data, notes = T.build(path, 2027, "2026-05-21", "2027-01-05", sample())
        T.check(data, T.dumps(data), sample())
        self.assertEqual(data["years"][0]["status"], "official")
        self.assertEqual(data["years"][0]["days_off"], 105)
        self.assertEqual([r["date"] for r in data["days"]], [r["date"] for r in sample()["days"]])
        self.assertEqual(T.diff(sample(), data)[-1][0], "年度")

    def test_repo_file(self):
        path = os.path.join(HERE, "..", "tw_calendar.json")
        if os.path.exists(path):
            data, text = T.load(path)
            T.check(data, text)


if __name__ == "__main__":
    unittest.main()
