from __future__ import annotations

import hashlib
import html
import io
import json
import os
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Iterator

import requests
import streamlit as st

try:
    from pypdf import PdfReader
except ImportError:  # pragma: no cover
    PdfReader = None

try:
    import docx  # python-docx
except ImportError:  # pragma: no cover
    docx = None

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import linear_kernel
except ImportError:  # pragma: no cover
    TfidfVectorizer = None
    linear_kernel = None


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------

APP_NAME = "Marginalia"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

MODELS = {
    "openai/gpt-oss-20b": "GPT-OSS 20B  (balanced)",
    "openai/gpt-oss-120b": "GPT-OSS 120B  (most capable)",
    "llama-3.3-70b-versatile": "Llama 3.3 70B  (versatile)",
    "llama-3.1-8b-instant": "Llama 3.1 8B  (fastest)",
    "__custom__": "Custom model ID",
}

SUPPORTED_TYPES = ["pdf", "docx", "txt", "md", "markdown", "csv", "json"]

STOPWORDS = set(
    """a about above after again against all am an and any are as at be because
    been before being below between both but by can could did do does doing down
    during each few for from further had has have having he her here hers herself
    him himself his how i if in into is it its itself just me more most my myself
    no nor not now of off on once only or other our ours ourselves out over own
    same she should so some such than that the their theirs them themselves then
    there these they this those through to too under until up very was we were
    what when where which while who whom why will with would you your yours
    yourself yourselves tell explain please""".split()
)

SUGGESTIONS = [
    "Summarize the key points of these documents",
    "List the most important figures, dates and names",
    "What conclusions or recommendations are made?",
    "What questions do these documents leave unanswered?",
]

st.set_page_config(
    page_title=f"{APP_NAME} | Document assistant",
    page_icon=":material/menu_book:",
    layout="wide",
    initial_sidebar_state="expanded",
)


# --------------------------------------------------------------------------
# Design system
# --------------------------------------------------------------------------
# Subject: a research desk for reading your own documents.
# Motif: the highlighter. Citations and matched terms are marked the way a
# careful reader marks a printed page. Everything else stays quiet: cool paper
# tones, ink-blue for actions, a serif for reading answers, a sans for the UI.

LIGHT_TOKENS = """
  --gw-paper: #F4F6F9;
  --gw-surface: #FFFFFF;
  --gw-ink: #1A2130;
  --gw-muted: #5B6478;
  --gw-faint: #8A92A3;
  --gw-rule: #DFE3EA;
  --gw-accent: #27428F;
  --gw-accent-hover: #1D3374;
  --gw-accent-soft: #E9EEF8;
  --gw-mark: #FBE69E;
  --gw-mark-ink: #4F3B00;
  --gw-danger: #A3261F;
  --gw-danger-soft: #FBEAE8;
  --gw-ok: #2D6A3E;
"""

DARK_TOKENS = """
  --gw-paper: #151A24;
  --gw-surface: #1C2230;
  --gw-ink: #E6E9EF;
  --gw-muted: #A1A9BA;
  --gw-faint: #747D90;
  --gw-rule: #2D3546;
  --gw-accent: #93AAF0;
  --gw-accent-hover: #B3C4F5;
  --gw-accent-soft: #232D47;
  --gw-mark: #5E4E14;
  --gw-mark-ink: #FAE7A6;
  --gw-danger: #F0948C;
  --gw-danger-soft: #3A2226;
  --gw-ok: #8CCB9C;
"""


def theme_tokens() -> str:
    """Pick tokens from Streamlit's active theme when exposed, else follow the OS."""
    theme_type = None
    try:
        theme_type = getattr(getattr(st.context, "theme", None), "type", None)
    except Exception:
        theme_type = None
    if theme_type == "dark":
        return f":root {{{DARK_TOKENS}}}"
    if theme_type == "light":
        return f":root {{{LIGHT_TOKENS}}}"
    return (
        f":root {{{LIGHT_TOKENS}}}\n"
        f"@media (prefers-color-scheme: dark) {{ :root {{{DARK_TOKENS}}} }}"
    )


