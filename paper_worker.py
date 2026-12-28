import datetime
import json
import math
import os
import time
from zoneinfo import ZoneInfo
import pandas as pd
import pyotp
import requests
from SmartApi import SmartConnect

IST = ZoneInfo("Asia/Kolkata")
SCRIP_MASTER_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
TRADE_LOG_FILE = "paper_trades_log.json"
ACTIVE_STRATEGY_FILE = "active_strategy.json"
DEFAULT_STARTING_CAPITAL = 100000.0

INDEX_CONFIG = [
    {"name": "Nifty", "exch": "NSE", "fo_exch": "NFO", "fo_name": "NIFTY", "token": "99926000", "step": 50, "has_oc": True},
    {"name": "Bank Nifty", "exch": "NSE", "fo_exch": "NFO", "fo_name": "BANKNIFTY", "token": "99926009", "step": 100, "has_oc": True},
    {"name": "Sensex", "exch": "BSE", "fo_exch": "BFO", "fo_name": "SENSEX", "token": "99919000", "step": 100, "has_oc": True},
    {"name": "FinNifty", "exch": "NSE", "fo_exch": "NFO", "fo_name": "FINNIFTY", "token": "99926037", "step": 50, "has_oc": True},
    {"name": "Midcap Nifty", "exch": "NSE", "fo_exch": "NFO", "fo_name": "MIDCPNIFTY", "token": "99926074", "step": 25, "has_oc": True},
    {"name": "Bankex", "exch": "BSE", "fo_exch": "BFO", "fo_name": "BANKEX", "token": "99919012", "step": 100, "has_oc": False},
]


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


