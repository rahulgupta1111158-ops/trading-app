import datetime
import math
import time
import numpy as np
import pandas as pd
import pyotp
import requests
import streamlit as st
from SmartApi import SmartConnect

st.set_page_config(
    page_title="My AI Trading Brain",
    layout="wide",
    initial_sidebar_state="collapsed",
)

SCRIP_MASTER_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"

INDEX_CONFIG = [
    {
        "name": "Nifty",
        "exch": "NSE",
        "fo_exch": "NFO",
        "symbol": "Nifty 50",
        "fo_name": "NIFTY",
        "token": "99926000",
        "step": 50,
        "has_oc": True,
    },
    {
        "name": "Bank Nifty",
        "exch": "NSE",
        "fo_exch": "NFO",
        "symbol": "Nifty Bank",
        "fo_name": "BANKNIFTY",
        "token": "99926009",
        "step": 100,
        "has_oc": True,
    },
    {
        "name": "Sensex",
        "exch": "BSE",
        "fo_exch": "BFO",
        "symbol": "SENSEX",
        "fo_name": "SENSEX",
        "token": "99919000",
        "step": 100,
        "has_oc": True,
    },
    {
        "name": "FinNifty",
        "exch": "NSE",
        "fo_exch": "NFO",
        "symbol": "Nifty Fin Service",
        "fo_name": "FINNIFTY",
        "token": "99926037",
        "step": 50,
        "has_oc": True,
    },
    {
        "name": "Midcap Nifty",
        "exch": "NSE",
        "fo_exch": "NFO",
        "symbol": "NIFTY MID SELECT",
        "fo_name": "MIDCPNIFTY",
        "token": "99926074",
        "step": 25,
        "has_oc": True,
    },
    {
        "name": "Bankex",
        "exch": "BSE",
        "fo_exch": "BFO",
        "symbol": "BANKEX",
        "fo_name": "BANKEX",
        "token": "99919012",
        "step": 100,
        "has_oc": False,
    },
    {
        "name": "GIFT Nifty",
        "exch": "NSE",
        "fo_exch": None,
        "symbol": "GIFT NIFTY",
        "fo_name": None,
        "token": None,
        "step": 50,
        "has_oc": False,
    },
    {
        "name": "Dow Jones",
        "exch": "US",
        "fo_exch": None,
        "symbol": "DOW JONES",
        "fo_name": None,
        "token": None,
        "step": 100,
        "has_oc": False,
    },
    {
        "name": "India VIX",
        "exch": "NSE",
        "fo_exch": None,
        "symbol": "India VIX",
        "fo_name": None,
        "token": "99926017",
        "step": 1,
        "has_oc": False,
    },
]


@st.cache_resource(ttl=300)
def get_smartapi_client():
    secrets = st.secrets
    api_key = secrets.get("ANGEL_API_KEY")
    client_code = secrets.get("ANGEL_CLIENT_CODE")
    mpin = secrets.get("ANGEL_MPIN")
    totp_secret = secrets.get("ANGEL_TOTP_SECRET")

    if not all([api_key, client_code, mpin, totp_secret]):
        return None, "Missing Secrets"

    try:
        smart_api = SmartConnect(api_key=api_key)
        totp = pyotp.TOTP(totp_secret).now()
        session = smart_api.generateSession(client_code, mpin, totp)
        if session and session.get("status"):
            return smart_api, "Connected"
        return None, session.get("message", "Login Failed") if session else "Login Failed"
    except Exception as e:
        return None, f"Error: {e}"


@st.cache_data(ttl=3600)
def load_scrip_master():
    try:
        resp = requests.get(SCRIP_MASTER_URL, timeout=20)
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, list) and data:
                return pd.DataFrame(data)
    except Exception:
        pass
    return pd.DataFrame()


def search_scrip_tokens(scrip_df, keyword):
    if scrip_df.empty or not keyword:
        return pd.DataFrame()
    kw = str(keyword).strip().upper()
    cols = [c for c in ["symbol", "name", "exch_seg", "token", "instrumenttype"] if c in scrip_df.columns]
    if not cols:
        return pd.DataFrame()
    mask = pd.Series(False, index=scrip_df.index)
    for col in ["symbol", "name"]:
        if col in scrip_df.columns:
            mask = mask | scrip_df[col].astype(str).str.upper().str.contains(kw, na=False)
    return scrip_df.loc[mask, cols].head(25)


def safe_float(val):
    try:
        if val is None or val == "":
            return None
        num = float(val)
        return None if math.isnan(num) or math.isinf(num) else num
    except Exception:
        return None