def inject_css() -> None:
    css = """
    /* ===== MARGINALIA: VISIBLE PROFESSIONAL THEME ===== */
:root {
  --main-bg: #1B1A1D;
  --plum: #3B1C32;
  --deep-plum: #6A1F56;
  --rose: #A64D78;
  --text-main: #F4C2C2;
  --text-muted: #D2B9C7;
  --ease-out-expo: cubic-bezier(0.16, 1, 0.3, 1);
}

/* KEYFRAMES */
@keyframes cardEntrance {
  0% {
    opacity: 0;
    transform: translateY(20px) scale(0.98);
  }
  100% {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}

@keyframes ambientPlumDrift {
  0% {
    background-position: 0% 50%;
  }
  50% {
    background-position: 100% 50%;
  }
  100% {
    background-position: 0% 50%;
  }
}

@keyframes subtleBorderGlow {
  0%, 100% {
    border-color: rgba(210, 185, 199, 0.18);
    box-shadow: 0 12px 35px rgba(0, 0, 0, 0.18);
  }
  50% {
    border-color: rgba(244, 194, 194, 0.42);
    box-shadow: 0 12px 38px rgba(166, 77, 120, 0.25);
  }
}

/* MAIN BACKGROUND WITH SLOW AMBIENT DRIFT */
html, body, .stApp, [data-testid="stAppViewContainer"] {
  background: radial-gradient(
      ellipse at 85% 5%,
      rgba(166, 77, 120, 0.28),
      transparent 50%
    ),
    radial-gradient(
      ellipse at 15% 75%,
      rgba(106, 31, 86, 0.30),
      transparent 50%
    ),
    linear-gradient(
      135deg,
      #1B1A1D 0%,
      #291B27 35%,
      #3B1C32 70%,
      #1B1A1D 100%
    ) !important;
  background-size: 180% 180% !important;
  background-attachment: fixed !important;
  animation: ambientPlumDrift 14s ease-in-out infinite !important;
  color: var(--text-main) !important;
  font-family: 'Inter', sans-serif;
}

header[data-testid="stHeader"] {
  background: transparent;
}

.block-container {
  max-width: 1050px;
  padding-top: 2.5rem;
  padding-bottom: 7rem;
}

[data-testid="stBottom"] > div {
  background: #211B25;
}

[data-testid="stBottomBlockContainer"] {
  max-width: 1050px;
}

/* HEADINGS */
h1, h2, h3, h4 {
  color: #F4C2C2 !important;
  font-family: 'Inter', sans-serif;
}

/* SIDEBAR */
[data-testid="stSidebar"] {
  background: linear-gradient(
    160deg,
    #3B1C32 0%,
    #30202F 45%,
    #211B25 100%
  ) !important;
  border-right: 1px solid rgba(166,77,120,0.18);
}

[data-testid="stSidebar"] .block-container {
  padding-top: 1.5rem;
}

[data-testid="stSidebar"] label,
[data-testid="stSidebar"] p,
.gw-side-title {
  color: #F4C2C2 !important;
  font-size: 1rem;
  font-weight: 700;
}

.gw-side-note {
  color: var(--text-muted);
  font-size: 0.82rem;
  line-height: 1.5;
}

.gw-doc {
  background: linear-gradient(
    135deg,
    rgba(59,28,50,0.82),
    rgba(106,31,86,0.38)
  );
  border: 1px solid rgba(210,185,199,0.16);
  border-radius: 13px;
  padding: 0.8rem;
  margin-top: 0.5rem;
  animation: cardEntrance 0.6s var(--ease-out-expo) both !important;
  transition: transform 0.25s var(--ease-out-expo), border-color 0.25s ease !important;
}

.gw-doc:hover {
  transform: translateX(5px) !important;
  border-color: #F4C2C2 !important;
}

.gw-doc-name {
  color: #F4C2C2;
  font-weight: 600;
  word-break: break-word;
}

.gw-doc-meta {
  color: var(--text-muted);
  font-size: 0.75rem;
}

/* MASTHEAD */
.gw-mast {
  background: linear-gradient(
    115deg,
    rgba(59,28,50,0.88),
    rgba(106,31,86,0.72),
    rgba(166,77,120,0.38)
  );
  border: 1px solid rgba(210,185,199,0.18);
  border-radius: 20px;
  padding: 1.6rem;
  backdrop-filter: blur(14px);
  margin-bottom: 1.5rem;
  animation: cardEntrance 0.7s var(--ease-out-expo) both, subtleBorderGlow 5s ease-in-out infinite !important;
  transition: transform 0.3s var(--ease-out-expo) !important;
}

.gw-mast:hover {
  transform: translateY(-2px) !important;
}

.gw-mast h1,
.gw-mast h1 .gw-hl {
  color: #F4C2C2 !important;
  background: none !important;
  -webkit-text-fill-color: #F4C2C2 !important;
  font-size: 2.5rem;
  font-weight: 800;
  letter-spacing: -0.02em;
}

.gw-mast p {
  color: var(--text-muted);
}

.gw-stat b {
  color: #F4C2C2;
}

.gw-stat span {
  color: var(--text-muted);
}

/* EMPTY STATE */
.gw-empty {
  background: linear-gradient(
    135deg,
    rgba(59,28,50,0.82),
    rgba(72,34,62,0.75),
    rgba(106,31,86,0.38)
  );
  border: 1px solid rgba(210,185,199,0.16);
  border-radius: 20px;
  padding: 2rem;
  box-shadow: 0 10px 30px rgba(0,0,0,0.16);
  backdrop-filter: blur(14px);
  animation: cardEntrance 0.75s var(--ease-out-expo) 0.1s both !important;
}

.gw-empty h2 {
  color: #F4C2C2 !important;
  font-size: 1.8rem;
}

.gw-empty > p {
  color: var(--text-muted);
  line-height: 1.6;
}

.gw-steps {
  list-style: none;
  counter-reset: s;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 1rem;
  padding: 0;
}

.gw-steps li {
  counter-increment: s;
  background: linear-gradient(
    145deg,
    rgba(27,26,29,0.65),
    rgba(59,28,50,0.75)
  );
  border: 1px solid rgba(210,185,199,0.15);
  border-radius: 14px;
  padding: 1rem;
  transition: transform 0.25s var(--ease-out-expo), border-color 0.25s ease, box-shadow 0.25s ease !important;
}

.gw-steps li:nth-child(1) { animation: cardEntrance 0.7s var(--ease-out-expo) 0.2s both !important; }
.gw-steps li:nth-child(2) { animation: cardEntrance 0.7s var(--ease-out-expo) 0.35s both !important; }
.gw-steps li:nth-child(3) { animation: cardEntrance 0.7s var(--ease-out-expo) 0.5s both !important; }

.gw-steps li:hover {
  transform: translateY(-5px) !important;
  border-color: #F4C2C2 !important;
  box-shadow: 0 10px 25px rgba(166, 77, 120, 0.28) !important;
}

.gw-steps li::before {
  content: counter(s);
  display: block;
  color: #F4C2C2;
  font-size: 1.4rem;
  font-weight: 800;
  margin-bottom: 0.5rem;
}

.gw-steps b {
  color: #F4C2C2;
}

.gw-steps span {
  color: var(--text-muted);
  font-size: 0.82rem;
  line-height: 1.5;
}

/* CHAT MESSAGES */
[data-testid="stChatMessage"] {
  background: linear-gradient(
    120deg,
    rgba(59,28,50,0.82),
    rgba(72,34,62,0.65)
  );
  border: 1px solid rgba(210,185,199,0.14);
  border-radius: 15px;
  padding: 1rem;
  margin-bottom: 0.8rem;
  animation: cardEntrance 0.55s var(--ease-out-expo) both !important;
}

[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] {
  color: #F4C2C2;
}

[data-testid="stChatMessage"] p,
[data-testid="stChatMessage"] li {
  color: #F4C2C2;
  line-height: 1.7;
}

[data-testid="stChatMessageAvatarUser"],
[data-testid="stChatMessageAvatarAssistant"] {
  background: #6A1F56;
  border: 1px solid #A64D78;
  color: #F4C2C2;
}

/* CHAT INPUT */
[data-testid="stChatInput"] {
  background: rgba(59,28,50,0.8);
  border: 1px solid rgba(166,77,120,0.45);
  border-radius: 14px;
  transition: border-color 0.25s ease, box-shadow 0.25s ease !important;
}

[data-testid="stChatInput"]:focus-within {
  border-color: #F4C2C2 !important;
  box-shadow: 0 0 0 3px rgba(244, 194, 194, 0.16) !important;
}

/* Typed text & placeholder in black */
[data-testid="stChatInput"] textarea {
  color: #000000 !important;
  -webkit-text-fill-color: #000000 !important;
}

[data-testid="stChatInput"] textarea::placeholder {
  color: #000000 !important;
  opacity: 0.75 !important;
  -webkit-text-fill-color: #000000 !important;
}

/* SOURCE CARDS */
.gw-src {
  background: linear-gradient(
    110deg,
    rgba(59,28,50,0.9),
    rgba(106,31,86,0.55)
  );
  border-left: 4px solid #A64D78;
  border-radius: 0 13px 13px 0;
  padding: 0.8rem 1rem;
  margin: 0.5rem 0 1rem;
  animation: cardEntrance 0.55s var(--ease-out-expo) both !important;
  transition: transform 0.25s var(--ease-out-expo), border-left-color 0.25s ease !important;
}

.gw-src:hover {
  transform: translateX(5px) !important;
  border-left-color: #F4C2C2 !important;
}

.gw-src-name {
  color: #F4C2C2;
  font-weight: 700;
}

.gw-src-page,
.gw-src-score {
  color: var(--text-muted);
}

.gw-src-text {
  color: #E6D3DE;
  line-height: 1.6;
}

.gw-src-text mark {
  background: #A64D78;
  color: #F4C2C2;
}

/* CITATIONS */
.gw-cite,
.gw-src-num {
  display: inline-block;
  background: linear-gradient(
    90deg,
    #6A1F56,
    #A64D78
  );
  color: #F4C2C2;
  border-radius: 5px;
  padding: 0.15rem 0.4rem;
  font-weight: 600;
  transition: transform 0.2s ease, filter 0.2s ease !important;
}

.gw-cite:hover,
.gw-src-num:hover {
  transform: translateY(-2px) !important;
  filter: brightness(1.18);
}

/* PRIMARY BUTTONS */
.stButton > button[kind="primary"] {
  background: linear-gradient(
    110deg,
    #6A1F56,
    #A64D78,
    #BD7898
  ) !important;
  color: #F4C2C2 !important;
  border: 1px solid rgba(255,255,255,0.12);
  border-radius: 11px;
  font-weight: 600;
  transition: transform 0.2s var(--ease-out-expo), box-shadow 0.2s ease !important;
}

.stButton > button[kind="primary"]:hover {
  transform: translateY(-2px) !important;
  box-shadow: 0 6px 18px rgba(166, 77, 120, 0.4) !important;
}

/* NORMAL BUTTONS */
.stButton > button,
.stDownloadButton > button {
  background: linear-gradient(
    110deg,
    #3B1C32,
    #522344
  );
  color: #F4C2C2 !important;
  border: 1px solid rgba(166,77,120,0.4);
  border-radius: 10px;
  transition: transform 0.2s var(--ease-out-expo), border-color 0.2s ease !important;
}

.stButton > button:hover,
.stDownloadButton > button:hover {
  border-color: #F4C2C2 !important;
  transform: translateY(-2px) !important;
}

/* FILE UPLOADER */
[data-testid="stFileUploaderDropzone"] {
  background: linear-gradient(
    135deg,
    rgba(59,28,50,0.85),
    rgba(106,31,86,0.5)
  );
  border: 1px dashed #A64D78;
  border-radius: 15px;
  transition: border-color 0.2s ease !important;
}

[data-testid="stFileUploaderDropzone"]:hover {
  border-color: #F4C2C2 !important;
}

/* EXPANDERS */
[data-testid="stExpander"] details {
  background: linear-gradient(
    135deg,
    #3B1C32,
    #30202F
  );
  border: 1px solid rgba(166,77,120,0.3);
  border-radius: 13px;
}

/* ERROR NOTICES */
.gw-error {
  background: linear-gradient(
    110deg,
    #3B1C32,
    #522344
  );
  color: #F4C2C2;
  border: 1px solid #A64D78;
  border-radius: 10px;
  padding: 0.8rem 1rem;
  animation: cardEntrance 0.45s var(--ease-out-expo) both !important;
}

/* MOBILE RESPONSIVE */
@media (max-width: 640px) {
  .gw-steps {
    grid-template-columns: 1fr;
  }
  .gw-stats {
    display: none;
  }
  .gw-mast h1 {
    font-size: 2rem;
  }
}

/* ===== CURSOR TWINKLING STARS ===== */
@keyframes starTwinkleFade {
  0% {
opacity: 0;
transform: translate(-50%, -50%) scale(0.3) rotate(0deg);
}
30% {
opacity: 1;
transform: translate(-50%, -50%) scale(1.1) rotate(45deg);
}
100% {
opacity: 0;
transform: translate(-50%, calc(-50% + 14px)) scale(0.2) rotate(120deg);
}
}
.marginalia-star {
position: fixed;
pointer-events: none;
z-index: 999999;
color: #F4C2C2;
text-shadow: 0 0 6px #F4C2C2, 0 0 12px #A64D78;
user-select: none;
animation: starTwinkleFade 0.85s ease-out forwards;
}
/* ===== PERMANENT AMBIENT TWINKLING STARS ===== */
@keyframes ambientStarTwinkle {
0%, 100% {
opacity: 0.15;
transform: scale(0.75);
}
50% {
opacity: 0.95;
transform: scale(1.2);
}
}
.marginalia-ambient-star {
position: fixed;
pointer-events: none;
z-index: 1;
color: #F4C2C2;
text-shadow: 0 0 6px #F4C2C2, 0 0 12px #A64D78;
user-select: none;
animation: ambientStarTwinkle var(--twinkle-dur, 3s) ease-in-out infinite;
animation-delay: var(--twinkle-delay, 0s);
}
"""
    st.markdown(f"<style>{css.replace('__TOKENS__', theme_tokens())}</style>", unsafe_allow_html=True)


