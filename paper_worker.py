import os
import pyotp
from SmartApi import SmartConnect

from mobile_app import (
    INDEX_CONFIG,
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

    state = load_trade_log()
    persistent_oi_map = state.get("last_oi", {})
    scrip_df = load_scrip_master()

    cfg = INDEX_CONFIG[0]
    sel_q = get_index_quote(smart_api, cfg, "Connected")

    pcr_val = "N/A"
    max_pain_val = "N/A"
    writing_val = "N/A"
    buildup_val = "N/A"
    oc_df = build_option_chain_df(sel_q["ltp"], cfg["step"], [], {}, num_strikes=12)

    if cfg["has_oc"] and sel_q["ltp"] is not None and not scrip_df.empty:
        _, contracts = get_option_contracts(
            scrip_df, cfg["fo_exch"], cfg["fo_name"], sel_q["ltp"], cfg["step"], num_strikes=12
        )
        market_map = fetch_option_market_data(smart_api, contracts, persistent_oi_map=persistent_oi_map)
        oc_df = build_option_chain_df(sel_q["ltp"], cfg["step"], contracts, market_map, num_strikes=12)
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
            buildup_val = classify_buildup(sel_q["chg_pct"], net_chg, net_pct)

    _, setup_signal, _ = evaluate_8_agents(
        sel_q, pcr_val, max_pain_val, writing_val, buildup_val, oc_df, kill_switch=False, allow_after_hours=False
    )
    updated = sync_paper_engine(cfg["name"], sel_q["ltp"], setup_signal, kill_switch=False)
    updated["last_oi"] = persistent_oi_map
    save_trade_log(updated)


if __name__ == "__main__":
    run_background_cycle()