def parse_expiry_date(exp_str):
    if not exp_str:
        return None
    s = str(exp_str).strip()
    for fmt in ("%d%b%Y", "%d%b%y", "%Y-%m-%d", "%d-%b-%Y"):
        try:
            return datetime.datetime.strptime(s.upper(), fmt).date()
        except ValueError:
            continue
    return None


@st.cache_data(ttl=120)
def get_prev_day_ohlc_cached(_status_key, exch, token):
    smart_api, _ = get_smartapi_client()
    if not smart_api or not token:
        return None, None
    try:
        now = datetime.datetime.now()
        to_dt = now.strftime("%Y-%m-%d %H:%M")
        from_dt = (now - datetime.timedelta(days=12)).strftime("%Y-%m-%d %H:%M")
        params = {
            "exchange": exch,
            "symboltoken": str(token),
            "interval": "ONE_DAY",
            "fromdate": from_dt,
            "todate": to_dt,
        }
        resp = smart_api.getCandleData(params)
        candles = resp.get("data") if isinstance(resp, dict) else None
        if candles:
            today_str = now.strftime("%Y-%m-%d")
            last_candle = candles[-1]
            if len(candles) >= 2 and str(last_candle[0]).startswith(today_str):
                prev_candle = candles[-2]
            else:
                prev_candle = last_candle
            return safe_float(prev_candle[2]), safe_float(prev_candle[3])
    except Exception:
        pass
    return None, None


def classify_buildup(price_chg_pct, oi_chg_val, oi_chg_pct):
    if price_chg_pct is None and oi_chg_val is None:
        return "N/A"
    p_move = price_chg_pct if price_chg_pct is not None else 0.0
    o_chg = oi_chg_val if oi_chg_val is not None else 0.0
    o_pct = oi_chg_pct if oi_chg_pct is not None else 0.0

    if abs(p_move) < 0.01 and abs(o_chg) < 1 and abs(o_pct) < 0.01:
        return "Flat / Neutral"
    if p_move > 0 and (o_chg > 0 or o_pct > 0):
        return "Long Buildup"
    if p_move < 0 and (o_chg > 0 or o_pct > 0):
        return "Short Buildup"
    if p_move > 0 and (o_chg < 0 or o_pct < 0):
        return "Short Covering"
    if p_move < 0 and (o_chg < 0 or o_pct < 0):
        return "Long Unwinding"
    if abs(p_move) >= 0.01 and abs(o_chg) < 1:
        return "Price Move (Flat OI)"
    return "Neutral / Mixed"


def classify_writing(call_oi_chg, put_oi_chg):
    if call_oi_chg is None and put_oi_chg is None:
        return "N/A"
    c_chg = call_oi_chg if call_oi_chg is not None else 0.0
    p_chg = put_oi_chg if put_oi_chg is not None else 0.0
    if abs(c_chg) < 1 and abs(p_chg) < 1:
        return "Flat / No Fresh Writing"
    if c_chg <= 0 and p_chg <= 0:
        return "Unwinding / Neutral"
    if p_chg > c_chg and p_chg > 0:
        return "Put Writing"
    if c_chg > p_chg and c_chg > 0:
        return "Call Writing"
    return "Balanced / Mixed"


def calculate_max_pain(chain_df):
    if chain_df.empty:
        return "N/A"
    strikes = chain_df["Strike"].tolist()
    call_oi = pd.to_numeric(chain_df["Call OI"], errors="coerce").fillna(0).tolist()
    put_oi = pd.to_numeric(chain_df["Put OI"], errors="coerce").fillna(0).tolist()

    if sum(call_oi) == 0 and sum(put_oi) == 0:
        return "N/A"

    min_pain = None
    best_strike = None

    for expiry_strike in strikes:
        total_pain = 0.0
        for s, c_oi, p_oi in zip(strikes, call_oi, put_oi):
            if expiry_strike > s:
                total_pain += (expiry_strike - s) * c_oi
            if expiry_strike < s:
                total_pain += (s - expiry_strike) * p_oi
        if min_pain is None or total_pain < min_pain:
            min_pain = total_pain
            best_strike = expiry_strike

    return best_strike if best_strike is not None else "N/A"


