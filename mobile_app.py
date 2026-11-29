from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo
import streamlit as st

IST = ZoneInfo("Asia/Kolkata")


@dataclass
class PaperTrade:
    trade_id: str
    symbol: str
    direction: str      # "CALL (CE)" या "PUT (PE)"
    entry_price: float
    stop_loss: float
    trailing_sl: float
    target_1: float
    target_2: float
    status: str = "OPEN"   # "OPEN", "TARGET_HIT", "SL_HIT", "TRAILING_SL_HIT"
    pnl_points: float = 0.0
    reason: str = ""


@dataclass
class AgentBundleOutput:
    option_chain_signal: str
    pcr_max_pain_signal: str
    trap_buildup_signal: str
    final_action: str       # "BUY CALL SETUP", "BUY PUT SETUP", "NO TRADE / WAIT"
    risk_guard_note: str
    paper_trade: Optional[PaperTrade] = None


class OptionChainAgent:
    """Option Chain के OI और Change in OI के आधार पर रुझान पढ़ता है।"""

    def analyze(self, oc_data: Dict) -> str:
        call_oi = float(oc_data.get("total_call_oi", 0))
        put_oi = float(oc_data.get("total_put_oi", 0))
        call_chg_oi = float(oc_data.get("call_chg_oi", 0))
        put_chg_oi = float(oc_data.get("put_chg_oi", 0))

        if put_chg_oi > call_chg_oi and put_oi >= call_oi * 0.85:
            return "Bullish Option Chain (Put writing/support build stronger than Call)"
        if call_chg_oi > put_chg_oi and call_oi >= put_oi * 0.85:
            return "Bearish Option Chain (Call writing/resistance build stronger than Put)"
        return "Neutral / Balanced Option Chain"


class PcrMaxPainAgent:
    """PCR और Max Pain के हिसाब से मौजूदा कीमत की स्थिति जांचता है।"""

    def analyze(self, ltp: float, pcr: float, max_pain: float) -> str:
        diff_from_mp = ltp - max_pain if max_pain > 0 else 0.0
        pcr_tag = "Bullish/Supportive" if pcr >= 1.0 else ("Bearish/Pressure" if pcr < 0.75 else "Neutral")
        return f"PCR: {pcr:.2f} ({pcr_tag}) | Max Pain: {max_pain:.0f} | Diff from MP: {diff_from_mp:+.1f}"


class TrapAndBuildupAgent:
    """Buildup/Writing और संभावित Trap की स्थिति दिखाता है।"""

    def analyze(self, buildup_text: str, writing_text: str, breakout_confirmed: bool, volume_spike: bool) -> str:
        trap_warning = ""
        if breakout_confirmed and not volume_spike:
            trap_warning = " | ⚠️ Trap Alert: Breakout without strong volume confirmation"
        return f"Buildup: {buildup_text or 'N/A'} | Writing: {writing_text or 'N/A'}{trap_warning}"


