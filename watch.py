#!/usr/bin/env python3
"""觀察公開資訊觀測站「每月營收彙總表」多久更新一次。只記錄時間，不提供資料給任何網站。只用標準函式庫。

每次執行：
  1. 讀 4 頁彙總表（上市／上櫃 × 國內／國外），記下每家公司「第一次出現」的時間，以及之後數字有沒有更正
  2. 讀一次「即時重大訊息」清單，記下主旨含「營收／營業收入」的公告時間，用來比較彙總表慢多久

用法：
  python watch.py            # 正式觀察（START～END 以外的日期自動改成試跑）
  python watch.py --dry      # 試跑：抓得到就印出家數，不存檔
"""
import html
import json
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

TW = timezone(timedelta(hours=8))
START, END, MONTH = date(2027, 1, 1), date(2027, 1, 15), "202612"   # 觀察期間、觀察哪個月的營收
ROOT = Path(__file__).resolve().parent
OUT, REPORT = ROOT / "data" / f"{MONTH}.json", ROOT / "REPORT.md"
TABLE = "https://mopsov.twse.com.tw/nas/t21/{market}/t21sc03_{y}_{m}_{kind}.html"
NEWS = "https://mopsov.twse.com.tw/mops/web/t05sr01_1"
PAGES = [(m, k) for m in ("sii", "otc") for k in (0, 1)]
BLOCK = ("因為安全性考量", "THIS PAGE CAN NOT BE ACCESSED", "Access Denied")
NEWS_ROW = r"<tr class='(?:even|odd)'>"
FMT = "%Y-%m-%d %H:%M"


def get(url, enc):
    """回傳 (狀態, 內容, Last-Modified)。狀態：ok／none（404，還沒產生）／其他＝失敗原因"""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            t, lm = r.read().decode(enc, "replace"), r.headers.get("Last-Modified")
        return ("被阻擋", "", None) if any(b in t for b in BLOCK) else ("ok", t, lm)
    except urllib.error.HTTPError as e:
        return ("none" if e.code == 404 else f"HTTP {e.code}", "", None)
    except Exception as e:
        return (type(e).__name__, "", None)