def get_index_quote(smart_api, cfg, status_msg):
    ltp = None
    open_p = None
    day_high = None
    day_low = None
    prev_close = None

    if smart_api and cfg["token"]:
        try:
            quote = smart_api.ltpData(cfg["exch"], cfg["symbol"], str(cfg["token"]))
            if isinstance(quote, dict) and quote.get("status") and quote.get("data"):
                d = quote["data"]
                ltp = safe_float(d.get("ltp"))
                open_p = safe_float(d.get("open"))
                day_high = safe_float(d.get("high"))
                day_low = safe_float(d.get("low"))
                prev_close = safe_float(d.get("close"))
        except Exception:
            pass

    prev_high, prev_low = get_prev_day_ohlc_cached(status_msg, cfg["exch"], cfg["token"])

    chg_pct = None
    if ltp is not None and prev_close not in (None, 0):
        chg_pct = round(((ltp - prev_close) / prev_close) * 100, 2)

    s1_str, s2_str, r1_str, r2_str = "N/A", "N/A", "N/A", "N/A"
    ref_h = day_high if day_high is not None else prev_high
    ref_l = day_low if day_low is not None else prev_low
    ref_c = prev_close if prev_close is not None else ltp
    if None not in (ref_h, ref_l, ref_c):
        pivot = (ref_h + ref_l + ref_c) / 3.0
        rng = ref_h - ref_l
        s1_str = f"{round((2 * pivot) - ref_h, 2)}"
        r1_str = f"{round((2 * pivot) - ref_l, 2)}"
        s2_str = f"{round(pivot - rng, 2)}"
        r2_str = f"{round(pivot + rng, 2)}"

    return {
        "name": cfg["name"],
        "ltp": ltp,
        "chg_pct": chg_pct,
        "open": open_p,
        "prev_close": prev_close,
        "day_high": day_high,
        "day_low": day_low,
        "prev_high": prev_high,
        "prev_low": prev_low,
        "s1": s1_str,
        "s2": s2_str,
        "r1": r1_str,
        "r2": r2_str,
    }


def get_option_contracts(scrip_df, fo_exch, fo_name, spot_price, step_size, num_strikes=50):
    if scrip_df.empty or not fo_exch or not fo_name or spot_price is None:
        return None, []

    needed_cols = {"exch_seg", "name", "symbol", "token", "expiry", "strike"}
    if not needed_cols.issubset(set(scrip_df.columns)):
        return None, []

    sub = scrip_df[
        (scrip_df["exch_seg"] == fo_exch) & (scrip_df["name"] == fo_name)
    ].copy()
    if sub.empty:
        return None, []

    today = datetime.date.today()
    sub["_exp_date"] = sub["expiry"].apply(parse_expiry_date)
    sub = sub[sub["_exp_date"].notna() & (sub["_exp_date"] >= today)]
    if sub.empty:
        return None, []

    nearest_exp = min(sub["_exp_date"].unique())
    exp_df = sub[sub["_exp_date"] == nearest_exp].copy()

    exp_df["_strike_raw"] = pd.to_numeric(exp_df["strike"], errors="coerce")
    atm = round(spot_price / step_size) * step_size
    target_strikes = {atm + (i * step_size) for i in range(-num_strikes, num_strikes + 1)}

    def match_strike(raw_s):
        if pd.isna(raw_s):
            return None
        if raw_s in target_strikes:
            return int(raw_s)
        if (raw_s / 100.0) in target_strikes:
            return int(raw_s / 100.0)
        return None

    exp_df["_strike_norm"] = exp_df["_strike_raw"].apply(match_strike)
    exp_df = exp_df[exp_df["_strike_norm"].notna()]

    contracts = []
    for _, r in exp_df.iterrows():
        sym = str(r["symbol"]).upper()
        opt_type = "CE" if sym.endswith("CE") else ("PE" if sym.endswith("PE") else None)
        if opt_type:
            contracts.append(
                {
                    "strike": int(r["_strike_norm"]),
                    "type": opt_type,
                    "symbol": str(r["symbol"]),
                    "token": str(r["token"]),
                    "exch": fo_exch,
                }
            )

    return nearest_exp.strftime("%d-%b-%Y"), contracts