def load_active_strategy():
    default_strategy = {
        "strategy_name": "Default Momentum + PCR",
        "market_bias": "CONTEXT_BASED",
        "candles": [],
        "entry_rule": "",
        "stop_loss_rule": "",
        "target_rule": "",
        "risk_constraints": {"max_trades_per_day": 1, "max_lots": 1},
    }
    if not os.path.exists(ACTIVE_STRATEGY_FILE):
        return default_strategy
    try:
        with open(ACTIVE_STRATEGY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "raw_output" not in data:
            return {**default_strategy, **data}
    except Exception as e:
        print(f"Strategy load warning: {e}")
    return default_strategy


def load_trade_log():
    default_state = {
        "starting_capital": DEFAULT_STARTING_CAPITAL,
        "capital": DEFAULT_STARTING_CAPITAL,
        "open_pos": None,
        "history": [],
        "last_oi": {},
        "alert_state": {},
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
                "last_oi": data.get("last_oi", {}) if isinstance(data.get("last_oi"), dict) else {},
                "alert_state": data.get("alert_state", {}) if isinstance(data.get("alert_state"), dict) else {},
                "updated_at": data.get("updated_at"),
            }
    except Exception:
        pass
    return default_state


def save_trade_log(state_data):
    state_data["updated_at"] = datetime.datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    with open(TRADE_LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(state_data, f, indent=2, ensure_ascii=False)


def send_alert_message(text_msg):
    sent = False

    # 1. Telegram Bot API
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if tg_token and tg_chat_id:
        try:
            tg_url = f"https://api.telegram.org/bot{tg_token}/sendMessage"
            resp = requests.post(
                tg_url,
                json={"chat_id": tg_chat_id, "text": text_msg},
                timeout=12,
            )
            ok_json = False
            desc = ""
            try:
                body = resp.json()
                ok_json = bool(body.get("ok"))
                desc = str(body.get("description", ""))
            except Exception:
                desc = resp.text[:200]

            if resp.status_code < 300 and ok_json:
                sent = True
                print(f"Telegram sent OK (status={resp.status_code})")
            else:
                print(f"Telegram API error ({resp.status_code}, ok={ok_json}): {desc[:300]}")
        except Exception as e:
            print(f"Telegram error: {e}")
    else:
        print("Telegram skipped: TELEGRAM_BOT_TOKEN या TELEGRAM_CHAT_ID missing है।")

    # 2. Custom Webhook URL
    webhook_url = os.environ.get("ALERT_WEBHOOK_URL", "").strip()
    webhook_token = os.environ.get("ALERT_WEBHOOK_TOKEN", "").strip()
    if webhook_url:
        try:
            headers = {"Content-Type": "application/json"}
            if webhook_token:
                headers["Authorization"] = f"Bearer {webhook_token}"
            payload = {
                "text": text_msg,
                "message": text_msg,
                "source": "My AI Trading Brain",
                "timestamp": datetime.datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST"),
            }
            resp = requests.post(webhook_url, json=payload, headers=headers, timeout=12)
            if resp.status_code < 300:
                sent = True
            else:
                print(f"Webhook error ({resp.status_code}): {resp.text[:300]}")
        except Exception as e:
            print(f"Webhook error: {e}")

    # 3. WhatsApp Cloud API
    wa_token = os.environ.get("WHATSAPP_TOKEN", "").strip()
    wa_phone_id = os.environ.get("WHATSAPP_PHONE_ID", "").strip()
    wa_to = os.environ.get("WHATSAPP_TO", "").strip()
    if wa_token and wa_phone_id and wa_to:
        try:
            url = f"https://graph.facebook.com/v21.0/{wa_phone_id}/messages"
            headers = {
                "Authorization": f"Bearer {wa_token}",
                "Content-Type": "application/json",
            }
            body = {
                "messaging_product": "whatsapp",
                "to": wa_to,
                "type": "text",
                "text": {"body": text_msg},
            }
            resp = requests.post(url, json=body, headers=headers, timeout=12)
            if resp.status_code < 300:
                sent = True
            else:
                print(f"WhatsApp API error ({resp.status_code}): {resp.text[:300]}")
        except Exception as e:
            print(f"WhatsApp API error: {e}")

    return sent


def get_smart_client():
    api_key = os.environ.get("ANGEL_API_KEY", "").strip()
    client_code = os.environ.get("ANGEL_CLIENT_CODE", "").strip()
    mpin = os.environ.get("ANGEL_MPIN", "").strip()
    totp_secret = os.environ.get("ANGEL_TOTP_SECRET", "").strip()
    if not all([api_key, client_code, mpin, totp_secret]):
        raise RuntimeError("Missing Angel SmartAPI environment secrets.")
    client = SmartConnect(api_key=api_key)
    totp = pyotp.TOTP(totp_secret).now()
    session = client.generateSession(client_code, mpin, totp)
    if not session or not session.get("status"):
        raise RuntimeError(f"SmartAPI login failed: {session}")
    return client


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


def get_prev_day_ohlc(client, exch, token):
    try:
        now = datetime.datetime.now(IST)
        params = {
            "exchange": exch,
            "symboltoken": str(token),
            "interval": "ONE_DAY",
            "fromdate": (now - datetime.timedelta(days=12)).strftime("%Y-%m-%d %H:%M"),
            "todate": now.strftime("%Y-%m-%d %H:%M"),
        }
        resp = client.getCandleData(params)
        candles = resp.get("data") if isinstance(resp, dict) else None
        if candles:
            today_str = now.strftime("%Y-%m-%d")
            last_c = candles[-1]
            prev_c = candles[-2] if (len(candles) >= 2 and str(last_c[0]).startswith(today_str)) else last_c
            return safe_float(prev_c[2]), safe_float(prev_c[3])
    except Exception:
        pass
    return None, None


def get_quote_and_levels(client, cfg):
    ltp = open_p = day_high = day_low = prev_close = None
    try:
        q = client.ltpData(
            cfg["exch"],
            cfg["name"] if cfg["exch"] == "BSE" else ("Nifty 50" if cfg["name"] == "Nifty" else cfg["name"]),
            str(cfg["token"]),
        )
        if isinstance(q, dict) and q.get("status") and q.get("data"):
            d = q["data"]
            ltp = safe_float(d.get("ltp"))
            open_p = safe_float(d.get("open"))
            day_high = safe_float(d.get("high"))
            day_low = safe_float(d.get("low"))
            prev_close = safe_float(d.get("close"))
    except Exception:
        pass

    prev_high, prev_low = get_prev_day_ohlc(client, cfg["exch"], cfg["token"])
    ref_h = day_high if day_high is not None else prev_high
    ref_l = day_low if day_low is not None else prev_low
    ref_c = prev_close if prev_close is not None else ltp

    s1 = s2 = r1 = r2 = None
    if None not in (ref_h, ref_l, ref_c):
        pivot = (ref_h + ref_l + ref_c) / 3.0
        rng = ref_h - ref_l
        s1 = round((2 * pivot) - ref_h, 2)
        r1 = round((2 * pivot) - ref_l, 2)
        s2 = round(pivot - rng, 2)
        r2 = round(pivot + rng, 2)

    chg_pct = round(((ltp - prev_close) / prev_close) * 100, 2) if (ltp is not None and prev_close not in (None, 0)) else None
    return {
        "name": cfg["name"],
        "ltp": ltp,
        "open": open_p,
        "day_high": day_high,
        "day_low": day_low,
        "prev_close": prev_close,
        "chg_pct": chg_pct,
        "s1": s1,
        "s2": s2,
        "r1": r1,
        "r2": r2,
    }


def analyze_option_chain(client, scrip_df, cfg, spot_ltp, oi_tracker):
    if not cfg["has_oc"] or spot_ltp is None or scrip_df.empty:
        return "N/A", "N/A", "N/A"
    needed = {"exch_seg", "name", "symbol", "token", "expiry", "strike"}
    if not needed.issubset(set(scrip_df.columns)):
        return "N/A", "N/A", "N/A"

    sub = scrip_df[(scrip_df["exch_seg"] == cfg["fo_exch"]) & (scrip_df["name"] == cfg["fo_name"])].copy()
    if sub.empty:
        return "N/A", "N/A", "N/A"

    today = datetime.datetime.now(IST).date()
    sub["_exp"] = sub["expiry"].apply(parse_expiry_date)
    sub = sub[sub["_exp"].notna() & (sub["_exp"] >= today)]
    if sub.empty:
        return "N/A", "N/A", "N/A"

    nearest_exp = min(sub["_exp"].unique())
    exp_df = sub[sub["_exp"] == nearest_exp].copy()
    exp_df["_s_raw"] = pd.to_numeric(exp_df["strike"], errors="coerce")
    atm = int(round(spot_ltp / cfg["step"]) * cfg["step"])
    targets = {atm + (i * cfg["step"]) for i in range(-8, 9)}

    def norm_s(v):
        if pd.isna(v):
            return None
        if v in targets:
            return int(v)
        if (v / 100.0) in targets:
            return int(v / 100.0)
        return None

    exp_df["_s_norm"] = exp_df["_s_raw"].apply(norm_s)
    exp_df = exp_df[exp_df["_s_norm"].notna()]

    tokens = []
    meta = {}
    for _, r in exp_df.iterrows():
        sym = str(r["symbol"]).upper()
        otype = "CE" if sym.endswith("CE") else ("PE" if sym.endswith("PE") else None)
        if otype:
            tok = str(r["token"])
            tokens.append(tok)
            meta[tok] = otype

    unique_tokens = list(dict.fromkeys(tokens))
    if not unique_tokens:
        return "N/A", "N/A", "N/A"

    total_call_oi = total_put_oi = 0.0
    total_call_chg = total_put_chg = 0.0

    for i in range(0, len(unique_tokens), 50):
        batch = unique_tokens[i : i + 50]
        try:
            resp = client.getMarketData("FULL", {cfg["fo_exch"]: batch})
            fetched = resp.get("data", {}).get("fetched", []) if isinstance(resp, dict) else []
            for item in fetched:
                tok = str(item.get("symbolToken", ""))
                otype = meta.get(tok)
                if not otype:
                    continue
                oi_v = safe_float(item.get("opnInterest")) or 0.0
                prev_oi_v = safe_float(item.get("prevOpenInterest"))
                if prev_oi_v not in (None, 0):
                    chg_v = oi_v - prev_oi_v
                else:
                    chg_v = (oi_v - oi_tracker[tok]) if tok in oi_tracker else 0.0
                    oi_tracker[tok] = oi_v

                if otype == "CE":
                    total_call_oi += oi_v
                    total_call_chg += chg_v
                else:
                    total_put_oi += oi_v
                    total_put_chg += chg_v
        except Exception:
            pass
        time.sleep(0.1)

    pcr_val = round(total_put_oi / total_call_oi, 2) if total_call_oi > 0 else "N/A"
    if abs(total_call_chg) < 1 and abs(total_put_chg) < 1:
        writing = "Flat / No Fresh Writing"
    elif total_put_chg > total_call_chg and total_put_chg > 0:
        writing = "Put Writing"
    elif total_call_chg > total_put_chg and total_call_chg > 0:
        writing = "Call Writing"
    else:
        writing = "Balanced / Mixed"

    return str(pcr_val), writing, f"CE_Chg:{total_call_chg:.0f}|PE_Chg:{total_put_chg:.0f}"


def check_level_proximity(ltp, q):
    if ltp is None:
        return None
    for label in ("R2", "R1", "S1", "S2"):
        lvl = q.get(label.lower())
        if lvl is not None and abs(ltp - lvl) <= max(8.0, ltp * 0.0005):
            return f"NEAR_{label}_{lvl}"
    return "CLEAR"


def run_cycle():
    now_ist = datetime.datetime.now(IST)
    market_open = (now_ist.weekday() < 5) and (datetime.time(9, 15) <= now_ist.time() <= datetime.time(15, 30))

    if os.environ.get("TELEGRAM_TEST_PING", "").strip() == "1":
        send_alert_message(f"🔔 Test Ping ({now_ist.strftime('%Y-%m-%d %H:%M:%S IST')})")

    strategy = load_active_strategy()
    strategy_name = str(strategy.get("strategy_name") or "Default Momentum + PCR")
    risk_cfg = strategy.get("risk_constraints") if isinstance(strategy.get("risk_constraints"), dict) else {}
    max_trades_per_day = int(risk_cfg.get("max_trades_per_day") or 1)
    default_qty = 50

    state = load_trade_log()
    oi_tracker = state.get("last_oi", {})
    alert_state = state.get("alert_state", {})

    if not market_open:
        state["updated_at"] = now_ist.strftime("%Y-%m-%d %H:%M:%S IST")
        save_trade_log(state)
        print(f"Market closed at {state['updated_at']}. Skipping alerts and trades.")
        return

    client = get_smart_client()
    scrip_df = load_scrip_master()

    today_str = now_ist.strftime("%Y-%m-%d")
    today_trades = sum(
        1 for item in state.get("history", [])
        if isinstance(item, dict) and str(item.get("exit_time", "")).startswith(today_str)
    ) + (1 if isinstance(state.get("open_pos"), dict) else 0)

    for cfg in INDEX_CONFIG:
        q = get_quote_and_levels(client, cfg)
        ltp = q["ltp"]
        pcr_val, writing_val, _ = analyze_option_chain(client, scrip_df, cfg, ltp, oi_tracker)
        prox = check_level_proximity(ltp, q)

        prev_rec = alert_state.get(cfg["name"], {})
        prev_writing = prev_rec.get("writing")
        prev_prox = prev_rec.get("prox")

        if writing_val != "N/A" and prev_writing and writing_val != prev_writing:
            send_alert_message(
                f"📊 Writing Change [{cfg['name']}] ({strategy_name})\n"
                f"LTP: {ltp} ({q['chg_pct']}%)\n"
                f"Writing: {prev_writing} ➔ {writing_val} | PCR: {pcr_val}\n"
                f"S1/S2: {q['s1']} / {q['s2']} | R1/R2: {q['r1']} / {q['r2']}"
            )

        if prox and prox != "CLEAR" and prox != prev_prox:
            send_alert_message(
                f"🎯 Level Alert [{cfg['name']}] ({strategy_name})\n"
                f"Status: {prox}\n"
                f"LTP: {ltp} | S1/S2: {q['s1']} / {q['s2']} | R1/R2: {q['r1']} / {q['r2']}"
            )

        if ltp is not None and q["prev_close"] is not None:
            pos = state.get("open_pos")
            if pos and pos.get("index") == cfg["name"]:
                if pos["side"] == "BUY":
                    if ltp > pos["peak"]:
                        pos["peak"] = ltp
                        pos["tsl"] = max(pos["tsl"], round(pos["peak"] - pos["sl_pts"], 2))
                    if ltp <= pos["tsl"] or ltp >= pos["t2"]:
                        exit_reason = "TARGET 2 HIT" if ltp >= pos["t2"] else "SL / TSL HIT"
                        pnl_val = round((ltp - pos["entry"]) * pos["qty"], 2)
                        state["capital"] = round(float(state["capital"]) + pnl_val, 2)
                        state["history"].append({
                            **pos,
                            "exit": ltp,
                            "exit_time": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                            "reason": exit_reason,
                            "pnl": pnl_val,
                        })
                        state["open_pos"] = None
                        send_alert_message(
                            f"❌ Trade Closed [{cfg['name']}] — {exit_reason}\n"
                            f"Exit: {ltp} | P&L: ₹{pnl_val:+,.2f} | Capital: ₹{state['capital']:,.2f}"
                        )
                elif pos["side"] == "SELL":
                    if ltp < pos["peak"]:
                        pos["peak"] = ltp
                        pos["tsl"] = min(pos["tsl"], round(pos["peak"] + pos["sl_pts"], 2))
                    if ltp >= pos["tsl"] or ltp <= pos["t2"]:
                        exit_reason = "TARGET 2 HIT" if ltp <= pos["t2"] else "SL / TSL HIT"
                        pnl_val = round((pos["entry"] - ltp) * pos["qty"], 2)
                        state["capital"] = round(float(state["capital"]) + pnl_val, 2)
                        state["history"].append({
                            **pos,
                            "exit": ltp,
                            "exit_time": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                            "reason": exit_reason,
                            "pnl": pnl_val,
                        })
                        state["open_pos"] = None
                        send_alert_message(
                            f"❌ Trade Closed [{cfg['name']}] — {exit_reason}\n"
                            f"Exit: {ltp} | P&L: ₹{pnl_val:+,.2f} | Capital: ₹{state['capital']:,.2f}"
                        )
            elif state.get("open_pos") is None and today_trades < max_trades_per_day:
                pcr_num = safe_float(pcr_val)
                bull = (ltp > q["prev_close"]) and (q["open"] is None or ltp >= q["open"]) and (pcr_num is None or pcr_num >= 0.90)
                bear = (ltp < q["prev_close"]) and (q["open"] is None or ltp <= q["open"]) and (pcr_num is None or pcr_num <= 1.15)
                if bull or bear:
                    sl_pts = round(max(15.0, ltp * 0.0012), 2)
                    side = "BUY" if bull else "SELL"
                    setup_lbl = "BUY CE / BULLISH" if bull else "BUY PE / BEARISH"
                    t1 = round(ltp + sl_pts * 1.5, 2) if bull else round(ltp - sl_pts * 1.5, 2)
                    t2 = round(ltp + sl_pts * 2.5, 2) if bull else round(ltp - sl_pts * 2.5, 2)
                    sl_p = round(ltp - sl_pts, 2) if bull else round(ltp + sl_pts, 2)
                    state["open_pos"] = {
                        "index": cfg["name"],
                        "strategy": strategy_name,
                        "side": side,
                        "setup": setup_lbl,
                        "reason": f"{strategy_name} | {setup_lbl} | PCR {pcr_val} | {writing_val}",
                        "entry_time": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                        "entry": ltp,
                        "peak": ltp,
                        "sl_pts": sl_pts,
                        "sl": sl_p,
                        "tsl": sl_p,
                        "t1": t1,
                        "t2": t2,
                        "qty": default_qty,
                    }
                    today_trades += 1
                    send_alert_message(
                        f"🚀 New Paper Trade [{cfg['name']}]\n"
                        f"Strategy: {strategy_name}\n"
                        f"Setup: {setup_lbl} @ {ltp}\n"
                        f"SL: {sl_p} | T1: {t1} | T2: {t2}\n"
                        f"PCR: {pcr_val} | {writing_val}"
                    )

        alert_state[cfg["name"]] = {"writing": writing_val, "prox": prox}

    state["last_oi"] = oi_tracker
    state["alert_state"] = alert_state
    save_trade_log(state)
    print(f"Cycle finished at {state['updated_at']} | Strategy: {strategy_name} | Capital: ₹{state['capital']:,.2f}")


if __name__ == "__main__":
    run_cycle()