class AutoPaperTradingEngine:
    """
    तय शर्तों के आधार पर वर्चुअल पेपर-ट्रेड खोलता है और Target / Trailing SL / SL अपडेट करता है।
    """

    def __init__(self):
        self.active_trade: Optional[PaperTrade] = None
        self.trade_history: List[PaperTrade] = []
        self._counter = 0

    def open_paper_trade(self, symbol: str, direction: str, entry: float, reason: str) -> PaperTrade:
        self._counter += 1
        if "CALL" in direction:
            sl = round(entry - 25.0, 2)
            t1 = round(entry + 35.0, 2)
            t2 = round(entry + 70.0, 2)
        else:
            sl = round(entry + 25.0, 2)
            t1 = round(entry - 35.0, 2)
            t2 = round(entry - 70.0, 2)

        trade = PaperTrade(
            trade_id=f"PT-{self._counter:03d}",
            symbol=symbol,
            direction=direction,
            entry_price=entry,
            stop_loss=sl,
            trailing_sl=sl,
            target_1=t1,
            target_2=t2,
            status="OPEN",
            pnl_points=0.0,
            reason=reason,
        )
        self.active_trade = trade
        self.trade_history.append(trade)
        return trade

    def update_live_price(self, ltp: float) -> Optional[PaperTrade]:
        t = self.active_trade
        if not t or t.status != "OPEN":
            return t

        if "CALL" in t.direction:
            t.pnl_points = round(ltp - t.entry_price, 2)
            # ट्रेलिंग SL ऊपर खिसकाना जब कीमत आगे बढ़े
            if ltp >= t.target_1 and t.trailing_sl < t.entry_price + 10:
                t.trailing_sl = round(t.entry_price + 10.0, 2)
            if ltp >= t.target_2:
                t.status = "TARGET_HIT"
                self.active_trade = None
            elif ltp <= t.trailing_sl:
                t.status = "TRAILING_SL_HIT" if t.trailing_sl > t.stop_loss else "SL_HIT"
                self.active_trade = None
        else:
            t.pnl_points = round(t.entry_price - ltp, 2)
            if ltp <= t.target_1 and t.trailing_sl > t.entry_price - 10:
                t.trailing_sl = round(t.entry_price - 10.0, 2)
            if ltp <= t.target_2:
                t.status = "TARGET_HIT"
                self.active_trade = None
            elif ltp >= t.trailing_sl:
                t.status = "TRAILING_SL_HIT" if t.trailing_sl < t.stop_loss else "SL_HIT"
                self.active_trade = None

        return t


class RiskGuardAndSummaryAgent:
    """सभी एजेंट्स के आउटपुट को जोड़कर फाइनल सिग्नल और रिस्क गार्ड लागू करता है।"""

    def __init__(self, paper_engine: AutoPaperTradingEngine):
        self.paper_engine = paper_engine

    def is_market_open(self, now_ist: Optional[datetime] = None) -> bool:
        current = now_ist or datetime.now(IST)
        if current.weekday() >= 5:
            return False
        return time(9, 15) <= current.time() <= time(15, 30)

    def evaluate(
        self,
        symbol: str,
        ltp: float,
        chart_trend: str,
        oc_signal: str,
        pcr_signal: str,
        trap_signal: str,
        strategy_rule_matched: Optional[str] = None,
        auto_paper_enabled: bool = True,
        now_ist: Optional[datetime] = None,
    ) -> AgentBundleOutput:
        market_open = self.is_market_open(now_ist)

        # पहले मौजूदा खुले पेपर-ट्रेड को लाइव कीमत पर अपडेट करें
        current_trade = self.paper_engine.update_live_price(ltp)

        if "Trap Alert" in trap_signal:
            return AgentBundleOutput(
                option_chain_signal=oc_signal,
                pcr_max_pain_signal=pcr_signal,
                trap_buildup_signal=trap_signal,
                final_action="NO TRADE / WAIT",
                risk_guard_note="Risk Guard: Trap/Fake-Move चेतावनी सक्रिय है, इसलिए नई एंट्री रोकी गई।",
                paper_trade=current_trade,
            )

        rule_suffix = f" | Matched Strategy Rule: {strategy_rule_matched}" if strategy_rule_matched else ""

        if chart_trend == "UPSIDE" and "Bullish" in oc_signal:
            action = "BUY CALL SETUP"
            note = f"Upside + Bullish Option Chain संरेखित।{rule_suffix}"
            if market_open and auto_paper_enabled and self.paper_engine.active_trade is None:
                current_trade = self.paper_engine.open_paper_trade(symbol, action, ltp, note)
        elif chart_trend == "DOWNSIDE" and "Bearish" in oc_signal:
            action = "BUY PUT SETUP"
            note = f"Downside + Bearish Option Chain संरेखित।{rule_suffix}"
            if market_open and auto_paper_enabled and self.paper_engine.active_trade is None:
                current_trade = self.paper_engine.open_paper_trade(symbol, action, ltp, note)
        else:
            action = "NO TRADE / WAIT"
            note = f"संकेत पूरी तरह एक दिशा में नहीं हैं।{rule_suffix}"

        return AgentBundleOutput(
            option_chain_signal=oc_signal,
            pcr_max_pain_signal=pcr_signal,
            trap_buildup_signal=trap_signal,
            final_action=action,
            risk_guard_note=note,
            paper_trade=current_trade,
        )


