from dataclasses import dataclass
from datetime import datetime, timedelta, time
import math
import os
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo
import streamlit as st
import streamlit.components.v1 as components

try:
    from SmartApi import SmartConnect
    import pyotp
    SMARTAPI_AVAILABLE = True
except Exception:
    SmartConnect = None
    pyotp = None
    SMARTAPI_AVAILABLE = False

IST = ZoneInfo("Asia/Kolkata")


@dataclass
class AgentNode:
    key: str
    title: str
    role: str
    status: str
    color: str
    detail: str


def _get_secret(name: str) -> Optional[str]:
    try:
        if name in st.secrets and st.secrets[name]:
            return str(st.secrets[name]).strip()
    except Exception:
        pass
    val = os.getenv(name)
    return val.strip() if val else None


@st.cache_resource(show_spinner=False)
def init_smartapi_client() -> tuple[Optional[Any], str]:
    """
    st.secrets या Environment Variables से SmartAPI सेशन बनाता है।
    कोई पासवर्ड/सीक्रेट कोड में नहीं लिखा जाता।
    """
    if not SMARTAPI_AVAILABLE:
        return None, "SmartApi / pyotp package not installed"

    api_key = _get_secret("SMARTAPI_KEY")
    client_id = _get_secret("SMARTAPI_CLIENT_ID")
    password = _get_secret("SMARTAPI_PASSWORD")
    totp_secret = _get_secret("SMARTAPI_TOTP")

    if not all([api_key, client_id, password, totp_secret]):
        return None, "Missing secrets (SMARTAPI_KEY, SMARTAPI_CLIENT_ID, SMARTAPI_PASSWORD, SMARTAPI_TOTP)"

    try:
        totp_code = pyotp.TOTP(totp_secret).now()
        client = SmartConnect(api_key=api_key)
        session = client.generateSession(client_id, password, totp_code)
        if not session or not session.get("status"):
            msg = session.get("message") if isinstance(session, dict) else "Session failed"
            return None, f"SmartAPI login failed: {msg}"
        return client, "Connected"
    except Exception as exc:
        return None, f"SmartAPI error: {exc}"


def _extract_ltp_payload(resp: Optional[Dict[str, Any]]) -> Dict[str, Optional[float]]:
    if not resp or not resp.get("status") or not isinstance(resp.get("data"), dict):
        return {"ltp": None, "open": None, "high": None, "low": None, "close": None}
    d = resp["data"]
    return {
        "ltp": float(d["ltp"]) if d.get("ltp") is not None else None,
        "open": float(d["open"]) if d.get("open") is not None else None,
        "high": float(d["high"]) if d.get("high") is not None else None,
        "low": float(d["low"]) if d.get("low") is not None else None,
        "close": float(d["close"]) if d.get("close") is not None else None,
    }


def _fetch_candles(
    client: Any,
    exchange: str,
    symbol_token: str,
    interval: str = "FIVE_MINUTE",
    lookback_days: int = 3,
) -> List[Dict[str, Any]]:
    if not client or not symbol_token:
        return []
    now_ist = datetime.now(IST)
    from_dt = (now_ist - timedelta(days=lookback_days)).strftime("%Y-%m-%d %H:%M")
    to_dt = now_ist.strftime("%Y-%m-%d %H:%M")
    try:
        resp = client.getCandleData(
            {
                "exchange": exchange,
                "symboltoken": str(symbol_token),
                "interval": interval,
                "fromdate": from_dt,
                "todate": to_dt,
            }
        )
        if not resp or not resp.get("status") or not isinstance(resp.get("data"), list):
            return []
        candles: List[Dict[str, Any]] = []
        for row in resp["data"]:
            if isinstance(row, (list, tuple)) and len(row) >= 6:
                candles.append(
                    {
                        "timestamp": row[0],
                        "open": float(row[1]),
                        "high": float(row[2]),
                        "low": float(row[3]),
                        "close": float(row[4]),
                        "volume": float(row[5]),
                    }
                )
        return candles
    except Exception:
        return []


