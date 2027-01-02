import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import watch as w

ROW = "<tr align=right><td align=center>{}</td><td>x</td><td nowrap> {}</td>" + "<td>1</td>" * 8 + "</tr>"
OK = {"a": "ok", "b": "none"}


def new():
    return {"month": "202612", "last_ok": None, "first": {}, "value": {}, "changed": [], "news": [], "runs": []}


class T(unittest.TestCase):
    def test_table(self):
        t = ROW.format("1101", "1,234") + ROW.format("合計", "9") + ROW.format("2330", "-5")
        self.assertEqual(w.parse_table(t), {"1101": 1234, "2330": -5})

    def test_news(self):
        t = ("<tr class='even'><td>2330</td><td>台積電</td><td>116/01/08</td><td>13:30:05</td><td>公告12月營收</td></tr>"
             "<tr class='odd'><td>1101</td><td>台泥</td><td>116/01/08</td><td>13:31:05</td><td>董事會決議</td></tr>")
        self.assertEqual(w.parse_news(t), [["2330", "116/01/08 13:30:05", "公告12月營收"]])

    def test_merge(self):
        s = new()
        w.merge(s, "2027-01-08 13:00", OK, {"a": {"1101": 1}}, {}, [])
        w.merge(s, "2027-01-08 13:30", {"a": "HTTP 502", "b": "ok"}, {"a": {}, "b": {"6488": 3}}, {}, [])   # a 失敗，b 照算
        w.merge(s, "2027-01-08 14:00", OK, {"a": {"1101": 2, "2330": 9}}, {}, [["2330", "116/01/08 13:30:05", "營收"]])
        self.assertEqual(s["first"]["1101"], [None, "2027-01-08 13:00", 1])
        self.assertEqual(s["first"]["6488"], ["2027-01-08 13:00", "2027-01-08 13:30", 3])
        self.assertEqual(s["first"]["2330"], ["2027-01-08 13:00", "2027-01-08 14:00", 9])
        self.assertEqual(s["changed"], [["1101", "2027-01-08 14:00", 1, 2]])
        r = w.report(s)
        self.assertIn("中位數 30 分鐘", r)
        self.assertIn("讀取失敗 1 次", r)
        self.assertIn("| 2027-01-08 | 14:00～14:59 | 1 |", r)


if __name__ == "__main__":
    unittest.main()
