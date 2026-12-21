import os
import time
import math
from typing import Dict, List
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import numpy as np
import pandas as pd
import yfinance as yf

app = FastAPI(title="NSE Quant & Market Intelligence Terminal")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Nifty 50 Universe organized by NSE Sector
NIFTY_SECTORS: Dict[str, Dict] = {
    "Nifty Bank & Financials": {
        "index": "^NSEBANK",
        "stocks": [
            ("HDFCBANK.NS", "HDFC Bank"),
            ("ICICIBANK.NS", "ICICI Bank"),
            ("SBIN.NS", "State Bank of India"),
            ("KOTAKBANK.NS", "Kotak Mahindra Bank"),
            ("AXISBANK.NS", "Axis Bank"),
            ("BAJFINANCE.NS", "Bajaj Finance"),
            ("BAJAJFINSV.NS", "Bajaj Finserv"),
            ("INDUSINDBK.NS", "IndusInd Bank"),
            ("SHRIRAMFIN.NS", "Shriram Finance"),
            ("HDFCLIFE.NS", "HDFC Life"),
            ("SBILIFE.NS", "SBI Life"),
        ],
    },
    "Nifty IT": {
        "index": "^CNXIT",
        "stocks": [
            ("TCS.NS", "Tata Consultancy Services"),
            ("INFY.NS", "Infosys"),
            ("HCLTECH.NS", "HCL Technologies"),
            ("WIPRO.NS", "Wipro"),
            ("TECHM.NS", "Tech Mahindra"),
            ("LTIM.NS", "LTIMindtree"),
        ],
    },
    "Nifty Auto": {
        "index": "^CNXAUTO",
        "stocks": [
            ("M&M.NS", "Mahindra & Mahindra"),
            ("MARUTI.NS", "Maruti Suzuki"),
            ("TATAMOTORS.NS", "Tata Motors"),
            ("BAJAJ-AUTO.NS", "Bajaj Auto"),
            ("EICHERMOT.NS", "Eicher Motors"),
            ("HEROMOTOCO.NS", "Hero MotoCorp"),
        ],
    },
    "Nifty Energy & Oil": {
        "index": "^CNXENERGY",
        "stocks": [
            ("RELIANCE.NS", "Reliance Industries"),
            ("ONGC.NS", "ONGC"),
            ("NTPC.NS", "NTPC"),
            ("POWERGRID.NS", "Power Grid Corp"),
            ("COALINDIA.NS", "Coal India"),
            ("BPCL.NS", "BPCL"),
            ("ADANIGREEN.NS", "Adani Green Energy"),
        ],
    },
    "Nifty Pharma & Healthcare": {
        "index": "^CNXPHARMA",
        "stocks": [
            ("SUNPHARMA.NS", "Sun Pharma"),
            ("CIPLA.NS", "Cipla"),
            ("DRREDDY.NS", "Dr. Reddy's Labs"),
            ("DIVISLAB.NS", "Divi's Laboratories"),
            ("APOLLOHOSP.NS", "Apollo Hospitals"),
        ],
    },
    "Nifty FMCG": {
        "index": "^CNXFMCG",
        "stocks": [
            ("ITC.NS", "ITC"),
            ("HINDUNILVR.NS", "Hindustan Unilever"),
            ("NESTLEIND.NS", "Nestle India"),
            ("BRITANNIA.NS", "Britannia Industries"),
            ("TATACONSUM.NS", "Tata Consumer"),
            ("VBL.NS", "Varun Beverages"),
        ],
    },
    "Nifty Metals & Mining": {
        "index": "^CNXMETAL",
        "stocks": [
            ("TATASTEEL.NS", "Tata Steel"),
            ("JSWSTEEL.NS", "JSW Steel"),
            ("HINDALCO.NS", "Hindalco Industries"),
            ("ADANIENT.NS", "Adani Enterprises"),
        ],
    },
    "Nifty Infra, Telecom & Consumer": {
        "index": "^NSEI",
        "stocks": [
            ("LT.NS", "Larsen & Toubro"),
            ("BHARTIARTL.NS", "Bharti Airtel"),
            ("ULTRACEMCO.NS", "UltraTech Cement"),
            ("GRASIM.NS", "Grasim Industries"),
            ("TITAN.NS", "Titan Company"),
            ("ASIANPAINT.NS", "Asian Paints"),
            ("TRENT.NS", "Trent"),
            ("BEL.NS", "Bharat Electronics"),
            ("ADANIPORTS.NS", "Adani Ports"),
        ],
    },
}

