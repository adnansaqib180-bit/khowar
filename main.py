import json
import os
import re
import sqlite3
import pandas as pd
import streamlit as st

# --- CONFIGURATION ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WORDS_FILE = os.path.join(BASE_DIR, "raw_khoar.txt")
DICT_FILE = os.path.join(BASE_DIR, "dictionary.json")

WORDS_FILE = os.path.join(BASE_DIR, "raw_khoar.txt")
DICT_FILE = os.path.join(BASE_DIR, "dictionary.json")  # Optional: auto-fills meanings if available
DB_FILE = "khowar_annotations.db"

st.set_page_config(page_title="Khowar Dataset Builder", page_icon="🏔️", layout="centered")

# --- DATABASE SETUP ---
def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS annotations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            word TEXT,
            english_meaning TEXT,
            khowar_sentence TEXT,
            english_sentence TEXT,
            contributor TEXT,
            status TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    return conn


conn = init_db()

# --- LOAD DATA ---
@st.cache_data
def load_words():
    if not os.path.exists(WORDS_FILE):
        return []
    with open(WORDS_FILE, "r", encoding="utf-8") as f:
        text = f.read()
    # Splits by newline, space, or comma and keeps unique clean words
    raw_words = re.split(r"[\s,،۔]+", text)
    seen = set()
    clean_words = []
    for w in raw_words:
        w = w.strip()
        if w and len(w) > 1 and not w.isdigit() and w not in seen:
            seen.add(w)
            clean_words.append(w)
    return clean_words

@st.cache_data
def load_reference_dict():
    if not os.path.exists(DICT_FILE):
        return {}
    try:
        with open(DICT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        ref = {}
        for item in data:
            clean_w = re.sub(r"\d+$", "", item.get("word", "")).strip()
            translations = item.get("translations", [])
            eng = ", ".join([t.get("english", "") for t in translations if t.get("english")])
            if clean_w and eng and clean_w not in ref:
                ref[clean_w] = eng
        return ref
    except Exception:
        return {}

all_words = load_words()
ref_dict = load_reference_dict()

# --- HELPER FUNCTIONS ---
def get_completed_words():
    c = conn.cursor()
    c.execute("SELECT word FROM annotations")
    return {row[0] for row in c.fetchall()}

def get_stats():
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM annotations WHERE status='saved'")
    saved_count = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM annotations WHERE status='skipped'")
    skipped_count = c.fetchone()[0]
    return saved_count, skipped_count

def save_entry(word, eng_meaning, khowar_sent, eng_sent, contributor, status="saved"):
    c = conn.cursor()
    c.execute("""
        INSERT OR REPLACE INTO annotations 
        (word, english_meaning, khowar_sentence, english_sentence, contributor, status)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (word, eng_meaning.strip(), khowar_sent.strip(), eng_sent.strip(), contributor.strip(), status))
    conn.commit()

def export_jsonl():
    c = conn.cursor()
    c.execute("SELECT word, english_meaning, khowar_sentence, english_sentence FROM annotations WHERE status='saved'")
    rows = c.fetchall()
    lines = []
    for word, eng_m, kh_s, en_s in rows:
        # Format 1: Word Meaning Instruction Pair
        if eng_m:
            lines.append(json.dumps({
                "instruction": f"What is the English meaning of the Khowar word '{word}'?",
                "output": eng_m
            }, ensure_ascii=False))
        # Format 2: Sentence Translation Pair
        if kh_s and en_s:
            lines.append(json.dumps({
                "instruction": f"Translate this English sentence into Khowar: {en_s}",
                "output": kh_s
            }, ensure_ascii=False))
    return "\n".join(lines)

# --- UI SIDEBAR ---
st.sidebar.title("🏔️ Khowar Data Studio")
contributor = st.sidebar.text_input("Contributor Name", value="Admin")

if not all_words:
    st.error(f"`{WORDS_FILE}` nahi mili! Apni 22k words wali file ko is folder mein `{WORDS_FILE}` ke naam se rakhein.")
    st.stop()

completed = get_completed_words()
saved_count, skipped_count = get_stats()
remaining_words = [w for w in all_words if w not in completed]

st.sidebar.metric("Total Words", len(all_words))
st.sidebar.metric("Saved Entries", saved_count)
st.sidebar.metric("Remaining", len(remaining_words))
st.sidebar.progress(min(len(completed) / max(len(all_words), 1), 1.0))

st.sidebar.markdown("---")
st.sidebar.subheader("📥 Export Fine-Tuning Data")
jsonl_data = export_jsonl()
st.sidebar.download_button(
    label="Download JSONL Dataset",
    data=jsonl_data,
    file_name="khowar_finetune_dataset.jsonl",
    mime="application/json",
    disabled=(saved_count == 0)
)

# --- MAIN ANNOTATION AREA ---
st.title("Khowar Word & Sentence Collector")

if not remaining_words:
    st.success("Mubarak ho! Tamam alfaaz complete ho chuke hain. Sidebar se apni JSONL file download karein.")
    st.stop()

current_word = remaining_words[0]
prefill_meaning = ref_dict.get(current_word, "")

# RTL Styled Box for Khowar Word
st.markdown(f"""
<div style="background-color: #1e293b; padding: 25px; border-radius: 12px; text-align: center; margin-bottom: 20px;">
    <span style="color: #94a3b8; font-size: 14px;">Current Khowar Word</span>
    <h1 style="color: #f8fafc; font-size: 48px; margin: 10px 0; direction: rtl; font-family: 'Noto Nastaliq Urdu', Arial;">{current_word}</h1>
</div>
""", unsafe_allow_html=True)

with st.form(key=f"form_{current_word}", clear_on_submit=True):
    eng_meaning = st.text_input(
        "1. English Meaning (or Urdu/English)",
        value=prefill_meaning,
        placeholder="e.g., bread, hospitality, mountain..."
    )
    khowar_sent = st.text_input(
        "2. Khowar Example Sentence (Perso-Arabic or Roman)",
        placeholder="Is lafz ko istemal karte hue ek Khowar jumla likhein..."
    )
    eng_sent = st.text_input(
        "3. English Translation of the Sentence",
        placeholder="Write the English translation of the sentence above..."
    )

    col1, col2 = st.columns([3, 1])
    with col1:
        submit_btn = st.form_submit_button("✅ Save & Next Word", use_container_width=True, type="primary")
    with col2:
        skip_btn = st.form_submit_button("⏭️ Skip / Invalid", use_container_width=True)

    if submit_btn:
        if not eng_meaning.strip() and not khowar_sent.strip():
            st.warning("Save karne se pehle kam az kam meaning ya sentence likhein.")
        else:
            save_entry(current_word, eng_meaning, khowar_sent, eng_sent, contributor, status="saved")
            st.rerun()

    if skip_btn:
        save_entry(current_word, "", "", "", contributor, status="skipped")
        st.rerun()

# --- RECENT ENTRIES PREVIEW ---
st.markdown("### 📝 Recent Saved Entries")
df_recent = pd.read_sql_query(
    "SELECT word, english_meaning, khowar_sentence, english_sentence, contributor FROM annotations WHERE status='saved' ORDER BY updated_at DESC LIMIT 5",
    conn
)
if not df_recent.empty:
    st.dataframe(df_recent, use_container_width=True)
else:
    st.info("Abhi tak koi entry save nahi hui. Upar pehla lafz fill karein!")
