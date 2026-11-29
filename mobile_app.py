from dataclasses import dataclass
from typing import Dict, List, Optional
import streamlit as st
import streamlit.components.v1 as components


@dataclass
class AgentNode:
    key: str
    title: str
    role: str
    status: str       # "ACTIVE", "ALERT", "CAUTION", "IDLE"
    color: str
    detail: str


def render_agent_constellation_canvas(agents: List[AgentNode], selected_key: str):
    """HTML5 Canvas पर चमकते हुए एनिमेटेड Agent Nodes और कनेक्शन बनाता है।"""
    nodes_js = "["
    for idx, ag in enumerate(agents):
        # सर्कल/ग्रिड लेआउट ताकि हर एजेंट साफ़ दिखे और आपस में जुड़ा लगे
        angle = (idx / max(len(agents), 1)) * 6.28318
        rx = 0.30
        ry = 0.28
        nx = 0.50 + rx * (0.85 if idx % 2 == 0 else 1.0) * __import__("math").cos(angle)
        ny = 0.50 + ry * __import__("math").sin(angle)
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
        background: radial-gradient(circle at 30% 25%, #111c36 0%, #060913 70%);
        color: #f8fafc;
        font-family: Inter, system-ui, -apple-system, sans-serif;
        overflow: hidden;
      }}
      .wrap {{
        position: relative;
        width: 100%;
        height: 390px;
        border: 1px solid #1e293b;
        border-radius: 14px;
        overflow: hidden;
      }}
      .header {{
        position: absolute;
        top: 10px;
        left: 14px;
        z-index: 2;
        font-size: 13px;
        color: #cbd5e1;
        background: rgba(15, 23, 42, 0.72);
        padding: 6px 10px;
        border-radius: 8px;
        border: 1px solid rgba(148, 163, 184, 0.2);
      }}
      canvas {{
        display: block;
        width: 100%;
        height: 100%;
      }}
    </style>
    </head>
    <body>
      <div class="wrap">
        <div class="header"><b>Agent Constellation</b> • 8 Specialized Trading Agents (Live Pulse)</div>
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

          // हल्के बैकग्राउंड कण (stars/grid dots)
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

          // एजेंट्स के बीच कनेक्शन लाइनें
          for (let i = 0; i < coords.length; i++) {{
            for (let j = i + 1; j < coords.length; j++) {{
              if ((i + j) % 2 === 0 || coords[i].selected || coords[j].selected) {{
                ctx.strokeStyle = (coords[i].selected || coords[j].selected)
                  ? "rgba(56, 189, 248, 0.45)"
                  : "rgba(100, 116, 139, 0.18)";
                ctx.lineWidth = (coords[i].selected || coords[j].selected) ? 1.8 : 1;
                ctx.beginPath();
                ctx.moveTo(coords[i].px, coords[i].py);
                ctx.lineTo(coords[j].px, coords[j].py);
                ctx.stroke();
              }}
            }}
          }}

          // हर एजेंट का चमकता Orb / Node
          coords.forEach((n, idx) => {{
            const pulse = 1 + 0.12 * Math.sin(t * 2.2 + idx);
            const baseR = n.selected ? 24 : 19;
            const r = baseR * pulse;

            // बाहरी ग्लो
            const grad = ctx.createRadialGradient(n.px, n.py, 2, n.px, n.py, r * 2.1);
            grad.addColorStop(0, n.color + "AA");
            grad.addColorStop(1, n.color + "00");
            ctx.fillStyle = grad;
            ctx.beginPath();
            ctx.arc(n.px, n.py, r * 2.1, 0, Math.PI * 2);
            ctx.fill();

            // मुख्य गोला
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

            // लेबल
            ctx.fillStyle = "#f8fafc";
            ctx.font = "bold 12px sans-serif";
            ctx.textAlign = "center";
            ctx.fillText(n.title, n.px, n.py + r * 0.68 + 15);

            ctx.fillStyle = "#94a3b8";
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
    components.html(html_code, height=405)


def main():
    st.set_page_config(page_title="My AI Trading Brain — 3D Command Deck", layout="wide")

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
            padding: 14px;
          }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # टॉप कमांड हेडर
    top_l, top_r = st.columns([3, 1])
    with top_l:
        st.markdown("### 🧠 My AI Trading Brain — Agent Command Deck")
        st.caption("SmartAPI Pipeline Ready • 8 Agents Active • Paper Trading Mode")
    with top_r:
        if st.button("🛑 KILL / EMERGENCY STOP" if not st.session_state.kill_switch else "✅ RESUME SYSTEM", use_container_width=True):
            st.session_state.kill_switch = not st.session_state.kill_switch
            st.rerun()

    if st.session_state.kill_switch:
        st.error("EMERGENCY STOP ACTIVE: सभी नए पेपर-ट्रेड और ऑटो सिग्नल अस्थायी रूप से रोके गए हैं।")

    # 8 एजेंट्स की सूची (आपके पुराने ऐप के डेटा से जुड़ी हुई)
    agents: List[AgentNode] = [
        AgentNode("session", "SessionGuard", "Market Hours & Filter", "ACTIVE", "#38bdf8", "09:15–15:30 IST सत्र और समय की जाँच।"),
        AgentNode("chart", "ChartPulse", "Trend, Candles & Patterns", "ALERT", "#22c55e", "1D/15m/5m रुझान, Hammer/Engulfing व चार्ट स्ट्रक्चर।"),
        AgentNode("oc", "OptionChain", "Call/Put OI & Chg OI", "ACTIVE", "#a855f7", "स्ट्राइक-वाइज़ OI और बदलाव से ऑप्शन चेन झुकाव।"),
        AgentNode("pcr", "PcrMaxPain", "PCR (0.71) & Max Pain (25700)", "CAUTION", "#f59e0b", "PCR 0.71 व Max Pain 25700 के सापेक्ष स्तर।"),
        AgentNode("sr", "SupportResist", "S1/S2 & R1/R2 Zones", "ACTIVE", "#06b6d4", "Nifty S1: 25663.88, S2: 25443.27, R1: 26007.13।"),
        AgentNode("breakout", "BreakoutWatch", "Breakout / Breakdown", "IDLE", "#60a5fa", "अहम स्तरों के ऊपर/नीचे कन्फर्म ब्रेकआउट/ब्रेकडाउन।"),
        AgentNode("trap", "TrapHunter", "Fake-Move & Trap Filter", "ACTIVE", "#f43f5e", "कम वॉल्यूम या उलटने वाले फेक-ब्रेकआउट से बचाव।"),
        AgentNode("risk", "RiskAndPaper", "Auto Paper + Target/TSL", "ACTIVE" if not st.session_state.kill_switch else "CAUTION", "#10b981", "वर्चुअल एंट्री, SL, Trailing SL, Target 1/2 और रिस्क नियंत्रण।"),
    ]

    selected_title = st.selectbox("Inspect Agent Detail:", [a.title for a in agents], index=1)
    selected_agent = next(a for a in agents if a.title == selected_title)

    left_col, right_col = st.columns([1.55, 1])

    with left_col:
        render_agent_constellation_canvas(agents, selected_agent.key)
        st.markdown(
            f"""
            <div class="panel-card">
                <div style="font-size:16px;font-weight:700;color:{selected_agent.color};">
                    {selected_agent.title} — <span style="color:#e2e8f0;">{selected_agent.role}</span>
                </div>
                <div style="font-size:13px;color:#94a3b8;margin-top:4px;">Status: <b>{selected_agent.status}</b></div>
                <div style="font-size:14px;color:#f1f5f9;margin-top:8px;">{selected_agent.detail}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with right_col:
        st.markdown(
            f"""
            <div class="panel-card">
                <div style="font-size:12px;color:#94a3b8;letter-spacing:0.6px;">PAPER ACCOUNT (VIRTUAL)</div>
                <div style="font-size:28px;font-weight:800;color:#22c55e;margin-top:4px;">
                    ₹{st.session_state.paper_balance + st.session_state.paper_pnl:,.2f}
                </div>
                <div style="font-size:13px;color:#cbd5e1;margin-top:6px;">
                    Live Unrealized P&L: <b>{st.session_state.paper_pnl:+.2f} pts</b> • Mode: <b>Paper Only</b>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown(
            """
            <div class="panel-card">
                <div style="font-size:14px;font-weight:700;margin-bottom:8px;">Nifty Snapshot (From Existing App)</div>
                <div style="font-size:13px;color:#cbd5e1;line-height:1.7;">
                    <b>LTP:</b> 25607.20 &nbsp;|&nbsp; <b>PCR:</b> 0.71 &nbsp;|&nbsp; <b>Max Pain:</b> 25700<br>
                    <b>S1 / S2:</b> 25663.88 / 25443.27<br>
                    <b>R1 / R2:</b> 26007.13 / 26129.77
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown(
            """
            <div class="kill-box">
                <div style="font-size:14px;font-weight:700;color:#fca5a5;">Risk Guard & Discipline</div>
                <div style="font-size:12px;color:#fecaca;margin-top:4px;line-height:1.5;">
                    बिना स्पष्ट नियम और ट्रैप जाँच के ट्रेड नहीं। हर पेपर-ट्रेड में SL, Trailing SL और Target लागू रहेगा।
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


if __name__ == "__main__":
    main()