# --- प्रोफेशनल डार्क कार्ड UI ---
def render_command_deck(symbol: str, ltp: float, out: AgentBundleOutput):
    action_color = {
        "BUY CALL SETUP": "#16a34a",
        "BUY PUT SETUP": "#dc2626",
        "NO TRADE / WAIT": "#d97706",
    }.get(out.final_action, "#475569")

    st.markdown(
        f"""
        <div style="background:#0b1120;border:1px solid #1e293b;border-left:5px solid {action_color};
                    border-radius:12px;padding:16px;color:#f8fafc;margin-bottom:12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
                <div style="font-size:17px;font-weight:700;">🧠 Trading Brain Command — {symbol} (LTP: {ltp:.2f})</div>
                <div style="background:{action_color};color:#fff;padding:4px 10px;border-radius:999px;font-size:12px;font-weight:700;">
                    {out.final_action}
                </div>
            </div>
            <div style="margin-top:10px;font-size:13px;color:#e2e8f0;line-height:1.6;">
                <b>Option Chain Agent:</b> {out.option_chain_signal}<br>
                <b>PCR & Max Pain Agent:</b> {out.pcr_max_pain_signal}<br>
                <b>Trap & Buildup Agent:</b> {out.trap_buildup_signal}<br>
                <b>Risk Guard:</b> {out.risk_guard_note}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if out.paper_trade:
        pt = out.paper_trade
        st.markdown(
            f"""
            <div style="background:#111827;border:1px solid #334155;border-radius:12px;padding:14px;color:#f8fafc;">
                <div style="font-weight:700;font-size:15px;">📄 Auto Paper-Trade ({pt.trade_id}) — {pt.status}</div>
                <div style="font-size:13px;color:#cbd5e1;margin-top:6px;line-height:1.6;">
                    <b>Direction:</b> {pt.direction} | <b>Entry:</b> {pt.entry_price:.2f} | <b>Live P&L:</b> {pt.pnl_points:+.2f} pts<br>
                    <b>SL:</b> {pt.stop_loss:.2f} | <b>Trailing SL:</b> {pt.trailing_sl:.2f} | <b>T1 / T2:</b> {pt.target_1:.2f} / {pt.target_2:.2f}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


if __name__ == "__main__":
    st.set_page_config(page_title="My AI Trading Brain — Agents & Paper Trade", layout="centered")
    st.title("My AI Trading Brain — Agent Pipeline")

    if "paper_engine" not in st.session_state:
        st.session_state.paper_engine = AutoPaperTradingEngine()

    oc_agent = OptionChainAgent()
    pcr_agent = PcrMaxPainAgent()
    trap_agent = TrapAndBuildupAgent()
    guard_agent = RiskGuardAndSummaryAgent(st.session_state.paper_engine)

    # आपके पुराने ऐप के सेक्शन 2-4 से आने वाला डेटा यहाँ जुड़ सकता है
    ltp = 25607.20
    oc_sig = oc_agent.analyze({"total_call_oi": 1800000, "total_put_oi": 1500000, "call_chg_oi": 250000, "put_chg_oi": 90000})
    pcr_sig = pcr_agent.analyze(ltp=ltp, pcr=0.71, max_pain=25700.0)
    trap_sig = trap_agent.analyze("Price Mov...", "Flat / No F...", breakout_confirmed=False, volume_spike=False)

    output = guard_agent.evaluate(
        symbol="NIFTY",
        ltp=ltp,
        chart_trend="DOWNSIDE",
        oc_signal=oc_sig,
        pcr_signal=pcr_sig,
        trap_signal=trap_sig,
        strategy_rule_matched=None,
        auto_paper_enabled=True,
    )
    render_command_deck("NIFTY", ltp, output)