FUNDS_ETFS_BONDS = [
    {"symbol": "NIFTYBEES.NS", "name": "Nippon India ETF Nifty 50 BeES", "category": "Equity ETF", "holdings": 50, "expense": "0.04%"},
    {"symbol": "BANKBEES.NS", "name": "Nippon India ETF Bank BeES", "category": "Sector ETF", "holdings": 12, "expense": "0.19%"},
    {"symbol": "JUNIORBEES.NS", "name": "Nippon India ETF Nifty Next 50", "category": "Large/Mid ETF", "holdings": 50, "expense": "0.15%"},
    {"symbol": "ITBEES.NS", "name": "Nippon India ETF Nifty IT", "category": "Sector ETF", "holdings": 10, "expense": "0.22%"},
    {"symbol": "GOLDBEES.NS", "name": "Nippon India ETF Gold BeES", "category": "Commodity ETF", "holdings": 1, "expense": "0.79%"},
    {"symbol": "LIQUIDBEES.NS", "name": "Nippon India ETF Liquid BeES", "category": "Money Market / Bond", "holdings": 18, "expense": "0.65%"},
    {"symbol": "GILT5YBEES.NS", "name": "Nippon India ETF 5 Year Gilt", "category": "G-Sec Bond ETF", "holdings": 6, "expense": "0.14%"},
    {"symbol": "MON100.NS", "name": "Motilal Oswal Nasdaq 100 ETF", "category": "Global ETF", "holdings": 101, "expense": "0.58%"},
]

_CACHE: Dict[str, Dict] = {}
CACHE_TTL_SECONDS = 300
MARKET_CACHE_TTL_SECONDS = 60  # 1-minute fresh cache for scalping


def _get_cached(key: str, ttl: int = CACHE_TTL_SECONDS):
    item = _CACHE.get(key)
    if item and (time.time() - item["ts"] < ttl):
        return item["data"]
    return None


def _set_cached(key: str, data):
    _CACHE[key] = {"ts": time.time(), "data": data}


def fetch_historical_closes(tickers: List[str], period: str = "6mo") -> tuple[pd.DataFrame, pd.DataFrame]:
    cache_key = f"hist_{period}_{','.join(sorted(tickers))}"
    cached = _get_cached(cache_key)
    if cached is not None:
        return cached

    raw = yf.download(
        tickers=tickers,
        period=period,
        interval="1d",
        auto_adjust=True,
        progress=False,
        threads=True,
    )
    if raw.empty:
        return pd.DataFrame(), pd.DataFrame()

    if isinstance(raw.columns, pd.MultiIndex):
        closes = raw["Close"].ffill().dropna(how="all")
        volumes = raw["Volume"].ffill().fillna(0)
    else:
        closes = raw[["Close"]].rename(columns={"Close": tickers[0]}).ffill()
        volumes = raw[["Volume"]].rename(columns={"Volume": tickers[0]}).fillna(0)

    _set_cached(cache_key, (closes, volumes))
    return closes, volumes


@app.get("/", response_class=HTMLResponse)
async def serve_frontend():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    index_path = os.path.join(base_dir, "index.html")
    target = index_path if os.path.exists(index_path) else os.path.join(base_dir, "indect.html")
    with open(target, "r", encoding="utf-8") as f:
        return HTMLResponse(
            content=f.read(),
            headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
        )


@app.get("/indect", response_class=HTMLResponse)
@app.get("/indect.html", response_class=HTMLResponse)
async def serve_indect_simulation():
    indect_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "indect.html")
    with open(indect_path, "r", encoding="utf-8") as f:
        return HTMLResponse(
            content=f.read(),
            headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
        )


