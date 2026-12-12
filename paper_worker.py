import datetime
import json
import os
from zoneinfo import ZoneInfo
import pyotp
import requests
from SmartApi import SmartConnect

from mobile_app import (
    INDEX_CONFIG,
    IST,
    TRADE_LOG_FILE,
    build_option_chain_df,
    calculate_max_pain,
    classify_buildup,
    classify_writing,
    evaluate_8_agents,
    fetch_option_market_data,
    get_index_quote,
    get_option_contracts,
    load_scrip_master,
    load_trade_log,
    save_trade_log,
    sync_paper_engine,
)

ALERT_STATE_FILE = "alert_state.json"


def load_alert_state():
    if os.path.exists(ALERT_STATE_FILE):
        try:
            with open(ALERT_STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    return {"last_sent": {}, "last_writing": None}


def save_alert_state(alert_state):
    try:
        with open(ALERT_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(alert_state, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def send_whatsapp_alert(message_text):
    token = os.getenv("WHATSAPP_TOKEN")
    phone_id = os.getenv("WHATSAPP_PHONE_ID")
    to_number = os.getenv("WHATSAPP_TO")
    webhook_url = os.getenv("ALERT_WEBHOOK_URL")

    sent = False
    if webhook_url:
        try:
            r = requests.post(webhook_url, json={"text": message_text}, timeout=12)
            if r.status_code < 300:
                sent = True
        except Exception:
            pass

    if token and phone_id and to_number:
        url = f"https://graph.facebook.com/v20.0/{phone_id}/messages"
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        payload = {
            "messaging_product": "whatsapp",
            "to": str(to_number).strip(),
            "type": "text",
            "text": {"preview_url": False, "body": message_text[:3900]},
        }
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=15)
            if r.status_code < 300:
                sent = True
        except Exception:
            pass

    return sent


def maybe_send_alerts(prev_state, new_state, index_name, quote_data, pcr_val, max_pain_val, writing_val, buildup_val):
    alert_state = load_alert_state()
    last_sent = alert_state.get("last_sent", {})
    now_ts = datetime.datetime.now(IST).timestamp()
    cooldown_sec = 1800  # 30 मिनट का कूल-डाउन ताकि बार-बार स्पैम न हो

    prev_pos = prev_state.get("open_pos")
    curr_pos = new_state.get("open_pos")
    prev_hist_len = len(prev_state.get("history", []))
    curr_hist = new_state.get("history", [])

    # 1. नया ट्रेड खुला
    if prev_pos is None and curr_pos is not None:
        msg = (
            f"🟢 *PAPER TRADE OPEN ({curr_pos.get('index')})*\n"
            f"Setup: {curr_pos.get('setup')}\n"
            f"Entry: {curr_pos.get('entry')} | Qty: {curr_pos.get('qty')}\n"
            f"SL: {curr_pos.get('sl')} | T1: {curr_pos.get('t1')} | T2: {curr_pos.get('t2')}\n"
            f"PCR: {pcr_val} | Max Pain: {max_pain_val}\n"
            f"वजह: {curr_pos.get('reason', 'N/A')}"
        )
        if send_whatsapp_alert(msg):
            last_sent["trade_open"] = now_ts

    # 2. ट्रेड बंद हुआ (SL / Target / Exit)
    if len(curr_hist) > prev_hist_len:
        last_tr = curr_hist[-1]
        pnl_v = float(last_tr.get("pnl", 0.0))
        icon = "🟢" if pnl_v >= 0 else "🔴"
        msg = (
            f"{icon} *PAPER TRADE CLOSED ({last_tr.get('index')})*\n"
            f"Reason: {last_tr.get('reason')}\n"
            f"Entry: {last_tr.get('entry')} → Exit: {last_tr.get('exit')}\n"
            f"Trade P&L: ₹{pnl_v:+,.2f}\n"
            f"Updated Balance: ₹{new_state.get('capital', 0):,.2f}"
        )
        if send_whatsapp_alert(msg):
            last_sent["trade_close"] = now_ts

    # 3. Call / Put Writing बदलाव अलर्ट
    if writing_val in ("Call Writing", "Put Writing") and writing_val != alert_state.get("last_writing"):
        if now_ts - float(last_sent.get("writing_change", 0)) >= cooldown_sec:
            msg = (
                f"📊 *OI WRITING ALERT ({index_name})*\n"
                f"Writing: {writing_val} | Buildup: {buildup_val}\n"
                f"LTP: {quote_data.get('ltp')} | PCR: {pcr_val} | Max Pain: {max_pain_val}"
            )
            if send_whatsapp_alert(msg):
                last_sent["writing_change"] = now_ts
        alert_state["last_writing"] = writing_val

    # 4. S1 या R1 लेवल के पास पहुँचने का अलर्ट
    ltp = quote_data.get("ltp")
    s1 = quote_data.get("s1_num")
    r1 = quote_data.get("r1_num")
    step = next((c["step"] for c in INDEX_CONFIG if c["name"] == index_name), 50)
    near_thresh = max(10.0, step * 0.35)

    if ltp is not None:
        if r1 is not None and abs(r1 - ltp) <= near_thresh:
            if now_ts - float(last_sent.get("level_r1", 0)) >= cooldown_sec:
                msg = f"🎯 *RESISTANCE R1 ALERT ({index_name})*\nLTP {ltp} is near R1 ({r1}) | PCR: {pcr_val}"
                if send_whatsapp_alert(msg):
                    last_sent["level_r1"] = now_ts
        if s1 is not None and abs(ltp - s1) <= near_thresh:
            if now_ts - float(last_sent.get("level_s1", 0)) >= cooldown_sec:
                msg = f"🛡️ *SUPPORT S1 ALERT ({index_name})*\nLTP {ltp} is near S1 ({s1}) | PCR: {pcr_val}"
                if send_whatsapp_alert(msg):
                    last_sent["level_s1"] = now_ts

    alert_state["last_sent"] = last_sent
    save_alert_state(alert_state)


def analyze_index(smart_api, cfg, scrip_df, persistent_oi_map, status_msg="Connected"):
    q = get_index_quote(smart_api, cfg, status_msg)
    pcr_val = "N/A"
    max_pain_val = "N/A"
    writing_val = "N/A"
    buildup_val = "N/A"
    oc_df = build_option_chain_df(q["ltp"], cfg["step"], [], {}, num_strikes=12)

    if cfg.get("has_oc") and q["ltp"] is not None and not scrip_df.empty:
        _, contracts = get_option_contracts(
            scrip_df, cfg["fo_exch"], cfg["fo_name"], q["ltp"], cfg["step"], num_strikes=12
        )
        market_map = fetch_option_market_data(smart_api, contracts, persistent_oi_map=persistent_oi_map)
        oc_df = build_option_chain_df(q["ltp"], cfg["step"], contracts, market_map, num_strikes=12)
        if not oc_df.empty:
            total_call_oi = oc_df["Call OI"].sum(skipna=True)
            total_put_oi = oc_df["Put OI"].sum(skipna=True)
            if total_call_oi > 0:
                pcr_val = round(total_put_oi / total_call_oi, 2)
            max_pain_val = calculate_max_pain(oc_df)
            c_chg = oc_df["Call Chg OI"].sum(skipna=True) if oc_df["Call Chg OI"].notna().any() else None
            p_chg = oc_df["Put Chg OI"].sum(skipna=True) if oc_df["Put Chg OI"].notna().any() else None
            writing_val = classify_writing(c_chg, p_chg)
            net_chg = (c_chg or 0.0) + (p_chg or 0.0) if (c_chg is not None or p_chg is not None) else None
            prev_oi = (total_call_oi + total_put_oi) - (net_chg or 0.0)
            net_pct = (net_chg / prev_oi) * 100.0 if (net_chg is not None and prev_oi > 0) else None
            buildup_val = classify_buildup(q["chg_pct"], net_chg, net_pct)

    _, setup_signal, hold_reason = evaluate_8_agents(
        q, pcr_val, max_pain_val, writing_val, buildup_val, oc_df, kill_switch=False, allow_after_hours=False
    )
    reason_text = (
        f"LTP {q['ltp']} (Open {q['open']}, PrevClose {q['prev_close']}) | "
        f"PCR {pcr_val} | MaxPain {max_pain_val} | {writing_val} | {buildup_val} | S1 {q['s1']} / R1 {q['r1']}"
    )
    return {
        "cfg": cfg,
        "quote": q,
        "pcr": pcr_val,
        "max_pain": max_pain_val,
        "writing": writing_val,
        "buildup": buildup_val,
        "signal": setup_signal,
        "hold_reason": hold_reason,
        "reason": reason_text,
    }


def run_background_cycle():
    api_key = os.getenv("ANGEL_API_KEY")
    client_code = os.getenv("ANGEL_CLIENT_CODE")
    mpin = os.getenv("ANGEL_MPIN")
    totp_secret = os.getenv("ANGEL_TOTP_SECRET")

    if not all([api_key, client_code, mpin, totp_secret]):
        raise RuntimeError("Missing ANGEL_* environment secrets.")

    smart_api = SmartConnect(api_key=api_key)
    totp = pyotp.TOTP(totp_secret).now()
    session = smart_api.generateSession(client_code, mpin, totp)
    if not (session and session.get("status")):
        raise RuntimeError("SmartAPI session generation failed.")

    prev_state = load_trade_log()
    persistent_oi_map = dict(prev_state.get("last_oi", {}))
    scrip_df = load_scrip_master()

    allowed_names_raw = os.getenv("TRADE_INDICES", "Nifty,Bank Nifty,Sensex,FinNifty,Midcap Nifty,Bankex")
    allowed_names = [x.strip() for x in allowed_names_raw.split(",") if x.strip()]
    candidate_cfgs = [c for c in INDEX_CONFIG if c["name"] in allowed_names and c.get("token")]
    if not candidate_cfgs:
        candidate_cfgs = [INDEX_CONFIG[0]]

    analyses = [analyze_index(smart_api, c, scrip_df, persistent_oi_map) for c in candidate_cfgs]

    open_pos = prev_state.get("open_pos")
    if open_pos is not None:
        target_name = open_pos.get("index", candidate_cfgs[0]["name"])
        chosen = next((a for a in analyses if a["cfg"]["name"] == target_name), analyses[0])
    else:
        signaled = [a for a in analyses if a["signal"] != "NONE" and a["quote"]["ltp"] is not None]
        chosen = signaled[0] if signaled else next((a for a in analyses if a["quote"]["ltp"] is not None), analyses[0])

    updated = sync_paper_engine(
        chosen["cfg"]["name"],
        chosen["quote"]["ltp"],
        chosen["signal"],
        kill_switch=False,
        trade_reason=chosen["reason"],
    )
    updated["last_oi"] = persistent_oi_map
    save_trade_log(updated)

    maybe_send_alerts(
        prev_state,
        updated,
        chosen["cfg"]["name"],
        chosen["quote"],
        chosen["pcr"],
        chosen["max_pain"],
        chosen["writing"],
        chosen["buildup"],
    )


if __name__ == "__main__":
    run_background_cycle()
