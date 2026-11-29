from dataclasses import dataclass
from typing import Dict, Optional
import streamlit as st


@dataclass
class GapOutlook:
    status: str         # "LIKELY GAP UP", "LIKELY GAP DOWN", "FLAT / NEUTRAL", "DATA PENDING (N/A)"
    est_diff_pts: Optional[float]
    confidence_note: str


class GapAndGlobalRadarAgent:
    """
    GIFT Nifty, Dow Jones और Prev Close के आधार पर संभावित Gap Up / Gap Down
    की स्थिति का आकलन करता है। (डेटा N/A होने पर बिना अंदाज़े के साफ़ बताता है।)
    """

    def analyze(
        self,
        selected_index: str,
        prev_close: Optional[float],
        gift_nifty: Optional[float],
        gift_prev_close: Optional[float],
        dow_jones_chg_pct: Optional[float],
    ) -> GapOutlook:
        # यदि GIFT Nifty का लाइव/हालिया डेटा उपलब्ध है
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
                    est_diff_pts=diff,
                    confidence_note=f"GIFT Nifty ({diff:+.2f} pts / {pct:+.2f}%){dow_note} — ऊपर खुलने की संभावना।",
                )
            if pct <= -0.35:
                return GapOutlook(
                    status="LIKELY GAP DOWN",
                    est_diff_pts=diff,
                    confidence_note=f"GIFT Nifty ({diff:+.2f} pts / {pct:+.2f}%){dow_note} — नीचे खुलने की संभावना।",
                )
            return GapOutlook(
                status="FLAT / NEUTRAL",
                est_diff_pts=diff,
                confidence_note=f"GIFT Nifty ({diff:+.2f} pts / {pct:+.2f}%){dow_note} — लगभग सपाट/रेंज में खुलने के संकेत।",
            )

        # यदि GIFT Nifty N/A है, तो Dow Jones के प्रतिशत से हल्का संकेत (यदि उपलब्ध हो)
        if dow_jones_chg_pct is not None:
            if dow_jones_chg_pct >= 0.60:
                return GapOutlook(
                    status="GAP UP WATCH (DOW CUE)",
                    est_diff_pts=None,
                    confidence_note=f"GIFT Nifty N/A | Dow {dow_jones_chg_pct:+.2f}% (सकारात्मक संकेत, अंतिम पुष्टि ओपनिंग पर)।",
                )
            if dow_jones_chg_pct <= -0.60:
                return GapOutlook(
                    status="GAP DOWN WATCH (DOW CUE)",
                    est_diff_pts=None,
                    confidence_note=f"GIFT Nifty N/A | Dow {dow_jones_chg_pct:+.2f}% (दबाव का संकेत, अंतिम पुष्टि ओपनिंग पर)।",
                )

        return GapOutlook(
            status="DATA PENDING (N/A)",
            est_diff_pts=None,
            confidence_note=f"{selected_index} (Prev Close: {prev_close}) — GIFT Nifty और Dow Jones फीड N/A है।",
        )