@app.get("/api/market-overview")
async def get_market_overview():
    cached = _get_cached("market_overview", ttl=MARKET_CACHE_TTL_SECONDS)
    if cached:
        return cached

    all_symbols = []
    symbol_meta = {}
    for sector, info in NIFTY_SECTORS.items():
        for sym, name in info["stocks"]:
            all_symbols.append(sym)
            symbol_meta[sym] = {"name": name, "sector": sector}

    indices = ["^NSEI", "^BSESN", "^NSEBANK", "^CNXIT", "^INDIAVIX"]
    closes, volumes = fetch_historical_closes(all_symbols + indices, period="1mo")

    index_cards = []
    index_labels = {
        "^NSEI": "NIFTY 50",
        "^BSESN": "SENSEX",
        "^NSEBANK": "NIFTY BANK",
        "^CNXIT": "NIFTY IT",
        "^INDIAVIX": "INDIA VIX",
    }
    for idx in indices:
        if idx in closes.columns and len(closes[idx].dropna()) >= 2:
            s = closes[idx].dropna()
            last_p = float(s.iloc[-1])
            prev_p = float(s.iloc[-2])
            chg = ((last_p - prev_p) / prev_p) * 100
            index_cards.append({
                "symbol": idx,
                "name": index_labels[idx],
                "price": round(last_p, 2),
                "changePct": round(chg, 2),
            })

    equities = []
    for sym in all_symbols:
        if sym not in closes.columns:
            continue
        s = closes[sym].dropna()
        v = volumes[sym].dropna() if sym in volumes.columns else pd.Series([0])
        if len(s) < 2:
            continue
        last_p = float(s.iloc[-1])
        prev_p = float(s.iloc[-2])
        chg_1d = ((last_p - prev_p) / prev_p) * 100
        chg_5d = ((last_p - float(s.iloc[-min(6, len(s))])) / float(s.iloc[-min(6, len(s))])) * 100

        avg_vol = float(v.iloc[-15:-1].mean()) if len(v) > 5 else float(v.mean())
        last_vol = float(v.iloc[-1]) if len(v) > 0 else 0
        vol_ratio = round(last_vol / avg_vol, 2) if avg_vol > 0 else 1.0

        inst_score = min(99, max(12, int(45 + (vol_ratio - 1.0) * 28 + abs(chg_1d) * 4)))
        order_flow = (
            "Institutional Accumulation"
            if (chg_1d > 0.4 and vol_ratio > 1.15)
            else ("Block Distribution" if (chg_1d < -0.4 and vol_ratio > 1.15) else "Balanced Retail/Algo Flow")
        )

        equities.append({
            "symbol": sym.replace(".NS", ""),
            "yahooSymbol": sym,
            "name": symbol_meta[sym]["name"],
            "sector": symbol_meta[sym]["sector"],
            "price": round(last_p, 2),
            "change1d": round(chg_1d, 2),
            "change5d": round(chg_5d, 2),
            "volumeRatio": vol_ratio,
            "instIntensity": inst_score,
            "orderFlow": order_flow,
        })

    result = {"indices": index_cards, "equities": equities}
    _set_cached("market_overview", result)
    return result


@app.get("/api/funds-etfs")
async def get_funds_etfs(period: str = Query("3mo", enum=["1mo", "3mo", "6mo", "1y"])):
    cache_key = f"funds_{period}"
    cached = _get_cached(cache_key)
    if cached:
        return cached

    syms = [item["symbol"] for item in FUNDS_ETFS_BONDS]
    closes, _ = fetch_historical_closes(syms, period=period)

    rows = []
    for item in FUNDS_ETFS_BONDS:
        sym = item["symbol"]
        if sym not in closes.columns:
            continue
        s = closes[sym].dropna()
        if len(s) < 2:
            continue
        start_p = float(s.iloc[0])
        end_p = float(s.iloc[-1])
        prev_p = float(s.iloc[-2])
        period_ret = ((end_p - start_p) / start_p) * 100
        day_ret = ((end_p - prev_p) / prev_p) * 100
        vol_est = float(s.pct_change().dropna().std() * np.sqrt(252) * 100)

        rows.append({
            "symbol": sym.replace(".NS", ""),
            "name": item["name"],
            "category": item["category"],
            "holdings": item["holdings"],
            "expense": item["expense"],
            "nav": round(end_p, 2),
            "dayChangePct": round(day_ret, 2),
            "periodReturnPct": round(period_ret, 2),
            "annualizedVolPct": round(vol_est, 2),
        })

    rows.sort(key=lambda x: x["periodReturnPct"], reverse=True)
    _set_cached(cache_key, rows)
    return rows