def fetch_real_smartapi_snapshot(client: Optional[Any]) -> Dict[str, Any]:
    """
    असली SmartAPI से इंडेक्स और कैंडल डेटा लाता है।
    यदि टोकन/सेशन उपलब्ध नहीं है तो None/Awaiting Feed लौटाता है (कोई सैंपल नंबर नहीं)।
    """
    # अपनी ज़रूरत के अनुसार Exchange और Symbol Tokens st.secrets या यहाँ सेट कर सकते हैं
    default_tokens = {
        "Nifty": {"exchange": "NSE", "token": _get_secret("TOKEN_NIFTY") or "99926000"},
        "Bank Nifty": {"exchange": "NSE", "token": _get_secret("TOKEN_BANKNIFTY") or "99926009"},
        "Sensex": {"exchange": "BSE", "token": _get_secret("TOKEN_SENSEX") or "99919000"},
        "FinNifty": {"exchange": "NSE", "token": _get_secret("TOKEN_FINNIFTY") or "99926037"},
        "Midcap Nifty": {"exchange": "NSE", "token": _get_secret("TOKEN_MIDCPNIFTY") or "99926074"},
        "Bankex": {"exchange": "BSE", "token": _get_secret("TOKEN_BANKEX") or ""},
    }

    indices_out: Dict[str, Dict[str, Any]] = {}
    candles_by_index: Dict[str, List[Dict[str, Any]]] = {}

    for idx_name, cfg in default_tokens.items():
        exch = cfg["exchange"]
        tok = cfg["token"]
        ltp = open_p = high_p = low_p = prev_close = chg_pct = None

        if client and tok:
            try:
                resp = client.ltpData(exch, idx_name, str(tok))
                parsed = _extract_ltp_payload(resp)
                ltp = parsed["ltp"]
                open_p = parsed["open"]
                high_p = parsed["high"]
                low_p = parsed["low"]
                prev_close = parsed["close"]
                if ltp is not None and prev_close and prev_close > 0:
                    chg_pct = round(((ltp - prev_close) / prev_close) * 100, 2)
            except Exception:
                pass

            candles_by_index[idx_name] = _fetch_candles(client, exch, str(tok), "FIVE_MINUTE", 2)
        else:
            candles_by_index[idx_name] = []

        indices_out[idx_name] = {
            "ltp": ltp,
            "open": open_p,
            "high": high_p,
            "low": low_p,
            "prev_close": prev_close,
            "chg_pct": chg_pct,
            "pcr": None,
            "max_pain": None,
            "s1": None,
            "s2": None,
            "r1": None,
            "r2": None,
        }

    return {
        "connected": bool(client is not None),
        "indices": indices_out,
        "candles_by_index": candles_by_index,
        "global": {
            "gift_nifty": None,
            "gift_prev_close": None,
            "dow_jones": None,
            "dow_chg_pct": None,
            "india_vix": None,
        },
    }


def fmt_num(val: Optional[float], decimals: int = 2) -> str:
    if val is None:
        return "Awaiting Feed"
    return f"{val:,.{decimals}f}"


def detect_chart_pulse(candles: List[Dict[str, Any]], ltp: Optional[float], prev_close: Optional[float]) -> str:
    if not candles or ltp is None:
        return "Awaiting Candle Feed"
    last = candles[-1]
    o, h, l, c = last["open"], last["high"], last["low"], last["close"]
    body = abs(c - o)
    upper_wick = h - max(o, c)
    lower_wick = min(o, c) - l
    pat = "Normal Candle"
    if body > 0 and lower_wick >= body * 2.0 and upper_wick <= body * 0.4:
        pat = "Hammer Watch"
    elif body > 0 and upper_wick >= body * 2.0 and lower_wick <= body * 0.4:
        pat = "Shooting Star Watch"

    bias = "NEUTRAL"
    if prev_close and prev_close > 0:
        if ltp > prev_close:
            bias = "UPSIDE vs Prev Close"
        elif ltp < prev_close:
            bias = "DOWNSIDE vs Prev Close"

    return f"{bias} | Last 5m: {pat} (C: {c:,.2f})"


