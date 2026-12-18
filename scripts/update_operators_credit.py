#!/usr/bin/env python3
"""
Daily/Weekly Data Center Operator Equity, SEC EDGAR, FRED & Credit News Updater.
Free stack:
  - Equity quotes: Yahoo Finance chart API (or Tiingo if TIINGO_API_KEY is set)
  - SEC filings & balance sheet debt/cash: data.sec.gov (User-Agent: OxygenRE-Alpha picard@oxygenre.com)
  - Macro credit spreads: FRED CSV (DGS10, BAMLC0A0CM, BAMLH0A0HYM2)
  - Operator credit/financing news: Google News RSS
Outputs: data/operators_credit.json
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

USER_AGENT_SEC = "OxygenRE-Alpha picard@oxygenre.com"
USER_AGENT_WEB = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "data" / "operators_credit.json"

# Canonical financial entity registry mapped to HUBS brands & developers
OPERATORS = [
    {
        "id": "google",
        "name": "Google (Alphabet)",
        "aliases": ["Google", "Google LLC", "Google / Tallgrass Energy / Related Digital", "Google / Related Digital"],
        "entity_type": "hyperscaler",
        "ticker": "GOOGL",
        "cik": "0001652044",
        "is_public": True,
        "sp_rating": "AA+",
        "moodys_rating": "Aa2",
        "credit_band": "strong",
        "bond_trading_summary": "IG Benchmark · 10Y notes ~+52 bps over UST",
        "capital_backers": "Self-funded balance sheet; co-dev partners Intersect (acq. by Alphabet), Crusoe, AES",
        "funding_status": "healthy",
        "risk_note": "Fortress IG balance sheet; partner-led behind-the-meter power & build-to-suit campuses."
    },
    {
        "id": "aws",
        "name": "Amazon AWS",
        "aliases": ["Amazon AWS", "Amazon Web Services", "Amazon Web Services / NorthPoint", "Homer City Redevelopment / AWS", "Amazon AWS / Panattoni"],
        "entity_type": "hyperscaler",
        "ticker": "AMZN",
        "cik": "0001018724",
        "is_public": True,
        "sp_rating": "AA",
        "moodys_rating": "A1",
        "credit_band": "strong",
        "bond_trading_summary": "IG Benchmark · 10Y notes ~+58 bps over UST",
        "capital_backers": "Self-funded balance sheet; nuclear/gas JV partners (Talen, Homer City, Rowan)",
        "funding_status": "healthy",
        "risk_note": "Highest total US pipeline MW; execution pace gated mainly by utility/ERCOT/PJM interconnect."
    },
    {
        "id": "microsoft",
        "name": "Microsoft",
        "aliases": ["Microsoft"],
        "entity_type": "hyperscaler",
        "ticker": "MSFT",
        "cik": "0000789019",
        "is_public": True,
        "sp_rating": "AAA",
        "moodys_rating": "Aaa",
        "credit_band": "strong",
        "bond_trading_summary": "AAA Benchmark · 10Y notes ~+38 bps over UST",
        "capital_backers": "Self-funded + $30B+ BlackRock/MGX AI Infrastructure Partnership",
        "funding_status": "healthy",
        "risk_note": "Only AAA-rated hyperscaler; selective lease pauses/reallocations tied to OpenAI capacity."
    },
    {
        "id": "meta",
        "name": "Meta Platforms",
        "aliases": ["Meta", "Meta Platforms"],
        "entity_type": "hyperscaler",
        "ticker": "META",
        "cik": "0001326801",
        "is_public": True,
        "sp_rating": "AA-",
        "moodys_rating": "Aa3",
        "credit_band": "strong",
        "bond_trading_summary": "IG Benchmark · 10Y notes ~+64 bps over UST",
        "capital_backers": "Self-funded + Blue Owl Capital / PIMCO JV structures (e.g. Hyperion LA)",
        "funding_status": "healthy",
        "risk_note": "Using off-balance-sheet JVs with private credit (Blue Owl) for multi-GW AI campuses."
    },
    {
        "id": "oracle",
        "name": "Oracle",
        "aliases": ["Oracle", "OpenAI / Oracle / Related Digital", "OpenAI / Oracle / STACK"],
        "entity_type": "hyperscaler",
        "ticker": "ORCL",
        "cik": "0001341439",
        "is_public": True,
        "sp_rating": "BBB",
        "moodys_rating": "Baa2",
        "credit_band": "stable",
        "bond_trading_summary": "Low-IG · 10Y notes ~+125 bps over UST (elevated capex leverage)",
        "capital_backers": "Public IG debt + Stargate JV partners (OpenAI, SoftBank, Crusoe, Vantage, Related)",
        "funding_status": "healthy",
        "risk_note": "Lowest IG rating among hyperscalers; heavy capex & Stargate lease commitments under rating watch."
    },
    {
        "id": "coreweave",
        "name": "CoreWeave",
        "aliases": ["CoreWeave", "Related Digital / CoreWeave"],
        "entity_type": "neocloud",
        "ticker": "CRWV",
        "cik": "0001769628",
        "is_public": True,
        "sp_rating": "B+",
        "moodys_rating": "B1",
        "credit_band": "watch",
        "bond_trading_summary": "High-Yield Neocloud · Senior notes ~9.25%–10.5% YTM (+520–640 bps)",
        "capital_backers": "Blackstone, Magnetar Capital, Coatue, Fidelity; $4.3B+ GPU-backed credit facilities",
        "funding_status": "watch",
        "risk_note": "High leverage & GPU-collateralized debt; bond spreads sensitive to OpenAI/Microsoft backlog."
    },
    {
        "id": "lambda",
        "name": "Lambda",
        "aliases": ["Lambda", "Lambda Labs"],
        "entity_type": "neocloud",
        "ticker": None,
        "cik": None,
        "is_public": False,
        "sp_rating": "Private (NR)",
        "moodys_rating": "NR",
        "credit_band": "at_risk",
        "bond_trading_summary": "Private Neocloud · Project-finance & GPU-lease dependent",
        "capital_backers": "US Innovative Technology (USIT), Macquarie; Blackstone & Coatue pulled site funding",
        "funding_status": "stalled_funding",
        "risk_note": "Sponsor pullback risk: Blackstone & Coatue walked away from proposed site financing."
    },
    {
        "id": "nscale",
        "name": "Nscale",
        "aliases": ["Nscale", "Nscale / Fidelis New Energy"],
        "entity_type": "neocloud",
        "ticker": None,
        "cik": None,
        "is_public": False,
        "sp_rating": "Private (NR)",
        "moodys_rating": "NR",
        "credit_band": "watch",
        "bond_trading_summary": "Private Neocloud · Venture & project-debt funded",
        "capital_backers": "Point72, Blue Owl, Fidelis New Energy",
        "funding_status": "watch",
        "risk_note": "Recent data-center pause headlines rattled neocloud peers; watch project-level drawdowns."
    },
    {
        "id": "crusoe",
        "name": "Crusoe",
        "aliases": ["Crusoe", "Crusoe / Stargate", "Crusoe Inc."],
        "entity_type": "developer",
        "ticker": None,
        "cik": None,
        "is_public": False,
        "sp_rating": "Private (NR)",
        "moodys_rating": "NR",
        "credit_band": "stable",
        "bond_trading_summary": "Private Dev · Backed by Blue Owl / Primary Digital project JV debt",
        "capital_backers": "Founders Fund, Blue Owl Capital, Primary Digital Infrastructure, Valor",
        "funding_status": "healthy",
        "risk_note": "Lead Stargate Abilene & Google Armstrong builder; credit relies on investment-grade offtakers."
    },
    {
        "id": "digital_realty",
        "name": "Digital Realty",
        "aliases": ["Digital Realty"],
        "entity_type": "colo_reit",
        "ticker": "DLR",
        "cik": "0001297996",
        "is_public": True,
        "sp_rating": "BBB",
        "moodys_rating": "Baa2",
        "credit_band": "stable",
        "bond_trading_summary": "IG REIT · 10Y senior notes ~+115 bps over UST",
        "capital_backers": "Public REIT equity/debt + Blackstone, Brookfield, GI Partners JVs",
        "funding_status": "healthy",
        "risk_note": "Institutional REIT balance sheet; uses private-capital JVs to fund hyperscale shells."
    },
    {
        "id": "equinix",
        "name": "Equinix",
        "aliases": ["Equinix"],
        "entity_type": "colo_reit",
        "ticker": "EQIX",
        "cik": "0001101239",
        "is_public": True,
        "sp_rating": "BBB+",
        "moodys_rating": "Baa2",
        "credit_band": "strong",
        "bond_trading_summary": "IG REIT · 10Y senior notes ~+98 bps over UST",
        "capital_backers": "Public REIT + $15B xScale JV with GIC & CPP Investments",
        "funding_status": "healthy",
        "risk_note": "Strongest colo REIT credit profile; xScale hyperscale builds co-funded by sovereign wealth."
    },
    {
        "id": "qts",
        "name": "QTS (Blackstone)",
        "aliases": ["QTS", "QTS Data Centers"],
        "entity_type": "developer",
        "ticker": "BX",
        "cik": "0001393818",
        "is_public": True,
        "sp_rating": "A+ (Parent BX)",
        "moodys_rating": "A1 (Parent BX)",
        "credit_band": "strong",
        "bond_trading_summary": "Private OpCo / BX-backed · CMBS & project-finance ABS market",
        "capital_backers": "Blackstone Infrastructure & BREIT (100% sponsor)",
        "funding_status": "healthy",
        "risk_note": "Deepest private-equity balance sheet; ticker/filings reflect parent Blackstone (BX)."
    },
    {
        "id": "applied_digital",
        "name": "Applied Digital",
        "aliases": ["Applied Digital"],
        "entity_type": "neocloud",
        "ticker": "APLD",
        "cik": "0001144879",
        "is_public": True,
        "sp_rating": "B- / NR",
        "moodys_rating": "NR",
        "credit_band": "watch",
        "bond_trading_summary": "High-Yield / Project Debt · Convertible & secured notes ~9%–11% cost",
        "capital_backers": "Macquarie Asset Management ($5B facility), NVIDIA",
        "funding_status": "watch",
        "risk_note": "Transitioning from crypto hosting to AI factories; heavy reliance on Macquarie project equity."
    },
    {
        "id": "iren",
        "name": "IREN (Iris Energy)",
        "aliases": ["IREN", "IREN (Iris Energy)"],
        "entity_type": "developer",
        "ticker": "IREN",
        "cik": "0001878848",
        "is_public": True,
        "sp_rating": "NR",
        "moodys_rating": "NR",
        "credit_band": "watch",
        "bond_trading_summary": "Convertible Notes · Equity-linked & equipment-finance funded",
        "capital_backers": "Public equity/convertibles + Sweetwater/Childress power assets",
        "funding_status": "watch",
        "risk_note": "Large West Texas GW interconnect portfolio (Sweetwater/Childress); capex needs hyperscaler JVs."
    },
    {
        "id": "cipher",
        "name": "Cipher Digital",
        "aliases": ["Cipher Digital", "Cipher Digital Inc."],
        "entity_type": "developer",
        "ticker": "CIFR",
        "cik": "0001819989",
        "is_public": True,
        "sp_rating": "NR",
        "moodys_rating": "NR",
        "credit_band": "watch",
        "bond_trading_summary": "Equity/Convertible Funded · Minimal traditional bond debt",
        "capital_backers": "Public equity + SoftBank / Bitfury backing",
        "funding_status": "watch",
        "risk_note": "Pivoting Texas BTC/ERCOT sites (Barber Lake, Black Pearl) toward AI colocation."
    },
    {
        "id": "mara",
        "name": "MARA Holdings",
        "aliases": ["MARA", "MARA Holdings Inc."],
        "entity_type": "developer",
        "ticker": "MARA",
        "cik": "0001507605",
        "is_public": True,
        "sp_rating": "NR",
        "moodys_rating": "NR",
        "credit_band": "watch",
        "bond_trading_summary": "Convertible Senior Notes · 0%–2.125% equity-linked converts",
        "capital_backers": "Public convertible market + BTC treasury",
        "funding_status": "watch",
        "risk_note": "Power-rich Texas footprint (Granbury, Matagorda); credit tied to BTC/AI conversion execution."
    },
    {
        "id": "nebius",
        "name": "Nebius Group",
        "aliases": ["Nebius"],
        "entity_type": "neocloud",
        "ticker": "NBIS",
        "cik": "0001513845",
        "is_public": True,
        "sp_rating": "NR",
        "moodys_rating": "NR",
        "credit_band": "stable",
        "bond_trading_summary": "Net-Cash Equity Funded · NVIDIA & Accel backed",
        "capital_backers": "Public equity, NVIDIA, Accel, Orbis",
        "funding_status": "healthy",
        "risk_note": "Lower debt burden than CoreWeave; scaling US AI factories (NJ, PA, MO)."
    },
    {
        "id": "vantage",
        "name": "Vantage Data Centers",
        "aliases": ["Vantage", "Vantage Data Centers"],
        "entity_type": "developer",
        "ticker": None,
        "cik": None,
        "is_public": False,
        "sp_rating": "ABS / Private",
        "moodys_rating": "NR",
        "credit_band": "stable",
        "bond_trading_summary": "Securitized ABS · Data center ABS tranches ~+165–210 bps",
        "capital_backers": "DigitalBridge, Silver Lake, AustralianSuper ($9.2B+ equity)",
        "funding_status": "healthy",
        "risk_note": "Leading issuer in data-center ABS market; building Stargate Frontier (Shackelford, TX)."
    },
    {
        "id": "tract",
        "name": "Tract",
        "aliases": ["Tract"],
        "entity_type": "developer",
        "ticker": None,
        "cik": None,
        "is_public": False,
        "sp_rating": "Private (NR)",
        "moodys_rating": "NR",
        "credit_band": "stable",
        "bond_trading_summary": "Private Land & Power Dev · Equity-funded land banking",
        "capital_backers": "TPG Rise Climate, Ruttenberg",
        "funding_status": "healthy",
        "risk_note": "Master-planned gigawatt land/power parks sold/leased to hyperscalers."
    }
]


def fetch_text(url: str, headers: dict[str, str] | None = None, timeout: int = 12) -> str:
    req = urllib.request.Request(url, headers=headers or {"User-Agent": USER_AGENT_WEB})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def fetch_fred() -> dict[str, dict]:
    series = {
        "ust_10y": ("DGS10", "10Y US Treasury"),
        "ig_oas": ("BAMLC0A0CM", "US IG Corp OAS"),
        "hy_oas": ("BAMLH0A0HYM2", "US HY Corp OAS"),
    }
    out = {}
    for key, (sid, label) in series.items():
        try:
            csv_txt = fetch_text(
                f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}",
                headers={"User-Agent": USER_AGENT_SEC},
            )
            valid = [ln.split(",") for ln in csv_txt.strip().splitlines()[1:] if "," in ln and ln.split(",")[1] != "."]
            if valid:
                dt, val = valid[-1]
                out[key] = {"series": sid, "label": label, "value": float(val), "as_of": dt}
        except Exception as e:
            out[key] = {"series": sid, "label": label, "value": None, "error": str(e)}
    return out


def fetch_equity_quote(ticker: str) -> dict:
    # Optional Tiingo path if user supplies TIINGO_API_KEY
    tiingo_key = os.environ.get("TIINGO_API_KEY", "").strip()
    if tiingo_key:
        try:
            raw = fetch_text(
                f"https://api.tiingo.com/tiingo/daily/{urllib.parse.quote(ticker)}/prices",
                headers={"Authorization": f"Token {tiingo_key}", "Content-Type": "application/json"},
            )
            rows = json.loads(raw)
            if rows:
                last = rows[-1]
                prev = rows[-2] if len(rows) > 1 else last
                px = float(last["close"])
                ppx = float(prev["close"])
                chg = ((px - ppx) / ppx * 100.0) if ppx else 0.0
                return {
                    "price": round(px, 2),
                    "change_pct": round(chg, 2),
                    "as_of": str(last["date"])[:10],
                    "source": "Tiingo EOD",
                }
        except Exception:
            pass

    # Free Yahoo Finance chart API (daily cadence)
    try:
        raw = fetch_text(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker)}?range=5d&interval=1d",
            headers={"User-Agent": USER_AGENT_WEB},
        )
        data = json.loads(raw)
        res = data["chart"]["result"][0]
        meta = res["meta"]
        closes = [c for c in res["indicators"]["quote"][0].get("close", []) if c is not None]
        px = float(meta.get("regularMarketPrice") or (closes[-1] if closes else 0))
        prev = float(meta.get("chartPreviousClose") or (closes[-2] if len(closes) > 1 else px))
        chg = ((px - prev) / prev * 100.0) if prev else 0.0
        ts = meta.get("regularMarketTime")
        as_of = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d") if ts else datetime.now(timezone.utc).strftime("%Y-%m-%d")
        return {
            "price": round(px, 2) if px else None,
            "change_pct": round(chg, 2) if px else None,
            "as_of": as_of,
            "source": "Yahoo Finance (Daily)",
        }
    except Exception as e:
        return {"price": None, "change_pct": None, "as_of": None, "source": f"Unavailable ({e})"}


def fetch_sec_summary(cik: str) -> dict:
    cik_pad = cik.zfill(10)
    out = {"latest_filing": None, "latest_8k_or_10q": None, "long_term_debt_b": None, "cash_b": None}
    try:
        raw = fetch_text(
            f"https://data.sec.gov/submissions/CIK{cik_pad}.json",
            headers={"User-Agent": USER_AGENT_SEC},
        )
        sub = json.loads(raw)
        rec = sub["filings"]["recent"]
        forms = rec.get("form", [])
        dates = rec.get("filingDate", [])
        accs = rec.get("accessionNumber", [])
        docs = rec.get("primaryDocument", [])
        cik_int = str(int(cik_pad))
        for i, fm in enumerate(forms[:200]):
            if fm in ("10-K", "10-Q", "8-K", "20-F", "6-K"):
                acc_clean = accs[i].replace("-", "")
                url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_clean}/{docs[i]}"
                item = {"form": fm, "date": dates[i], "url": url}
                if out["latest_filing"] is None:
                    out["latest_filing"] = item
                if fm in ("10-K", "10-Q", "20-F") and out["latest_8k_or_10q"] is None:
                    out["latest_8k_or_10q"] = item
                    break
        time.sleep(0.15)

        # Fetch XBRL companyfacts for LongTermDebt & Cash
        cf_raw = fetch_text(
            f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik_pad}.json",
            headers={"User-Agent": USER_AGENT_SEC},
        )
        cf = json.loads(cf_raw)
        us_gaap = cf.get("facts", {}).get("us-gaap", {})
        for tag in ("LongTermDebt", "LongTermDebtNoncurrent", "DebtAndCapitalLeaseObligations", "LongTermDebtAndCapitalLeaseObligations"):
            units = us_gaap.get(tag, {}).get("units", {}).get("USD", [])
            if units:
                latest = sorted(units, key=lambda x: x.get("end", ""))[-1]
                val = float(latest["val"])
                if val > 0:
                    out["long_term_debt_b"] = round(val / 1e9, 2)
                    break
        for tag in ("CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsAndShortTermInvestments"):
            units = us_gaap.get(tag, {}).get("units", {}).get("USD", [])
            if units:
                latest = sorted(units, key=lambda x: x.get("end", ""))[-1]
                out["cash_b"] = round(float(latest["val"]) / 1e9, 2)
                break
        time.sleep(0.15)
    except Exception:
        pass
    return out


def classify_news(title: str) -> tuple[str, str]:
    t = title.lower()
    if any(k in t for k in ("pull", "walk", "pause", "halt", "collapse", "wary", "default", "downgrade", "cut")):
        return "financing_pulled", "critical"
    if any(k in t for k in ("bond", "yield", "spread", "credit rating", "moody", "s&p", "fitch")):
        return "credit_rating", "warning"
    if any(k in t for k in ("debt", "loan", "facility", "financing", "billion", "raise", "credit")):
        return "debt_raise", "neutral"
    return "capex_expansion", "positive"


def fetch_credit_news() -> list[dict]:
    queries = [
        ("coreweave", '"CoreWeave" data center debt OR bond OR credit OR financing'),
        ("lambda", '"Lambda" data center Blackstone OR Coatue OR financing OR debt'),
        ("nscale", '"Nscale" data center pause OR financing OR debt'),
        ("sector", '"AI data center" debt OR bond OR "private credit" OR "credit rating"'),
        ("hyperscale", '"Google" OR "Meta" OR "Oracle" data center financing OR debt OR Intersect OR "Blue Owl"'),
    ]
    seen_titles = set()
    articles = []
    for op_hint, q in queries:
        try:
            url = f"https://news.google.com/rss/search?q={urllib.parse.quote(q)}&hl=en-US&gl=US&ceid=US:en"
            xml_txt = fetch_text(url)
            root = ET.fromstring(xml_txt)
            for it in root.findall(".//item")[:5]:
                raw_title = (it.findtext("title") or "").strip()
                if not raw_title or raw_title in seen_titles:
                    continue
                seen_titles.add(raw_title)
                parts = raw_title.rsplit(" - ", 1)
                headline = parts[0].strip()
                source = parts[1].strip() if len(parts) > 1 else "News"
                pub = (it.findtext("pubDate") or "").strip()
                link = (it.findtext("link") or "").strip()
                cat, sev = classify_news(headline)
                # Detect primary operator mention
                hl_low = headline.lower()
                matched_op = op_hint
                for op in OPERATORS:
                    if op["id"] in hl_low or op["name"].split(" ")[0].lower() in hl_low:
                        matched_op = op["id"]
                        break
                articles.append({
                    "operator_id": matched_op,
                    "headline": headline,
                    "source": source,
                    "url": link,
                    "published_at": pub[:16] if pub else "",
                    "category": cat,
                    "severity": sev,
                })
        except Exception:
            continue
    # Sort critical/warning first, then keep top 18
    sev_rank = {"critical": 0, "warning": 1, "neutral": 2, "positive": 3}
    articles.sort(key=lambda a: sev_rank.get(a["severity"], 9))
    return articles[:18]


def main() -> None:
    print("Fetching FRED macro credit spreads...")
    fred = fetch_fred()

    enriched_ops = []
    for op in OPERATORS:
        print(f"Processing {op['name']}...")
        eq = fetch_equity_quote(op["ticker"]) if op["ticker"] else {
            "price": None, "change_pct": None, "as_of": None, "source": "Private"
        }
        sec = fetch_sec_summary(op["cik"]) if op["cik"] else {
            "latest_filing": None, "latest_8k_or_10q": None, "long_term_debt_b": None, "cash_b": None
        }
        enriched_ops.append({
            **op,
            "equity": eq,
            "sec": sec,
        })

    print("Fetching Google News RSS credit & financing headlines...")
    news = fetch_credit_news()

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "sources": {
            "equity": "Tiingo EOD / Yahoo Finance (Daily)",
            "sec": "SEC EDGAR data.sec.gov (picard@oxygenre.com)",
            "credit_macro": "St. Louis Fed FRED (DGS10, IG OAS, HY OAS)",
            "news": "Google News RSS",
        },
        "macro": fred,
        "operators": enriched_ops,
        "news": news,
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({len(enriched_ops)} operators, {len(news)} news items).")


if __name__ == "__main__":
    main()