# --------------------------------------------------------------------------
# Document ingestion
# --------------------------------------------------------------------------


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    doc_name: str
    page: int | None
    text: str


def extract_pages(name: str, data: bytes) -> list[tuple[int | None, str]]:
    """Return (page_number, text) pairs. Non-paginated formats use page None."""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""

    if ext == "pdf":
        if PdfReader is None:
            raise RuntimeError("PDF support needs the pypdf package: pip install pypdf")
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:
                raise RuntimeError("This PDF is password protected.") from exc
        return [(i + 1, page.extract_text() or "") for i, page in enumerate(reader.pages)]

    if ext == "docx":
        if docx is None:
            raise RuntimeError("Word support needs the python-docx package: pip install python-docx")
        document = docx.Document(io.BytesIO(data))
        blocks = [p.text for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    blocks.append(" | ".join(cells))
        return [(None, "\n\n".join(blocks))]

    if ext == "json":
        try:
            parsed = json.loads(data.decode("utf-8", errors="replace"))
            return [(None, json.dumps(parsed, indent=2, ensure_ascii=False))]
        except json.JSONDecodeError:
            pass

    for encoding in ("utf-8", "utf-16", "latin-1"):
        try:
            return [(None, data.decode(encoding))]
        except UnicodeDecodeError:
            continue
    return [(None, data.decode("utf-8", errors="replace"))]


SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])|\n{2,}")


