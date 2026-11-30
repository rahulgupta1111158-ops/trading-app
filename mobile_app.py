from dataclasses import dataclass
import math
from typing import Dict, List, Optional
import streamlit as st
import streamlit.components.v1 as components


@dataclass
class AgentNode:
    key: str
    title: str
    role: str
    status: str
    color: str
    detail: str


@dataclass
class GapOutlook:
    status: str
    confidence_note: str


@dataclass
class PaperTradeState:
    trade_id: str
    index_name: str
    side: str
    entry: float
    sl: float
    trailing_sl: float
    target1: float
    target2: float
    pnl_pts: float
    status: str


class GapAndGlobalRadarAgent:
    def analyze(
        self,
        selected_index: str,
        prev_close: Optional[float],
        gift_nifty: Optional[float],
        gift_prev_close: Optional[float],
        dow_jones_chg_pct: Optional[float],
    ) -> GapOutlook:
        if gift_nifty is not None and gift_prev_close is not None and gift_prev_close > 0:
            diff = round(gift_nifty - gift_prev_close, 2)
            pct = (diff / gift_prev_close) * 100
            dow_note = (
                f" | Dow: {dow_jones_chg_pct:+.2f}%"
                if dow_jones_chg_pct is not None
                else " | Dow: N/A"
            )
            if pct >= 0.35:
                return GapOutlook(
                    status="LIKELY GAP UP",
                    confidence_note=f"GIFT Nifty ({diff:+.2f} pts / {pct:+.2f}%){dow_note} — ऊपर खुलने की संभावना।",
                )
            if pct <= -0.35:
                return GapOutlook(
                    status="LIKELY GAP DOWN",
                    confidence_note=f"GIFT Nifty ({diff:+.2f} pts / {pct:+.2f}%){dow_note} — नीचे खुलने की संभावना।",
                )
            return GapOutlook(
                status="FLAT / NEUTRAL",
                confidence_note=f"GIFT Nifty ({diff:+.2f} pts / {pct:+.2f}%){dow_note} — लगभग सपाट/रेंज में खुलने के संकेत।",
            )

        if dow_jones_chg_pct is not None:
            if dow_jones_chg_pct >= 0.60:
                return GapOutlook(
                    status="GAP UP WATCH (DOW CUE)",
                    confidence_note=f"GIFT Nifty N/A | Dow {dow_jones_chg_pct:+.2f}% (सकारात्मक संकेत, अंतिम पुष्टि ओपनिंग पर)।",
                )
            if dow_jones_chg_pct <= -0.60:
                return GapOutlook(
                    status="GAP DOWN WATCH (DOW CUE)",
                    confidence_note=f"GIFT Nifty N/A | Dow {dow_jones_chg_pct:+.2f}% (दबाव का संकेत, अंतिम पुष्टि ओपनिंग पर)।",
                )

        return GapOutlook(
            status="DATA PENDING (N/A)",
            confidence_note=f"{selected_index} (Prev Close: {prev_close}) — GIFT Nifty और Dow Jones फीड N/A है।",
        )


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
        height: 415px;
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
        background: rgba(15, 23, 42, 0.82);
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
    components.html(html_code, height=430)