def fetch_option_market_data(smart_api, contracts):
    results = {}
    if not smart_api or not contracts:
        return results

    if "session_oi_baseline" not in st.session_state:
        st.session_state["session_oi_baseline"] = {}
    baseline_map = st.session_state["session_oi_baseline"]

    by_exch = {}
    for c in contracts:
        by_exch.setdefault(c["exch"], []).append(c["token"])

    for exch, tokens in by_exch.items():
        unique_tokens = list(dict.fromkeys(tokens))
        batch_size = 50
        for i in range(0, len(unique_tokens), batch_size):
            batch = unique_tokens[i : i + batch_size]
            try:
                resp = smart_api.getMarketData("FULL", {exch: batch})
                fetched = resp.get("data", {}).get("fetched", []) if isinstance(resp, dict) else []
                for item in fetched:
                    tok = str(item.get("symbolToken", ""))
                    if tok:
                        ltp_v = safe_float(item.get("ltp"))
                        oi_v = safe_float(item.get("opnInterest"))
                        prev_oi_v = safe_float(item.get("prevOpenInterest"))
                        vol_v = safe_float(item.get("tradeVolume"))

                        chg_oi_v = None
                        if oi_v is not None and prev_oi_v is not None:
                            chg_oi_v = oi_v - prev_oi_v
                        elif oi_v is not None:
                            if tok not in baseline_map:
                                baseline_map[tok] = oi_v
                            chg_oi_v = oi_v - baseline_map[tok]

                        results[tok] = {
                            "ltp": ltp_v,
                            "oi": oi_v,
                            "chg_oi": chg_oi_v,
                            "vol": vol_v,
                        }
            except Exception:
                pass
            time.sleep(0.15)

    return results


def build_option_chain_df(spot_price, step_size, contracts, market_map, num_strikes=50):
    cols = [
        "Call OI",
        "Call Chg OI",
        "Call Vol",
        "Call LTP",
        "Strike",
        "Put LTP",
        "Put Vol",
        "Put Chg OI",
        "Put OI",
    ]
    if spot_price is None:
        return pd.DataFrame(columns=cols)

    atm = int(round(spot_price / step_size) * step_size)
    strikes = [int(atm + (i * step_size)) for i in range(-num_strikes, num_strikes + 1)]

    lookup = {}
    for c in contracts:
        lookup[(c["strike"], c["type"])] = market_map.get(c["token"], {})

    rows = []
    for k in strikes:
        ce = lookup.get((k, "CE"), {})
        pe = lookup.get((k, "PE"), {})
        rows.append(
            {
                "Call OI": ce.get("oi") if ce.get("oi") is not None else np.nan,
                "Call Chg OI": ce.get("chg_oi") if ce.get("chg_oi") is not None else np.nan,
                "Call Vol": ce.get("vol") if ce.get("vol") is not None else np.nan,
                "Call LTP": ce.get("ltp") if ce.get("ltp") is not None else np.nan,
                "Strike": k,
                "Put LTP": pe.get("ltp") if pe.get("ltp") is not None else np.nan,
                "Put Vol": pe.get("vol") if pe.get("vol") is not None else np.nan,
                "Put Chg OI": pe.get("chg_oi") if pe.get("chg_oi") is not None else np.nan,
                "Put OI": pe.get("oi") if pe.get("oi") is not None else np.nan,
            }
        )
    return pd.DataFrame(rows)


def fmt_val(val, suffix=""):
    if val is None:
        return "N/A"
    return f"{val}{suffix}"