def plain(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def parse_table(t):
    """{代號: 當月營收（千元）}"""
    rows = {}
    for tr in re.split(r"<tr[^>]*>", t, flags=re.I):
        td = [plain(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)]
        if len(td) >= 10 and re.fullmatch(r"\d{4}", td[0]) and re.fullmatch(r"-?[\d,]+", td[2]):
            rows[td[0]] = int(td[2].replace(",", ""))
    return rows


def parse_news(t):
    """主旨含營收的即時重訊：[[代號, 公告日期時間, 主旨]]，日期照網站原樣（民國年）"""
    out = []
    for m in re.finditer(r"<tr class='(?:even|odd)'>(.*?)</tr>", t, re.S):
        c = [plain(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", m.group(1), re.S)[:5]]
        if len(c) == 5 and re.search("營收|營業收入", c[4]):
            out.append([c[0], f"{c[2]} {c[3]}", c[4]])
    return out


def merge(st, now, status, pages, lm, news):
    """併入這次觀察。每一頁分開判斷：某頁讀取失敗，只影響那一頁的公司，避免把讀取失敗誤認成還沒公布"""
    last = st.setdefault("page_ok", {})                       # 各頁上次成功讀取的時間
    for pg, s in status.items():
        if s not in ("ok", "none"):
            continue
        for c, v in pages.get(pg, {}).items():
            if c not in st["first"]:
                st["first"][c] = [last.get(pg, st["last_ok"]), now, v]   # 出現在「這一頁上次成功」和「這次」之間
                st["value"][c] = v
            elif v != st["value"][c]:
                st["changed"].append([c, now, st["value"][c], v])
                st["value"][c] = v
        last[pg] = now
    ok = all(s in ("ok", "none") for s in status.values())
    if ok:
        st["last_ok"] = now
    known = {(n[0], n[1]) for n in st["news"]}
    st["news"] += [n for n in news if (n[0], n[1]) not in known]
    st["runs"].append([now, sum(map(len, pages.values())), ok, {k: v for k, v in status.items() if v != "ok"}, lm])


def roc(s):
    y, m, d, hh, mm = map(int, re.findall(r"\d+", s)[:5])
    return datetime(y + 1911 if y < 1911 else y, m, d, hh, mm)


def report(st):
    p = lambda s: datetime.strptime(s, FMT)
    runs, first = st["runs"], st["first"]
    seen = [(c, a, b) for c, (a, b, _) in first.items() if a]     # 第一次觀察就在的，不知道實際時間，不算
    L = [f"# {MONTH[:4]} 年 {int(MONTH[4:])} 月營收：彙總表更新時間觀察", "",
         f"最後更新：{runs[-1][0]}（台灣時間）。觀察 {len(runs)} 次，其中至少一頁讀取失敗 {sum(not r[2] for r in runs)} 次。",
         f"目前彙總表 {len(st['value'])} 家；第一次觀察時就已存在 {len(first) - len(seen)} 家（不知道實際出現時間，不列入下表）。",
         f"事後更正 {len(st['changed'])} 次。", "", "## 新出現家數（依時段）", "", "| 日期 | 時段 | 家數 |", "|---|---|---|"]
    cnt = {}
    for _, _, b in seen:
        cnt[(b[:10], b[11:13])] = cnt.get((b[:10], b[11:13]), 0) + 1
    L += [f"| {d} | {h}:00～{h}:59 | {n} |" for (d, h), n in sorted(cnt.items())]
    lag = []
    for c, t, _ in st["news"]:
        if c in first and first[c][0]:
            lag.append((p(first[c][1]) - roc(t)).total_seconds() / 60)
    L += ["", "## 和即時重大訊息比較", ""]
    if lag:
        L += [f"可比較 {len(lag)} 筆：彙總表比重大訊息晚，中位數 {statistics.median(lag):.0f} 分鐘（最少 {min(lag):.0f}、最多 {max(lag):.0f}；負數＝彙總表比較早）。",
              "時間以「觀察到的那一次」計算，所以最多會多算一個觀察間隔。主旨含「營收」的公告不一定是當月營收，少數可能誤配。"]
    else:
        L += ["還沒有可以比較的公司。"]
    return "\n".join(L) + "\n"


def main():
    now = datetime.now(TW)
    dry = "--dry" in sys.argv or not START <= now.date() <= END
    ym = MONTH
    if dry:                                                        # 試跑用已經公布完的月份，確認抓得到
        k = now.year * 12 + now.month - 2
        ym = f"{k // 12}{k % 12 + 1:02d}"
    pages, status, lm = {}, {}, {}
    for market, kind in PAGES:
        for attempt in range(2):                                   # 連線失敗時隔 10 秒再試一次
            s, t, mod = get(TABLE.format(market=market, y=int(ym[:4]) - 1911, m=int(ym[4:]), kind=kind), "cp950")
            if s in ("ok", "none"):
                break
            time.sleep(10)
        page = parse_table(t)
        if s == "ok" and t and not page and "查無" not in t and "無符合" not in t:
            s = "讀不到公司"
        status[f"{market}_{kind}"], lm[f"{market}_{kind}"] = s, mod
        pages[f"{market}_{kind}"] = page
        time.sleep(2)
    count = sum(map(len, pages.values()))
    s, t, _ = get(NEWS, "utf-8")
    news = parse_news(t)
    print(f"{ym}：{count} 家，各頁 {status}，Last-Modified {lm}；"
          f"即時重訊 {s}，共 {len(re.findall(NEWS_ROW, t))} 筆，含營收 {len(news)} 筆")
    if dry:
        print("試跑，不存檔")
        return 0 if count > 1500 and s == "ok" else 1
    st = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {
        "month": MONTH, "last_ok": None, "first": {}, "value": {}, "changed": [], "news": [], "runs": []}
    merge(st, now.strftime(FMT), status, pages, lm, news)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(st, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    REPORT.write_text(report(st), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