def chunk_text(text: str, size: int, overlap: int) -> list[str]:
    """Sentence-aware chunking with a character budget and sentence overlap."""
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        return []

    units = [u.strip() for u in SENTENCE_SPLIT.split(text) if u and u.strip()]
    pieces: list[str] = []
    for unit in units:
        while len(unit) > size:
            cut = unit.rfind(" ", 0, size)
            cut = cut if cut > size * 0.5 else size
            pieces.append(unit[:cut].strip())
            unit = unit[cut:].strip()
        if unit:
            pieces.append(unit)

    chunks: list[str] = []
    current: list[str] = []
    length = 0
    for piece in pieces:
        if current and length + len(piece) + 1 > size:
            chunks.append(" ".join(current))
            keep: list[str] = []
            kept = 0
            for prev in reversed(current):
                if kept + len(prev) + 1 > overlap:
                    break
                keep.insert(0, prev)
                kept += len(prev) + 1
            current, length = keep, kept
        current.append(piece)
        length += len(piece) + 1
    if current:
        chunks.append(" ".join(current))
    return [c for c in chunks if len(c.strip()) > 20]


# --------------------------------------------------------------------------
# Retrieval: BM25 + TF-IDF fused with Reciprocal Rank Fusion
# --------------------------------------------------------------------------

WORD_RE = re.compile(r"[a-z0-9]+")


def normalize_token(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def tokenize(text: str) -> list[str]:
    return [
        normalize_token(w)
        for w in WORD_RE.findall(text.lower())
        if len(w) > 1 and w not in STOPWORDS
    ]


class HybridIndex:
    RRF_K = 60

    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        self.n = len(chunks)
        self.term_freqs: list[Counter] = []
        self.lengths: list[int] = []
        self.doc_freq: Counter = Counter()
        self.postings: dict[str, list[int]] = defaultdict(list)

        for idx, chunk in enumerate(chunks):
            tokens = tokenize(chunk.text)
            counts = Counter(tokens)
            self.term_freqs.append(counts)
            self.lengths.append(len(tokens))
            self.doc_freq.update(counts.keys())
            for term in counts:
                self.postings[term].append(idx)
        self.avg_len = (sum(self.lengths) / self.n) if self.n else 1.0

        self.vectorizer = None
        self.matrix = None
        if TfidfVectorizer is not None and self.n:
            try:
                self.vectorizer = TfidfVectorizer(
                    ngram_range=(1, 2), sublinear_tf=True, stop_words="english", max_features=200_000
                )
                self.matrix = self.vectorizer.fit_transform([c.text for c in chunks])
            except ValueError:
                self.vectorizer = None

    @property
    def has_similarity(self) -> bool:
        return self.vectorizer is not None

    def bm25(self, query: str, k1: float = 1.5, b: float = 0.75) -> dict[int, float]:
        import math

        scores: dict[int, float] = defaultdict(float)
        for term in set(tokenize(query)):
            postings = self.postings.get(term)
            if not postings:
                continue
            df = self.doc_freq[term]
            idf = math.log(1 + (self.n - df + 0.5) / (df + 0.5))
            for idx in postings:
                tf = self.term_freqs[idx][term]
                denom = tf + k1 * (1 - b + b * self.lengths[idx] / self.avg_len)
                scores[idx] += idf * tf * (k1 + 1) / denom
        return scores

    def similarity(self, query: str) -> dict[int, float]:
        if not self.has_similarity:
            return {}
        vector = self.vectorizer.transform([query])
        if vector.nnz == 0:
            return {}
        sims = linear_kernel(vector, self.matrix).ravel()
        return {int(i): float(s) for i, s in enumerate(sims) if s > 0}

    def search(self, query: str, k: int, mode: str = "Hybrid") -> list[dict]:
        if not self.n or not query.strip():
            return []
        keyword = self.bm25(query) if mode in ("Hybrid", "Keyword") else {}
        semantic = self.similarity(query) if mode in ("Hybrid", "Similarity") else {}
        if mode == "Similarity" and not semantic and not self.has_similarity:
            keyword = self.bm25(query)

        fused: dict[int, float] = defaultdict(float)
        for ranking in (keyword, semantic):
            ordered = sorted(ranking.items(), key=lambda x: x[1], reverse=True)
            for rank, (idx, _) in enumerate(ordered, start=1):
                fused[idx] += 1.0 / (self.RRF_K + rank)
        if not fused:
            return []

        sources_used = sum(1 for r in (keyword, semantic) if r) or 1
        best_possible = sources_used / (self.RRF_K + 1)
        results = []
        for idx, score in sorted(fused.items(), key=lambda x: x[1], reverse=True)[:k]:
            chunk = self.chunks[idx]
            results.append(
                {
                    "chunk_id": chunk.chunk_id,
                    "doc_id": chunk.doc_id,
                    "doc_name": chunk.doc_name,
                    "page": chunk.page,
                    "text": chunk.text,
                    "relevance": min(1.0, score / best_possible),
                    "keyword": keyword.get(idx, 0.0),
                    "similarity": semantic.get(idx, 0.0),
                }
            )
        return results


# --------------------------------------------------------------------------
# Groq client
# --------------------------------------------------------------------------


class GroqError(Exception):
    def __init__(self, title: str, detail: str):
        super().__init__(f"{title}: {detail}")
        self.title = title
        self.detail = detail


def _raise_for_response(response: requests.Response) -> None:
    try:
        message = response.json().get("error", {}).get("message", "") or response.text
    except ValueError:
        message = response.text
    message = (message or "No details returned.").strip()[:400]
    code = response.status_code
    if code == 401:
        raise GroqError("The API key was rejected", "Check the Groq API key in the sidebar and try again.")
    if code == 429:
        raise GroqError("Rate limit reached", f"Wait a moment, then resend your question. {message}")
    if code in (400, 404) and "model" in message.lower():
        raise GroqError("Model unavailable", f"Choose another model in the sidebar. {message}")
    if code == 413:
        raise GroqError("Request too large", "Lower the number of passages or the memory window in the sidebar.")
    raise GroqError(f"Groq returned error {code}", message)


def _payload(model: str, messages: list[dict], temperature: float, max_tokens: int, stream: bool) -> dict:
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_completion_tokens": max_tokens,
        "stream": stream,
    }
    if model.startswith("openai/gpt-oss"):
        payload["reasoning_effort"] = "low"
    return payload


