import json
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import yfinance as yf

CAIRO_TZ = ZoneInfo("Africa/Cairo")
FMP_API_KEY = os.environ.get("FMP_API_KEY") or "Skg45noZThn3rPI5cLfjOVbkL7q6hg1m"

BENCHMARKS = [
    ("S&P 500", "^GSPC"),
    ("Nasdaq", "^IXIC"),
    ("DJIA 30", "^DJI"),
    ("Japan 225", "^N225"),
    ("US 10Y Yield", "^TNX"),
    ("VIX", "^VIX"),
    ("Gold", "GC=F"),
    ("USD / EGP", "EGP=X"),
]

def make_session() -> requests.Session:
    s = requests.Session()
    retries = Retry(total=3, backoff_factor=1.5, status_forcelist=[429, 500, 502, 503, 504])
    s.mount("https://", HTTPAdapter(max_retries=retries))
    s.headers.update({"User-Agent": "CairoMarketBrief/1.0"})
    return s

def fetch_from_forexfactory(session: requests.Session, today_cairo: datetime) -> list[dict]:
    url = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
    resp = session.get(url, timeout=15)
    resp.raise_for_status()
    events = resp.json()

    out = []
    for ev in events:
        if ev.get("country") != "USD" or ev.get("impact") not in ("High", "Medium"):
            continue
        raw_date = ev.get("date")
        if not raw_date:
            continue
        dt = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
        cairo_dt = dt.astimezone(CAIRO_TZ)
        if cairo_dt.date() != today_cairo.date():
            continue
        out.append({
            "timeCairo": cairo_dt.strftime("%H:%M"),
            "event": ev.get("title", "US Release"),
            "impact": ev.get("impact", "Medium"),
            "estimate": ev.get("forecast") or "—",
            "previous": ev.get("previous") or "—",
            "actual": ev.get("actual") or None,
        })
    out.sort(key=lambda x: x["timeCairo"])
    return out

def fetch_from_fmp(session: requests.Session, today_cairo: datetime) -> list[dict]:
    start = today_cairo.strftime("%Y-%m-%d")
    end = (today_cairo + timedelta(days=1)).strftime("%Y-%m-%d")
    url = "https://financialmodelingprep.com/stable/economic-calendar"
    resp = session.get(url, params={"from": start, "to": end, "apikey": FMP_API_KEY}, timeout=15)
    resp.raise_for_status()
    events = resp.json()

    out = []
    for ev in events:
        if ev.get("country") != "US" or ev.get("impact") not in ("High", "Medium"):
            continue
        raw_dt = datetime.strptime(ev["date"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ZoneInfo("UTC"))
        cairo_dt = raw_dt.astimezone(CAIRO_TZ)
        if cairo_dt.date() != today_cairo.date():
            continue
        out.append({
            "timeCairo": cairo_dt.strftime("%H:%M"),
            "event": ev.get("event", "US Release"),
            "impact": ev.get("impact", "Medium"),
            "estimate": str(ev.get("estimate") or "—"),
            "previous": str(ev.get("previous") or "—"),
            "actual": str(ev["actual"]) if ev.get("actual") is not None else None,
        })
    return out

def fetch_us_releases(session: requests.Session, today_cairo: datetime) -> tuple[list[dict], str | None]:
    try:
        return fetch_from_forexfactory(session, today_cairo), None
    except Exception as ff_err:
        try:
            return fetch_from_fmp(session, today_cairo), None
        except Exception:
            return [], f"Calendar feed error: {ff_err}"

def fetch_benchmarks() -> list[dict]:
    items = []
    for name, ticker in BENCHMARKS:
        try:
            hist = yf.Ticker(ticker).history(period="5d")
            if len(hist) < 2:
                continue
            last_c = float(hist["Close"].iloc[-1])
            prev_c = float(hist["Close"].iloc[-2])
            pct = ((last_c - prev_c) / prev_c) * 100
            price_str = f"{last_c:,.2f}%" if ticker == "^TNX" else (f"${last_c:,.2f}" if ticker == "GC=F" else f"{last_c:,.2f}")
            items.append({
                "name": name,
                "price": price_str,
                "changePct": f"{pct:+.2f}%",
                "positive": pct >= 0,
            })
        except Exception:
            continue
    return items

def main() -> None:
    now_cairo = datetime.now(CAIRO_TZ)
    session = make_session()
    releases, cal_err = fetch_us_releases(session, now_cairo)
    benchmarks = fetch_benchmarks()

    high_events = [r["event"] for r in releases if r["impact"] == "High"]
    if cal_err:
        summary = f"{cal_err}. Market benchmark closes are updated below."
    elif high_events:
        summary = f"Key US releases today (Cairo time): {', '.join(high_events[:3])}. Delayed benchmark closes are updated below."
    elif releases:
        summary = f"{len(releases)} medium-impact US release(s) scheduled today (Cairo time). Review benchmark moves below."
    else:
        summary = "No high- or medium-impact US macro releases scheduled today. Review overnight benchmark moves below."

    payload = {
        "generatedAtCairo": now_cairo.strftime("%H:%M %Z"),
        "summary": summary,
        "benchmarks": benchmarks,
        "releases": releases,
    }
    os.makedirs("docs", exist_ok=True)
    with open("docs/brief.json", "w") as f:
        json.dump(payload, f, indent=2)

if __name__ == "__main__":
    main()
