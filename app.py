import streamlit as st
import pandas as pd
import json
import random
import io
from collections import Counter
from math import comb
from pathlib import Path
import plotly.express as px
import plotly.graph_objects as go

# Page config
st.set_page_config(
    page_title="Champions Cup Simulator",
    page_icon="trophy",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# CSS
st.markdown("""
<style>
  .stApp { background-color: #0e1117; }
  .cc-header {
    background: linear-gradient(135deg,#1a1a2e 0%,#16213e 60%,#0f3460 100%);
    border:2px solid #FFD700; border-radius:12px;
    padding:20px 30px 14px; margin-bottom:20px; text-align:center;
  }
  .cc-header h1 { color:#FFD700; font-size:2.2em; margin:0; letter-spacing:2px; }
  .cc-header p  { color:#aaa; margin:4px 0 0; font-size:0.9em; }
  .stTabs [data-baseweb="tab-list"] { gap:4px; flex-wrap:wrap; }
  .stTabs [data-baseweb="tab"] {
    background:#16213e; color:#ccc; border-radius:6px 6px 0 0;
    padding:7px 14px; font-weight:600; border:1px solid #2a2a4a;
  }
  .stTabs [aria-selected="true"] {
    background:#FFD700 !important; color:#000 !important; border-color:#FFD700 !important;
  }
  .win-box {
    text-align:center; border-radius:10px; padding:18px;
    font-size:1.4em; font-weight:bold; margin:10px 0;
  }
  .log-box {
    background:#111827; border:1px solid #2a2a4a; border-radius:8px;
    padding:12px; max-height:380px; overflow-y:auto; font-size:0.85em; line-height:1.7;
  }
</style>
""", unsafe_allow_html=True)

# ---- Paths & defaults --------------------------------------------------------
# Flexible: nutzt data/ Unterordner falls vorhanden, sonst Hauptordner (z.B. Streamlit Cloud)
_ROOT = Path(__file__).parent
_SUB  = _ROOT / "data"
DATA_DIR = _SUB if _SUB.exists() else _ROOT
try:
    DATA_DIR.mkdir(exist_ok=True)
except Exception:
    pass  # read-only filesystem (Streamlit Cloud) – kein Problem

CARDS_FILE = DATA_DIR / "cards.json"
RULES_FILE = DATA_DIR / "rules.json"
DECKS_FILE = DATA_DIR / "decks.json"
BATCH_FILE = DATA_DIR / "batch_results.json"

DEFAULT_RULES = {
    "LP_Start": 8000, "Starthand": 5, "Karten_pro_Zug": 1,
    "Min_Deck": 20, "Max_Deck": 60, "Max_Kopien_pro_Karte": 3,
    "Extra_Deck_Max": 15, "Monsterfelder": 5, "Zauber_Fallen_Felder": 5,
    "Tribute_Level_5_6": 1, "Tribute_Level_7_plus": 2, "Max_Runden": 20,
    "Verbotene_Karten": [], "Limitierte_Karten": [], "Semi_Limitierte_Karten": [],
    "Hausregeln": "",
}

DEFAULT_CARDS = [
    {"Name":"Der Hepder","Kartenkategorie":"Monster","Untertyp":"Effekt",
     "Effekt":"Wenn diese Karte normal beschworen wird: Ziehe 1 Karte.",
     "ATK":1800,"VER":1000,"Stufe":4},
    {"Name":"Hitze","Kartenkategorie":"Zauber","Untertyp":"Normal",
     "Effekt":"Alle Wassermonster auf dem Spielfeld erhalten -500 ATK.",
     "ATK":0,"VER":0,"Stufe":0},
    {"Name":"Zauber der Erneuerung","Kartenkategorie":"Zauber","Untertyp":"Normal",
     "Effekt":"Ziehe 2 Karten, dann lege 1 Karte aus deiner Hand ab.",
     "ATK":0,"VER":0,"Stufe":0},
]

CAT_COLORS = {"Monster":"#b85c00","Zauber":"#1a3a8f","Falle":"#6a006a"}
CAT_ICONS  = {"Monster":"[M]","Zauber":"[Z]","Falle":"[F]"}

# ---- I/O ---------------------------------------------------------------------
def _load(path, default):
    if path.exists():
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default() if callable(default) else default

def _save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def load_cards():  return _load(CARDS_FILE, list(DEFAULT_CARDS))
def save_cards(c): _save(CARDS_FILE, c)
def load_rules():  return _load(RULES_FILE, dict(DEFAULT_RULES))
def save_rules(r): _save(RULES_FILE, r)
def load_decks():  return _load(DECKS_FILE, {})
def save_decks(d): _save(DECKS_FILE, d)
def load_batch():  return _load(BATCH_FILE, [])
def save_batch(b): _save(BATCH_FILE, b)

# ---- Session state -----------------------------------------------------------
if "cards"         not in st.session_state: st.session_state.cards         = load_cards()
if "rules"         not in st.session_state: st.session_state.rules         = load_rules()
if "decks"         not in st.session_state: st.session_state.decks         = load_decks()
if "deck1"         not in st.session_state: st.session_state.deck1         = {}
if "deck2"         not in st.session_state: st.session_state.deck2         = {}
if "batch_results" not in st.session_state: st.session_state.batch_results = load_batch()
if "single_result" not in st.session_state: st.session_state.single_result = None

# ---- Helpers -----------------------------------------------------------------
def get_card(name):
    return next((c for c in st.session_state.cards if c["Name"] == name), None)

def p_at_least_one(N, K, n):
    if K <= 0 or N <= 0 or n <= 0: return 0.0
    if N - K < n: return 1.0
    return 1 - comb(N - K, n) / comb(N, n)

def p_exactly(N, K, n, k):
    if k > min(K, n) or k < max(0, n - (N - K)): return 0.0
    return comb(K, k) * comb(N - K, n - k) / comb(N, n)

# ---- Game simulation engine --------------------------------------------------
def _parse_effect(card_name, hand, field_own, field_opp, lp_own, lp_opp, draw_pile, rules):
    c = get_card(card_name)
    if not c: return lp_own, lp_opp, []
    eff  = c.get("Effekt", "").lower()
    logs = []
    lp_max = rules.get("LP_Start", 8000)

    if "ziehe" in eff and "karte" in eff:
        n_draw = 2 if "2" in eff else 1
        for _ in range(n_draw):
            if draw_pile:
                hand.append(draw_pile.pop(0))
        logs.append(f"  -> Effekt: Zieht {n_draw} Karte(n).")

    if "heile" in eff:
        lp_own = min(lp_own + 500, lp_max)
        logs.append("  -> Effekt: Heilt 500 LP.")

    if "erhalten -" in eff and field_opp:
        logs.append("  -> Effekt: Gegnerische Monster -500 ATK (vereinfacht).")

    if "direktschaden" in eff or "schaden" in eff:
        lp_opp = max(0, lp_opp - 500)
        logs.append(f"  -> Effekt: 500 Direktschaden -> S2 LP: {lp_opp}")

    return lp_own, lp_opp, logs


def simulate_game(deck1_dict, deck2_dict, rules, max_turns=None, verbose=True):
    if max_turns is None:
        max_turns = rules.get("Max_Runden", 20)

    lp1 = rules.get("LP_Start", 8000)
    lp2 = rules.get("LP_Start", 8000)
    hand_size = rules.get("Starthand", 5)
    draw_n    = rules.get("Karten_pro_Zug", 1)

    dl1 = [n for n, cnt in deck1_dict.items() for _ in range(cnt)]
    dl2 = [n for n, cnt in deck2_dict.items() for _ in range(cnt)]
    random.shuffle(dl1)
    random.shuffle(dl2)

    hand1, pile1 = list(dl1[:hand_size]), list(dl1[hand_size:])
    hand2, pile2 = list(dl2[:hand_size]), list(dl2[hand_size:])
    field1, field2 = [], []
    log = []

    def mons(hand):
        return [n for n in hand if get_card(n) and get_card(n)["Kartenkategorie"] == "Monster"]

    def spells(hand):
        return [n for n in hand if get_card(n) and get_card(n)["Kartenkategorie"] == "Zauber"]

    def traps(hand):
        return [n for n in hand if get_card(n) and get_card(n)["Kartenkategorie"] == "Falle"]

    def c_atk(n): return (get_card(n) or {}).get("ATK", 0)
    def c_ver(n): return (get_card(n) or {}).get("VER", 0)

    for turn in range(1, max_turns + 1):
        # -- Player 1 turn --
        if verbose: log.append(f"== Runde {turn} | Spieler 1 (LP: {lp1}) ==")

        if turn > 1:
            for _ in range(draw_n):
                if pile1:
                    hand1.append(pile1.pop(0))
                else:
                    if verbose: log.append("  S1: Deck leer -> Spieler 2 gewinnt!")
                    return {"winner": 2, "turns": turn, "lp1": 0, "lp2": lp2, "log": log}

        m1 = mons(hand1)
        if m1:
            best = max(m1, key=c_atk)
            hand1.remove(best)
            field1.append(best)
            c = get_card(best)
            if verbose:
                log.append(f"  Beschwort: {best} (ATK {c['ATK']} / VER {c['VER']})")
            lp1, lp2, el = _parse_effect(best, hand1, field1, field2, lp1, lp2, pile1, rules)
            if verbose: log.extend(el)

        for sp in spells(hand1)[:2]:
            lp1, lp2, el = _parse_effect(sp, hand1, field1, field2, lp1, lp2, pile1, rules)
            hand1.remove(sp)
            if verbose:
                log.append(f"  Zauber: {sp}")
                log.extend(el)

        for atk_name in list(field1):
            if lp2 <= 0: break
            atk_val = c_atk(atk_name)
            if field2:
                def_name = min(field2, key=c_ver)
                def_val  = c_ver(def_name)
                if atk_val > def_val:
                    diff = atk_val - def_val
                    lp2 -= diff
                    field2.remove(def_name)
                    if verbose:
                        log.append(f"  {atk_name}({atk_val}) schlaegt {def_name}({def_val}): -{diff} LP -> S2 LP: {max(0,lp2)}")
                elif atk_val == def_val:
                    field1.remove(atk_name)
                    field2.remove(def_name)
                    if verbose: log.append(f"  {atk_name} vs {def_name}: Beide zerstoert.")
                    break
                else:
                    diff = def_val - atk_val
                    lp1 -= diff
                    field1.remove(atk_name)
                    if verbose:
                        log.append(f"  {atk_name}({atk_val}) vs {def_name}({def_val}): {atk_name} zerstoert, -{diff} LP -> S1 LP: {max(0,lp1)}")
                    break
            else:
                lp2 -= atk_val
                if verbose: log.append(f"  Direktangriff {atk_name}({atk_val}) -> S2 LP: {max(0,lp2)}")

        if lp2 <= 0:
            if verbose: log.append(f"*** Spieler 1 gewinnt in Runde {turn}! ***")
            return {"winner": 1, "turns": turn, "lp1": max(0, lp1), "lp2": 0, "log": log}

        if traps(hand1):
            trap = traps(hand1)[0]
            lp1 = min(lp1 + 300, rules.get("LP_Start", 8000))
            hand1.remove(trap)
            if verbose: log.append(f"  Falle {trap}: +300 LP")

        # -- Player 2 turn --
        if verbose: log.append(f"== Runde {turn} | Spieler 2 (LP: {lp2}) ==")

        for _ in range(draw_n):
            if pile2:
                hand2.append(pile2.pop(0))
            else:
                if verbose: log.append("  S2: Deck leer -> Spieler 1 gewinnt!")
                return {"winner": 1, "turns": turn, "lp1": lp1, "lp2": 0, "log": log}

        m2 = mons(hand2)
        if m2:
            best = max(m2, key=c_atk)
            hand2.remove(best)
            field2.append(best)
            c = get_card(best)
            if verbose:
                log.append(f"  Beschwort: {best} (ATK {c['ATK']} / VER {c['VER']})")
            lp2, lp1, el = _parse_effect(best, hand2, field2, field1, lp2, lp1, pile2, rules)
            if verbose: log.extend(el)

        for sp in spells(hand2)[:2]:
            lp2, lp1, el = _parse_effect(sp, hand2, field2, field1, lp2, lp1, pile2, rules)
            hand2.remove(sp)
            if verbose:
                log.append(f"  Zauber: {sp}")
                log.extend(el)

        for atk_name in list(field2):
            if lp1 <= 0: break
            atk_val = c_atk(atk_name)
            if field1:
                def_name = min(field1, key=c_ver)
                def_val  = c_ver(def_name)
                if atk_val > def_val:
                    diff = atk_val - def_val
                    lp1 -= diff
                    field1.remove(def_name)
                    if verbose:
                        log.append(f"  {atk_name}({atk_val}) schlaegt {def_name}({def_val}): -{diff} LP -> S1 LP: {max(0,lp1)}")
                elif atk_val == def_val:
                    field2.remove(atk_name)
                    field1.remove(def_name)
                    if verbose: log.append(f"  {atk_name} vs {def_name}: Beide zerstoert.")
                    break
                else:
                    diff = def_val - atk_val
                    lp2 -= diff
                    field2.remove(atk_name)
                    if verbose:
                        log.append(f"  {atk_name}({atk_val}) vs {def_name}({def_val}): {atk_name} zerstoert, -{diff} LP -> S2 LP: {max(0,lp2)}")
                    break
            else:
                lp1 -= atk_val
                if verbose: log.append(f"  Direktangriff {atk_name}({atk_val}) -> S1 LP: {max(0,lp1)}")

        if lp1 <= 0:
            if verbose: log.append(f"*** Spieler 2 gewinnt in Runde {turn}! ***")
            return {"winner": 2, "turns": turn, "lp1": 0, "lp2": max(0, lp2), "log": log}

        if traps(hand2):
            trap = traps(hand2)[0]
            lp2 = min(lp2 + 300, rules.get("LP_Start", 8000))
            hand2.remove(trap)
            if verbose: log.append(f"  Falle {trap}: +300 LP")

    # Time limit
    if lp1 > lp2:   winner, msg = 1, f"Zeitlimit: Spieler 1 gewinnt (LP {lp1} vs {lp2})"
    elif lp2 > lp1: winner, msg = 2, f"Zeitlimit: Spieler 2 gewinnt (LP {lp2} vs {lp1})"
    else:            winner, msg = 0, "Zeitlimit: Unentschieden"
    if verbose: log.append(msg)
    return {"winner": winner, "turns": max_turns, "lp1": max(0, lp1), "lp2": max(0, lp2), "log": log}


# ---- Header ------------------------------------------------------------------
st.markdown("""
<div class="cc-header">
  <h1>&#127942; CHAMPIONS CUP</h1>
  <p>Kartenspiel-Entwicklungs &amp; Balancing-Simulator &middot; Yu-Gi-Oh Regeln</p>
</div>
""", unsafe_allow_html=True)

all_cards = st.session_state.cards
m1, m2, m3, m4 = st.columns(4)
m1.metric("Karten gesamt", len(all_cards))
m2.metric("Monster",  sum(1 for c in all_cards if c["Kartenkategorie"] == "Monster"))
m3.metric("Zauber",   sum(1 for c in all_cards if c["Kartenkategorie"] == "Zauber"))
m4.metric("Fallen",   sum(1 for c in all_cards if c["Kartenkategorie"] == "Falle"))

# ---- Tabs --------------------------------------------------------------------
tab_single, tab_batch, tab_cards, tab_rules_t, tab_excel, tab_report = st.tabs([
    "Einzelsimulation",
    "Batch-Simulation",
    "Karten verwalten",
    "Regeln anpassen",
    "Excel-Import/Export",
    "Balancing-Report",
])


# ==============================================================================
# TAB 1 -- EINZELSIMULATION
# ==============================================================================
with tab_single:
    st.header("Einzelsimulation")
    st.caption("Simuliert eine komplette Partie zwischen zwei Decks mit vollem Spielprotokoll.")

    rules_s     = st.session_state.rules
    saved_decks = st.session_state.decks
    deck_names  = list(saved_decks.keys())

    col_d1, col_vs, col_d2 = st.columns([5, 1, 5])

    with col_d1:
        st.subheader("Spieler 1")
        if deck_names:
            d1_choice = st.selectbox("Deck Spieler 1", ["-- Schnell-Deck --"] + deck_names, key="s1_deck", label_visibility="collapsed")
            if d1_choice != "-- Schnell-Deck --":
                st.session_state.deck1 = dict(saved_decks[d1_choice])

        d1_total = sum(st.session_state.deck1.values())
        if d1_total:
            st.caption(f"{d1_total} Karten geladen")
        else:
            st.info("Kein Deck. Schnell-Deck nutzen.")

        if st.button("Zufalls-Deck S1", use_container_width=True):
            pool = [c for c in st.session_state.cards if c["Kartenkategorie"] in ("Monster", "Zauber")]
            if len(pool) >= 5:
                chosen = random.sample(pool, min(len(pool), 12))
                st.session_state.deck1 = {c["Name"]: 2 for c in chosen}
                st.rerun()
            else:
                st.error("Nicht genug Karten in der Datenbank!")

    with col_vs:
        st.markdown("<div style='text-align:center;font-size:2em;padding-top:50px;color:#FFD700'>VS</div>", unsafe_allow_html=True)

    with col_d2:
        st.subheader("Spieler 2")
        if deck_names:
            d2_choice = st.selectbox("Deck Spieler 2", ["-- Schnell-Deck --"] + list(reversed(deck_names)), key="s2_deck", label_visibility="collapsed")
            if d2_choice != "-- Schnell-Deck --":
                st.session_state.deck2 = dict(saved_decks[d2_choice])

        d2_total = sum(st.session_state.deck2.values())
        if d2_total:
            st.caption(f"{d2_total} Karten geladen")
        else:
            st.info("Kein Deck. Schnell-Deck nutzen.")

        if st.button("Zufalls-Deck S2", use_container_width=True):
            pool = [c for c in st.session_state.cards if c["Kartenkategorie"] in ("Monster", "Zauber")]
            if len(pool) >= 5:
                chosen = random.sample(pool, min(len(pool), 12))
                st.session_state.deck2 = {c["Name"]: 2 for c in chosen}
                st.rerun()
            else:
                st.error("Nicht genug Karten in der Datenbank!")

    st.divider()

    can_sim = sum(st.session_state.deck1.values()) > 0 and sum(st.session_state.deck2.values()) > 0
    if st.button("Partie starten", type="primary", use_container_width=True, disabled=not can_sim):
        result = simulate_game(st.session_state.deck1, st.session_state.deck2, rules_s, verbose=True)
        st.session_state.single_result = result

    if not can_sim:
        st.info("Lade Decks fuer beide Spieler oder nutze den Zufalls-Deck-Button.")

    res = st.session_state.single_result
    if res:
        st.divider()
        rc1, rc2, rc3 = st.columns(3)
        w = res["winner"]
        if w == 1:
            rc1.markdown('<div class="win-box" style="background:#1a3a1a;border:2px solid #22c55e;color:#22c55e">Spieler 1 gewinnt!</div>', unsafe_allow_html=True)
            rc3.markdown('<div class="win-box" style="background:#2a1a1a;border:2px solid #ef4444;color:#ef4444">Spieler 2 verliert</div>', unsafe_allow_html=True)
        elif w == 2:
            rc1.markdown('<div class="win-box" style="background:#2a1a1a;border:2px solid #ef4444;color:#ef4444">Spieler 1 verliert</div>', unsafe_allow_html=True)
            rc3.markdown('<div class="win-box" style="background:#1a3a1a;border:2px solid #22c55e;color:#22c55e">Spieler 2 gewinnt!</div>', unsafe_allow_html=True)
        else:
            rc1.markdown('<div class="win-box" style="background:#1a2a3a;border:2px solid #FFD700;color:#FFD700">Unentschieden</div>', unsafe_allow_html=True)
            rc3.markdown('<div class="win-box" style="background:#1a2a3a;border:2px solid #FFD700;color:#FFD700">Unentschieden</div>', unsafe_allow_html=True)
        with rc2:
            st.metric("Runden", res["turns"])
            st.metric("Rest-LP", f"S1: {res['lp1']:,}  |  S2: {res['lp2']:,}")

        lp_start = rules_s.get("LP_Start", 8000)
        fig_lp = go.Figure()
        fig_lp.add_bar(name="Spieler 1", x=["Spieler 1"], y=[res["lp1"]],
                       marker_color="#22c55e" if w == 1 else "#ef4444")
        fig_lp.add_bar(name="Spieler 2", x=["Spieler 2"], y=[res["lp2"]],
                       marker_color="#22c55e" if w == 2 else "#ef4444")
        fig_lp.add_hline(y=lp_start, line_dash="dot", line_color="#555",
                         annotation_text=f"Start-LP: {lp_start}")
        fig_lp.update_layout(
            title="Verbleibende Lebenspunkte",
            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(255,255,255,0.03)",
            font_color="white", barmode="group", height=260,
            showlegend=False, margin=dict(t=40, b=10),
        )
        st.plotly_chart(fig_lp, use_container_width=True)

        st.subheader("Spielprotokoll")
        log_html = "<br>".join(
            f"<span style='color:#FFD700;font-weight:bold'>{l}</span>"
            if l.startswith("==") or "gewinnt" in l
            else l
            for l in res["log"]
        )
        st.markdown(f'<div class="log-box">{log_html}</div>', unsafe_allow_html=True)


# ==============================================================================
# TAB 2 -- BATCH-SIMULATION
# ==============================================================================
with tab_batch:
    st.header("Batch-Simulation")
    st.caption("Fuehrt viele Partien automatisch durch und zeigt aggregierte Statistiken.")

    rules_b     = st.session_state.rules
    saved_decks = st.session_state.decks
    deck_names  = list(saved_decks.keys())

    col_b1, col_b2, col_b3 = st.columns([3, 3, 2])
    with col_b1:
        bd1 = st.selectbox("Deck Spieler 1", deck_names if deck_names else ["(keine Decks)"], key="batch_d1")
    with col_b2:
        bd2 = st.selectbox("Deck Spieler 2", list(reversed(deck_names)) if deck_names else ["(keine Decks)"], key="batch_d2")
    with col_b3:
        n_batch = st.select_slider("Partien", [50, 100, 200, 500, 1000], value=200)

    can_batch = bool(deck_names) and bd1 in saved_decks and bd2 in saved_decks

    if st.button(f"{n_batch} Partien simulieren", type="primary", use_container_width=True, disabled=not can_batch):
        deck_a = saved_decks[bd1]
        deck_b = saved_decks[bd2]
        results = []
        prog = st.progress(0, f"Simuliere 0 / {n_batch} ...")
        for i in range(n_batch):
            r = simulate_game(deck_a, deck_b, rules_b, verbose=False)
            r["deck1_name"] = bd1
            r["deck2_name"] = bd2
            results.append(r)
            if i % max(1, n_batch // 40) == 0:
                prog.progress((i+1)/n_batch, f"Simuliere {i+1} / {n_batch} ...")
        prog.progress(1.0, "Fertig!")
        st.session_state.batch_results = results
        save_batch(results)

    if not can_batch:
        st.info("Speichere zuerst Decks im Tab 'Karten verwalten'.")

    if st.session_state.batch_results:
        results  = st.session_state.batch_results
        n        = len(results)
        w1       = sum(1 for r in results if r["winner"] == 1)
        w2       = sum(1 for r in results if r["winner"] == 2)
        draws    = sum(1 for r in results if r["winner"] == 0)
        avg_t    = sum(r["turns"] for r in results) / n
        d1_name  = results[0].get("deck1_name", "Spieler 1")
        d2_name  = results[0].get("deck2_name", "Spieler 2")

        st.divider()
        st.subheader(f"Ergebnisse: {n} Partien -- {d1_name} vs {d2_name}")

        bm1, bm2, bm3, bm4, bm5 = st.columns(5)
        bm1.metric(f"Siege {d1_name}", w1,  f"{w1/n*100:.1f}%")
        bm2.metric(f"Siege {d2_name}", w2,  f"{w2/n*100:.1f}%")
        bm3.metric("Unentschieden",    draws, f"{draws/n*100:.1f}%")
        bm4.metric("Ø Runden",         f"{avg_t:.1f}")
        bm5.metric("Balance",          "OK" if abs(w1-w2)/n < 0.1 else "Unausgeglichen")

        bc1, bc2 = st.columns(2)
        with bc1:
            fig_wr = go.Figure(go.Pie(
                labels=[f"{d1_name} gewinnt", f"{d2_name} gewinnt", "Unentschieden"],
                values=[w1, w2, draws],
                marker_colors=["#22c55e","#ef4444","#FFD700"],
                hole=0.4, textinfo="label+percent",
            ))
            fig_wr.update_layout(
                title="Siegrate", paper_bgcolor="rgba(0,0,0,0)",
                font_color="white", height=300, margin=dict(t=50,b=10), showlegend=False,
            )
            st.plotly_chart(fig_wr, use_container_width=True)

        with bc2:
            turn_counts = Counter(r["turns"] for r in results)
            fig_turns = go.Figure(go.Bar(
                x=sorted(turn_counts.keys()),
                y=[turn_counts[k] for k in sorted(turn_counts.keys())],
                marker_color="#4169E1",
            ))
            fig_turns.update_layout(
                title="Rundenzahl-Verteilung",
                xaxis_title="Runden", yaxis_title="Anzahl Partien",
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(255,255,255,0.03)",
                font_color="white", height=300, margin=dict(t=50,b=10),
            )
            st.plotly_chart(fig_turns, use_container_width=True)

        lp_fig = go.Figure()
        lp_fig.add_trace(go.Box(y=[r["lp1"] for r in results], name=f"{d1_name}", marker_color="#22c55e"))
        lp_fig.add_trace(go.Box(y=[r["lp2"] for r in results], name=f"{d2_name}", marker_color="#ef4444"))
        lp_fig.update_layout(
            title="Verbleibende LP (Verteilung)",
            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(255,255,255,0.03)",
            font_color="white", height=280, margin=dict(t=50,b=10),
        )
        st.plotly_chart(lp_fig, use_container_width=True)

        with st.expander("Letzte 20 Partien"):
            rows = [{"Partie": i+1,
                     "Gewinner": d1_name if r["winner"]==1 else (d2_name if r["winner"]==2 else "--"),
                     "Runden": r["turns"],
                     f"LP {d1_name}": r["lp1"],
                     f"LP {d2_name}": r["lp2"]}
                    for i, r in enumerate(results[-20:])]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


# ==============================================================================
# TAB 3 -- KARTEN VERWALTEN
# ==============================================================================
with tab_cards:
    st.header("Karten verwalten")
    st.caption("Werte direkt editieren. Anderungen nach 'Speichern' dauerhaft gespeichert.")

    all_cards = st.session_state.cards

    fc1, fc2 = st.columns([3, 2])
    with fc1:
        card_search = st.text_input("Suche", "", placeholder="Kartenname ...")
    with fc2:
        cat_filter = st.multiselect("Kategorie filtern", ["Monster","Zauber","Falle"],
                                    default=["Monster","Zauber","Falle"])

    df_all = pd.DataFrame(all_cards) if all_cards else pd.DataFrame(
        columns=["Name","Kartenkategorie","Untertyp","Effekt","ATK","VER","Stufe"])

    filtered = df_all.copy()
    if card_search:
        filtered = filtered[filtered["Name"].str.contains(card_search, case=False, na=False)]
    if cat_filter:
        filtered = filtered[filtered["Kartenkategorie"].isin(cat_filter)]

    DISPLAY_COLS = [c for c in ["Name","Kartenkategorie","Effekt","ATK","VER","Stufe","Untertyp"]
                    if c in filtered.columns]

    edited_df = st.data_editor(
        filtered[DISPLAY_COLS].reset_index(drop=True),
        column_config={
            "Name":            st.column_config.TextColumn("Name", width="medium"),
            "Kartenkategorie": st.column_config.SelectboxColumn("Kartenkategorie",
                                options=["Monster","Zauber","Falle"], width="small"),
            "Effekt":          st.column_config.TextColumn("Effekt", width="large"),
            "ATK":             st.column_config.NumberColumn("ATK", min_value=0, max_value=9999, step=100),
            "VER":             st.column_config.NumberColumn("VER", min_value=0, max_value=9999, step=100),
            "Stufe":           st.column_config.NumberColumn("Stufe", min_value=0, max_value=12),
            "Untertyp":        st.column_config.SelectboxColumn("Untertyp",
                                options=["Normal","Effekt","Ritual","Fusion","Synchro","Xyz",
                                         "Ausruestung","Feld","Kontinuierlich","Schnell","Konter"]),
        },
        use_container_width=True, num_rows="dynamic", height=450, key="card_editor",
    )

    sv1, sv2 = st.columns([1, 3])
    with sv1:
        if st.button("Speichern", type="primary", use_container_width=True):
            edited_names = set(filtered["Name"].tolist())
            unchanged    = [c for c in all_cards if c["Name"] not in edited_names]
            new_cards    = []
            for _, row in edited_df.iterrows():
                if not str(row.get("Name","")).strip():
                    continue
                new_cards.append({
                    "Name":            str(row.get("Name","")).strip(),
                    "Kartenkategorie": str(row.get("Kartenkategorie","Monster")),
                    "Untertyp":        str(row.get("Untertyp","Normal")),
                    "Effekt":          str(row.get("Effekt","")),
                    "ATK":             int(row.get("ATK",0) or 0),
                    "VER":             int(row.get("VER",0) or 0),
                    "Stufe":           int(row.get("Stufe",0) or 0),
                })
            st.session_state.cards = unchanged + new_cards
            save_cards(st.session_state.cards)
            st.success(f"{len(st.session_state.cards)} Karten gespeichert.")
            st.rerun()
    with sv2:
        st.caption("Doppelklick auf eine Zelle zum Bearbeiten | Neue Zeile am Ende hinzufuegen | Zeile markieren + Entf. zum Loeschen")

    # -- Deckbauer -------------------------------------------------------------
    st.divider()
    st.subheader("Deckbauer")

    rules_d   = st.session_state.rules
    max_cop   = rules_d.get("Max_Kopien_pro_Karte", 3)
    min_d     = rules_d.get("Min_Deck", 20)
    max_d     = rules_d.get("Max_Deck", 60)
    banned    = rules_d.get("Verbotene_Karten", [])
    limited   = rules_d.get("Limitierte_Karten", [])
    semi_lim  = rules_d.get("Semi_Limitierte_Karten", [])

    db_col, dk_col = st.columns([1, 1], gap="large")

    with db_col:
        st.write("**Kartenpool**")
        pool_search = st.text_input("Kartensuche", "", key="pool_search", placeholder="Suche ...")
        pool_cat    = st.multiselect("Kategorie", ["Monster","Zauber","Falle"],
                                     default=["Monster","Zauber","Falle"],
                                     key="pool_cat")

        shown_pool = [c for c in st.session_state.cards
                      if (not pool_search or pool_search.lower() in c["Name"].lower())
                      and c["Kartenkategorie"] in pool_cat]

        if shown_pool:
            pool_data = []
            for c in shown_pool:
                name = c["Name"]
                pool_data.append({
                    "Karte":   name,
                    "Typ":     c["Kartenkategorie"],
                    "ATK":     str(c["ATK"]) if c["Kartenkategorie"] == "Monster" else "-",
                    "VER":     str(c["VER"]) if c["Kartenkategorie"] == "Monster" else "-",
                    "Deck 1":  st.session_state.deck1.get(name, 0),
                    "Deck 2":  st.session_state.deck2.get(name, 0),
                })
            st.dataframe(pd.DataFrame(pool_data), use_container_width=True,
                         hide_index=True, height=280)

        add_names = [c["Name"] for c in shown_pool]
        if add_names:
            add_card = st.selectbox("Karte hinzufuegen", add_names, key="add_card_select")
            ac1, ac2, ac3 = st.columns(3)
            with ac1:
                if st.button("+ Deck 1", use_container_width=True):
                    eff_max = 1 if add_card in limited else (2 if add_card in semi_lim else max_cop)
                    if add_card not in banned and st.session_state.deck1.get(add_card, 0) < eff_max:
                        st.session_state.deck1[add_card] = st.session_state.deck1.get(add_card, 0) + 1
                        st.rerun()
            with ac2:
                if st.button("+ Deck 2", use_container_width=True):
                    eff_max = 1 if add_card in limited else (2 if add_card in semi_lim else max_cop)
                    if add_card not in banned and st.session_state.deck2.get(add_card, 0) < eff_max:
                        st.session_state.deck2[add_card] = st.session_state.deck2.get(add_card, 0) + 1
                        st.rerun()
            with ac3:
                if st.button("- Entfernen", use_container_width=True):
                    for dk in ["deck1", "deck2"]:
                        d = st.session_state[dk]
                        if add_card in d:
                            if d[add_card] > 1:
                                d[add_card] -= 1
                            else:
                                del d[add_card]
                    st.rerun()

    with dk_col:
        for label, dk_key in [("Deck 1", "deck1"), ("Deck 2", "deck2")]:
            d     = st.session_state[dk_key]
            total = sum(d.values())
            st.write(f"**{label}** -- {total} Karten")
            if 0 < total < min_d:
                st.caption(f"Zu wenig (min. {min_d})")
            elif total > max_d:
                st.caption(f"Zu viele (max. {max_d})")
            elif total > 0:
                st.caption("Gueltig")
            if d:
                st.progress(min(total / max_d, 1.0))
                for nm, cnt in sorted(d.items()):
                    c = get_card(nm)
                    cat = c["Kartenkategorie"] if c else ""
                    st.write(f"{cat[:1]} {nm} x{cnt}")

            sname = st.text_input(f"Name {label}", f"Mein {label}", key=f"save_name_{dk_key}")
            cs1, cs2 = st.columns(2)
            with cs1:
                if st.button(f"Speichern", key=f"btn_save_{dk_key}", use_container_width=True):
                    if d:
                        st.session_state.decks[sname] = dict(d)
                        save_decks(st.session_state.decks)
                        st.success(f"'{sname}' gespeichert!")
                    else:
                        st.warning("Deck leer!")
            with cs2:
                if st.button(f"Leeren", key=f"btn_clear_{dk_key}", use_container_width=True):
                    st.session_state[dk_key] = {}
                    st.rerun()
            st.divider()

    # Saved decks list
    if st.session_state.decks:
        st.write("**Gespeicherte Decks:**")
        for dname, ddeck in list(st.session_state.decks.items()):
            dc1, dc2 = st.columns([4, 1])
            with dc1:
                if st.button(f"Laden: {dname} ({sum(ddeck.values())} Karten)",
                             key=f"load_{dname}", use_container_width=True):
                    st.session_state.deck1 = dict(ddeck)
                    st.rerun()
            with dc2:
                if st.button("X", key=f"del_{dname}"):
                    del st.session_state.decks[dname]
                    save_decks(st.session_state.decks)
                    st.rerun()


# ==============================================================================
# TAB 4 -- REGELN ANPASSEN
# ==============================================================================
with tab_rules_t:
    st.header("Regeln anpassen")

    rules_r   = st.session_state.rules
    all_cards = st.session_state.cards
    rl, rr    = st.columns([1, 1], gap="large")

    with rl:
        st.subheader("Spielparameter")
        with st.form("rules_form"):
            st.write("**Grundregeln**")
            lp         = st.number_input("Start-LP",             100, 99999, rules_r.get("LP_Start",8000),       step=500)
            starthand  = st.number_input("Startkarten",           1, 10,    rules_r.get("Starthand",5))
            draw_turn  = st.number_input("Karten ziehen pro Zug", 0, 5,     rules_r.get("Karten_pro_Zug",1))
            max_turns  = st.number_input("Max. Runden pro Partie",5, 50,    rules_r.get("Max_Runden",20))

            st.write("**Deck-Regeln**")
            min_deck   = st.number_input("Min. Deckgroesse",      1, 200,   rules_r.get("Min_Deck",20))
            max_deck   = st.number_input("Max. Deckgroesse",       1, 200,   rules_r.get("Max_Deck",60))
            max_copies = st.number_input("Max. Kopien pro Karte",  1, 10,    rules_r.get("Max_Kopien_pro_Karte",3))
            extra_max  = st.number_input("Extra-Deck Max.",        0, 30,    rules_r.get("Extra_Deck_Max",15))

            st.write("**Spielfeld**")
            mon_zones  = st.number_input("Monsterfelder",          1, 10,    rules_r.get("Monsterfelder",5))
            st_zones   = st.number_input("Zauber-/Fallen-Felder",  1, 10,    rules_r.get("Zauber_Fallen_Felder",5))

            st.write("**Beschwoerungs-Regeln**")
            trib_56    = st.number_input("Tribute Stufe 5-6",      0, 3,     rules_r.get("Tribute_Level_5_6",1))
            trib_7     = st.number_input("Tribute Stufe 7+",       0, 3,     rules_r.get("Tribute_Level_7_plus",2))

            sv_col, rs_col = st.columns(2)
            saved_r = sv_col.form_submit_button("Speichern", type="primary", use_container_width=True)
            reset_r = rs_col.form_submit_button("Yu-Gi-Oh Standard", use_container_width=True)

            if saved_r:
                st.session_state.rules.update({
                    "LP_Start": int(lp), "Starthand": int(starthand),
                    "Karten_pro_Zug": int(draw_turn), "Max_Runden": int(max_turns),
                    "Min_Deck": int(min_deck), "Max_Deck": int(max_deck),
                    "Max_Kopien_pro_Karte": int(max_copies), "Extra_Deck_Max": int(extra_max),
                    "Monsterfelder": int(mon_zones), "Zauber_Fallen_Felder": int(st_zones),
                    "Tribute_Level_5_6": int(trib_56), "Tribute_Level_7_plus": int(trib_7),
                })
                save_rules(st.session_state.rules)
                st.success("Regeln gespeichert!")
                st.rerun()
            if reset_r:
                st.session_state.rules = dict(DEFAULT_RULES)
                save_rules(st.session_state.rules)
                st.success("Standard wiederhergestellt!")
                st.rerun()

    with rr:
        r = st.session_state.rules
        st.subheader("Aktuelle Regeluebersicht")
        st.markdown(f"""
| Regel | Wert |
|-------|------|
| Start-LP | **{r.get('LP_Start',8000):,}** |
| Startkarten | **{r.get('Starthand',5)}** |
| Karten/Zug | **{r.get('Karten_pro_Zug',1)}** |
| Max. Runden | **{r.get('Max_Runden',20)}** |
| Deckgroesse | **{r.get('Min_Deck',20)} - {r.get('Max_Deck',60)}** |
| Max. Kopien | **{r.get('Max_Kopien_pro_Karte',3)}x** |
| Extra-Deck | **max. {r.get('Extra_Deck_Max',15)}** |
| Monsterfelder | **{r.get('Monsterfelder',5)}** |
| Zauber/Fallen | **{r.get('Zauber_Fallen_Felder',5)}** |
| Tribute Stufe 5-6 | **{r.get('Tribute_Level_5_6',1)}** |
| Tribute Stufe 7+ | **{r.get('Tribute_Level_7_plus',2)}** |
        """)

        st.divider()
        st.subheader("Bannliste")
        all_names  = [c["Name"] for c in all_cards]
        banned_s   = st.multiselect("Verboten (0 Kopien)",        all_names, default=r.get("Verbotene_Karten",[]))
        limited_s  = st.multiselect("Limitiert (max. 1 Kopie)",   all_names, default=r.get("Limitierte_Karten",[]))
        semi_s     = st.multiselect("Semi-Limitiert (max. 2)",    all_names, default=r.get("Semi_Limitierte_Karten",[]))

        if st.button("Bannliste speichern", use_container_width=True, type="primary"):
            st.session_state.rules["Verbotene_Karten"]       = banned_s
            st.session_state.rules["Limitierte_Karten"]      = limited_s
            st.session_state.rules["Semi_Limitierte_Karten"] = semi_s
            save_rules(st.session_state.rules)
            st.success("Bannliste gespeichert!")
            st.rerun()

        st.divider()
        st.subheader("Hausregeln")
        custom = st.text_area("Eigene Regeln", value=r.get("Hausregeln",""), height=100,
                              label_visibility="collapsed",
                              placeholder="Eigene Regeln, Turnierbedingungen ...")
        if st.button("Hausregeln speichern", use_container_width=True):
            st.session_state.rules["Hausregeln"] = custom
            save_rules(st.session_state.rules)
            st.success("Gespeichert!")


# ==============================================================================
# TAB 5 -- EXCEL IMPORT / EXPORT
# ==============================================================================
with tab_excel:
    st.header("Excel-Import / Export")

    all_cards = st.session_state.cards

    st.subheader("Exportieren")
    ec1, ec2 = st.columns(2)

    with ec1:
        buf = io.BytesIO()
        pd.DataFrame(all_cards).to_excel(buf, index=False)
        st.download_button(
            "Kartendatenbank (.xlsx)", buf.getvalue(),
            "champions_cup_karten.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )

    with ec2:
        if st.session_state.batch_results:
            rows = [{"Partie": i+1, "Gewinner": r["winner"],
                     "Runden": r["turns"], "LP S1": r["lp1"], "LP S2": r["lp2"]}
                    for i, r in enumerate(st.session_state.batch_results)]
            buf2 = io.BytesIO()
            pd.DataFrame(rows).to_excel(buf2, index=False)
            st.download_button(
                "Batch-Ergebnisse (.xlsx)", buf2.getvalue(),
                "batch_ergebnisse.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )
        else:
            st.info("Keine Batch-Ergebnisse zum Exportieren.")

    st.divider()
    st.subheader("XLSX-Vorlage")
    st.markdown("Pflicht-Spalten: **Name**, **Kartenkategorie**, **Effekt** | Optional: Untertyp, ATK, VER, Stufe")
    tmpl_df = pd.DataFrame([
        {"Name":"Beispiel-Monster","Kartenkategorie":"Monster","Untertyp":"Effekt",
         "Effekt":"Karteneffekt hier.","ATK":1800,"VER":1000,"Stufe":4},
        {"Name":"Beispielzauber","Kartenkategorie":"Zauber","Untertyp":"Normal",
         "Effekt":"Zaubereffekt hier.","ATK":0,"VER":0,"Stufe":0},
        {"Name":"Beispielfalle","Kartenkategorie":"Falle","Untertyp":"Normal",
         "Effekt":"Falleneffekt hier.","ATK":0,"VER":0,"Stufe":0},
    ])
    buf_t = io.BytesIO()
    tmpl_df.to_excel(buf_t, index=False)
    st.download_button("Vorlage herunterladen", buf_t.getvalue(), "karten_vorlage.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       use_container_width=True)

    st.divider()
    st.subheader("Importieren")
    uploaded = st.file_uploader("XLSX-Datei hochladen", type=["xlsx"])

    if uploaded:
        try:
            df_up = pd.read_excel(uploaded)
            required = {"Name","Kartenkategorie","Effekt"}
            missing  = required - set(df_up.columns)
            if missing:
                st.error(f"Fehlende Spalten: {', '.join(missing)}")
            else:
                for col, default in [("Untertyp","Normal"),("ATK",0),("VER",0),("Stufe",0)]:
                    if col not in df_up.columns:
                        df_up[col] = default
                df_up.fillna({"Untertyp":"Normal","ATK":0,"VER":0,"Stufe":0,"Effekt":""}, inplace=True)

                st.write(f"**{len(df_up)} Karten erkannt:**")
                st.dataframe(df_up[["Name","Kartenkategorie","Effekt","ATK","VER"]],
                             use_container_width=True, hide_index=True)

                ic1, ic2 = st.columns(2)
                with ic1:
                    if st.button("Hinzufuegen / Aktualisieren", type="primary", use_container_width=True):
                        added, updated = 0, 0
                        for _, row in df_up.iterrows():
                            card = {"Name": str(row["Name"]).strip(),
                                    "Kartenkategorie": str(row["Kartenkategorie"]),
                                    "Untertyp": str(row["Untertyp"]),
                                    "Effekt": str(row["Effekt"]),
                                    "ATK": int(row["ATK"]), "VER": int(row["VER"]),
                                    "Stufe": int(row["Stufe"])}
                            idx = next((i for i, c in enumerate(st.session_state.cards)
                                        if c["Name"] == card["Name"]), None)
                            if idx is not None:
                                st.session_state.cards[idx] = card; updated += 1
                            else:
                                st.session_state.cards.append(card); added += 1
                        save_cards(st.session_state.cards)
                        st.success(f"{added} neu hinzugefuegt, {updated} aktualisiert.")
                        st.rerun()
                with ic2:
                    if st.button("Datenbank komplett ersetzen", use_container_width=True):
                        new_list = [{"Name": str(r["Name"]).strip(),
                                     "Kartenkategorie": str(r["Kartenkategorie"]),
                                     "Untertyp": str(r["Untertyp"]),
                                     "Effekt": str(r["Effekt"]),
                                     "ATK": int(r["ATK"]), "VER": int(r["VER"]),
                                     "Stufe": int(r["Stufe"])}
                                    for _, r in df_up.iterrows()]
                        st.session_state.cards = new_list
                        save_cards(st.session_state.cards)
                        st.success(f"{len(new_list)} Karten importiert.")
                        st.rerun()
        except Exception as e:
            st.error(f"Fehler beim Lesen: {e}")


# ==============================================================================
# TAB 6 -- BALANCING-REPORT
# ==============================================================================
with tab_report:
    st.header("Balancing-Report")

    results   = st.session_state.batch_results
    all_cards = st.session_state.cards

    if not results:
        st.info("Fuehre zuerst eine Batch-Simulation durch.")
    else:
        n       = len(results)
        w1      = sum(1 for r in results if r["winner"] == 1)
        w2      = sum(1 for r in results if r["winner"] == 2)
        draws   = sum(1 for r in results if r["winner"] == 0)
        d1_name = results[0].get("deck1_name", "Spieler 1")
        d2_name = results[0].get("deck2_name", "Spieler 2")
        avg_t   = sum(r["turns"] for r in results) / n

        balance = 100 - abs(w1 - w2) / n * 100
        color   = "#22c55e" if balance > 80 else "#FFD700" if balance > 60 else "#ef4444"
        label   = "Gut ausgewogen" if balance > 80 else "Leicht unausgeglichen" if balance > 60 else "Stark unausgeglichen"

        st.markdown(f"""
        <div style="background:#16213e;border:2px solid {color};border-radius:12px;
                    padding:20px;text-align:center;margin-bottom:20px">
          <div style="font-size:3em;font-weight:bold;color:{color}">{balance:.1f} / 100</div>
          <div style="color:#aaa;font-size:1.1em">Balance-Score &middot; {label}</div>
        </div>
        """, unsafe_allow_html=True)

        rm1, rm2, rm3, rm4 = st.columns(4)
        rm1.metric(f"Siegrate {d1_name}", f"{w1/n*100:.1f}%")
        rm2.metric(f"Siegrate {d2_name}", f"{w2/n*100:.1f}%")
        rm3.metric("Ø Runden",            f"{avg_t:.1f}")
        rm4.metric("Unentschieden",        f"{draws/n*100:.1f}%")

        rp1, rp2 = st.columns(2)
        with rp1:
            fig_gauge = go.Figure(go.Indicator(
                mode="gauge+number",
                value=w1/n*100,
                title={"text": f"Siegrate {d1_name} (%)"},
                gauge={
                    "axis": {"range": [0, 100]},
                    "bar":  {"color": "#22c55e"},
                    "steps": [
                        {"range": [0,  40], "color": "#2a1a1a"},
                        {"range": [40, 60], "color": "#2a2a1a"},
                        {"range": [60,100], "color": "#1a2a1a"},
                    ],
                    "threshold": {"line": {"color":"#FFD700","width":3}, "value": 50},
                },
            ))
            fig_gauge.update_layout(
                paper_bgcolor="rgba(0,0,0,0)", font_color="white",
                height=280, margin=dict(t=60,b=10),
            )
            st.plotly_chart(fig_gauge, use_container_width=True)

        with rp2:
            fig_sc = go.Figure()
            fig_sc.add_trace(go.Scatter(
                x=[r["turns"] for r in results], y=[r["lp1"] for r in results],
                mode="markers", name=d1_name,
                marker=dict(color="#22c55e", opacity=0.4, size=5),
            ))
            fig_sc.add_trace(go.Scatter(
                x=[r["turns"] for r in results], y=[r["lp2"] for r in results],
                mode="markers", name=d2_name,
                marker=dict(color="#ef4444", opacity=0.4, size=5),
            ))
            fig_sc.update_layout(
                title="Rest-LP nach Rundenzahl",
                xaxis_title="Runden", yaxis_title="Rest-LP",
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(255,255,255,0.03)",
                font_color="white", height=280, margin=dict(t=50,b=10),
            )
            st.plotly_chart(fig_sc, use_container_width=True)

        st.divider()
        st.subheader("Empfehlungen")

        if balance < 60:
            loser  = d1_name if w1 < w2 else d2_name
            winner = d2_name if w1 < w2 else d1_name
            st.warning(
                f"**{winner}** gewinnt deutlich haeufiger ({max(w1,w2)/n*100:.0f}%). "
                f"Empfehlung: Staerke das Deck von **{loser}** durch Monster mit hoeheren "
                f"ATK-Werten oder mehr Effektkarten."
            )
        elif balance < 80:
            st.info("Das Balancing ist leicht unausgeglichen. Kleine Anpassungen an Kartenwerten koennen helfen.")
        else:
            st.success("Das Spiel ist gut ausgewogen! Beide Decks haben aehnliche Gewinnchancen.")

        if avg_t < 3:
            st.warning("Partien enden sehr schnell (Ø < 3 Runden) -- ATK-Werte moeglicherweise zu hoch.")
        elif avg_t > 15:
            st.warning("Partien dauern sehr lange (Ø > 15 Runden) -- mehr Angriffsmechaniken erwaegen.")
        else:
            st.success(f"Rundenanzahl ist ausgewogen: Ø {avg_t:.1f} Runden pro Partie.")

        monsters = [c for c in all_cards if c["Kartenkategorie"] == "Monster"]
        if monsters:
            st.divider()
            st.subheader("Karten-Statistiken")
            atk_vals = [c["ATK"] for c in monsters]
            ver_vals = [c["VER"] for c in monsters]
            st.markdown(f"""
| Stat | Wert |
|------|------|
| Anz. Monster | **{len(monsters)}** |
| Ø ATK | **{sum(atk_vals)/len(atk_vals):.0f}** |
| Max ATK | **{max(atk_vals)}** |
| Ø VER | **{sum(ver_vals)/len(ver_vals):.0f}** |
| Max VER | **{max(ver_vals)}** |
            """)