def render_indices_and_gap_section(indices_feed: Dict[str, Dict], global_feed: Dict[str, Optional[float]]):
    st.markdown(
        """
        <style>
          .idx-card {
            background: #0d1322;
            border: 1px solid #1e293b;
            border-radius: 12px;
            padding: 14px;
            margin-bottom: 10px;
          }
          .idx-title { font-size: 14px; color: #94a3b8; font-weight: 600; }
          .idx-val { font-size: 22px; color: #f8fafc; font-weight: 800; margin-top: 2px; }
          .idx-sub { font-size: 13px; color: #cbd5e1; margin-top: 4px; }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("### 🇮🇳 Indian Indices & Gap Up/Down Radar")

    index_names = list(indices_feed.keys())
    selected_idx = st.selectbox("Select Active Index for Agent Focus:", index_names, index=0)

    # सभी भारतीय इंडेक्स का ग्रिड (3 कॉलम)
    cols = st.columns(3)
    for i, name in enumerate(index_names):
        info = indices_feed[name]
        ltp = info.get("ltp")
        chg_pct = info.get("chg_pct")
        prev_c = info.get("prev_close")

        ltp_str = f"{ltp:,.2f}" if ltp is not None else "N/A"
        chg_str = f"{chg_pct:+.2f}%" if chg_pct is not None else "N/A"
        prev_str = f"{prev_c:,.2f}" if prev_c is not None else "N/A"
        color = "#22c55e" if (chg_pct or 0) > 0 else ("#ef4444" if (chg_pct or 0) < 0 else "#94a3b8")

        with cols[i % 3]:
            st.markdown(
                f"""
                <div class="idx-card">
                    <div class="idx-title">{name}</div>
                    <div class="idx-val">{ltp_str}</div>
                    <div class="idx-sub" style="color:{color};"><b>{chg_str}</b> <span style="color:#94a3b8;">| Prev: {prev_str}</span></div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    # Gap Up / Gap Down Radar कार्ड (GIFT Nifty + Dow Jones)
    radar = GapAndGlobalRadarAgent()
    cur_info = indices_feed[selected_idx]
    gap_out = radar.analyze(
        selected_index=selected_idx,
        prev_close=cur_info.get("prev_close"),
        gift_nifty=global_feed.get("gift_nifty"),
        gift_prev_close=global_feed.get("gift_prev_close"),
        dow_jones_chg_pct=global_feed.get("dow_chg_pct"),
    )

    gift_val = global_feed.get("gift_nifty")
    dow_val = global_feed.get("dow_jones")
    vix_val = global_feed.get("india_vix")

    gift_disp = f"{gift_val:,.2f}" if gift_val is not None else "N/A"
    dow_disp = f"{dow_val:,.2f}" if dow_val is not None else "N/A"
    vix_disp = f"{vix_val:.2f}" if vix_val is not None else "N/A"

    st.markdown(
        f"""
        <div class="idx-card" style="border-left: 5px solid #38bdf8; margin-top: 8px;">
            <div style="font-size:16px;font-weight:700;color:#f8fafc;">
                🌐 Global & Gap Radar — {gap_out.status}
            </div>
            <div style="font-size:14px;color:#cbd5e1;margin-top:6px;line-height:1.6;">
                <b>GIFT Nifty:</b> {gift_disp} &nbsp;|&nbsp; <b>Dow Jones:</b> {dow_disp} &nbsp;|&nbsp; <b>India VIX:</b> {vix_disp}<br>
                <b>Assessment:</b> {gap_out.confidence_note}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    return selected_idx


if __name__ == "__main__":
    st.set_page_config(page_title="Indices & Gap Radar", layout="wide")
    st.markdown("<style>.stApp { background-color: #050811; color: #f8fafc; }</style>", unsafe_allow_html=True)

    # आपके पुराने ऐप के इंडेक्स मान (N/A फीड को भी वैसे ही रखा गया है)
    sample_indices = {
        "Nifty": {"ltp": 25607.20, "chg_pct": -1.07, "prev_close": 25884.50},
        "Bank Nifty": {"ltp": 63040.90, "chg_pct": -0.78, "prev_close": 63535.30},
        "Sensex": {"ltp": 83339.26, "chg_pct": -1.17, "prev_close": 84326.59},
        "FinNifty": {"ltp": 28337.15, "chg_pct": -1.33, "prev_close": 28718.90},
        "Midcap Nifty": {"ltp": 14360.25, "chg_pct": 0.14, "prev_close": 14340.60},
        "Bankex": {"ltp": 71023.49, "chg_pct": -0.85, "prev_close": 71634.68},
    }
    sample_global = {
        "gift_nifty": None,
        "gift_prev_close": None,
        "dow_jones": None,
        "dow_chg_pct": None,
        "india_vix": 16.55,
    }

    render_indices_and_gap_section(sample_indices, sample_global)