def groq_complete(api_key: str, model: str, messages: list[dict], temperature: float = 0.0, max_tokens: int = 400) -> str:
    try:
        response = requests.post(
            GROQ_URL,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=_payload(model, messages, temperature, max_tokens, stream=False),
            timeout=60,
        )
    except requests.exceptions.RequestException as exc:
        raise GroqError("Could not reach Groq", str(exc)) from exc
    if response.status_code != 200:
        _raise_for_response(response)
    try:
        return response.json()["choices"][0]["message"].get("content") or ""
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise GroqError("Unexpected response", "Groq returned a response in an unknown format.") from exc


def groq_stream(
    api_key: str, model: str, messages: list[dict], temperature: float, max_tokens: int, meta: dict
) -> Iterator[str]:
    try:
        response = requests.post(
            GROQ_URL,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=_payload(model, messages, temperature, max_tokens, stream=True),
            stream=True,
            timeout=(10, 180),
        )
    except requests.exceptions.RequestException as exc:
        raise GroqError("Could not reach Groq", str(exc)) from exc

    with response:
        if response.status_code != 200:
            _raise_for_response(response)
        response.encoding = "utf-8"
        for line in response.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                event = json.loads(data)
            except json.JSONDecodeError:
                continue
            if "error" in event:
                raise GroqError("Generation stopped", str(event["error"].get("message", event["error"])))
            usage = (event.get("x_groq") or {}).get("usage") or event.get("usage")
            if usage:
                meta["usage"] = usage
            choices = event.get("choices") or []
            if choices:
                piece = (choices[0].get("delta") or {}).get("content")
                if piece:
                    yield piece


# --------------------------------------------------------------------------
# Prompting
# --------------------------------------------------------------------------


def build_system_prompt(user_name: str, hits: list[dict], has_docs: bool, strict: bool) -> str:
    base = (
        f"You are {APP_NAME}, a careful research assistant. The user's name is {user_name}. "
        "Remember earlier messages and details shared in this conversation. "
        "Write clearly and concisely. Use Markdown headings, lists or tables only when they make the answer easier to read. "
        "Do not use emojis."
    )
    if not has_docs:
        return base + " No documents have been uploaded, so answer from general knowledge."

    if not hits:
        if strict:
            return base + (
                " The user has uploaded documents, but no passages matched this question. "
                "Say plainly that the uploaded documents do not appear to cover it and suggest how to rephrase. "
                "Do not answer from general knowledge."
            )
        return base + (
            " The user has uploaded documents, but no passages matched this question. "
            "Say so in one sentence, then answer from general knowledge."
        )

    blocks = []
    for i, hit in enumerate(hits, start=1):
        location = f", page {hit['page']}" if hit["page"] else ""
        blocks.append(f"[{i}] {hit['doc_name']}{location}\n{hit['text']}")
    context = "\n\n".join(blocks)
    rules = (
        "Answer using the numbered source passages below. "
        "Cite every claim drawn from a passage with its number in square brackets placed right after the claim, "
        "for example [1] or [2][3]. Only cite numbers that exist. Never invent quotations, figures or page numbers. "
        "If passages disagree, point out the disagreement."
    )
    if strict:
        rules += (
            " If the passages do not contain the answer, say that the documents do not cover it. "
            "Do not fill gaps from general knowledge."
        )
    else:
        rules += (
            " If the passages are incomplete, you may add general knowledge, but label it clearly as "
            "'General knowledge' and do not attach citations to it."
        )
    return f"{base}\n\n{rules}\n\nSource passages:\n\n{context}"


def contextualize_query(api_key: str, model: str, history: list[dict], question: str) -> str:
    """Rewrite a follow-up question into a standalone search query."""
    recent = [m for m in history if m["role"] in ("user", "assistant")][-6:]
    if not recent:
        return question
    convo = "\n".join(f"{m['role'].title()}: {m['content'][:700]}" for m in recent)
    messages = [
        {
            "role": "system",
            "content": (
                "Rewrite the user's latest question as one standalone search query that makes sense without the "
                "conversation. Resolve pronouns and references to earlier topics. Keep key names and terms. "
                "Return only the query text, with no quotes or explanation."
            ),
        },
        {"role": "user", "content": f"Conversation:\n{convo}\n\nLatest question: {question}"},
    ]
    try:
        rewritten = groq_complete(api_key, model, messages, temperature=0.0, max_tokens=500).strip().strip('"')
    except GroqError:
        return question
    if not rewritten or len(rewritten) > 400:
        return question
    return rewritten


# --------------------------------------------------------------------------
# Formatting helpers
# --------------------------------------------------------------------------

CITE_RE = re.compile(r"\[(\d{1,2}(?:\s*[,;]\s*\d{1,2})*)\]|【(\d{1,2})[^】]*】")
FENCE_RE = re.compile(r"(```.*?```)", re.S)


def format_answer(text: str, n_sources: int) -> str:
    """Turn [n] citations into highlighter marks, leaving code blocks untouched."""
    if n_sources == 0:
        return text

    def repl(match: re.Match) -> str:
        raw = match.group(1) or match.group(2)
        numbers = [n.strip() for n in re.split(r"[,;]", raw)]
        if not all(n.isdigit() and 1 <= int(n) <= n_sources for n in numbers):
            return match.group(0)
        return "".join(f'<span class="gw-cite" title="Source {n}">{n}</span>' for n in numbers)

    parts = FENCE_RE.split(text)
    return "".join(p if p.startswith("```") else CITE_RE.sub(repl, p) for p in parts)


def highlight_terms(text: str, query: str, limit: int = 700) -> str:
    snippet = text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " ..."
    safe = html.escape(snippet)
    terms = sorted(
        {w for w in WORD_RE.findall(query.lower()) if len(w) > 2 and w not in STOPWORDS}, key=len, reverse=True
    )
    if not terms:
        return safe
    stems = [re.escape(normalize_token(t)) for t in terms]
    pattern = re.compile(r"\b(" + "|".join(stems) + r")\w*", re.I)
    return pattern.sub(lambda m: f"<mark>{m.group(0)}</mark>", safe)


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def error_block(title: str, detail: str) -> str:
    return f'<div class="gw-error" role="alert"><b>{html.escape(title)}</b>{html.escape(detail)}</div>'


# --------------------------------------------------------------------------
# State
# --------------------------------------------------------------------------