def render_agent_constellation_canvas(agents: List[AgentNode], selected_key: str):
    nodes_js = "["
    for idx, ag in enumerate(agents):
        angle = (idx / max(len(agents), 1)) * 2 * math.pi
        rx = 0.31
        ry = 0.28
        nx = 0.50 + rx * (0.92 if idx % 2 == 0 else 1.0) * math.cos(angle)
        ny = 0.52 + ry * math.sin(angle)
        is_sel = "true" if ag.key == selected_key else "false"
        nodes_js += (
            f'{{key:"{ag.key}", title:"{ag.title}", role:"{ag.role}", '
            f'status:"{ag.status}", color:"{ag.color}", detail:"{ag.detail}", '
            f'x:{nx:.4f}, y:{ny:.4f}, selected:{is_sel}}},'
        )
    nodes_js += "]"

    html_code = f"""
    <!DOCTYPE html>
    <html>
    <head>
    <style>
      body {{
        margin: 0;
        background: radial-gradient(circle at 30% 25%, #111c36 0%, #060913 72%);
        color: #f8fafc;
        font-family: Inter, system-ui, -apple-system, sans-serif;
        overflow: hidden;
      }}
      .wrap {{
        position: relative;
        width: 100%;
        height: 410px;
        border: 1px solid #1e293b;
        border-radius: 14px;
        overflow: hidden;
      }}
      .header {{
        position: absolute;
        top: 10px;
        left: 12px;
        z-index: 2;
        font-size: 13px;
        color: #e2e8f0;
        background: rgba(15, 23, 42, 0.85);
        padding: 6px 10px;
        border-radius: 8px;
        border: 1px solid rgba(148, 163, 184, 0.25);
      }}
      canvas {{ display: block; width: 100%; height: 100%; }}
    </style>
    </head>
    <body>
      <div class="wrap">
        <div class="header"><b>Agent Constellation</b> • 8 Agents Network</div>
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

          ctx.fillStyle = "rgba(148, 163, 184, 0.16)";
          for (let i = 0; i < 36; i++) {{
            const sx = ((i * 97 + t * 8) % canvas.width);
            const sy = ((i * 53) % canvas.height);
            ctx.beginPath();
            ctx.arc(sx, sy, 1.3, 0, Math.PI * 2);
            ctx.fill();
          }}

          const coords = nodes.map(n => ({{
            ...n,
            px: n.x * canvas.width,
            py: n.y * canvas.height
          }}));

          for (let i = 0; i < coords.length; i++) {{
            for (let j = i + 1; j < coords.length; j++) {{
              if ((i + j) % 2 === 0 || coords[i].selected || coords[j].selected) {{
                ctx.strokeStyle = (coords[i].selected || coords[j].selected)
                  ? "rgba(56, 189, 248, 0.48)"
                  : "rgba(100, 116, 139, 0.18)";
                ctx.lineWidth = (coords[i].selected || coords[j].selected) ? 1.8 : 1;
                ctx.beginPath();
                ctx.moveTo(coords[i].px, coords[i].py);
                ctx.lineTo(coords[j].px, coords[j].py);
                ctx.stroke();
              }}
            }}
          }}

          coords.forEach((n, idx) => {{
            const pulse = 1 + 0.12 * Math.sin(t * 2.2 + idx);
            const baseR = n.selected ? 23 : 18;
            const r = baseR * pulse;

            const grad = ctx.createRadialGradient(n.px, n.py, 2, n.px, n.py, r * 2.1);
            grad.addColorStop(0, n.color + "AA");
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
              ctx.lineWidth = 2.2;
              ctx.beginPath();
              ctx.arc(n.px, n.py, r * 0.92, 0, Math.PI * 2);
              ctx.stroke();
            }}

            ctx.fillStyle = "#f8fafc";
            ctx.font = "bold 12px sans-serif";
            ctx.textAlign = "center";
            ctx.fillText(n.title, n.px, n.py + r * 0.68 + 15);

            ctx.fillStyle = "#cbd5e1";
            ctx.font = "10px sans-serif";
            ctx.fillText(n.status, n.px, n.py + r * 0.68 + 28);
          }});

          requestAnimationFrame(draw);
        }}
        draw();
      </script>
    </body>
    </html>
    """
    components.html(html_code, height=425)