def main():
    st.title("My AI Trading Brain")

    c_top1, c_top2, c_top3 = st.columns([2, 1, 1])
    with c_top1:
        smart_api, status_msg = get_smartapi_client()
        st.caption(f"SmartAPI Status: **{status_msg}**")
    with c_top2:
        auto_refresh = st.toggle("15s Auto Refresh", value=False)
    with c_top3:
        if st.button("Refresh Now"):
            st.cache_resource.clear()
            st.cache_data.clear()
            st.rerun()

    st.divider()

    st.subheader("1. Market Indices")
    quotes = [get_index_quote(smart_api, cfg, status_msg) for cfg in INDEX_CONFIG]
    for row_start in range(0, len(quotes), 3):
        cols = st.columns(3)
        for idx, q in enumerate(quotes[row_start : row_start + 3]):
            with cols[idx]:
                ltp_txt = fmt_val(q["ltp"])
                chg_txt = f"{q['chg_pct']:+.2f}%" if q["chg_pct"] is not None else "N/A"
                st.metric(q["name"], ltp_txt, chg_txt if q["chg_pct"] is not None else None)
                st.caption(f"Prev Close: {fmt_val(q['prev_close'])}")

    st.divider()

    index_names = [c["name"] for c in INDEX_CONFIG]
    selected_name = st.selectbox("Select Index", index_names, index=0)
    selected_cfg = next(c for c in INDEX_CONFIG if c["name"] == selected_name)
    sel_q = next(q for q in quotes if q["name"] == selected_name)

    st.subheader(f"2. Price Levels & Support / Resistance — {selected_name}")
    p1, p2, p3, p4, p5 = st.columns(5)
    p1.metric("LTP", fmt_val(sel_q["ltp"]))
    p2.metric("Prev Close", fmt_val(sel_q["prev_close"]))
    p3.metric("Open", fmt_val(sel_q["open"]))
    p4.metric("Day High", fmt_val(sel_q["day_high"]))
    p5.metric("Day Low", fmt_val(sel_q["day_low"]))

    sr1, sr2, sr3, sr4 = st.columns(4)
    sr1.metric("Support 1 (S1)", sel_q["s1"])
    sr2.metric("Support 2 (S2)", sel_q["s2"])
    sr3.metric("Resistance 1 (R1)", sel_q["r1"])
    sr4.metric("Resistance 2 (R2)", sel_q["r2"])

    st.divider()

    scrip_df = load_scrip_master()
    oc_df = pd.DataFrame()
    expiry_label = None
    pcr_val = "N/A"
    max_pain_val = "N/A"
    writing_val = "N/A"
    buildup_val = "N/A"
    strikes_range = 50

    if selected_cfg["has_oc"] and sel_q["ltp"] is not None and not scrip_df.empty:
        expiry_label, contracts = get_option_contracts(
            scrip_df,
            selected_cfg["fo_exch"],
            selected_cfg["fo_name"],
            sel_q["ltp"],
            selected_cfg["step"],
            num_strikes=strikes_range,
        )
        market_map = fetch_option_market_data(smart_api, contracts)
        oc_df = build_option_chain_df(
            sel_q["ltp"],
            selected_cfg["step"],
            contracts,
            market_map,
            num_strikes=strikes_range,
        )
        if not oc_df.empty:
            total_call_oi = oc_df["Call OI"].sum(skipna=True)
            total_put_oi = oc_df["Put OI"].sum(skipna=True)
            if total_call_oi > 0:
                pcr_val = round(total_put_oi / total_call_oi, 2)
            max_pain_val = calculate_max_pain(oc_df)

            total_call_chg_oi = oc_df["Call Chg OI"].sum(skipna=True) if oc_df["Call Chg OI"].notna().any() else None
            total_put_chg_oi = oc_df["Put Chg OI"].sum(skipna=True) if oc_df["Put Chg OI"].notna().any() else None
            writing_val = classify_writing(total_call_chg_oi, total_put_chg_oi)

            net_oi_chg_val = None
            if total_call_chg_oi is not None or total_put_chg_oi is not None:
                net_oi_chg_val = (total_call_chg_oi or 0.0) + (total_put_chg_oi or 0.0)

            net_oi_chg_pct = None
            prev_total_oi = (total_call_oi + total_put_oi) - (net_oi_chg_val or 0.0)
            if net_oi_chg_val is not None and prev_total_oi > 0:
                net_oi_chg_pct = (net_oi_chg_val / prev_total_oi) * 100.0

            buildup_val = classify_buildup(sel_q["chg_pct"], net_oi_chg_val, net_oi_chg_pct)

    st.subheader(f"3. PCR, Max Pain, Call/Put Writing & Buildup — {selected_name}")
    d1, d2, d3, d4 = st.columns(4)
    d1.metric("PCR", str(pcr_val))
    d2.metric("Max Pain", str(max_pain_val))
    d3.metric("Writing", str(writing_val))
    d4.metric("Buildup", str(buildup_val))

    st.divider()

    exp_text = f" (Expiry: {expiry_label})" if expiry_label else ""
    st.subheader(f"4. Option Chain — {selected_name}{exp_text}")
    if not selected_cfg["has_oc"]:
        st.info("Option chain not applicable for this index.")
    elif sel_q["ltp"] is None:
        st.info("Spot LTP unavailable.")
    else:
        st.dataframe(oc_df.fillna("N/A"), use_container_width=True, hide_index=True)

    st.divider()

    with st.expander("5. Scrip Master Symbol / Token Lookup (Check GIFT Nifty / Dow Jones)"):
        query_kw = st.text_input("Search symbol or name in OpenAPIScripMaster", value="GIFT")
        if not scrip_df.empty and query_kw.strip():
            found_df = search_scrip_tokens(scrip_df, query_kw)
            if found_df.empty:
                st.caption(f"No matching contract found for '{query_kw}' in OpenAPIScripMaster.")
            else:
                st.dataframe(found_df, use_container_width=True, hide_index=True)
        elif scrip_df.empty:
            st.caption("Scrip Master not loaded.")

    if auto_refresh:
        time.sleep(15)
        st.rerun()


if __name__ == "__main__":
    main()