def main():
    st.set_page_config(page_title="My AI Trading Brain", layout="wide")

    if "kill_switch" not in st.session_state:
        st.session_state.kill_switch = False
    if "paper_balance" not in st.session_state:
        st.session_state.paper_balance = 100000.0
    if "paper_pnl" not in st.session_state:
        st.session_state.paper_pnl = 0.0

    st.markdown(
        """
        <style>
          .stApp { background-color: #050811; color: #f8fafc; }
          .panel-card {
            background: #0d1322;
            border: 1px solid #1e293b;
            border-radius: 14px;
            padding: 16px;
            margin-bottom: 12px;
          }
          .kill-box {
            background: #2a0c12;
            border: 1px solid #991b1b;
            border-radius: 14px;
            padding: 15px;
            margin-bottom: 12px;
          }
          .idx-card {
            background: #0d1322;
            border: 1px solid #1e293b;
            border-radius: 12px;
            padding: 14px;
            margin-bottom: 10px;
          }
          .idx-title { font-size: 15px; color: #94a3b8; font-weight: 700; }
          .idx-val { font-size: 22px; color: #f8fafc; font-weight: 800; margin-top: 3px; }
          .idx-sub { font-size: 14px; margin-top: 4px; }
          div.stButton > button {
            font-size: 15px !important;
            font-weight: 700 !important;
            padding: 10px 14px !important;
            white-space: nowrap !important;
          }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # 1. हेडर और पूरा दिखाई देने वाला KILL बटन
    st.markdown("## 🧠 My AI Trading Brain")
    st.caption("8 Specialized Agents • Paper Trading • All Indian Indices & Gap Radar")

    btn_label = "🛑 KILL / EMERGENCY STOP" if not st.session_state.kill_switch else "✅ RESUME SYSTEM"
    if st.button(btn_label, use_container_width=True):
        st.session_state.kill_switch = not st.session_state.kill_switch
        st.rerun()

    if st.session_state.kill_switch:
        st.error("EMERGENCY STOP ACTIVE: सभी नए पेपर-ट्रेड और ऑटो सिग्नल रोके गए हैं।")

    # 2. सभी Indian Indices और Global/Gap डेटा
    indices_feed: Dict[str, Dict] = {
        "Nifty": {"ltp": 25607.20, "chg_pct": -1.07, "prev_close": 25884.50, "pcr": 0.71, "max_pain": 25700},
        "Bank Nifty": {"ltp": 63040.90, "chg_pct": -0.78, "prev_close": 63535.30, "pcr": 0.84, "max_pain": 63200},
        "Sensex": {"ltp": 83339.26, "chg_pct": -1.17, "prev_close": 84326.59, "pcr": 0.78, "max_pain": 83500},
        "FinNifty": {"ltp": 28337.15, "chg_pct": -1.33, "prev_close": 28718.90, "pcr": 0.75, "max_pain": 28400},
        "Midcap Nifty": {"ltp": 14360.25, "chg_pct": 0.14, "prev_close": 14340.60, "pcr": 0.92, "max_pain": 14350},
        "Bankex": {"ltp": 71023.49, "chg_pct": -0.85, "prev_close": 71634.68, "pcr": 0.80, "max_pain": 71200},
    }
    global_feed: Dict[str, Optional[float]] = {
        "gift_nifty": None,
        "gift_prev_close": None,
        "dow_jones": None,
        "dow_chg_pct": None,
        "india_vix": 16.55,
    }

    selected_idx = st.selectbox("Select Active Index:", list(indices_feed.keys()), index=0)
    cur_info = indices_feed[selected_idx]

    # 3. 8 एजेंट्स नेटवर्क
    agents: List[AgentNode] = [
        AgentNode("session", "SessionGuard", "Market Hours & Filter", "ACTIVE", "#38bdf8", "09:15–15:30 IST सत्र और बाज़ार समय की जाँच।"),
        AgentNode("chart", "ChartPulse", "Trend, Candles & Patterns", "ALERT", "#22c55e", f"{selected_idx}: 1D/15m/5m रुझान, कैंडल और चार्ट पैटर्न।"),
        AgentNode("oc", "OptionChain", "Call/Put OI & Chg OI", "ACTIVE", "#a855f7", "स्ट्राइक-वाइज़ OI और बदलाव से ऑप्शन चेन झुकाव।"),
        AgentNode("pcr", "PcrMaxPain", f"PCR ({cur_info['pcr']}) & Max Pain ({cur_info['max_pain']})", "CAUTION", "#f59e0b", "PCR और Max Pain के मुकाबले कीमत की स्थिति।"),
        AgentNode("sr", "SupportResist", "S1/S2 & R1/R2 Zones", "ACTIVE", "#06b6d4", "प्रमुख सपोर्ट और रेजिस्टेंस ज़ोन की निगरानी।"),
        AgentNode("breakout", "BreakoutWatch", "Breakout / Breakdown", "IDLE", "#60a5fa", "अहम स्तरों के ऊपर/नीचे कन्फर्म ब्रेकआउट/ब्रेकडाउन।"),
        AgentNode("trap", "TrapHunter", "Fake-Move & Trap Filter", "ACTIVE", "#f43f5e", "कम वॉल्यूम या उलटने वाले फेक-ब्रेकआउट से बचाव।"),
        AgentNode("risk", "RiskAndPaper", "Auto Paper + Target/TSL", "ACTIVE" if not st.session_state.kill_switch else "CAUTION", "#10b981", "वर्चुअल एंट्री, SL, Trailing SL, Target 1/2 और रिस्क गार्ड।"),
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
                <div style="font-size:14px;color:#94a3b8;letter-spacing:0.6px;font-weight:700;">PAPER ACCOUNT (VIRTUAL)</div>
                <div style="font-size:32px;font-weight:800;color:#22c55e;margin-top:4px;">
                    ₹{st.session_state.paper_balance + st.session_state.paper_pnl:,.2f}
                </div>
                <div style="font-size:15px;color:#e2e8f0;margin-top:6px;">
                    Live P&L: <b>{st.session_state.paper_pnl:+.2f} pts</b> • Mode: <b>Paper Only</b>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown(
            f"""
            <div class="panel-card">
                <div style="font-size:17px;font-weight:700;margin-bottom:6px;">{selected_idx} Snapshot</div>
                <div style="font-size:15px;color:#e2e8f0;line-height:1.75;">
                    <b>LTP:</b> {cur_info['ltp']:,.2f} &nbsp;|&nbsp; <b>Chg:</b> {cur_info['chg_pct']:+.2f}%<br>
                    <b>Prev Close:</b> {cur_info['prev_close']:,.2f}<br>
                    <b>PCR:</b> {cur_info['pcr']} &nbsp;|&nbsp; <b>Max Pain:</b> {cur_info['max_pain']}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # वर्चुअल पेपर-ट्रेड स्थिति कार्ड
        sample_trade = PaperTradeState(
            trade_id="PT-READY",
            index_name=selected_idx,
            side="STANDBY / WAITING SIGNAL",
            entry=cur_info["ltp"],
            sl=round(cur_info["ltp"] - 25.0, 2),
            trailing_sl=round(cur_info["ltp"] - 25.0, 2),
            target1=round(cur_info["ltp"] + 35.0, 2),
            target2=round(cur_info["ltp"] + 70.0, 2),
            pnl_pts=0.0,
            status="PAUSED BY KILL SWITCH" if st.session_state.kill_switch else "MONITORING LIVE SETUP",
        )
        st.markdown(
            f"""
            <div class="panel-card">
                <div style="font-size:16px;font-weight:700;color:#38bdf8;">📄 Paper Trade Engine ({sample_trade.status})</div>
                <div style="font-size:14px;color:#e2e8f0;margin-top:6px;line-height:1.7;">
                    <b>Setup:</b> {sample_trade.side}<br>
                    <b>Ref Entry:</b> {sample_trade.entry:,.2f} &nbsp;|&nbsp; <b>SL:</b> {sample_trade.sl:,.2f}<br>
                    <b>Trailing SL:</b> {sample_trade.trailing_sl:,.2f} &nbsp;|&nbsp; <b>T1 / T2:</b> {sample_trade.target1:,.2f} / {sample_trade.target2:,.2f}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown(
            """
            <div class="kill-box">
                <div style="font-size:16px;font-weight:700;color:#fca5a5;">Risk Guard & Discipline</div>
                <div style="font-size:14px;color:#fecaca;margin-top:6px;line-height:1.55;">
                    बिना स्पष्ट नियम और ट्रैप जाँच के ट्रेड नहीं। हर पेपर-ट्रेड में SL, Trailing SL और Target लागू रहेगा।
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # 4. सभी Indian Indices + GIFT Nifty / Dow Jones Gap Radar
    st.markdown("### 🇮🇳 Indian Indices & Gap Up/Down Radar")
    cols = st.columns(3)
    for i, (name, info) in enumerate(indices_feed.items()):
        color = "#22c55e" if info["chg_pct"] > 0 else ("#ef4444" if info["chg_pct"] < 0 else "#94a3b8")
        with cols[i % 3]:
            st.markdown(
                f"""
                <div class="idx-card">
                    <div class="idx-title">{name}</div>
                    <div class="idx-val">{info['ltp']:,.2f}</div>
                    <div class="idx-sub" style="color:{color};">
                        <b>{info['chg_pct']:+.2f}%</b> <span style="color:#94a3b8;">| Prev: {info['prev_close']:,.2f}</span>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    gap_out = GapAndGlobalRadarAgent().analyze(
        selected_index=selected_idx,
        prev_close=cur_info["prev_close"],
        gift_nifty=global_feed["gift_nifty"],
        gift_prev_close=global_feed["gift_prev_close"],
        dow_jones_chg_pct=global_feed["dow_chg_pct"],
    )

    st.markdown(
        f"""
        <div class="idx-card" style="border-left:5px solid #38bdf8;margin-top:6px;">
            <div style="font-size:17px;font-weight:700;color:#f8fafc;">
                🌐 Global & Gap Radar — {gap_out.status}
            </div>
            <div style="font-size:15px;color:#e2e8f0;margin-top:6px;line-height:1.6;">
                <b>GIFT Nifty:</b> N/A &nbsp;|&nbsp; <b>Dow Jones:</b> N/A &nbsp;|&nbsp; <b>India VIX:</b> {global_feed['india_vix']:.2f}<br>
                <b>Assessment:</b> {gap_out.confidence_note}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