@app.get("/api/monte-carlo/simulate")
async def run_sector_monte_carlo(
    sector: str = Query("ALL"),
    horizon_days: int = Query(21, ge=5, le=63),
    num_paths: int = Query(3000, ge=500, le=10000),
    capital: float = Query(500000.0, ge=10000.0),
    strategy: str = Query("max_sharpe", enum=["max_sharpe", "impulse_alpha", "inv_vol", "equal_weight"]),
    risk_profile: str = Query("balanced", enum=["conservative", "balanced", "aggressive"]),
):
    target_sectors = (
        list(NIFTY_SECTORS.keys())
        if sector == "ALL"
        else ([sector] if sector in NIFTY_SECTORS else list(NIFTY_SECTORS.keys()))
    )

    all_tickers = ["^INDIAVIX"]
    for sec in target_sectors:
        all_tickers.append(NIFTY_SECTORS[sec]["index"])
        for sym, _ in NIFTY_SECTORS[sec]["stocks"]:
            all_tickers.append(sym)
    all_tickers = list(dict.fromkeys(all_tickers))

    closes, volumes = fetch_historical_closes(all_tickers, period="6mo")
    if closes.empty:
        return JSONResponse(status_code=503, content={"error": "Market feed temporarily unavailable."})

    vix_level = 14.5
    if "^INDIAVIX" in closes.columns and len(closes["^INDIAVIX"].dropna()) > 0:
        vix_level = float(closes["^INDIAVIX"].dropna().iloc[-1])
    vix_regime_mult = float(np.clip(vix_level / 14.5, 0.80, 1.55))

    risk_mult = 0.85 if risk_profile == "conservative" else (1.20 if risk_profile == "aggressive" else 1.0)
    dt = 1.0 / 252.0
    rng = np.random.default_rng()
    df_t = 4.0
    t_scale = math.sqrt((df_t - 2.0) / df_t)

    sector_summaries = []
    all_stock_results = []

    for sec in target_sectors:
        sec_info = NIFTY_SECTORS[sec]
        sec_idx = sec_info["index"]
        valid_stocks = [
            (sym, name) for sym, name in sec_info["stocks"]
            if sym in closes.columns and len(closes[sym].dropna()) >= 65
        ]
        if not valid_stocks:
            continue

        syms = [s[0] for s in valid_stocks]
        names = {s[0]: s[1] for s in valid_stocks}

        price_df = closes[syms].dropna()
        log_rets = np.log(price_df / price_df.shift(1)).dropna()
        if len(log_rets) < 40:
            continue

        sec_ret_21 = 0.0
        sec_ret_63 = 0.0
        if sec_idx in closes.columns and len(closes[sec_idx].dropna()) >= 64:
            idx_s = closes[sec_idx].dropna()
            sec_ret_21 = float(np.log(idx_s.iloc[-1] / idx_s.iloc[-22]))
            sec_ret_63 = float(np.log(idx_s.iloc[-1] / idx_s.iloc[-64]))

        corr_matrix = log_rets.corr().fillna(0.0).values
        np.fill_diagonal(corr_matrix, 1.0)
        eigvals, eigvecs = np.linalg.eigh(corr_matrix)
        eigvals = np.maximum(eigvals, 1e-6)
        corr_psd = eigvecs @ np.diag(eigvals) @ eigvecs.T
        d_inv = np.diag(1.0 / np.sqrt(np.diag(corr_psd)))
        corr_psd = d_inv @ corr_psd @ d_inv
        chol = np.linalg.cholesky(corr_psd)

        n_assets = len(syms)
        z_indep = rng.standard_t(df=df_t, size=(horizon_days, num_paths, n_assets)) * t_scale
        z_corr = np.einsum("ij,tpj->tpi", chol, z_indep)

        sec_best_stock = None
        sec_best_score = -1e9

        for idx_i, sym in enumerate(syms):
            s_prices = price_df[sym]
            s_rets = log_rets[sym].values
            s_vols = volumes[sym].reindex(price_df.index).fillna(0).values if sym in volumes.columns else np.ones(len(s_prices))

            spot = float(s_prices.iloc[-1])

            ret_21 = float(np.log(s_prices.iloc[-1] / s_prices.iloc[-22]))
            ret_63 = float(np.log(s_prices.iloc[-1] / s_prices.iloc[-64]))
            rs_alpha_annual = ((ret_21 - sec_ret_21) * (252.0 / 21.0) * 0.60) + (
                (ret_63 - sec_ret_63) * (252.0 / 63.0) * 0.40
            )
            base_mu = float(np.mean(s_rets[-63:]) * 252.0)

            avg_vol_20 = float(np.mean(s_vols[-21:-1])) if len(s_vols) > 21 else float(np.mean(s_vols))
            recent_vol_3 = float(np.mean(s_vols[-3:])) if len(s_vols) >= 3 else avg_vol_20
            vol_impulse = (recent_vol_3 / avg_vol_20) if avg_vol_20 > 0 else 1.0
            impulse_mult = float(np.clip(1.0 + (vol_impulse - 1.0) * 0.25, 0.85, 1.35))

            adj_mu = float(np.clip((0.55 * base_mu + 0.45 * rs_alpha_annual) * impulse_mult, -0.45, 0.75))

            ewma_var = float(pd.Series(s_rets).ewm(span=20).var().iloc[-1])
            ann_sigma = float(np.clip(math.sqrt(ewma_var * 252.0) * vix_regime_mult * risk_mult, 0.12, 0.85))

            daily_std = float(np.std(s_rets))
            jump_mask = np.abs(s_rets) > (2.8 * daily_std)
            jump_freq_annual = float(np.clip(np.mean(jump_mask) * 252.0, 0.5, 18.0))
            jump_mean = float(np.mean(s_rets[jump_mask])) if np.any(jump_mask) else 0.0
            jump_std = float(np.std(s_rets[jump_mask])) if np.sum(jump_mask) > 1 else daily_std * 1.5

            shocks = z_corr[:, :, idx_i]
            poisson_jumps = rng.poisson(jump_freq_annual * dt, size=(horizon_days, num_paths))
            jump_sizes = poisson_jumps * rng.normal(jump_mean, max(jump_std, 0.005), size=(horizon_days, num_paths))
            jump_compensator = jump_freq_annual * (math.exp(jump_mean + 0.5 * jump_std ** 2) - 1.0)

            daily_log_growth = (
                (adj_mu - jump_compensator - 0.5 * ann_sigma ** 2) * dt
                + ann_sigma * math.sqrt(dt) * shocks
                + jump_sizes
            )
            cum_log_growth = np.cumsum(daily_log_growth, axis=0)
            price_paths = spot * np.exp(cum_log_growth)

            terminal_prices = price_paths[-1, :]
            terminal_returns = ((terminal_prices - spot) / spot) * 100.0

            min_possible_ret = float(np.percentile(terminal_returns, 5))
            expected_ret = float(np.percentile(terminal_returns, 50))
            mean_ret = float(np.mean(terminal_returns))
            max_possible_ret = float(np.percentile(terminal_returns, 95))
            win_prob = float(np.mean(terminal_returns > 0.0) * 100.0)
            cvar_95 = float(np.mean(terminal_returns[terminal_returns <= np.percentile(terminal_returns, 5)]))

            asymmetry = round(max_possible_ret / max(abs(min_possible_ret), 0.5), 2)
            sim_sharpe = round(expected_ret / max(float(np.std(terminal_returns)), 0.5), 2)

            p05_curve = [round(spot, 2)] + [round(float(x), 2) for x in np.percentile(price_paths, 5, axis=1)]
            p50_curve = [round(spot, 2)] + [round(float(x), 2) for x in np.percentile(price_paths, 50, axis=1)]
            p95_curve = [round(spot, 2)] + [round(float(x), 2) for x in np.percentile(price_paths, 95, axis=1)]
            sample_paths = [
                [round(spot, 2)] + [round(float(x), 2) for x in price_paths[:, p_i]]
                for p_i in range(min(14, num_paths))
            ]

            if strategy == "impulse_alpha":
                rank_score = expected_ret * 0.65 + (vol_impulse - 1.0) * 10.0
            elif strategy == "inv_vol":
                rank_score = expected_ret * 0.40 - ann_sigma * 15.0
            elif strategy == "equal_weight":
                rank_score = expected_ret
            else:
                rank_score = expected_ret * 0.50 + sim_sharpe * 0.50

            stock_entry = {
                "symbol": sym.replace(".NS", ""),
                "name": names[sym],
                "sector": sec,
                "spotPrice": round(spot, 2),
                "minReturnPct": round(min_possible_ret, 2),
                "expectedReturnPct": round(expected_ret, 2),
                "meanReturnPct": round(mean_ret, 2),
                "maxReturnPct": round(max_possible_ret, 2),
                "minPrice": round(spot * (1 + min_possible_ret / 100.0), 2),
                "expectedPrice": round(spot * (1 + expected_ret / 100.0), 2),
                "maxPrice": round(spot * (1 + max_possible_ret / 100.0), 2),
                "winProbPct": round(win_prob, 1),
                "cvar95Pct": round(cvar_95, 2),
                "asymmetryRatio": asymmetry,
                "simSharpe": sim_sharpe,
                "annVolPct": round(ann_sigma * 100.0, 1),
                "volumeImpulse": round(vol_impulse, 2),
                "rankScore": round(rank_score, 3),
                "fan": {
                    "days": list(range(0, horizon_days + 1)),
                    "p05": p05_curve,
                    "p50": p50_curve,
                    "p95": p95_curve,
                    "samples": sample_paths,
                },
            }
            all_stock_results.append(stock_entry)

            if rank_score > sec_best_score:
                sec_best_score = rank_score
                sec_best_stock = stock_entry["symbol"]

        if sec_best_stock:
            sector_summaries.append({
                "sector": sec,
                "topPick": sec_best_stock,
                "topScore": round(sec_best_score, 2)
            })

    all_stock_results.sort(key=lambda x: x["rankScore"], reverse=True)
    return {
        "vix": round(vix_level, 2),
        "capital": capital,
        "strategy": strategy,
        "horizonDays": horizon_days,
        "sectorSummaries": sector_summaries,
        "stocks": all_stock_results,
    }