def main():
    st.set_page_config(page_title="My AI Trading Brain — SmartAPI Live", layout="wide")

    if "kill_switch" not in st.session_state:
        st.session_state.kill_switch = False

    st.markdown(
        """
        <style>
          .stApp { background-color: #050811; color: #f8fafc; }
          label, .stSelectbox label { color: #e2e8f0 !important; font-size: 14px !important; font-weight: 600 !important; }
          div[data-baseweb="select"] > div {
            background-color: #111827 !important;
            color: #f8fafc !important;
            border-color: #334155 !important;
          }
          div.stButton > button {
            background-color: #7f1d1d !important;
            color: #ffffff !important;
            border: 1px solid #ef4444 !important;
            font-size: 15px !important;
            font-weight: 700 !important;
            padding: 10px 14px !important;
          }
          .panel-card {
            background: #0d1322;
            border: 1px solid #1e293b;
            border-radius: 14px;
            padding: 16px;
            margin-bottom: 12px;
          }
          .idx-card {
            background: #0d1322;
            border: 1px solid #1e293b;
            border-radius: 12px;
            padding: 14px;
            margin-bottom: 10px;
          }
        </style>
        """,
        unsafe_allow_html=True,
    )

    client, conn_msg = init_smartapi_client()
    snapshot = fetch_real_smartapi_snapshot(client)
    indices_feed = snapshot["indices"]
    candles_by_idx = snapshot["candles_by_index"]
    global_feed = snapshot["global"]
    has_live_data = bool(snapshot.get("connected"))

    now_ist = datetime.now(IST)
    market_open = (now_ist.weekday() < 5) and (time(9, 15) <= now_ist.time() <= time(15, 30))

    st.markdown("## 🧠 My AI Trading Brain")
    st.caption(f"SmartAPI Status: {conn_msg} • Market Session: {'OPEN (09:15–15:30 IST)' if market_open else 'CLOSED'}")

    btn_label = "🛑 KILL / EMERGENCY STOP" if not st.session_state.kill_switch else "✅ RESUME SYSTEM"
    if st.button(btn_label, use_container_width=True):
        st.session_state.kill_switch = not st.session_state.kill_switch
        st.rerun()

    if st.session_state.kill_switch:
        st.error("EMERGENCY STOP ACTIVE: सभी नए पेपर-ट्रेड और ऑटो सिग्नल रोके गए हैं।")

    if not has_live_data:
        st.warning(f"SmartAPI कनेक्शन सक्रिय नहीं है ({conn_msg})। कृपया Streamlit Secrets / Env में क्रेडेंशियल्स सेट करें—कोई सैंपल डेटा नहीं दिखाया जा रहा है।")

    selected_idx = st.selectbox("Select Active Index:", list(indices_feed.keys()), index=0)
    cur_info = indices_feed[selected_idx]
    cur_candles = candles_by_idx.get(selected_idx, [])
    pulse_text = detect_chart_pulse(cur_candles, cur_info.get("ltp"), cur_info.get("prev_close"))

    agent_status_live = "AWAITING FEED" if not has_live_data else ("PAUSED" if st.session_state.kill_switch else "LIVE")

    agents: List[AgentNode] = [
        AgentNode("session", "SessionGuard", "Market Hours & Filter", "OPEN" if market_open else "CLOSED", "#38bdf8", f"IST समय: {now_ist.strftime('%H:%M:%S')} | {'बाज़ार खुला' if market_open else 'बाज़ार बंद'}।"),
        AgentNode("chart", "ChartPulse", "Trend, Candles & Patterns", agent_status_live, "#22c55e", f"{selected_idx}: {pulse_text}"),
        AgentNode("oc", "OptionChain", "Call/Put OI & Chg OI", agent_status_live, "#a855f7", "लाइव ऑप्शन चेन फीड से जुड़ने के लिए तैयार।"),
        AgentNode("pcr", "PcrMaxPain", "PCR & Max Pain", agent_status_live, "#f59e0b", "लाइव PCR और Max Pain फीड की प्रतीक्षा।"),
        AgentNode("sr", "SupportResist", "S1/S2 & R1/R2 Zones", agent_status_live, "#06b6d4", "लाइव सपोर्ट और रेजिस्टेंस स्तर।"),
        AgentNode("breakout", "BreakoutWatch", "Breakout / Breakdown", agent_status_live, "#60a5fa", "लाइव ब्रेकआउट / ब्रेकडाउन निगरानी।"),
        AgentNode("trap", "TrapHunter", "Fake-Move & Trap Filter", agent_status_live, "#f43f5e", "झूठी चाल और ट्रैप चेतावनी।"),
        AgentNode("risk", "RiskAndPaper", "Auto Paper + Target/TSL", agent_status_live, "#10b981", "असली सिग्नल आने पर ही पेपर-ट्रेड, SL, Trailing SL और Target।"),
    ]

    selected_title = st.selectbox("Inspect Agent Detail:", [a.title for a in agents], index=1)
    selected_agent = next(a for a in agents if a.title == selected_title)

    left_col, right_col = st.columns([1.45, 1])

    with left_col:
        render_agent_constellation_canvas(agents, selected_agent.key)
        st.markdown(
            f"""
            <div class="panel-card">
                <div style="font-size:18px;font-weight:700;color:{selected_agent.color};">
                    {selected_agent.title} — <span style="color:#f8fafc;">{selected_agent.role}</span>
                </div>
                <div style="font-size:15px;color:#cbd5e1;margin-top:6px;">Status: <b>{selected_agent.status}</b></div>
                <div style="font-size:15px;color:#f8fafc;margin-top:8px;line-height:1.55;">{selected_agent.detail}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with right_col:
        st.markdown(
            f"""
            <div class="panel-card">
                <div style="font-size:14px;color:#94a3b8;font-weight:700;">{selected_idx} LIVE SNAPSHOT</div>
                <div style="font-size:26px;font-weight:800;color:#f8fafc;margin-top:4px;">{fmt_num(cur_info.get("ltp"))}</div>
                <div style="font-size:14px;color:#cbd5e1;margin-top:8px;line-height:1.7;">
                    <b>Chg %:</b> {fmt_num(cur_info.get("chg_pct"))}% | <b>Prev Close:</b> {fmt_num(cur_info.get("prev_close"))}<br>
                    <b>Candles Loaded:</b> {len(cur_candles)} (5m)
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("### 🇮🇳 Indian Indices")
    cols = st.columns(3)
    for i, (name, info) in enumerate(indices_feed.items()):
        with cols[i % 3]:
            st.markdown(
                f"""
                <div class="idx-card">
                    <div style="font-size:15px;color:#94a3b8;font-weight:700;">{name}</div>
                    <div style="font-size:21px;color:#f8fafc;font-weight:800;margin-top:3px;">{fmt_num(info.get("ltp"))}</div>
                    <div style="font-size:13px;color:#cbd5e1;margin-top:4px;">Prev: {fmt_num(info.get("prev_close"))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown(
        f"""
        <div class="idx-card" style="border-left:5px solid #38bdf8;margin-top:6px;">
            <div style="font-size:17px;font-weight:700;color:#f8fafc;">🌐 Global & Gap Radar</div>
            <div style="font-size:14px;color:#e2e8f0;margin-top:6px;line-height:1.6;">
                <b>GIFT Nifty:</b> {fmt_num(global_feed.get("gift_nifty"))} |
                <b>Dow Jones:</b> {fmt_num(global_feed.get("dow_jones"))} |
                <b>India VIX:</b> {fmt_num(global_feed.get("india_vix"))}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