def init_state() -> None:
    defaults = {
        "messages": [],
        "docs": {},
        "index": None,
        "index_sig": None,
        "uploader_key": 0,
        "notices": [],
        "pending_prompt": None,
        "user_name": "",
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def resolve_api_key() -> tuple[str, str]:
    """Return (key, origin). Sidebar input overrides secrets and environment."""
    typed = st.session_state.get("api_key_input", "").strip()
    if typed:
        return typed, "sidebar"
    try:
        secret = st.secrets.get("GROQ_API_KEY", "")
    except Exception:
        secret = ""
    if secret:
        return secret, "secrets"
    env = os.environ.get("GROQ_API_KEY", "")
    if env:
        return env, "environment"
    return "", ""


def ingest_files(files) -> None:
    docs = st.session_state.docs
    for f in files:
        data = f.getvalue()
        doc_id = hashlib.sha1(data).hexdigest()[:12]
        if doc_id in docs:
            st.session_state.notices.append(("info", f"{f.name} is already in the library."))
            continue
        try:
            pages = extract_pages(f.name, data)
        except Exception as exc:
            st.session_state.notices.append(("error", f"{f.name} could not be read. {exc}"))
            continue
        chars = sum(len(t.strip()) for _, t in pages)
        if chars < 20:
            st.session_state.notices.append(
                ("error", f"{f.name} has no readable text. Scanned PDFs need OCR before upload.")
            )
            continue
        docs[doc_id] = {
            "name": f.name,
            "pages": pages,
            "page_count": sum(1 for p, _ in pages if p is not None),
            "size": len(data),
            "words": sum(len(t.split()) for _, t in pages),
            "added": datetime.now().strftime("%H:%M"),
        }
        st.session_state.notices.append(("success", f"Added {f.name}"))


def get_index(size: int, overlap: int) -> HybridIndex | None:
    docs = st.session_state.docs
    signature = (tuple(sorted(docs)), size, overlap)
    if st.session_state.index_sig != signature:
        chunks: list[Chunk] = []
        for doc_id, doc in docs.items():
            for page, text in doc["pages"]:
                for j, piece in enumerate(chunk_text(text, size, overlap)):
                    chunks.append(Chunk(f"{doc_id}-{page}-{j}", doc_id, doc["name"], page, piece))
        st.session_state.index = HybridIndex(chunks) if chunks else None
        st.session_state.index_sig = signature
    return st.session_state.index


def transcript_markdown() -> str:
    name = st.session_state.user_name or "User"
    lines = [f"# {APP_NAME} transcript", f"Exported {datetime.now():%Y-%m-%d %H:%M}", ""]
    if st.session_state.docs:
        lines.append("Documents: " + ", ".join(d["name"] for d in st.session_state.docs.values()))
        lines.append("")
    for msg in st.session_state.messages:
        who = name if msg["role"] == "user" else APP_NAME
        lines += [f"## {who}", "", msg["content"], ""]
        for i, src in enumerate(msg.get("sources") or [], start=1):
            page = f", page {src['page']}" if src.get("page") else ""
            lines.append(f"- [{i}] {src['doc_name']}{page}")
        if msg.get("sources"):
            lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# UI components
# --------------------------------------------------------------------------


def render_sidebar() -> dict:
    with st.sidebar:
        st.markdown('<div class="gw-side-title">Library</div>', unsafe_allow_html=True)
        st.markdown(
            '<p class="gw-side-note">Answers are drawn from the documents you add here. '
            "Files stay in this session only.</p>",
            unsafe_allow_html=True,
        )
        uploads = st.file_uploader(
            "Add documents",
            type=SUPPORTED_TYPES,
            accept_multiple_files=True,
            key=f"uploader_{st.session_state.uploader_key}",
            label_visibility="collapsed",
        )
        if uploads:
            with st.spinner("Reading and indexing documents"):
                ingest_files(uploads)
            st.session_state.uploader_key += 1
            st.rerun()

        docs = st.session_state.docs
        if docs:
            for doc_id, doc in list(docs.items()):
                col_text, col_btn = st.columns([4, 1.4], vertical_alignment="center")
                pages = f"{doc['page_count']} pages, " if doc["page_count"] else ""
                col_text.markdown(
                    f'<div class="gw-doc"><div class="gw-doc-name">{html.escape(doc["name"])}</div>'
                    f'<div class="gw-doc-meta">{pages}{doc["words"]:,} words, {human_size(doc["size"])}</div></div>',
                    unsafe_allow_html=True,
                )
                if col_btn.button("Remove", key=f"rm_{doc_id}", help=f"Remove {doc['name']}"):
                    docs.pop(doc_id, None)
                    st.session_state.notices.append(("info", f"Removed {doc['name']}"))
                    st.rerun()
            if len(docs) > 1 and st.button("Remove all documents", use_container_width=True):
                docs.clear()
                st.rerun()

        st.divider()
        st.markdown('<div class="gw-side-title">You</div>', unsafe_allow_html=True)
        st.text_input("Your name", key="user_name", placeholder="Used to personalise answers")

        st.markdown('<div class="gw-side-title" style="margin-top:0.75rem">Connection</div>', unsafe_allow_html=True)
        st.text_input(
            "Groq API key",
            key="api_key_input",
            type="password",
            placeholder="gsk_...",
            help="Overrides GROQ_API_KEY from secrets or the environment. Get a key at console.groq.com.",
        )
        key, origin = resolve_api_key()
        if key:
            st.markdown(f'<div class="gw-key-state"><b>Connected</b> using key from {origin}</div>', unsafe_allow_html=True)
        else:
            st.markdown('<div class="gw-key-state">Add a key to start asking questions.</div>', unsafe_allow_html=True)

        with st.expander("Model"):
            choice = st.selectbox("Model", list(MODELS), format_func=MODELS.get, index=0)
            if choice == "__custom__":
                model = st.text_input("Model ID", value="openai/gpt-oss-20b").strip() or "openai/gpt-oss-20b"
            else:
                model = choice
            temperature = st.slider("Creativity", 0.0, 1.0, 0.2, 0.05, help="Lower values give more literal, repeatable answers.")
            max_tokens = st.slider("Maximum answer length (tokens)", 256, 8192, 2048, 256)
            memory_turns = st.slider("Conversation memory (turns)", 1, 20, 8, help="How many earlier exchanges are sent with each question.")

        with st.expander("Retrieval"):
            use_rag = st.toggle("Search documents", value=True, help="Turn off to chat without your documents.")
            strict = st.radio(
                "When documents lack the answer",
                ["Say so", "Use general knowledge"],
                index=0,
                horizontal=False,
            ) == "Say so"
            mode = st.radio(
                "Search method",
                ["Hybrid", "Keyword", "Similarity"],
                index=0,
                horizontal=True,
                help="Hybrid combines exact keyword matching (BM25) with TF-IDF similarity.",
            )
            top_k = st.slider("Passages per answer", 1, 12, 5)
            rewrite = st.toggle(
                "Understand follow-up questions",
                value=True,
                help="Rewrites questions like 'what about the second one?' into a full search query.",
            )
            chunk_size = st.slider("Passage size (characters)", 300, 2400, 900, 100)
            overlap = st.slider("Passage overlap (characters)", 0, 600, 150, 25)

        st.divider()
        col_a, col_b = st.columns(2)
        if col_a.button("New conversation", use_container_width=True, disabled=not st.session_state.messages):
            st.session_state.messages = []
            st.rerun()
        col_b.download_button(
            "Export",
            data=transcript_markdown(),
            file_name=f"groundwork-transcript-{datetime.now():%Y%m%d-%H%M}.md",
            mime="text/markdown",
            use_container_width=True,
            disabled=not st.session_state.messages,
        )

    return {
        "api_key": key,
        "model": model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "memory_turns": memory_turns,
        "use_rag": use_rag,
        "strict": strict,
        "mode": mode,
        "top_k": top_k,
        "rewrite": rewrite,
        "chunk_size": chunk_size,
        "overlap": min(overlap, chunk_size // 2),
    }


def render_masthead(index: HybridIndex | None) -> None:
    docs = st.session_state.docs
    n_docs = len(docs)
    n_chunks = index.n if index else 0
    n_words = sum(d["words"] for d in docs.values())
    subtitle = (
        "Ask questions and get answers grounded in your own documents, with every claim traced to its source."
    )
    stats = (
        f'<div class="gw-stats">'
        f'<div class="gw-stat"><b>{n_docs}</b><span>{"document" if n_docs == 1 else "documents"}</span></div>'
        f'<div class="gw-stat"><b>{n_chunks:,}</b><span>passages indexed</span></div>'
        f'<div class="gw-stat"><b>{n_words:,}</b><span>words</span></div>'
        f"</div>"
    )
    st.markdown(
        f'<div class="gw-mast"><div><h1><span class="gw-hl">{APP_NAME}</span></h1><p>{subtitle}</p></div>{stats}</div>',
        unsafe_allow_html=True,
    )


def render_empty_state(has_docs: bool) -> None:
    if not has_docs:
        st.markdown(
            """
<div class="gw-empty">
  <h2>Start by adding a document</h2>
  <p>Use the Library panel on the left to add reports, papers, contracts or notes.
  You can also ask general questions now; answers will use the model's own knowledge until documents are added.</p>
  <ol class="gw-steps">
    <li><b>Add documents</b><span>PDF, Word, text, Markdown, CSV or JSON files.</span></li>
    <li><b>Ask a question</b><span>The most relevant passages are found and sent with your question.</span></li>
    <li><b>Check the sources</b><span>Highlighted numbers in each answer point to the exact passages used.</span></li>
  </ol>
</div>""",
            unsafe_allow_html=True,
        )
        return

    st.markdown(
        """
<div class="gw-empty">
  <h2>Your library is ready</h2>
  <p>Ask anything about the documents you added. Each answer cites its sources, and you can open them to read the original passage.</p>
</div>
<div class="gw-prompt-label">Try one of these</div>""",
        unsafe_allow_html=True,
    )
    cols = st.columns(2)
    for i, suggestion in enumerate(SUGGESTIONS):
        if cols[i % 2].button(suggestion, key=f"sugg_{i}", use_container_width=True):
            st.session_state.pending_prompt = suggestion
            st.rerun()


def render_sources(sources: list[dict], query: str) -> None:
    if not sources:
        return
    label = f"Sources ({len(sources)} passage{'s' if len(sources) != 1 else ''})"
    with st.expander(label):
        for i, src in enumerate(sources, start=1):
            page = f'<span class="gw-src-page">page {src["page"]}</span>' if src.get("page") else ""
            score_parts = []
            if src.get("similarity"):
                score_parts.append(f"similarity {src['similarity']:.2f}")
            if src.get("keyword"):
                score_parts.append(f"keyword {src['keyword']:.1f}")
            score = ", ".join(score_parts)
            pct = int(round(src.get("relevance", 0) * 100))
            st.markdown(
                f'<div class="gw-src"><div class="gw-src-head">'
                f'<span class="gw-src-num">{i}</span>'
                f'<span class="gw-src-name">{html.escape(src["doc_name"])}</span>{page}'
                f'<span class="gw-src-score">{score}</span></div>'
                f'<div class="gw-bar" title="Relevance {pct}%"><i style="width:{pct}%"></i></div>'
                f'<div class="gw-src-text">{highlight_terms(src["text"], query)}</div></div>',
                unsafe_allow_html=True,
            )


def render_meta(meta: dict) -> None:
    if not meta:
        return
    items = []
    if meta.get("model"):
        items.append(f"<span>Model <b>{html.escape(meta['model'])}</b></span>")
    if meta.get("latency") is not None:
        items.append(f"<span>Time <b>{meta['latency']:.1f} s</b></span>")
    usage = meta.get("usage") or {}
    if usage.get("total_tokens"):
        items.append(f"<span>Tokens <b>{usage['total_tokens']:,}</b></span>")
    if meta.get("mode_label"):
        items.append(f"<span>{html.escape(meta['mode_label'])}</span>")
    st.markdown(f'<div class="gw-meta">{"".join(items)}</div>', unsafe_allow_html=True)


def render_assistant_message(msg: dict) -> None:
    sources = msg.get("sources") or []
    if msg.get("rewritten"):
        st.markdown(
            f'<div class="gw-rewrite">Searched for: <i>{html.escape(msg["rewritten"])}</i></div>',
            unsafe_allow_html=True,
        )
    if msg.get("error"):
        st.markdown(error_block(msg["error"]["title"], msg["error"]["detail"]), unsafe_allow_html=True)
    else:
        st.markdown(format_answer(msg["content"], len(sources)), unsafe_allow_html=True)
    render_meta(msg.get("meta") or {})
    render_sources(sources, msg.get("query") or "")


def render_history() -> None:
    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            if msg["role"] == "user":
                st.markdown(msg["content"])
            else:
                render_assistant_message(msg)


# --------------------------------------------------------------------------
# Conversation turn
# --------------------------------------------------------------------------


def answer_question(question: str, cfg: dict, index: HybridIndex | None) -> None:
    history = list(st.session_state.messages)
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        record: dict = {"role": "assistant", "content": "", "sources": [], "meta": {}, "query": question}

        if not cfg["api_key"]:
            record["error"] = {
                "title": "No API key",
                "detail": "Paste your Groq API key in the Connection section of the sidebar, then send your question again.",
            }
            render_assistant_message(record)
            st.session_state.messages.append(record)
            return

        has_docs = bool(st.session_state.docs) and index is not None
        searching = cfg["use_rag"] and has_docs
        hits: list[dict] = []
        status = st.empty()

        if searching:
            query = question
            if cfg["rewrite"] and history:
                status.markdown('<div class="gw-searching">Interpreting your question</div>', unsafe_allow_html=True)
                query = contextualize_query(cfg["api_key"], cfg["model"], history, question)
                if query.strip().lower() != question.strip().lower():
                    record["rewritten"] = query
            status.markdown('<div class="gw-searching">Searching your documents</div>', unsafe_allow_html=True)
            hits = index.search(query, cfg["top_k"], cfg["mode"])
            record["query"] = query
            if record.get("rewritten"):
                status.markdown(
                    f'<div class="gw-rewrite">Searched for: <i>{html.escape(query)}</i></div>', unsafe_allow_html=True
                )
            else:
                status.empty()

        system_prompt = build_system_prompt(
            st.session_state.user_name or "User", hits, has_docs and cfg["use_rag"], cfg["strict"]
        )
        window = [
            {"role": m["role"], "content": m["content"]}
            for m in history
            if m["role"] in ("user", "assistant") and m.get("content") and not m.get("error")
        ][-cfg["memory_turns"] * 2 :]
        messages = [{"role": "system", "content": system_prompt}, *window, {"role": "user", "content": question}]

        placeholder = st.empty()
        meta: dict = {"model": cfg["model"]}
        if searching:
            meta["mode_label"] = f"{len(hits)} passage{'s' if len(hits) != 1 else ''} used"
        elif has_docs and not cfg["use_rag"]:
            meta["mode_label"] = "Document search off"
        else:
            meta["mode_label"] = "General knowledge"

        started = time.perf_counter()
        answer = ""
        try:
            last_paint = 0.0
            for piece in groq_stream(cfg["api_key"], cfg["model"], messages, cfg["temperature"], cfg["max_tokens"], meta):
                answer += piece
                now = time.perf_counter()
                if now - last_paint > 0.05:
                    placeholder.markdown(
                        format_answer(answer, len(hits)) + '<span class="gw-cursor"></span>', unsafe_allow_html=True
                    )
                    last_paint = now
            if not answer.strip():
                raise GroqError(
                    "Empty answer",
                    "The model returned no text. Increase the maximum answer length or choose another model.",
                )
        except GroqError as exc:
            placeholder.empty()
            if answer.strip():
                record["content"] = answer
                placeholder.markdown(format_answer(answer, len(hits)), unsafe_allow_html=True)
                st.markdown(error_block(exc.title, exc.detail), unsafe_allow_html=True)
            else:
                record["error"] = {"title": exc.title, "detail": exc.detail}
                st.markdown(error_block(exc.title, exc.detail), unsafe_allow_html=True)
            st.session_state.messages.append(record)
            return

        meta["latency"] = time.perf_counter() - started
        placeholder.markdown(format_answer(answer, len(hits)), unsafe_allow_html=True)
        record.update({"content": answer, "sources": hits, "meta": meta})
        render_meta(meta)
        render_sources(hits, record["query"])
        st.session_state.messages.append(record)


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------


def main() -> None:
    init_state()
    inject_css()
    cfg = render_sidebar()
    index = get_index(cfg["chunk_size"], cfg["overlap"]) if st.session_state.docs else None

    for kind, text in st.session_state.notices:
        st.toast(text)
    st.session_state.notices = []

    render_masthead(index)

    if not st.session_state.messages and not st.session_state.pending_prompt:
        render_empty_state(bool(st.session_state.docs))

    render_history()

    placeholder_text = "Ask about your documents" if st.session_state.docs else "Ask a question"
    prompt = st.chat_input(placeholder_text)
    if st.session_state.pending_prompt and not prompt:
        prompt = st.session_state.pending_prompt
    st.session_state.pending_prompt = None

    if prompt and prompt.strip():
        answer_question(prompt.strip(), cfg, index)


if __name__ == "__main__":
    main()
import streamlit.components.v1 as components

components.html(
    """
    <script>
    (function() {
        const parentWin = window.parent;
        const doc = parentWin.document;
        const root = doc.documentElement;
        const shapes = ["✦"];

        // 1. Ensure permanent background stars exist on root <html>
        if (!doc.getElementById("marginalia-star-field")) {
            const starContainer = doc.createElement("div");
            starContainer.id = "marginalia-star-field";
            starContainer.style.position = "fixed";
            starContainer.style.inset = "0";
            starContainer.style.pointerEvents = "none";
            starContainer.style.zIndex = "1";
            root.appendChild(starContainer);

            for (let i = 0; i < 45; i++) {
                const bgStar = doc.createElement("span");
                bgStar.className = "marginalia-ambient-star";
                bgStar.textContent = shapes[Math.floor(Math.random() * shapes.length)];
                bgStar.style.left = (Math.random() * 100) + "vw";
                bgStar.style.top = (Math.random() * 100) + "vh";
                bgStar.style.fontSize = (7 + Math.random() * 8) + "px";
                bgStar.style.setProperty("--twinkle-dur", (2.2 + Math.random() * 3.5) + "s");
                bgStar.style.setProperty("--twinkle-delay", (Math.random() * 3) + "s");
                starContainer.appendChild(bgStar);
            }
        }

        // 2. Define a single persistent handler on window.parent
        if (!parentWin.__marginaliaMouseHandler) {
            let lastTime = 0;
            parentWin.__marginaliaMouseHandler = function(e) {
                const now = Date.now();
                if (now - lastTime < 30) return;
                lastTime = now;

                const star = doc.createElement("span");
                star.className = "marginalia-star";
                star.textContent = shapes[Math.floor(Math.random() * shapes.length)];

                const offsetX = (Math.random() - 0.5) * 18;
                const offsetY = (Math.random() - 0.5) * 18;
                star.style.left = (e.clientX + offsetX) + "px";
                star.style.top = (e.clientY + offsetY) + "px";
                star.style.fontSize = (8 + Math.random() * 7) + "px";

                // Append to <html> root so Streamlit chat rerenders never touch it
                root.appendChild(star);
                setTimeout(() => star.remove(), 850);
            };
        }

        // 3. Re-bind cleanly on every Streamlit rerun so it never disconnects
        doc.removeEventListener("pointermove", parentWin.__marginaliaMouseHandler, true);
        doc.addEventListener("pointermove", parentWin.__marginaliaMouseHandler, true);
    })();
    </script>
    """,
    height=0,
    width=0,
)