# ==========================================================
# READ-ONLY DHANHQ v2 LIVE DATA (ZERO TRADING / BALANCE SAFE)
# Set DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN in Render Environment
# ==========================================================
import requests as _requests

DHAN_BASE = "https://api.dhan.co/v2"
DHAN_INDEX_MAP: Dict[str, Dict] = {
    "NIFTY 50": {"dhan_id": 13, "seg": "IDX_I", "step": 50},
    "SENSEX": {"dhan_id": 51, "seg": "IDX_I", "step": 100},
    "BANKNIFTY": {"dhan_id": 25, "seg": "IDX_I", "step": 100},
    "FINNIFTY": {"dhan_id": 27, "seg": "IDX_I", "step": 50},
    "MIDCPNIFTY": {"dhan_id": 442, "seg": "IDX_I", "step": 25},
}
_DHAN_EXP_CACHE: Dict[str, List[str]] = {}
_DHAN_OC_CACHE: Dict[str, Dict] = {}
_DHAN_OC_TS: Dict[str, float] = {}
_DHAN_LAST_ERROR: str = ""
_DHAN_CACHE_TTL_SECONDS: float = 1.5  # Faster polling with 429 stale-cache fallback

ALLOWED_READ_ONLY_DHAN = {
    "/marketfeed/ltp",
    "/marketfeed/quote",
    "/optionchain/expirylist",
    "/optionchain",
}


