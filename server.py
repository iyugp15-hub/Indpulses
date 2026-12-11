import os
import time
import math
from typing import Dict, List, Optional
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

# Simple in-memory TTL cache to prevent Yahoo Finance rate-limiting
_CACHE: Dict[str, Dict] = {}
CACHE_TTL_SECONDS = 300


def _get_cached(key: str):
    item = _CACHE.get(key)
    if item and (time.time() - item["ts"] < CACHE_TTL_SECONDS):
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
    html_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
    with open(html_path, "r", encoding="utf-8") as f:
        return HTMLResponse(
            content=f.read(),
            headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
        )


@app.get("/api/market-overview")
async def get_market_overview():
    cached = _get_cached("market_overview")
    if cached:
        return cached

    all_symbols = []
    symbol_meta = {}
    for sector, info in NIFTY_SECTORS.items():
        for sym, name in info["stocks"]:
            all_symbols.append(sym)
            symbol_meta[sym] = {"name": name, "sector": sector}

    indices = ["^NSEI", "^NSEBANK", "^CNXIT", "^INDIAVIX"]
    closes, volumes = fetch_historical_closes(all_symbols + indices, period="1mo")

    index_cards = []
    index_labels = {
        "^NSEI": "NIFTY 50",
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

        # Proxy for institutional split-order / block accumulation intensity
        inst_score = min(99, max(12, int(45 + (vol_ratio - 1.0) * 28 + abs(chg_1d) * 4)))
        order_flow = "Institutional Accumulation" if (chg_1d > 0.4 and vol_ratio > 1.15) else (
            "Block Distribution" if (chg_1d < -0.4 and vol_ratio > 1.15) else "Balanced Retail/Algo Flow"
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
    closes, volumes = fetch_historical_closes(syms, period=period)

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
    """
    Correlated Sector-by-Sector Monte Carlo Engine tailored for NSE:
    - Cholesky-correlated shocks within each sector
    - Drift anchored to 21D & 63D relative alpha vs sector index + volume impulse multiplier
    - EWMA conditional volatility scaled by live India VIX regime
    - Student's t (df=4) fat tails + Merton jump-diffusion impulse shocks
    """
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

    # Live India VIX regime multiplier
    vix_level = 14.5
    if "^INDIAVIX" in closes.columns and len(closes["^INDIAVIX"].dropna()) > 0:
        vix_level = float(closes["^INDIAVIX"].dropna().iloc[-1])
    vix_regime_mult = float(np.clip(vix_level / 14.5, 0.80, 1.55))

    dt = 1.0 / 252.0
    rng = np.random.default_rng()
    df_t = 4.0  # Student's t degrees of freedom for NSE heavy tails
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

        # Sector benchmark 21D & 63D log return for Relative Strength Alpha
        sec_ret_21 = 0.0
        sec_ret_63 = 0.0
        if sec_idx in closes.columns and len(closes[sec_idx].dropna()) >= 64:
            idx_s = closes[sec_idx].dropna()
            sec_ret_21 = float(np.log(idx_s.iloc[-1] / idx_s.iloc[-22]))
            sec_ret_63 = float(np.log(idx_s.iloc[-1] / idx_s.iloc[-64]))

        # Cholesky decomposition of intra-sector correlation matrix
        corr_matrix = log_rets.corr().fillna(0.0).values
        np.fill_diagonal(corr_matrix, 1.0)
        # Ensure positive semi-definite
        eigvals, eigvecs = np.linalg.eigh(corr_matrix)
        eigvals = np.maximum(eigvals, 1e-6)
        corr_psd = eigvecs @ np.diag(eigvals) @ eigvecs.T
        d_inv = np.diag(1.0 / np.sqrt(np.diag(corr_psd)))
        corr_psd = d_inv @ corr_psd @ d_inv
        chol = np.linalg.cholesky(corr_psd)

        n_assets = len(syms)
        # Generate correlated Student-t shocks: shape (horizon_days, num_paths, n_assets)
        z_indep = rng.standard_t(df=df_t, size=(horizon_days, num_paths, n_assets)) * t_scale
        z_corr = np.einsum("ij,tpj->tpi", chol, z_indep)

        sec_best_stock = None
        sec_best_score = -1e9

        for idx_i, sym in enumerate(syms):
            s_prices = price_df[sym]
            s_rets = log_rets[sym].values
            s_vols = volumes[sym].reindex(price_df.index).fillna(0).values if sym in volumes.columns else np.ones(len(s_prices))

            spot = float(s_prices.iloc[-1])

            # 1. Drift & Impulse Factor (21D & 63D RS Alpha + Volume Surge)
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

            # Dampened realistic annualized drift
            adj_mu = float(np.clip((0.55 * base_mu + 0.45 * rs_alpha_annual) * impulse_mult, -0.45, 0.75))

            # 2. EWMA Conditional Volatility + India VIX Regime Scaling
            ewma_var = float(pd.Series(s_rets).ewm(span=20).var().iloc[-1])
            ann_sigma = float(np.clip(math.sqrt(ewma_var * 252.0) * vix_regime_mult, 0.12, 0.85))

            # 3. Merton Jump-Diffusion Impulse Parameters (historical >2.8 sigma days)
            daily_std = float(np.std(s_rets))
            jump_mask = np.abs(s_rets) > (2.8 * daily_std)
            jump_freq_annual = float(np.clip(np.mean(jump_mask) * 252.0, 0.5, 18.0))
            jump_mean = float(np.mean(s_rets[jump_mask])) if np.any(jump_mask) else 0.0
            jump_std = float(np.std(s_rets[jump_mask])) if np.sum(jump_mask) > 1 else daily_std * 1.5

            # Vectorized path evolution: (horizon_days, num_paths)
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
            price_paths = spot * np.exp(cum_log_growth)  # shape: (horizon_days, num_paths)

            terminal_prices = price_paths[-1, :]
            terminal_returns = ((terminal_prices - spot) / spot) * 100.0

            min_possible_ret = float(np.percentile(terminal_returns, 5))    # 5th percentile floor
            expected_ret = float(np.percentile(terminal_returns, 50))       # Median expected return
            mean_ret = float(np.mean(terminal_returns))
            max_possible_ret = float(np.percentile(terminal_returns, 95))   # 95th percentile upside
            win_prob = float(np.mean(terminal_returns > 0.0) * 100.0)
            cvar_95 = float(np.mean(terminal_returns[terminal_returns <= np.percentile(terminal_returns, 5)]))

            asymmetry = round(max_possible_ret / max(abs(min_possible_ret), 0.5), 2)
            sim_sharpe = round(expected_ret / max(float(np.std(terminal_returns)), 0.5), 2)

            # Daily percentile fan & 12 sample paths for interactive charting
            p05_curve = [round(spot, 2)] + [round(float(x), 2) for x in np.percentile(price_paths, 5, axis=1)]
            p50_curve = [round(spot, 2)] + [round(float(x), 2) for x in np.percentile(price_paths, 50, axis=1)]
            p95_curve = [round(spot, 2)] + [round(float(x), 2) for x in np.percentile(price_paths, 95, axis=1)]
            sample_paths = []
            for p_i in range(min(14, num_paths)):
                sample_paths.append([round(spot, 2)] + [round(float(x), 2) for x in price_paths[:, p_i]])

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
                "fan": {
                    "days": list(range(0, horizon_days + 1)),
                    "p05": p05_curve,
                    "p50": p50_curve,
                    "p95": p95_curve,
                    "samples": sample_paths,
                },
            }
            all_stock_results.append(stock_entry)

            rank_score = expected_ret * 0.5 + sim_sharpe * 2.0 + (win_prob - 50.0) * 0.15
            if rank_score > sec_best_score:
                sec_best_score = rank_score
                sec_best_stock = stock_entry

        if sec_best_stock:
            sec_stocks = [x for x in all_stock_results if x["sector"] == sec]
            sector_summaries.append({
                "sector": sec,
                "stockCount": len(sec_stocks),
                "topPickSymbol": sec_best_stock["symbol"],
                "topPickName": sec_best_stock["name"],
                "topExpectedPct": sec_best_stock["expectedReturnPct"],
                "topMaxPct": sec_best_stock["maxReturnPct"],
                "topMinPct": sec_best_stock["minReturnPct"],
                "topWinProbPct": sec_best_stock["winProbPct"],
                "avgSectorExpectedPct": round(float(np.mean([x["expectedReturnPct"] for x in sec_stocks])), 2),
            })

    # Apply Risk Profile Filtering
    if risk_profile == "conservative":
        eligible = [s for s in all_stock_results if s["winProbPct"] >= 54.0 and s["minReturnPct"] > -9.5]
    elif risk_profile == "aggressive":
        eligible = [s for s in all_stock_results if s["maxReturnPct"] >= 7.0]
    else:
        eligible = [s for s in all_stock_results if s["winProbPct"] >= 50.0]

    if len(eligible) < 5:
        eligible = sorted(all_stock_results, key=lambda x: x["simSharpe"], reverse=True)[:8]

    # Rank & select top portfolio basket (1-2 leaders per sector when ALL is chosen, or top 6 in single sector)
    if sector == "ALL":
        eligible_sorted = sorted(eligible, key=lambda x: (x["simSharpe"] * 0.6 + x["expectedReturnPct"] * 0.4), reverse=True)
        selected_basket = []
        sector_counts: Dict[str, int] = {}
        for st in eligible_sorted:
            c = sector_counts.get(st["sector"], 0)
            if c < 2 and len(selected_basket) < 10:
                selected_basket.append(st)
                sector_counts[st["sector"]] = c + 1
    else:
        selected_basket = sorted(
            eligible, key=lambda x: (x["simSharpe"] * 0.6 + x["expectedReturnPct"] * 0.4), reverse=True
        )[:6]

    # Compute Portfolio Weights based on chosen strategy
    raw_weights = []
    for st in selected_basket:
        if strategy == "max_sharpe":
            w = max(st["simSharpe"], 0.1) ** 1.3
        elif strategy == "impulse_alpha":
            w = max(st["expectedReturnPct"], 0.2) * max(st["asymmetryRatio"], 0.3)
        elif strategy == "inv_vol":
            w = 1.0 / max(st["annVolPct"], 5.0)
        else:  # equal_weight
            w = 1.0
        raw_weights.append(w)

    total_w = sum(raw_weights) if sum(raw_weights) > 0 else 1.0
    norm_weights = [w / total_w for w in raw_weights]

    portfolio_rows = []
    port_exp_ret = 0.0
    port_min_ret = 0.0
    port_max_ret = 0.0
    total_deployed = 0.0

    for st, weight in zip(selected_basket, norm_weights):
        alloc_inr = capital * weight
        qty = int(alloc_inr // st["spotPrice"])
        actual_inr = round(qty * st["spotPrice"], 2)
        total_deployed += actual_inr

        exp_pnl = actual_inr * (st["expectedReturnPct"] / 100.0)
        min_pnl = actual_inr * (st["minReturnPct"] / 100.0)
        max_pnl = actual_inr * (st["maxReturnPct"] / 100.0)

        port_exp_ret += weight * st["expectedReturnPct"]
        port_min_ret += weight * st["minReturnPct"]
        port_max_ret += weight * st["maxReturnPct"]

        portfolio_rows.append({
            "symbol": st["symbol"],
            "name": st["name"],
            "sector": st["sector"],
            "weightPct": round(weight * 100.0, 1),
            "spotPrice": st["spotPrice"],
            "qty": qty,
            "allocatedInr": actual_inr,
            "minReturnPct": st["minReturnPct"],
            "expectedReturnPct": st["expectedReturnPct"],
            "maxReturnPct": st["maxReturnPct"],
            "expectedPnlInr": round(exp_pnl, 2),
            "minPnlInr": round(min_pnl, 2),
            "maxPnlInr": round(max_pnl, 2),
            "winProbPct": st["winProbPct"],
        })

    all_stock_results.sort(key=lambda x: x["expectedReturnPct"], reverse=True)
    sector_summaries.sort(key=lambda x: x["topExpectedPct"], reverse=True)

    return {
        "meta": {
            "sector": sector,
            "horizonDays": horizon_days,
            "numPaths": num_paths,
            "capital": capital,
            "deployedCapital": round(total_deployed, 2),
            "unallocatedCash": round(capital - total_deployed, 2),
            "strategy": strategy,
            "riskProfile": risk_profile,
            "indiaVix": round(vix_level, 2),
            "vixRegimeMult": round(vix_regime_mult, 2),
        },
        "portfolioSummary": {
            "expectedReturnPct": round(port_exp_ret, 2),
            "minReturnPct": round(port_min_ret, 2),
            "maxReturnPct": round(port_max_ret, 2),
            "expectedValueInr": round(capital * (1 + port_exp_ret / 100.0), 2),
            "minValueInr": round(capital * (1 + port_min_ret / 100.0), 2),
            "maxValueInr": round(capital * (1 + port_max_ret / 100.0), 2),
        },
        "sectorSummaries": sector_summaries,
        "portfolio": portfolio_rows,
        "stocks": all_stock_results,
    }
