import datetime
import json
import math
import os
import time
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import pyotp
import requests
import streamlit as st
import streamlit.components.v1 as components
from SmartApi import SmartConnect

st.set_page_config(
    page_title="My AI Trading Brain",
    layout="wide",
    initial_sidebar_state="collapsed",
)

IST = ZoneInfo("Asia/Kolkata")
SCRIP_MASTER_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
TRADE_LOG_FILE = "paper_trades_log.json"
DEFAULT_STARTING_CAPITAL = 100000.0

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


def load_trade_log():
    default_state = {
        "starting_capital": DEFAULT_STARTING_CAPITAL,
        "capital": DEFAULT_STARTING_CAPITAL,
        "open_pos": None,
        "history": [],
        "last_oi": {},
        "updated_at": None,
    }
    if not os.path.exists(TRADE_LOG_FILE):
        return default_state
    try:
        with open(TRADE_LOG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            hist = data.get("history", [])
            if not isinstance(hist, list):
                hist = []
            hist_pnl = round(sum(float(item.get("pnl", 0.0) or 0.0) for item in hist if isinstance(item, dict)), 2)
            raw_start = data.get("starting_capital")
            raw_cap = data.get("capital")

            start_cap = float(raw_start) if raw_start is not None else DEFAULT_STARTING_CAPITAL
            curr_cap = round(float(raw_cap), 2) if raw_cap is not None else round(start_cap + hist_pnl, 2)

            return {
                "starting_capital": round(start_cap, 2),
                "capital": curr_cap,
                "open_pos": data.get("open_pos"),
                "history": hist,
                "last_oi": data.get("last_oi", {}),
                "updated_at": data.get("updated_at"),
            }
    except Exception:
        pass
    return default_state


def save_trade_log(state_data):
    state_data["updated_at"] = datetime.datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    try:
        with open(TRADE_LOG_FILE, "w", encoding="utf-8") as f:
            json.dump(state_data, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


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
        now = datetime.datetime.now(IST)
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


@st.cache_data(ttl=60)
def get_intraday_candles_cached(_status_key, exch, token):
    smart_api, _ = get_smartapi_client()
    if not smart_api or not token:
        return []
    try:
        now = datetime.datetime.now(IST)
        to_dt = now.strftime("%Y-%m-%d %H:%M")
        from_dt = (now - datetime.timedelta(days=3)).strftime("%Y-%m-%d %H:%M")
        params = {
            "exchange": exch,
            "symboltoken": str(token),
            "interval": "FIVE_MINUTE",
            "fromdate": from_dt,
            "todate": to_dt,
        }
        resp = smart_api.getCandleData(params)
        raw = resp.get("data") if isinstance(resp, dict) else None
        if not raw:
            return []
        parsed = []
        for row in raw[-32:]:
            if len(row) >= 5:
                o_v = safe_float(row[1])
                h_v = safe_float(row[2])
                l_v = safe_float(row[3])
                c_v = safe_float(row[4])
                if None not in (o_v, h_v, l_v, c_v):
                    parsed.append({
                        "time": str(row[0])[11:16],
                        "open": o_v,
                        "high": h_v,
                        "low": l_v,
                        "close": c_v,
                    })
        return parsed
    except Exception:
        return []


def render_candle_chart(candles, title_label, sel_q):
    if not candles:
        st.info("इंट्राडे कैंडल डेटा अभी उपलब्ध नहीं है।")
        return

    c_json = json.dumps(candles)
    levels_payload = {
        "r2": sel_q.get("r2_num"),
        "r1": sel_q.get("r1_num"),
        "s1": sel_q.get("s1_num"),
        "s2": sel_q.get("s2_num"),
        "ltp": sel_q.get("ltp"),
    }
    l_json = json.dumps(levels_payload)

    html_chart = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <style>
        body {{ margin: 0; background: #070b14; color: #ffffff; font-family: system-ui, -apple-system, sans-serif; }}
        .box {{ border: 1.5px solid #475569; border-radius: 12px; padding: 10px; background: #0a0f1d; }}
        .top {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 6px; margin-bottom: 8px; }}
        .title {{ font-size: 15px; font-weight: 800; color: #ffffff; }}
        .legend {{ display: flex; flex-wrap: wrap; gap: 8px; font-size: 11.5px; font-weight: 800; }}
        .tag-r2 {{ color: #fb7185; }}
        .tag-r1 {{ color: #fb923c; }}
        .tag-s1 {{ color: #34d399; }}
        .tag-s2 {{ color: #38bdf8; }}
        canvas {{ width: 100%; height: 270px; display: block; }}
      </style>
    </head>
    <body>
      <div class="box">
        <div class="top">
          <div class="title">{title_label} (5m Candles + S1/S2 &amp; R1/R2 Lines)</div>
          <div class="legend">
            <span class="tag-r2">━ R2: {sel_q.get("r2")}</span>
            <span class="tag-r1">━ R1: {sel_q.get("r1")}</span>
            <span class="tag-s1">━ S1: {sel_q.get("s1")}</span>
            <span class="tag-s2">━ S2: {sel_q.get("s2")}</span>
          </div>
        </div>
        <canvas id="ch"></canvas>
      </div>
      <script>
        const data = {c_json};
        const lv = {l_json};
        const canvas = document.getElementById("ch");
        const ctx = canvas.getContext("2d");

        function drawChart() {{
          const rect = canvas.getBoundingClientRect();
          canvas.width = rect.width;
          canvas.height = rect.height;
          ctx.clearRect(0, 0, canvas.width, canvas.height);

          const allPrices = [];
          data.forEach(d => {{ allPrices.push(d.high, d.low); }});
          [lv.r2, lv.r1, lv.s1, lv.s2, lv.ltp].forEach(v => {{
            if (typeof v === "number" && !isNaN(v)) allPrices.push(v);
          }});

          const rawMax = Math.max(...allPrices);
          const rawMin = Math.min(...allPrices);
          const padVal = Math.max((rawMax - rawMin) * 0.06, 8);
          const maxP = rawMax + padVal;
          const minP = rawMin - padVal;
          const span = Math.max(maxP - minP, 1);

          const padL = 8, padR = 76, padT = 14, padB = 24;
          const w = canvas.width - padL - padR;
          const h = canvas.height - padT - padB;
          const yPos = p => padT + ((maxP - p) / span) * h;

          // हल्की बैकग्राउंड ग्रिड
          ctx.strokeStyle = "#1e293b";
          ctx.lineWidth = 1;
          for (let g = 0; g <= 4; g++) {{
            const gy = padT + (g / 4) * h;
            ctx.beginPath();
            ctx.moveTo(padL, gy);
            ctx.lineTo(padL + w, gy);
            ctx.stroke();
            const priceLbl = (maxP - (g / 4) * span).toFixed(1);
            ctx.fillStyle = "#f1f5f9";
            ctx.font = "bold 11.5px sans-serif";
            ctx.fillText(priceLbl, padL + w + 6, gy + 4);
          }}

          // Support और Resistance की चारों सीधी रेखाएँ (S1, S2, R1, R2)
          const levelLines = [
            {{ key: "R2", val: lv.r2, color: "#fb7185", dash: [] }},
            {{ key: "R1", val: lv.r1, color: "#fb923c", dash: [6, 3] }},
            {{ key: "S1", val: lv.s1, color: "#34d399", dash: [6, 3] }},
            {{ key: "S2", val: lv.s2, color: "#38bdf8", dash: [] }},
          ];

          levelLines.forEach(item => {{
            if (typeof item.val === "number" && !isNaN(item.val)) {{
              const ly = yPos(item.val);
              ctx.save();
              ctx.strokeStyle = item.color;
              ctx.lineWidth = 2;
              ctx.setLineDash(item.dash);
              ctx.beginPath();
              ctx.moveTo(padL, ly);
              ctx.lineTo(padL + w, ly);
              ctx.stroke();
              ctx.restore();

              // बाईं तरफ़ लेबल बैज (R2 / R1 / S1 / S2)
              const tagTxt = item.key + " " + item.val.toFixed(1);
              ctx.font = "bold 11px sans-serif";
              const tw = ctx.measureText(tagTxt).width + 8;
              ctx.fillStyle = item.color;
              ctx.fillRect(padL + 4, ly - 15, tw, 15);
              ctx.fillStyle = "#050811";
              ctx.fillText(tagTxt, padL + 8, ly - 4);
            }}
          }});

          // कैंडलस्टिक बनाना
          const stepX = w / Math.max(data.length, 1);
          const bodyW = Math.max(5, Math.min(13, stepX * 0.62));

          data.forEach((d, idx) => {{
            const cx = padL + idx * stepX + stepX / 2;
            const bull = d.close >= d.open;
            const col = bull ? "#22c55e" : "#ef4444";

            ctx.strokeStyle = col;
            ctx.lineWidth = 1.8;
            ctx.beginPath();
            ctx.moveTo(cx, yPos(d.high));
            ctx.lineTo(cx, yPos(d.low));
            ctx.stroke();

            const yO = yPos(d.open);
            const yC = yPos(d.close);
            const topY = Math.min(yO, yC);
            const bH = Math.max(2.5, Math.abs(yC - yO));

            ctx.fillStyle = col;
            ctx.fillRect(cx - bodyW / 2, topY, bodyW, bH);

            if (idx % 5 === 0 || idx === data.length - 1) {{
              ctx.fillStyle = "#ffffff";
              ctx.font = "bold 11px sans-serif";
              ctx.textAlign = "center";
              ctx.fillText(d.time, cx, padT + h + 16);
              ctx.textAlign = "left";
            }}
          }});

          // लाइव LTP की चमकीली पीली लाइन
          if (typeof lv.ltp === "number" && !isNaN(lv.ltp)) {{
            const yLtp = yPos(lv.ltp);
            ctx.save();
            ctx.strokeStyle = "#facc15";
            ctx.lineWidth = 1.6;
            ctx.setLineDash([3, 3]);
            ctx.beginPath();
            ctx.moveTo(padL, yLtp);
            ctx.lineTo(padL + w, yLtp);
            ctx.stroke();
            ctx.restore();

            ctx.fillStyle = "#facc15";
            ctx.fillRect(padL + w + 2, yLtp - 9, 72, 18);
            ctx.fillStyle = "#050811";
            ctx.font = "bold 11.5px sans-serif";
            ctx.fillText(lv.ltp.toFixed(1), padL + w + 6, yLtp + 4);
          }}
        }}
        drawChart();
        window.addEventListener("resize", drawChart);
      </script>
    </body>
    </html>
    """
    components.html(html_chart, height=318)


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

    s1_num = s2_num = r1_num = r2_num = None
    s1_str, s2_str, r1_str, r2_str = "N/A", "N/A", "N/A", "N/A"
    ref_h = day_high if day_high is not None else prev_high
    ref_l = day_low if day_low is not None else prev_low
    ref_c = prev_close if prev_close is not None else ltp
    if None not in (ref_h, ref_l, ref_c):
        pivot = (ref_h + ref_l + ref_c) / 3.0
        rng = ref_h - ref_l
        s1_num = round((2 * pivot) - ref_h, 2)
        r1_num = round((2 * pivot) - ref_l, 2)
        s2_num = round(pivot - rng, 2)
        r2_num = round(pivot + rng, 2)
        s1_str = f"{s1_num}"
        r1_str = f"{r1_num}"
        s2_str = f"{s2_num}"
        r2_str = f"{r2_num}"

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
        "s1_num": s1_num,
        "s2_num": s2_num,
        "r1_num": r1_num,
        "r2_num": r2_num,
    }


def get_option_contracts(scrip_df, fo_exch, fo_name, spot_price, step_size, num_strikes=12):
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

    today = datetime.datetime.now(IST).date()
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


def fetch_option_market_data(smart_api, contracts, persistent_oi_map=None):
    results = {}
    if not smart_api or not contracts:
        return results

    if persistent_oi_map is None:
        if "session_oi_baseline" not in st.session_state:
            st.session_state["session_oi_baseline"] = {}
        oi_tracker = st.session_state["session_oi_baseline"]
    else:
        oi_tracker = persistent_oi_map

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
                        if oi_v is not None and prev_oi_v not in (None, 0):
                            chg_oi_v = oi_v - prev_oi_v
                        elif oi_v is not None:
                            if tok in oi_tracker:
                                chg_oi_v = oi_v - oi_tracker[tok]
                            else:
                                chg_oi_v = 0.0
                            oi_tracker[tok] = oi_v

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


def build_option_chain_df(spot_price, step_size, contracts, market_map, num_strikes=12):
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


def render_option_chain_html(oc_df: pd.DataFrame):
    if oc_df.empty:
        st.info("Option chain data unavailable.")
        return

    clean_df = oc_df.fillna("N/A")
    headers = "".join(
        [
            f"<th style='padding:9px 8px;border-bottom:1.5px solid #64748b;color:#ffffff;font-size:13.5px;font-weight:800;text-align:right;'>{col}</th>"
            for col in clean_df.columns
        ]
    )
    rows_html = []
    for _, r in clean_df.iterrows():
        cells = []
        for col in clean_df.columns:
            val = r[col]
            if isinstance(val, float):
                txt = f"{val:,.2f}" if val % 1 != 0 else f"{int(val):,}"
            elif isinstance(val, int) and col != "Strike":
                txt = f"{val:,}"
            else:
                txt = str(val)
            is_strike = col == "Strike"
            color = "#38bdf8" if is_strike else "#ffffff"
            weight = "800" if is_strike else "700"
            cells.append(
                f"<td style='padding:8px 8px;border-bottom:1px solid #1e293b;color:{color};font-weight:{weight};font-size:13.5px;text-align:right;white-space:nowrap;'>{txt}</td>"
            )
        rows_html.append(f"<tr>{''.join(cells)}</tr>")

    html_table = f"""
    <div style="overflow-x:auto;background:#080d19;border:1.5px solid #475569;border-radius:12px;padding:10px;">
      <table style="width:100%;border-collapse:collapse;">
        <thead><tr>{headers}</tr></thead>
        <tbody>{''.join(rows_html)}</tbody>
      </table>
    </div>
    """
    st.markdown(html_table, unsafe_allow_html=True)


def fmt_val(val, suffix=""):
    if val is None:
        return "N/A"
    return f"{val}{suffix}"


def evaluate_8_agents(sel_q, pcr_val, max_pain_val, writing_val, buildup_val, oc_df, kill_switch, allow_after_hours=False):
    now_ist = datetime.datetime.now(IST)
    market_open = (now_ist.weekday() < 5) and (datetime.time(9, 15) <= now_ist.time() <= datetime.time(15, 30))
    can_trade_session = market_open or allow_after_hours

    ltp = sel_q.get("ltp")
    prev_close = sel_q.get("prev_close")
    open_p = sel_q.get("open")
    day_high = sel_q.get("day_high")
    day_low = sel_q.get("day_low")
    s1 = sel_q.get("s1_num")
    s2 = sel_q.get("s2_num")
    r1 = sel_q.get("r1_num")
    r2 = sel_q.get("r2_num")

    sess_status = "OPEN" if market_open else ("OVERRIDE" if allow_after_hours else "CLOSED")
    sess_detail = f"IST {now_ist.strftime('%H:%M:%S')} — {'लाइव मार्केट सत्र सक्रिय' if market_open else ('आफ्टर-आवर्स टेस्ट मोड सक्रिय' if allow_after_hours else 'बाज़ार बंद')}"

    if ltp is None:
        chart_status = "NO DATA"
        chart_detail = "LTP डेटा उपलब्ध नहीं।"
        trend_dir = "NEUTRAL"
    else:
        if prev_close is not None and ltp > prev_close and (open_p is None or ltp >= open_p):
            trend_dir = "BULLISH"
            chart_status = "BULLISH"
        elif prev_close is not None and ltp < prev_close and (open_p is None or ltp <= open_p):
            trend_dir = "BEARISH"
            chart_status = "BEARISH"
        else:
            trend_dir = "SIDEWAYS"
            chart_status = "RANGE"
        chart_detail = f"LTP: {ltp} | Open: {fmt_val(open_p)} | High: {fmt_val(day_high)} | Low: {fmt_val(day_low)} ({trend_dir})"

    max_call_strike = "N/A"
    max_put_strike = "N/A"
    if not oc_df.empty and oc_df["Call OI"].notna().any():
        idx_c = oc_df["Call OI"].idxmax()
        max_call_strike = int(oc_df.loc[idx_c, "Strike"])
    if not oc_df.empty and oc_df["Put OI"].notna().any():
        idx_p = oc_df["Put OI"].idxmax()
        max_put_strike = int(oc_df.loc[idx_p, "Strike"])

    if max_call_strike == "N/A" and max_put_strike == "N/A":
        oc_status = "N/A"
        oc_detail = "ऑप्शन चेन OI उपलब्ध नहीं।"
    else:
        oc_status = "LIVE"
        oc_detail = f"Max Call OI: {max_call_strike} | Max Put OI: {max_put_strike} | Writing: {writing_val}"

    if pcr_val == "N/A":
        pcr_status = "N/A"
        pcr_detail = "PCR / Max Pain उपलब्ध नहीं।"
    else:
        pcr_num = float(pcr_val)
        pcr_bias = "Bullish PCR" if pcr_num >= 1.0 else ("Bearish PCR" if pcr_num <= 0.85 else "Neutral PCR")
        pcr_status = "CAUTION" if pcr_num <= 0.70 else "ACTIVE"
        pcr_detail = f"PCR: {pcr_val} ({pcr_bias}) | Max Pain: {max_pain_val} | Buildup: {buildup_val}"

    if ltp is None or s1 is None or r1 is None:
        sr_status = "N/A"
        sr_detail = "S1/S2/R1/R2 स्तर उपलब्ध नहीं।"
    else:
        sr_status = "ACTIVE"
        sr_detail = f"S1: {sel_q['s1']} | S2: {sel_q['s2']} | R1: {sel_q['r1']} | R2: {sel_q['r2']}"

    if ltp is None or day_high is None or day_low is None:
        bo_status = "IDLE"
        bo_detail = "ब्रेकआउट निगरानी प्रतीक्षा में।"
    else:
        if r2 is not None and ltp >= r2:
            bo_status = "R2 BREAKOUT"
            bo_detail = f"R2 ({sel_q['r2']}) के ऊपर मजबूत ब्रेकआउट!"
        elif r1 is not None and ltp >= r1:
            bo_status = "R1 BREAKOUT"
            bo_detail = f"R1 ({sel_q['r1']}) के ऊपर ब्रेकआउट!"
        elif s2 is not None and ltp <= s2:
            bo_status = "S2 BREAKDOWN"
            bo_detail = f"S2 ({sel_q['s2']}) के नीचे मजबूत ब्रेकडाउन!"
        elif s1 is not None and ltp <= s1:
            bo_status = "S1 BREAKDOWN"
            bo_detail = f"S1 ({sel_q['s1']}) के नीचे ब्रेकडाउन!"
        else:
            bo_status = "WATCHING"
            bo_detail = f"S1 ({sel_q['s1']}) और R1 ({sel_q['r1']}) के बीच।"

    if buildup_val in ("Price Move (Flat OI)", "Flat / Neutral", "Unwinding / Neutral"):
        trap_status = "INFO"
        trap_detail = f"{buildup_val} — OI बदलाव कम/शून्य होने पर भी प्राइस ट्रेंड के आधार पर ट्रेड अनुमत।"
    elif buildup_val == "N/A":
        trap_status = "IDLE"
        trap_detail = "OI डेटा उपलब्ध नहीं।"
    else:
        trap_status = "CLEAR"
        trap_detail = f"संकेत सक्रिय: {buildup_val} | {writing_val}"

    setup_signal = "NONE"
    hold_reason = "असली सेटअप की प्रतीक्षा।"
    if kill_switch:
        hold_reason = "Emergency Kill Switch चालू है।"
    elif not can_trade_session:
        hold_reason = "मार्केट सत्र बंद है (09:15–15:30 IST से बाहर)।"
    elif ltp is None:
        hold_reason = "लाइव LTP उपलब्ध नहीं है।"
    else:
        pcr_num = float(pcr_val) if pcr_val != "N/A" else None
        bull_ok = (trend_dir == "BULLISH") and (pcr_num is None or pcr_num >= 0.90)
        bear_ok = (trend_dir == "BEARISH") and (pcr_num is None or pcr_num <= 1.15)
        if bull_ok:
            setup_signal = "BUY CE / BULLISH"
            hold_reason = f"BULLISH सेटअप कन्फर्म ({chart_detail} | PCR {pcr_val} | {writing_val})."
        elif bear_ok:
            setup_signal = "BUY PE / BEARISH"
            hold_reason = f"BEARISH सेटअप कन्फर्म ({chart_detail} | PCR {pcr_val} | {writing_val})."
        else:
            hold_reason = f"वर्तमान रुझान ({trend_dir}) और PCR ({pcr_val}) पर सेटअप नहीं बना।"

    if kill_switch:
        risk_status = "KILLED"
        risk_detail = "EMERGENCY STOP सक्रिय: नया ट्रेड बंद।"
    elif setup_signal == "NONE":
        risk_status = "STANDBY"
        risk_detail = hold_reason
    else:
        risk_status = "SIGNAL"
        risk_detail = f"असली सेटअप मिला: {setup_signal} @ {ltp} — {hold_reason}"

    agents = [
        {"key": "session", "title": "SessionGuard", "role": "Market Hours", "status": sess_status, "color": "#38bdf8", "detail": sess_detail},
        {"key": "chart", "title": "ChartPulse", "role": "Live Price Trend", "status": chart_status, "color": "#22c55e", "detail": chart_detail},
        {"key": "oc", "title": "OptionChain", "role": "Call/Put OI Walls", "status": oc_status, "color": "#a855f7", "detail": oc_detail},
        {"key": "pcr", "title": "PcrMaxPain", "role": "PCR & Max Pain", "status": pcr_status, "color": "#f59e0b", "detail": pcr_detail},
        {"key": "sr", "title": "SupportResist", "role": "S1/S2 & R1/R2", "status": sr_status, "color": "#06b6d4", "detail": sr_detail},
        {"key": "breakout", "title": "BreakoutWatch", "role": "Breakout / Breakdown", "status": bo_status, "color": "#60a5fa", "detail": bo_detail},
        {"key": "trap", "title": "TrapHunter", "role": "OI Filter (Non-Blocking)", "status": trap_status, "color": "#f43f5e", "detail": trap_detail},
        {"key": "risk", "title": "RiskAndPaper", "role": "Paper Engine + SL/TSL", "status": risk_status, "color": "#10b981", "detail": risk_detail},
    ]
    return agents, setup_signal, hold_reason


def render_agent_constellation(agents, selected_key):
    nodes_js = "["
    for idx, ag in enumerate(agents):
        angle = (idx / max(len(agents), 1)) * 2 * math.pi
        nx = 0.50 + 0.31 * (0.92 if idx % 2 == 0 else 1.0) * math.cos(angle)
        ny = 0.52 + 0.28 * math.sin(angle)
        is_sel = "true" if ag["key"] == selected_key else "false"
        nodes_js += (
            f'{{key:"{ag["key"]}", title:"{ag["title"]}", status:"{ag["status"]}", '
            f'color:"{ag["color"]}", x:{nx:.4f}, y:{ny:.4f}, selected:{is_sel}}},'
        )
    nodes_js += "]"

    html_code = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <style>
        body {{ margin: 0; background: radial-gradient(circle at 30% 25%, #111c36 0%, #060913 72%); color: #ffffff; font-family: Inter, system-ui, -apple-system, sans-serif; overflow: hidden; }}
        .wrap {{ position: relative; width: 100%; height: 390px; border: 1.5px solid #475569; border-radius: 14px; overflow: hidden; }}
        .header {{ position: absolute; top: 10px; left: 12px; z-index: 2; font-size: 13.5px; font-weight: 800; color: #ffffff; background: rgba(15, 23, 42, 0.92); padding: 6px 10px; border-radius: 8px; border: 1px solid #64748b; }}
        canvas {{ display: block; width: 100%; height: 100%; }}
      </style>
    </head>
    <body>
      <div class="wrap">
        <div class="header"><b>Agent Constellation</b> • 8 Live SmartAPI Agents</div>
        <canvas id="c"></canvas>
      </div>
      <script>
        const canvas = document.getElementById("c");
        const ctx = canvas.getContext("2d");
        const nodes = {nodes_js};
        function resize() {{
          const rect = canvas.parentElement.getBoundingClientRect();
          canvas.width = rect.width;
          canvas.height = rect.height;
        }}
        resize();
        window.addEventListener("resize", resize);
        let t = 0;
        function draw() {{
          t += 0.03;
          ctx.clearRect(0, 0, canvas.width, canvas.height);
          ctx.fillStyle = "rgba(203, 213, 225, 0.25)";
          for (let i = 0; i < 36; i++) {{
            const sx = ((i * 97 + t * 8) % canvas.width);
            const sy = ((i * 53) % canvas.height);
            ctx.beginPath();
            ctx.arc(sx, sy, 1.5, 0, Math.PI * 2);
            ctx.fill();
          }}
          const coords = nodes.map(n => ({{ ...n, px: n.x * canvas.width, py: n.y * canvas.height }}));
          for (let i = 0; i < coords.length; i++) {{
            for (let j = i + 1; j < coords.length; j++) {{
              if ((i + j) % 2 === 0 || coords[i].selected || coords[j].selected) {{
                ctx.strokeStyle = (coords[i].selected || coords[j].selected) ? "rgba(56, 189, 248, 0.65)" : "rgba(148, 163, 184, 0.28)";
                ctx.lineWidth = (coords[i].selected || coords[j].selected) ? 2.2 : 1.2;
                ctx.beginPath();
                ctx.moveTo(coords[i].px, coords[i].py);
                ctx.lineTo(coords[j].px, coords[j].py);
                ctx.stroke();
              }}
            }}
          }}
          coords.forEach((n, idx) => {{
            const pulse = 1 + 0.12 * Math.sin(t * 2.2 + idx);
            const baseR = n.selected ? 22 : 17;
            const r = baseR * pulse;
            const grad = ctx.createRadialGradient(n.px, n.py, 2, n.px, n.py, r * 2.1);
            grad.addColorStop(0, n.color + "BB");
            grad.addColorStop(1, n.color + "00");
            ctx.fillStyle = grad;
            ctx.beginPath();
            ctx.arc(n.px, n.py, r * 2.1, 0, Math.PI * 2);
            ctx.fill();
            ctx.fillStyle = n.color;
            ctx.beginPath();
            ctx.arc(n.px, n.py, r * 0.68, 0, Math.PI * 2);
            ctx.fill();
            if (n.selected) {{
              ctx.strokeStyle = "#ffffff";
              ctx.lineWidth = 2.5;
              ctx.beginPath();
              ctx.arc(n.px, n.py, r * 0.92, 0, Math.PI * 2);
              ctx.stroke();
            }}
            ctx.fillStyle = "#ffffff";
            ctx.font = "bold 13px sans-serif";
            ctx.textAlign = "center";
            ctx.fillText(n.title, n.px, n.py + r * 0.68 + 16);
            ctx.fillStyle = "#f1f5f9";
            ctx.font = "bold 11px sans-serif";
            ctx.fillText(n.status, n.px, n.py + r * 0.68 + 30);
          }});
          requestAnimationFrame(draw);
        }}
        draw();
      </script>
    </body>
    </html>
    """
    components.html(html_code, height=405)


def sync_paper_engine(selected_name, spot_ltp, setup_signal, kill_switch, trade_reason=""):
    state = load_trade_log()
    if "starting_capital" not in state:
        state["starting_capital"] = DEFAULT_STARTING_CAPITAL
    pos = state.get("open_pos")
    now_str = datetime.datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")

    if kill_switch and pos is not None:
        exit_p = spot_ltp if spot_ltp is not None else pos["entry"]
        pnl_pts = (exit_p - pos["entry"]) if pos["side"] == "BUY" else (pos["entry"] - exit_p)
        pnl_val = round(pnl_pts * pos["qty"], 2)
        state["capital"] = round(float(state["capital"]) + pnl_val, 2)
        state["history"].append({**pos, "exit": exit_p, "exit_time": now_str, "reason": "EMERGENCY KILL", "pnl": pnl_val})
        state["open_pos"] = None
        save_trade_log(state)
        return state

    if pos is not None and spot_ltp is not None:
        if pos["side"] == "BUY":
            if spot_ltp > pos["peak"]:
                pos["peak"] = spot_ltp
                pos["tsl"] = max(pos["tsl"], round(pos["peak"] - pos["sl_pts"], 2))
            if spot_ltp <= pos["tsl"]:
                pnl_val = round((spot_ltp - pos["entry"]) * pos["qty"], 2)
                state["capital"] = round(float(state["capital"]) + pnl_val, 2)
                state["history"].append({**pos, "exit": spot_ltp, "exit_time": now_str, "reason": "SL / TSL HIT", "pnl": pnl_val})
                state["open_pos"] = None
            elif spot_ltp >= pos["t2"]:
                pnl_val = round((spot_ltp - pos["entry"]) * pos["qty"], 2)
                state["capital"] = round(float(state["capital"]) + pnl_val, 2)
                state["history"].append({**pos, "exit": spot_ltp, "exit_time": now_str, "reason": "TARGET 2 HIT", "pnl": pnl_val})
                state["open_pos"] = None
            else:
                state["open_pos"] = pos
        else:
            if spot_ltp < pos["peak"]:
                pos["peak"] = spot_ltp
                pos["tsl"] = min(pos["tsl"], round(pos["peak"] + pos["sl_pts"], 2))
            if spot_ltp >= pos["tsl"]:
                pnl_val = round((pos["entry"] - spot_ltp) * pos["qty"], 2)
                state["capital"] = round(float(state["capital"]) + pnl_val, 2)
                state["history"].append({**pos, "exit": spot_ltp, "exit_time": now_str, "reason": "SL / TSL HIT", "pnl": pnl_val})
                state["open_pos"] = None
            elif spot_ltp <= pos["t2"]:
                pnl_val = round((pos["entry"] - spot_ltp) * pos["qty"], 2)
                state["capital"] = round(float(state["capital"]) + pnl_val, 2)
                state["history"].append({**pos, "exit": spot_ltp, "exit_time": now_str, "reason": "TARGET 2 HIT", "pnl": pnl_val})
                state["open_pos"] = None
            else:
                state["open_pos"] = pos

    if state.get("open_pos") is None and not kill_switch and spot_ltp is not None and setup_signal != "NONE":
        sl_pts = round(max(15.0, spot_ltp * 0.0012), 2)
        if "BULLISH" in setup_signal:
            state["open_pos"] = {
                "index": selected_name,
                "side": "BUY",
                "setup": setup_signal,
                "reason": trade_reason or f"BULLISH setup @ {spot_ltp}",
                "entry_time": now_str,
                "entry": spot_ltp,
                "peak": spot_ltp,
                "sl_pts": sl_pts,
                "sl": round(spot_ltp - sl_pts, 2),
                "tsl": round(spot_ltp - sl_pts, 2),
                "t1": round(spot_ltp + sl_pts * 1.5, 2),
                "t2": round(spot_ltp + sl_pts * 2.5, 2),
                "qty": 50,
            }
        elif "BEARISH" in setup_signal:
            state["open_pos"] = {
                "index": selected_name,
                "side": "SELL",
                "setup": setup_signal,
                "reason": trade_reason or f"BEARISH setup @ {spot_ltp}",
                "entry_time": now_str,
                "entry": spot_ltp,
                "peak": spot_ltp,
                "sl_pts": sl_pts,
                "sl": round(spot_ltp + sl_pts, 2),
                "tsl": round(spot_ltp + sl_pts, 2),
                "t1": round(spot_ltp - sl_pts * 1.5, 2),
                "t2": round(spot_ltp - sl_pts * 2.5, 2),
                "qty": 50,
            }

    save_trade_log(state)
    return state


def main():
    if "kill_switch" not in st.session_state:
        st.session_state.kill_switch = False

    st.markdown(
        """
        <style>
          .stApp { background-color: #050811; color: #ffffff; }
          h1, h2, h3, p, span, div, label, .stSelectbox label { color: #ffffff !important; }
          [data-testid="stMetricLabel"] { color: #f1f5f9 !important; font-size: 14px !important; font-weight: 800 !important; }
          [data-testid="stMetricValue"] { color: #ffffff !important; font-size: 23px !important; font-weight: 900 !important; }
          [data-testid="stMetricDelta"] { font-size: 14.5px !important; font-weight: 800 !important; }
          div[data-baseweb="select"] > div { background-color: #111827 !important; color: #ffffff !important; border-color: #64748b !important; font-weight: 700 !important; }
          div.stButton > button:not([kind="primary"]) { background-color: #1e293b !important; color: #ffffff !important; border: 1.5px solid #64748b !important; font-weight: 800 !important; }
          .idx-card { background: #0a1020; border: 1.5px solid #334155; border-radius: 12px; padding: 10px 12px; margin-bottom: 10px; }
          .agent-card, .full-metric-card { background: #0a1020; border: 1.5px solid #475569; border-radius: 14px; padding: 14px; margin-bottom: 12px; }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.title("🧠 My AI Trading Brain")
    c_top1, c_top2, c_top3 = st.columns([2, 1, 1])
    with c_top1:
        smart_api, status_msg = get_smartapi_client()
        st.markdown(f"<div style='font-size:14px;font-weight:700;color:#e2e8f0;'>SmartAPI Status: <span style='color:#22c55e;'>{status_msg}</span></div>", unsafe_allow_html=True)
    with c_top2:
        auto_refresh = st.toggle("15s Auto Refresh", value=False)
    with c_top3:
        if st.button("Refresh Now"):
            st.cache_resource.clear()
            st.cache_data.clear()
            st.rerun()

    kill_label = "🛑 KILL / EMERGENCY STOP" if not st.session_state.kill_switch else "✅ RESUME SYSTEM"
    if st.button(kill_label, type="primary", use_container_width=True):
        st.session_state.kill_switch = not st.session_state.kill_switch
        st.rerun()

    if st.session_state.kill_switch:
        st.error("EMERGENCY STOP ACTIVE: सभी नए पेपर-ट्रेड और ऑटो सिग्नल बंद हैं।")

    st.divider()
    st.subheader("1. Market Indices")
    quotes = [get_index_quote(smart_api, cfg, status_msg) for cfg in INDEX_CONFIG]
    for row_start in range(0, len(quotes), 3):
        cols = st.columns(3)
        for idx, q in enumerate(quotes[row_start : row_start + 3]):
            with cols[idx]:
                ltp_txt = fmt_val(q["ltp"])
                if q["chg_pct"] is not None:
                    chg_val = q["chg_pct"]
                    badge_bg = "rgba(34, 197, 94, 0.22)" if chg_val >= 0 else "rgba(239, 68, 68, 0.22)"
                    badge_fg = "#4ade80" if chg_val >= 0 else "#f87171"
                    arrow = "▲" if chg_val >= 0 else "▼"
                    chg_html = (
                        f"<span style='display:inline-block;background:{badge_bg};color:{badge_fg};"
                        f"padding:2px 8px;border-radius:999px;font-size:13px;font-weight:800;margin-top:4px;'>"
                        f"{arrow} {chg_val:+.2f}%</span>"
                    )
                else:
                    chg_html = (
                        "<span style='display:inline-block;background:rgba(148,163,184,0.2);color:#e2e8f0;"
                        "padding:2px 8px;border-radius:999px;font-size:13px;font-weight:800;margin-top:4px;'>N/A</span>"
                    )
                st.markdown(
                    f"""
                    <div class="idx-card">
                      <div style="font-size:13.5px;font-weight:800;color:#e2e8f0;">{q['name']}</div>
                      <div style="font-size:22px;font-weight:900;color:#ffffff;margin-top:2px;">{ltp_txt}</div>
                      <div>{chg_html}</div>
                      <div style="font-size:12.5px;font-weight:700;color:#cbd5e1;margin-top:5px;">Prev Close: {fmt_val(q['prev_close'])}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    st.divider()
    index_names = [c["name"] for c in INDEX_CONFIG]
    selected_name = st.selectbox("Select Index", index_names, index=0)
    selected_cfg = next(c for c in INDEX_CONFIG if c["name"] == selected_name)
    sel_q = next(q for q in quotes if q["name"] == selected_name)

    st.subheader(f"2. Price Levels, Candles & Support / Resistance — {selected_name}")
    p1, p2, p3, p4, p5 = st.columns(5)
    p1.metric("LTP", fmt_val(sel_q["ltp"]))
    p2.metric("Prev Close", fmt_val(sel_q["prev_close"]))
    p3.metric("Open", fmt_val(sel_q["open"]))
    p4.metric("Day High", fmt_val(sel_q["day_high"]))
    p5.metric("Day Low", fmt_val(sel_q["day_low"]))

    sr1, sr2, sr3, sr4 = st.columns(4)
    sr1.markdown(
        f'<div class="idx-card"><div style="color:#34d399;font-size:13px;font-weight:800;">Support 1 (S1)</div>'
        f'<div style="color:#ffffff;font-size:21px;font-weight:900;margin-top:2px;">{sel_q["s1"]}</div></div>',
        unsafe_allow_html=True,
    )
    sr2.markdown(
        f'<div class="idx-card"><div style="color:#38bdf8;font-size:13px;font-weight:800;">Support 2 (S2)</div>'
        f'<div style="color:#ffffff;font-size:21px;font-weight:900;margin-top:2px;">{sel_q["s2"]}</div></div>',
        unsafe_allow_html=True,
    )
    sr3.markdown(
        f'<div class="idx-card"><div style="color:#fb923c;font-size:13px;font-weight:800;">Resistance 1 (R1)</div>'
        f'<div style="color:#ffffff;font-size:21px;font-weight:900;margin-top:2px;">{sel_q["r1"]}</div></div>',
        unsafe_allow_html=True,
    )
    sr4.markdown(
        f'<div class="idx-card"><div style="color:#fb7185;font-size:13px;font-weight:800;">Resistance 2 (R2)</div>'
        f'<div style="color:#ffffff;font-size:21px;font-weight:900;margin-top:2px;">{sel_q["r2"]}</div></div>',
        unsafe_allow_html=True,
    )

    if selected_cfg.get("token"):
        candles_data = get_intraday_candles_cached(status_msg, selected_cfg["exch"], selected_cfg["token"])
        render_candle_chart(candles_data, selected_name, sel_q)

    st.divider()
    scrip_df = load_scrip_master()
    oc_df = pd.DataFrame()
    expiry_label = None
    pcr_val = "N/A"
    max_pain_val = "N/A"
    writing_val = "N/A"
    buildup_val = "N/A"
    strikes_range = 12

    persisted_state = load_trade_log()
    persistent_oi_map = persisted_state.get("last_oi", {})

    if selected_cfg["has_oc"] and sel_q["ltp"] is not None and not scrip_df.empty:
        expiry_label, contracts = get_option_contracts(
            scrip_df,
            selected_cfg["fo_exch"],
            selected_cfg["fo_name"],
            sel_q["ltp"],
            selected_cfg["step"],
            num_strikes=strikes_range,
        )
        market_map = fetch_option_market_data(smart_api, contracts, persistent_oi_map=persistent_oi_map)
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
    d1, d2 = st.columns(2)
    d1.metric("PCR", str(pcr_val))
    d2.metric("Max Pain", str(max_pain_val))
    w1, w2 = st.columns(2)
    w1.markdown(
        f'<div class="full-metric-card"><div style="color:#f1f5f9;font-size:14px;font-weight:800;">Writing</div>'
        f'<div style="color:#ffffff;font-size:19px;font-weight:900;margin-top:4px;">{writing_val}</div></div>',
        unsafe_allow_html=True,
    )
    w2.markdown(
        f'<div class="full-metric-card"><div style="color:#f1f5f9;font-size:14px;font-weight:800;">Buildup</div>'
        f'<div style="color:#ffffff;font-size:19px;font-weight:900;margin-top:4px;">{buildup_val}</div></div>',
        unsafe_allow_html=True,
    )

    st.divider()
    st.subheader(f"4. AI Agent Constellation & Paper Engine — {selected_name}")
    allow_after_hours = st.checkbox("बाज़ार बंद होने पर भी लाइव डेटा से पेपर-ट्रेड टेस्ट अनुमति दें", value=False)
    agents, setup_signal, hold_reason = evaluate_8_agents(
        sel_q,
        pcr_val,
        max_pain_val,
        writing_val,
        buildup_val,
        oc_df,
        st.session_state.kill_switch,
        allow_after_hours=allow_after_hours,
    )
    live_reason = (
        f"LTP {sel_q['ltp']} (Open {sel_q['open']}, PrevClose {sel_q['prev_close']}) | "
        f"PCR {pcr_val} | MaxPain {max_pain_val} | {writing_val} | {buildup_val} | "
        f"S1 {sel_q['s1']} / S2 {sel_q['s2']} | R1 {sel_q['r1']} / R2 {sel_q['r2']}"
    )
    state = sync_paper_engine(
        selected_name,
        sel_q["ltp"],
        setup_signal,
        st.session_state.kill_switch,
        trade_reason=live_reason,
    )
    state["last_oi"] = persistent_oi_map
    save_trade_log(state)

    sel_agent_title = st.selectbox("Inspect Agent:", [a["title"] for a in agents], index=1)
    active_agent = next(a for a in agents if a["title"] == sel_agent_title)

    ag_left, ag_right = st.columns([1.45, 1])
    with ag_left:
        render_agent_constellation(agents, active_agent["key"])
        st.markdown(
            f"""
            <div class="agent-card">
              <div style="font-size:18px;font-weight:900;color:{active_agent['color']};">
                {active_agent['title']} — <span style="color:#ffffff;">{active_agent['role']}</span>
              </div>
              <div style="font-size:15.5px;font-weight:700;color:#ffffff;margin-top:5px;">Status: <b>{active_agent['status']}</b></div>
              <div style="font-size:15.5px;font-weight:700;color:#ffffff;margin-top:6px;">{active_agent['detail']}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with ag_right:
        cap = float(state.get("capital", DEFAULT_STARTING_CAPITAL))
        start_cap = float(state.get("starting_capital", DEFAULT_STARTING_CAPITAL))
        realized_pnl = round(cap - start_cap, 2)
        pos = state.get("open_pos")
        live_pnl = 0.0
        if pos is not None and sel_q["ltp"] is not None:
            pts = (sel_q["ltp"] - pos["entry"]) if pos["side"] == "BUY" else (pos["entry"] - sel_q["ltp"])
            live_pnl = round(pts * pos["qty"], 2)

        cap_color = "#4ade80" if cap >= start_cap else "#f87171"
        realized_color = "#4ade80" if realized_pnl >= 0 else "#f87171"
        live_color = "#4ade80" if live_pnl >= 0 else "#f87171"

        st.markdown(
            f"""
            <div class="agent-card">
              <div style="font-size:14px;color:#f1f5f9;font-weight:900;letter-spacing:0.3px;">PAPER ACCOUNT (PERSISTENT ENGINE)</div>
              <div style="font-size:30px;font-weight:900;color:{cap_color};margin-top:5px;">₹{cap:,.2f}</div>
              <div style="font-size:16px;font-weight:800;color:#ffffff;margin-top:8px;">
                Net Realized P&amp;L: <span style="color:{realized_color};">₹{realized_pnl:+,.2f}</span> <span style="color:#e2e8f0;font-size:14px;">(Base ₹{start_cap:,.0f})</span>
              </div>
              <div style="font-size:16px;font-weight:800;color:#ffffff;margin-top:6px;">
                Live Unrealized P&amp;L: <span style="color:{live_color};">₹{live_pnl:+,.2f}</span>
              </div>
              <div style="font-size:13.5px;font-weight:700;color:#f1f5f9;margin-top:8px;">Last Sync: {state.get('updated_at') or 'N/A'}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if pos is None:
            st.markdown(
                f"""
                <div class="agent-card">
                  <div style="font-size:17px;font-weight:900;color:#38bdf8;">Paper Trade Engine — STANDBY</div>
                  <div style="font-size:15px;font-weight:700;color:#ffffff;margin-top:6px;line-height:1.55;">
                    कोई खुला पेपर-ट्रेड नहीं है।<br>
                    <b>स्थिति:</b> {hold_reason}
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f"""
                <div class="agent-card">
                  <div style="font-size:17px;font-weight:900;color:#4ade80;">ACTIVE PAPER TRADE ({pos['index']})</div>
                  <div style="font-size:15px;font-weight:700;color:#ffffff;margin-top:6px;line-height:1.65;">
                    <b>Setup:</b> {pos['setup']}<br>
                    <b>Entry:</b> {pos['entry']} ({pos.get('entry_time', '')})<br>
                    <b>SL / Trailing SL:</b> {pos['sl']} / {pos['tsl']}<br>
                    <b>Target 1 / Target 2:</b> {pos['t1']} / {pos['t2']}<br>
                    <b>ट्रेड लेने की वजह:</b> {pos.get('reason', 'N/A')}
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    if state["history"]:
        st.markdown("**Paper Trade History (Saved Log):**")
        st.dataframe(pd.DataFrame(state["history"]), use_container_width=True, hide_index=True)

    st.divider()
    exp_text = f" (Expiry: {expiry_label})" if expiry_label else ""
    st.subheader(f"5. Option Chain — {selected_name}{exp_text}")
    if not selected_cfg["has_oc"]:
        st.info("Option chain not applicable for this index.")
    elif sel_q["ltp"] is None:
        st.info("Spot LTP unavailable.")
    else:
        render_option_chain_html(oc_df)

    st.divider()
    with st.expander("6. Scrip Master Symbol / Token Lookup (Check GIFT Nifty / Dow Jones)"):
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