def _dhan_read_post(endpoint: str, payload: Dict) -> Dict:
    if endpoint not in ALLOWED_READ_ONLY_DHAN:
        raise RuntimeError(f"Blocked non-read-only Dhan endpoint: {endpoint}")
    global _DHAN_LAST_ERROR
    cid = os.getenv("DHAN_CLIENT_ID", "").strip()
    tok = os.getenv("DHAN_ACCESS_TOKEN", "").strip()
    if not cid and not tok:
        _DHAN_LAST_ERROR = "Missing DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN in Render Environment"
        return {"_error": _DHAN_LAST_ERROR}
    if not cid:
        _DHAN_LAST_ERROR = "Missing DHAN_CLIENT_ID in Render Environment"
        return {"_error": _DHAN_LAST_ERROR}
    if not tok:
        _DHAN_LAST_ERROR = "Missing DHAN_ACCESS_TOKEN in Render Environment"
        return {"_error": _DHAN_LAST_ERROR}
    try:
        resp = _requests.post(
            f"{DHAN_BASE}{endpoint}",
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "client-id": cid,
                "access-token": tok,
            },
            json=payload,
            timeout=7,
        )
    except Exception as exc:
        _DHAN_LAST_ERROR = f"Network error calling DhanHQ: {str(exc)[:140]}"
        return {"_error": _DHAN_LAST_ERROR}
    if resp.status_code != 200:
        _DHAN_LAST_ERROR = f"Dhan {resp.status_code}: {resp.text[:160]}"
        return {"_error": _DHAN_LAST_ERROR}
    _DHAN_LAST_ERROR = ""
    return resp.json()


def _dhan_fetch_chain(symbol: str, expiry: str = "") -> Dict:
    sym = symbol.upper().strip()
    meta = DHAN_INDEX_MAP.get(sym)
    if not meta:
        return {"_error": f"Unsupported index: {sym}"}

    exp = expiry.strip()
    if not exp:
        if sym in _DHAN_EXP_CACHE and _DHAN_EXP_CACHE[sym]:
            exp = _DHAN_EXP_CACHE[sym][0]
        else:
            exp_raw = _dhan_read_post(
                "/optionchain/expirylist",
                {"UnderlyingScrip": meta["dhan_id"], "UnderlyingSeg": meta["seg"]},
            )
            exps = exp_raw.get("data") or []
            if not exps:
                return {"_error": exp_raw.get("_error", "No expiries returned / token missing")}
            _DHAN_EXP_CACHE[sym] = exps
            exp = exps[0]

    ck = f"{sym}_{exp}"
    now = time.time()
    if ck in _DHAN_OC_CACHE and (now - _DHAN_OC_TS.get(ck, 0)) < _DHAN_CACHE_TTL_SECONDS:
        return _DHAN_OC_CACHE[ck]

    raw = _dhan_read_post(
        "/optionchain",
        {"UnderlyingScrip": meta["dhan_id"], "UnderlyingSeg": meta["seg"], "Expiry": exp},
    )
    if "_error" in raw or not raw.get("data"):
        # Serve recent cached chain on transient 429 rate-limit instead of dropping to 0
        if ck in _DHAN_OC_CACHE and (now - _DHAN_OC_TS.get(ck, 0)) < 12.0:
            return _DHAN_OC_CACHE[ck]
        return {"_error": raw.get("_error", "Empty option chain response")}

    out = {
        "symbol": sym,
        "expiry": exp,
        "last_price": raw["data"].get("last_price"),
        "oc": raw["data"].get("oc") or {},
        "fetched_at": time.strftime("%H:%M:%S"),
    }
    _DHAN_OC_CACHE[ck] = out
    _DHAN_OC_TS[ck] = now
    return out


@app.get("/api/dhan/health")
async def dhan_health(test: int = Query(0)):
    cid = bool(os.getenv("DHAN_CLIENT_ID", "").strip())
    tok = bool(os.getenv("DHAN_ACCESS_TOKEN", "").strip())
    out = {
        "status": "ok",
        "mode": "READ_ONLY_DATA_ONLY",
        "trading_endpoints": 0,
        "dhan_configured": cid and tok,
        "client_id_set": cid,
        "access_token_set": tok,
        "cache_ttl_seconds": _DHAN_CACHE_TTL_SECONDS,
        "last_error": _DHAN_LAST_ERROR,
        "indices": list(DHAN_INDEX_MAP.keys()),
    }
    if test:
        probe = _dhan_read_post("/optionchain/expirylist", {"UnderlyingScrip": 13, "UnderlyingSeg": "IDX_I"})
        out["live_probe_ok"] = bool(probe.get("data"))
        if "_error" in probe:
            out["live_probe_error"] = probe["_error"]
        else:
            out["sample_expiry"] = (probe.get("data") or [None])[0]
    return out


@app.get("/api/option-chain")
async def api_option_chain(symbol: str = Query("SENSEX"), expiry: str = Query("")):
    chain = _dhan_fetch_chain(symbol, expiry)
    if "_error" in chain:
        return JSONResponse(status_code=503, content={"mode": "READ_ONLY_DATA_ONLY", "error": chain["_error"]})

    strikes = {}
    for k_str, pair in chain["oc"].items():
        try:
            k = int(round(float(k_str)))
        except ValueError:
            continue
        for leg, suf in (("ce", "CE"), ("pe", "PE")):
            node = pair.get(leg) or {}
            if node.get("last_price"):
                strikes[f"{k}_{suf}"] = {
                    "ltp": node.get("last_price"),
                    "iv": node.get("implied_volatility"),
                    "oi": node.get("oi", 0),
                    "volume": node.get("volume", 0),
                    "top_bid_price": node.get("top_bid_price"),
                    "top_bid_quantity": node.get("top_bid_quantity"),
                    "top_ask_price": node.get("top_ask_price"),
                    "top_ask_quantity": node.get("top_ask_quantity"),
                }

    return {
        "mode": "READ_ONLY_DATA_ONLY",
        "source": "DhanHQ v2 Live (Render)",
        "symbol": chain["symbol"],
        "expiry": chain["expiry"],
        "spot": chain["last_price"],
        "fetched_at": chain["fetched_at"],
        "strikes": strikes,
    }


@app.get("/api/option-depth")
async def api_option_depth(
    symbol: str = Query("SENSEX"),
    strike: float = Query(...),
    opt_type: str = Query("CE"),
    expiry: str = Query(""),
):
    strike = int(round(float(strike)))
    chain = _dhan_fetch_chain(symbol, expiry)
    if "_error" in chain:
        return JSONResponse(status_code=503, content={"mode": "READ_ONLY_DATA_ONLY", "error": chain["_error"]})

    leg_key = "ce" if opt_type.upper() == "CE" else "pe"
    matched = None
    for k_str, pair in chain["oc"].items():
        try:
            if int(round(float(k_str))) == int(strike):
                matched = pair.get(leg_key) or {}
                break
        except ValueError:
            continue

    if not matched:
        return JSONResponse(status_code=404, content={"error": f"Strike {strike} {opt_type} not found"})

    return {
        "mode": "READ_ONLY_DATA_ONLY",
        "source": "DhanHQ v2 Live (Render)",
        "symbol": chain["symbol"],
        "strike": strike,
        "opt_type": opt_type.upper(),
        "expiry": chain["expiry"],
        "spot": chain["last_price"],
        "ltp": matched.get("last_price"),
        "iv": matched.get("implied_volatility"),
        "oi": matched.get("oi", 0),
        "volume": matched.get("volume", 0),
        "top_bid_price": matched.get("top_bid_price"),
        "top_bid_quantity": matched.get("top_bid_quantity"),
        "top_ask_price": matched.get("top_ask_price"),
        "top_ask_quantity": matched.get("top_ask_quantity"),
        "fetched_at": chain["fetched_at"],
    }


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
