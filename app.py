from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st


APP_TITLE = "Paragon Product Risk Intelligence"
DEFAULT_OPENAI_MODEL = "gpt-5.4-mini"
APP_DIR = Path(__file__).resolve().parent
LOCAL_SECRET_DIR = APP_DIR / ".erm_local"
LOCAL_SECRET_FILE = LOCAL_SECRET_DIR / "openai_api_key.enc.json"
LOCAL_DB_FILE = LOCAL_SECRET_DIR / "risk_register.sqlite3"
MAX_PROMPT_CHARS = 22000
REVIEW_DECISIONS = ["Review Ulang", "Setuju", "Tolak"]

COLUMN_LABELS = {
    "Risk Theme": "Tema Risiko",
    "Analysis Engine": "Mesin Analisis",
    "Owner": "Pemilik Risiko",
    "Risk Statement": "Pernyataan Risiko",
    "Likelihood": "Likelihood",
    "Impact": "Impact",
    "Risk Score": "Skor Risiko",
    "Level": "Level",
    "Relevance": "Relevansi",
    "Velocity": "Kecepatan",
    "Confidence": "Keyakinan",
    "Internal Evidence": "Evidence Internal",
    "External Evidence": "Evidence Eksternal",
    "Recommended Controls": "Kontrol yang Disarankan",
    "KRI": "KRI",
    "Response": "Respons Risiko",
    "Opportunity": "Peluang Strategis",
    "Opportunity Action": "Aksi Menangkap Peluang",
    "Opportunity Trigger": "Sinyal Timing Peluang",
    "Register Status": "Status Register",
    "Registered At": "Waktu Masuk Register",
    "Review Decision": "Keputusan Review",
    "Review Note": "Catatan Review",
    "Database ID": "ID Database",
    "Batch ID": "Batch Review",
    "Duplicate Status": "Status Duplikasi",
    "Similar Risk": "Risiko yang Mirip",
    "Duplicate Score": "Skor Kemiripan",
    "Appetite Status": "Status Appetite",
}

DEFAULT_WEB_QUERY = """Cari konteks terbaru yang relevan untuk risiko produk ParagonCorp/Paragon Technology and Innovation, khususnya Wardah, Make Over, Emina, Kahf, dan produk kosmetik/personal care Indonesia.
Fokus pada:
1. aturan BPOM kosmetik, klaim produk, label, notifikasi, bahan kosmetik;
2. halal BPJPH/MUI dan dokumen pemasok;
3. tren industri kosmetik Indonesia, social media, reputasi brand;
4. harga minyak/petrochemical, resin plastik, surfactant, fragrance, packaging;
5. geopolitik/perang/logistik yang memengaruhi bahan baku impor.
Buat ringkasan yang hanya berisi konteks yang dapat memicu risiko produk."""


SAMPLE_INTERNAL_DOCUMENT = """
Laporan internal product risk Q4.

Keluhan konsumen naik pada SKU sunscreen dan complexion karena perubahan tekstur,
kemasan bocor, dan klaim manfaat yang perlu ditinjau ulang oleh tim regulatory.
Beberapa batch produk color cosmetics memiliki yield di bawah target dan membutuhkan
rework. Supplier fragrance dan active ingredient memberi informasi potensi keterlambatan
lead time 3-5 minggu karena gangguan pengiriman internasional. Tim procurement juga
melaporkan kenaikan harga resin plastik, surfactant, dan bahan turunan petrochemical.

QA menemukan deviasi minor pada dokumentasi GMP di salah satu line filling. Tidak ada
recall, tetapi tim quality meminta monitoring complaint rate, batch rejection, dan
stability test untuk SKU prioritas. Tim halal compliance menandai kebutuhan pembaruan
dokumen pemasok untuk beberapa bahan impor.
"""


SAMPLE_SIGNALS = [
    {
        "source": "Geopolitik",
        "signal": "Konflik regional dan risiko perang mengganggu jalur logistik laut, menaikkan freight cost, dan memperpanjang lead time bahan baku impor.",
        "severity": 4,
    },
    {
        "source": "Komoditas",
        "signal": "Harga minyak mentah dan turunan petrochemical naik, berpotensi menaikkan biaya resin plastik, surfactant, fragrance, dan packaging.",
        "severity": 4,
    },
    {
        "source": "Regulasi BPOM",
        "signal": "BPOM memperketat evaluasi klaim kosmetik, label, izin edar, dan bahan tertentu pada produk personal care.",
        "severity": 5,
    },
    {
        "source": "Halal & pemasok",
        "signal": "Perubahan persyaratan dokumen halal pemasok impor meningkatkan risiko keterlambatan approval material.",
        "severity": 3,
    },
    {
        "source": "Pasar & reputasi",
        "signal": "Percakapan media sosial tentang iritasi kulit dan klaim sunscreen meningkat pada kategori beauty lokal.",
        "severity": 3,
    },
]


RISK_LIBRARY: dict[str, dict[str, Any]] = {
    "Kepatuhan Regulasi dan BPOM": {
        "owner": "Regulatory Affairs",
        "base_impact": 5,
        "keywords": [
            "bpom",
            "regulasi",
            "aturan",
            "izin edar",
            "notifikasi",
            "klaim",
            "label",
            "bahan tertentu",
            "bahan dilarang",
            "sanksi",
            "approval",
            "compliance",
        ],
        "risk_statement": "Perubahan atau pengetatan aturan produk dapat membuat klaim, label, izin edar, atau formula tidak lagi sesuai persyaratan.",
        "controls": "Regulatory watchlist, legal review klaim, gap assessment formula-label, dan approval gate sebelum launch atau relaunch.",
        "kri": "Jumlah perubahan regulasi relevan, SLA approval BPOM, temuan label/claim review, SKU dengan dokumen izin edar mendekati expiry.",
        "response": "Mitigate: lakukan impact assessment per SKU dan prioritaskan produk dengan penjualan tinggi atau klaim sensitif.",
        "opportunity": "Menjadi brand yang paling cepat menyesuaikan klaim, label, dan formula sehingga trust konsumen dan retailer naik.",
        "opportunity_action": "Siapkan regulatory fast-track squad untuk SKU prioritas dan buat claim library yang siap dipakai tim brand saat aturan berubah.",
        "opportunity_trigger": "Draft/peraturan BPOM baru, lonjakan diskusi klaim produk, atau banyak kompetitor yang belum siap compliance.",
    },
    "Volatilitas Harga Bahan Baku": {
        "owner": "Procurement dan Finance",
        "base_impact": 4,
        "keywords": [
            "harga minyak",
            "minyak",
            "petrochemical",
            "resin",
            "surfactant",
            "fragrance",
            "packaging",
            "bahan baku",
            "cogs",
            "biaya",
            "inflasi",
            "komoditas",
        ],
        "risk_statement": "Kenaikan harga komoditas dan bahan turunan minyak dapat menekan margin produk dan mengganggu rencana harga.",
        "controls": "Supplier hedging, dual sourcing, formula cost review, should-cost model, dan approval deviasi margin.",
        "kri": "Harga minyak, indeks resin plastik, purchase price variance, margin per SKU, coverage kontrak bahan strategis.",
        "response": "Mitigate/transfer: aktifkan alternatif supplier, renegosiasi kontrak, dan simulasi pricing atau pack-size.",
        "opportunity": "Mendorong inovasi formula, kemasan, dan pack-size yang lebih efisien sebelum kompetitor menaikkan harga.",
        "opportunity_action": "Jalankan value engineering sprint untuk SKU high-volume dan siapkan opsi bundling atau ukuran ekonomis dengan margin terjaga.",
        "opportunity_trigger": "Harga bahan naik melewati threshold, supplier memberi sinyal kenaikan kontrak, atau margin SKU prioritas turun.",
    },
    "Gangguan Rantai Pasok": {
        "owner": "Supply Chain",
        "base_impact": 4,
        "keywords": [
            "perang",
            "konflik",
            "logistik",
            "lead time",
            "pengiriman",
            "freight",
            "supplier",
            "keterlambatan",
            "impor",
            "stockout",
            "distribusi",
            "dc",
        ],
        "risk_statement": "Gangguan geopolitik, jalur pengiriman, atau pemasok dapat membuat bahan dan produk terlambat tersedia.",
        "controls": "Safety stock untuk material kritikal, supplier risk rating, alternate lane, dan weekly exception meeting.",
        "kri": "Supplier OTIF, lead time variance, inventory days of cover, freight cost index, material shortage incidents.",
        "response": "Mitigate: tetapkan buffer material kritikal dan scenario plan untuk SKU prioritas.",
        "opportunity": "Mengamankan availability produk saat pasar terganggu dan merebut share dari kompetitor yang mengalami stockout.",
        "opportunity_action": "Prioritaskan produksi SKU hero, buka alternate lane/supplier lokal, dan sinkronkan kampanye dengan stok yang paling aman.",
        "opportunity_trigger": "Lead time impor melebar, freight naik, kompetitor stockout, atau distributor meminta alokasi ekstra.",
    },
    "Kualitas dan Keamanan Produk": {
        "owner": "Quality Assurance",
        "base_impact": 5,
        "keywords": [
            "qa",
            "quality",
            "gmp",
            "cpkb",
            "deviasi",
            "batch",
            "yield",
            "rework",
            "recall",
            "complaint",
            "keluhan",
            "iritasi",
            "stability",
            "rejection",
            "kontaminasi",
        ],
        "risk_statement": "Deviasi kualitas, complaint, atau potensi keamanan produk dapat memicu investigasi, recall, atau pembatasan penjualan.",
        "controls": "Trend complaint, CAPA, release gate berbasis risiko, stability monitoring, dan QA escalation untuk batch prioritas.",
        "kri": "Complaint rate per million units, batch rejection, deviation aging, CAPA overdue, hasil stability test kritikal.",
        "response": "Mitigate: buka investigasi QA untuk sinyal high severity dan lakukan containment pada SKU terdampak.",
        "opportunity": "Mengubah insight complaint menjadi perbaikan produk dan klaim kualitas yang lebih kuat di mata konsumen.",
        "opportunity_action": "Bangun complaint-to-innovation loop untuk SKU prioritas dan uji quick reformulation atau packaging improvement.",
        "opportunity_trigger": "Pola complaint berulang, hasil stability menunjukkan area perbaikan, atau review konsumen menyebut kebutuhan baru.",
    },
    "Kepatuhan Halal dan Etika": {
        "owner": "Halal Assurance dan Regulatory",
        "base_impact": 4,
        "keywords": [
            "halal",
            "bpjph",
            "mui",
            "sertifikasi",
            "dokumen pemasok",
            "bahan impor",
            "traceability",
            "pemasok impor",
        ],
        "risk_statement": "Keterlambatan atau ketidaksesuaian dokumen halal dapat menghambat penggunaan material dan peluncuran produk.",
        "controls": "Halal document tracker, supplier onboarding checklist, traceability review, dan early renewal reminder.",
        "kri": "Material tanpa dokumen halal valid, renewal overdue, lead time approval halal, supplier document completeness.",
        "response": "Mitigate: freeze material berisiko tinggi sampai dokumen lengkap atau gunakan alternatif material tersertifikasi.",
        "opportunity": "Memperkuat positioning halal assurance sebagai pembeda brand lokal dan mempercepat ekspansi channel yang sensitif halal.",
        "opportunity_action": "Buat halal-ready supplier pool dan materi komunikasi traceability untuk brand yang relevan.",
        "opportunity_trigger": "Aturan halal baru, demand retailer/channel halal meningkat, atau kompetitor mengalami isu dokumen halal.",
    },
    "Reputasi Brand dan Kepercayaan Pasar": {
        "owner": "Brand, Corporate Communication, dan CX",
        "base_impact": 4,
        "keywords": [
            "media sosial",
            "viral",
            "reputasi",
            "brand",
            "klaim manfaat",
            "sunscreen",
            "iritasi",
            "review negatif",
            "konsumen",
            "beauty lokal",
            "complaint",
        ],
        "risk_statement": "Isu konsumen, klaim produk, atau percakapan negatif dapat menurunkan kepercayaan pasar pada brand.",
        "controls": "Social listening, claim substantiation pack, response playbook, dan eskalasi cepat ke QA-Regulatory.",
        "kri": "Negative sentiment ratio, volume complaint per brand, top issue velocity, response time, share of negative mentions.",
        "response": "Mitigate: siapkan holding statement berbasis fakta dan sinkronkan investigasi QA dengan komunikasi brand.",
        "opportunity": "Menangkap perubahan kebutuhan konsumen lebih cepat dan membangun narasi brand yang responsif serta berbasis evidence.",
        "opportunity_action": "Ubah top consumer pain point menjadi content, edukasi produk, atau backlog inovasi bersama Brand, CX, dan R&D.",
        "opportunity_trigger": "Topik sosial naik cepat, sentiment kompetitor melemah, atau konsumen meminta benefit/format produk baru.",
    },
}


@dataclass
class TextSource:
    name: str
    text: str
    source_type: str


@dataclass
class EngineSettings:
    engine: str
    api_key: str
    model: str
    reasoning_effort: str
    fallback_to_rules: bool
    draft_risk_count: int
    risk_appetite: int


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def split_sentences(text: str) -> list[str]:
    chunks = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [clean_text(chunk) for chunk in chunks if len(clean_text(chunk)) > 20]


def keyword_hits(text: str, keywords: list[str]) -> int:
    lower_text = text.lower()
    total = 0
    for keyword in keywords:
        pattern = r"\b" + re.escape(keyword.lower()) + r"\b"
        total += len(re.findall(pattern, lower_text))
    return total


def extract_evidence(text: str, keywords: list[str], limit: int = 3) -> list[str]:
    evidence: list[str] = []
    for sentence in split_sentences(text):
        lower_sentence = sentence.lower()
        if any(keyword.lower() in lower_sentence for keyword in keywords):
            evidence.append(sentence)
        if len(evidence) >= limit:
            break
    return evidence


def clamp(value: int | float, minimum: int, maximum: int) -> int:
    return int(max(minimum, min(maximum, round(value))))


def risk_level(score: int) -> str:
    if score >= 20:
        return "Extreme"
    if score >= 15:
        return "High"
    if score >= 8:
        return "Medium"
    return "Low"


def confidence_label(score: int) -> str:
    if score >= 80:
        return "High"
    if score >= 60:
        return "Medium"
    return "Low"


def encrypted_key_exists() -> bool:
    return LOCAL_SECRET_FILE.exists()


def load_cryptography() -> tuple[Any, Any, Any, Any]:
    try:
        from cryptography.fernet import Fernet, InvalidToken
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    except ImportError as exc:
        raise RuntimeError("Install `cryptography` from requirements.txt to save encrypted API keys.") from exc
    return Fernet, InvalidToken, hashes, PBKDF2HMAC


def derive_fernet_key(passphrase: str, salt: bytes) -> bytes:
    Fernet, InvalidToken, hashes, PBKDF2HMAC = load_cryptography()
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=390000,
    )
    return base64.urlsafe_b64encode(kdf.derive(passphrase.encode("utf-8")))


def save_api_key_encrypted(api_key: str, passphrase: str) -> None:
    if not api_key.strip():
        raise ValueError("API key belum diisi.")
    if len(passphrase) < 8:
        raise ValueError("Passphrase minimal 8 karakter.")

    Fernet, InvalidToken, hashes, PBKDF2HMAC = load_cryptography()
    salt = os.urandom(16)
    fernet = Fernet(derive_fernet_key(passphrase, salt))
    payload = {
        "version": 1,
        "salt": base64.urlsafe_b64encode(salt).decode("utf-8"),
        "token": fernet.encrypt(api_key.encode("utf-8")).decode("utf-8"),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    LOCAL_SECRET_DIR.mkdir(parents=True, exist_ok=True)
    LOCAL_SECRET_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def load_api_key_encrypted(passphrase: str) -> str:
    if not LOCAL_SECRET_FILE.exists():
        raise FileNotFoundError("Belum ada API key terenkripsi yang tersimpan.")
    if not passphrase:
        raise ValueError("Masukkan passphrase untuk membuka API key.")

    Fernet, InvalidToken, hashes, PBKDF2HMAC = load_cryptography()
    payload = json.loads(LOCAL_SECRET_FILE.read_text(encoding="utf-8"))
    salt = base64.urlsafe_b64decode(payload["salt"].encode("utf-8"))
    fernet = Fernet(derive_fernet_key(passphrase, salt))
    try:
        return fernet.decrypt(payload["token"].encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Passphrase salah atau file API key terenkripsi rusak.") from exc


def delete_encrypted_api_key() -> None:
    if LOCAL_SECRET_FILE.exists():
        LOCAL_SECRET_FILE.unlink()


def mask_api_key(api_key: str) -> str:
    if not api_key:
        return "not set"
    if len(api_key) <= 10:
        return "set"
    return f"{api_key[:7]}...{api_key[-4:]}"


def streamlit_secret(key: str, default: str = "") -> str:
    try:
        return str(st.secrets.get(key, default))
    except Exception:
        return default


def db_connection() -> sqlite3.Connection:
    LOCAL_SECRET_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(LOCAL_DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def init_local_db() -> None:
    with db_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS risk_reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id TEXT NOT NULL,
                risk_theme TEXT,
                owner TEXT,
                risk_statement TEXT,
                likelihood INTEGER,
                impact INTEGER,
                risk_score INTEGER,
                level TEXT,
                relevance INTEGER,
                velocity TEXT,
                confidence TEXT,
                internal_evidence TEXT,
                external_evidence TEXT,
                recommended_controls TEXT,
                kri TEXT,
                response TEXT,
                opportunity TEXT,
                opportunity_action TEXT,
                opportunity_trigger TEXT,
                analysis_engine TEXT,
                duplicate_status TEXT,
                similar_risk TEXT,
                duplicate_score INTEGER,
                appetite_status TEXT,
                review_decision TEXT NOT NULL,
                review_note TEXT,
                register_status TEXT NOT NULL,
                registered_at TEXT NOT NULL
            )
            """
        )
        existing_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(risk_reviews)").fetchall()
        }
        migrations = {
            "duplicate_status": "ALTER TABLE risk_reviews ADD COLUMN duplicate_status TEXT",
            "similar_risk": "ALTER TABLE risk_reviews ADD COLUMN similar_risk TEXT",
            "duplicate_score": "ALTER TABLE risk_reviews ADD COLUMN duplicate_score INTEGER",
            "appetite_status": "ALTER TABLE risk_reviews ADD COLUMN appetite_status TEXT",
            "opportunity": "ALTER TABLE risk_reviews ADD COLUMN opportunity TEXT",
            "opportunity_action": "ALTER TABLE risk_reviews ADD COLUMN opportunity_action TEXT",
            "opportunity_trigger": "ALTER TABLE risk_reviews ADD COLUMN opportunity_trigger TEXT",
        }
        for column, statement in migrations.items():
            if column not in existing_columns:
                conn.execute(statement)


def decision_to_status(decision: str) -> str:
    if decision == "Setuju":
        return "Masuk Risk Register"
    if decision == "Tolak":
        return "Ditolak"
    return "Perlu Review Ulang"


def status_for_review_row(row: pd.Series) -> str:
    duplicate_status = str(row.get("Duplicate Status", "Unik"))
    if row.get("Review Decision") == "Setuju" and duplicate_status != "Unik":
        return "Potensi Duplikat - Tidak Masuk Register"
    return decision_to_status(str(row.get("Review Decision", "Review Ulang")))


def save_review_decisions(df: pd.DataFrame) -> tuple[str, dict[str, int]]:
    init_local_db()
    batch_id = datetime.now().strftime("%Y%m%d%H%M%S")
    registered_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    counts = {decision: 0 for decision in REVIEW_DECISIONS}
    counts["Duplikat"] = 0

    with db_connection() as conn:
        for _, row in normalize_risk_dataframe(df).iterrows():
            decision = row.get("Review Decision", "Review Ulang")
            if decision not in REVIEW_DECISIONS:
                decision = "Review Ulang"
            register_status = status_for_review_row(row)
            if register_status == "Potensi Duplikat - Tidak Masuk Register":
                counts["Duplikat"] += 1
            counts[decision] += 1
            conn.execute(
                """
                INSERT INTO risk_reviews (
                    batch_id, risk_theme, owner, risk_statement, likelihood, impact,
                    risk_score, level, relevance, velocity, confidence, internal_evidence,
                    external_evidence, recommended_controls, kri, response,
                    opportunity, opportunity_action, opportunity_trigger, analysis_engine,
                    duplicate_status, similar_risk, duplicate_score, appetite_status,
                    review_decision, review_note, register_status, registered_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    row.get("Risk Theme", ""),
                    row.get("Owner", ""),
                    row.get("Risk Statement", ""),
                    int(row.get("Likelihood", 1)),
                    int(row.get("Impact", 1)),
                    int(row.get("Risk Score", 1)),
                    row.get("Level", ""),
                    int(row.get("Relevance", 1)),
                    row.get("Velocity", ""),
                    row.get("Confidence", ""),
                    row.get("Internal Evidence", ""),
                    row.get("External Evidence", ""),
                    row.get("Recommended Controls", ""),
                    row.get("KRI", ""),
                    row.get("Response", ""),
                    row.get("Opportunity", ""),
                    row.get("Opportunity Action", ""),
                    row.get("Opportunity Trigger", ""),
                    row.get("Analysis Engine", ""),
                    row.get("Duplicate Status", "Unik"),
                    row.get("Similar Risk", "-"),
                    int(row.get("Duplicate Score", 0) or 0),
                    row.get("Appetite Status", ""),
                    decision,
                    row.get("Review Note", ""),
                    register_status,
                    registered_at,
                ),
            )
    return batch_id, counts


def load_review_database() -> pd.DataFrame:
    init_local_db()
    with db_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                id AS "Database ID",
                batch_id AS "Batch ID",
                risk_theme AS "Risk Theme",
                owner AS "Owner",
                risk_statement AS "Risk Statement",
                likelihood AS "Likelihood",
                impact AS "Impact",
                risk_score AS "Risk Score",
                level AS "Level",
                relevance AS "Relevance",
                velocity AS "Velocity",
                confidence AS "Confidence",
                internal_evidence AS "Internal Evidence",
                external_evidence AS "External Evidence",
                recommended_controls AS "Recommended Controls",
                kri AS "KRI",
                response AS "Response",
                COALESCE(opportunity, '') AS "Opportunity",
                COALESCE(opportunity_action, '') AS "Opportunity Action",
                COALESCE(opportunity_trigger, '') AS "Opportunity Trigger",
                analysis_engine AS "Analysis Engine",
                COALESCE(duplicate_status, 'Unik') AS "Duplicate Status",
                COALESCE(similar_risk, '-') AS "Similar Risk",
                COALESCE(duplicate_score, 0) AS "Duplicate Score",
                COALESCE(appetite_status, '') AS "Appetite Status",
                review_decision AS "Review Decision",
                review_note AS "Review Note",
                register_status AS "Register Status",
                registered_at AS "Registered At"
            FROM risk_reviews
            ORDER BY id DESC
            """
        ).fetchall()
    return pd.DataFrame([dict(row) for row in rows])


def clear_review_database() -> None:
    init_local_db()
    with db_connection() as conn:
        conn.execute("DELETE FROM risk_reviews")


def read_uploaded_file(uploaded_file: Any) -> TextSource:
    name = uploaded_file.name
    suffix = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    raw = uploaded_file.read()

    if suffix in {"txt", "md"}:
        text = raw.decode("utf-8", errors="ignore")
    elif suffix == "csv":
        df = pd.read_csv(io.BytesIO(raw))
        text = df.to_csv(index=False)
    elif suffix == "pdf":
        text = read_pdf(raw)
    elif suffix == "docx":
        text = read_docx(raw)
    else:
        text = raw.decode("utf-8", errors="ignore")

    return TextSource(name=name, text=clean_text(text), source_type="Internal")


def read_pdf(raw: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        return "PDF uploaded, but pypdf is not installed. Install requirements.txt to parse PDF."

    reader = PdfReader(io.BytesIO(raw))
    pages = [page.extract_text() or "" for page in reader.pages]
    return "\n".join(pages)


def read_docx(raw: bytes) -> str:
    try:
        from docx import Document
    except ImportError:
        return "DOCX uploaded, but python-docx is not installed. Install requirements.txt to parse DOCX."

    document = Document(io.BytesIO(raw))
    paragraphs = [paragraph.text for paragraph in document.paragraphs]
    return "\n".join(paragraphs)


def parse_external_text(value: str) -> list[dict[str, Any]]:
    signals: list[dict[str, Any]] = []
    for line in value.splitlines():
        line = clean_text(line)
        if not line:
            continue
        severity_match = re.search(r"\[(\d)\]", line)
        severity = int(severity_match.group(1)) if severity_match else 3
        signals.append({"source": "Manual external signal", "signal": line, "severity": severity})
    return signals


def obj_get(value: Any, key: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(key, default)
    return getattr(value, key, default)


def extract_web_sources(response: Any) -> list[dict[str, str]]:
    sources: list[dict[str, str]] = []

    for item in obj_get(response, "output", []) or []:
        action = obj_get(item, "action")
        for source in obj_get(action, "sources", []) or []:
            url = obj_get(source, "url")
            title = obj_get(source, "title", url)
            if url:
                sources.append({"title": title or url, "url": url})

        for content in obj_get(item, "content", []) or []:
            for annotation in obj_get(content, "annotations", []) or []:
                if obj_get(annotation, "type") == "url_citation":
                    url = obj_get(annotation, "url")
                    title = obj_get(annotation, "title", url)
                    if url:
                        sources.append({"title": title or url, "url": url})

    unique_sources: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for source in sources:
        if source["url"] in seen_urls:
            continue
        seen_urls.add(source["url"])
        unique_sources.append(source)
    return unique_sources[:12]


def fetch_web_context(settings: EngineSettings, query: str) -> dict[str, Any]:
    if not settings.api_key:
        raise ValueError("OpenAI API key belum tersedia. Isi key di sidebar untuk memakai pencarian internet.")

    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("Install `openai` from requirements.txt to use web search.") from exc

    client = OpenAI(api_key=settings.api_key)
    prompt = f"""
Anda membantu tim ERM Paragon membuat konteks risiko produk terkini.
Gunakan pencarian web untuk menemukan konteks terbaru dan relevan.

Fokus pencarian:
{query}

Output dalam Bahasa Indonesia:
1. Ringkasan 5-8 poin konteks penting.
2. Potensi dampak ke risiko produk Paragon.
3. Sinyal yang perlu dipantau sebagai KRI.
Cantumkan sitasi sumber web di dalam jawaban jika tersedia.
"""

    request = {
        "model": settings.model,
        "tools": [
            {
                "type": "web_search",
                "user_location": {
                    "type": "approximate",
                    "country": "ID",
                    "city": "Jakarta",
                    "timezone": "Asia/Jakarta",
                },
            }
        ],
        "tool_choice": "auto",
        "include": ["web_search_call.action.sources"],
        "input": prompt,
    }
    if settings.reasoning_effort != "none":
        request["reasoning"] = {"effort": settings.reasoning_effort}

    try:
        response = client.responses.create(**request)
    except Exception:
        request["tools"][0]["type"] = "web_search_preview"
        response = client.responses.create(**request)

    return {
        "summary": clean_text(response.output_text),
        "sources": extract_web_sources(response),
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "query": query,
    }


def analyze_risks(
    internal_sources: list[TextSource],
    external_signals: list[dict[str, Any]],
    min_relevance: int,
    max_risks: int | None = None,
) -> pd.DataFrame:
    internal_text = "\n".join(source.text for source in internal_sources)
    external_text = "\n".join(signal["signal"] for signal in external_signals)
    rows: list[dict[str, Any]] = []

    for risk_name, spec in RISK_LIBRARY.items():
        keywords = spec["keywords"]
        internal_hits = keyword_hits(internal_text, keywords)
        external_hits = keyword_hits(external_text, keywords)
        matched_signals = [
            signal
            for signal in external_signals
            if keyword_hits(signal["signal"], keywords) > 0
        ]
        signal_severity = sum(signal.get("severity", 3) for signal in matched_signals)
        max_signal_severity = max([signal.get("severity", 3) for signal in matched_signals] or [0])
        evidence_count = internal_hits + external_hits + len(matched_signals)

        relevance = clamp(1 + internal_hits * 0.45 + external_hits * 0.45 + signal_severity * 0.25, 1, 5)
        if relevance < min_relevance and evidence_count == 0:
            continue

        likelihood_raw = (
            1
            + math.log1p(external_hits + len(matched_signals)) * 0.75
            + math.log1p(internal_hits) * 0.45
            + max_signal_severity * 0.2
        )
        impact_raw = spec["base_impact"] + max(0, max_signal_severity - 3) * 0.25
        likelihood = clamp(likelihood_raw, 1, 5)
        impact = clamp(impact_raw, 1, 5)
        velocity = "Fast" if external_hits + signal_severity >= 5 else "Medium" if evidence_count else "Slow"
        score = likelihood * impact
        confidence = clamp(45 + evidence_count * 8 + min(signal_severity * 2, 20), 35, 95)

        internal_evidence = extract_evidence(internal_text, keywords, limit=3)
        external_evidence = extract_evidence(external_text, keywords, limit=3)

        rows.append(
            {
                "Risk Theme": risk_name,
                "Owner": spec["owner"],
                "Risk Statement": spec["risk_statement"],
                "Likelihood": likelihood,
                "Impact": impact,
                "Risk Score": score,
                "Level": risk_level(score),
                "Relevance": relevance,
                "Velocity": velocity,
                "Confidence": f"{confidence_label(confidence)} ({confidence}%)",
                "Internal Evidence": " | ".join(internal_evidence) or "-",
                "External Evidence": " | ".join(external_evidence) or "-",
                "Recommended Controls": spec["controls"],
                "KRI": spec["kri"],
                "Response": spec["response"],
                "Opportunity": spec["opportunity"],
                "Opportunity Action": spec["opportunity_action"],
                "Opportunity Trigger": spec["opportunity_trigger"],
            }
        )

    if not rows:
        return pd.DataFrame(columns=result_columns())

    df = pd.DataFrame(rows).sort_values(["Risk Score", "Relevance"], ascending=False).reset_index(drop=True)
    if max_risks:
        df = df.head(max_risks).reset_index(drop=True)
    return df


def truncate_text(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    return value[:limit] + "\n[TRUNCATED FOR LLM CONTEXT]"


def build_llm_context(
    internal_sources: list[TextSource],
    external_signals: list[dict[str, Any]],
    baseline_df: pd.DataFrame,
) -> str:
    internal_blocks = []
    for source in internal_sources:
        internal_blocks.append(
            f"### {source.name} ({source.source_type})\n{truncate_text(source.text, 5500)}"
        )

    external_blocks = []
    for signal in external_signals:
        external_blocks.append(
            f"- source={signal['source']}; severity={signal.get('severity', 3)}; signal={signal['signal']}"
        )

    baseline_records = baseline_df[
        [
            "Risk Theme",
            "Likelihood",
            "Impact",
            "Risk Score",
            "Level",
            "Opportunity",
            "Opportunity Trigger",
            "Internal Evidence",
            "External Evidence",
        ]
    ].to_dict("records")

    context = f"""
Internal documents:
{chr(10).join(internal_blocks) or "No internal documents provided."}

External signals:
{chr(10).join(external_blocks) or "No external signals provided."}

Rules-based baseline:
{json.dumps(baseline_records, ensure_ascii=False, indent=2)}
"""
    return truncate_text(context, MAX_PROMPT_CHARS)


def llm_system_prompt() -> str:
    return """
Anda adalah analis enterprise risk management yang mendukung tata kelola risiko produk ParagonCorp.
Gunakan logika COSO ERM 2017 Principle 10-11 dan ISO 31000 untuk risk identification/risk analysis.
Fokus hanya pada risiko lini produk: regulasi/BPOM, halal, kualitas dan keamanan produk,
rantai pasok, volatilitas biaya bahan baku, reputasi brand, serta sinyal eksternal pasar.

Aturan:
- Gunakan dokumen internal, sinyal eksternal, konteks internet, dan baseline yang diberikan sebagai evidence.
- Jangan mengarang fakta di luar konteks yang tersedia.
- Tulis seluruh output dalam Bahasa Indonesia yang ringkas dan mudah dipahami manajemen.
- Setiap likelihood, impact, dan relevance memakai skala 1-5.
- Risk Score adalah likelihood x impact.
- Level mengikuti: 20-25 Extreme, 15-19 High, 8-14 Medium, 1-7 Low.
- Sertakan evidence yang bisa direview manusia dan KRI yang praktis.
- Untuk setiap risiko, sertakan opportunity yang bisa dimanfaatkan Paragon, aksi menangkap peluang,
  dan sinyal timing agar perusahaan tidak terlambat bergerak.
- Output hanya structured data sesuai schema.
"""


def analyze_llm_risks(
    internal_sources: list[TextSource],
    external_signals: list[dict[str, Any]],
    min_relevance: int,
    settings: EngineSettings,
) -> pd.DataFrame:
    if not settings.api_key:
        raise ValueError("OpenAI API key belum tersedia. Isi key di sidebar atau load dari encrypted storage.")

    try:
        from openai import OpenAI
        from pydantic import BaseModel, Field
    except ImportError as exc:
        raise RuntimeError("Install `openai` and `pydantic` from requirements.txt to use LLM mode.") from exc

    class LLMRiskItem(BaseModel):
        risk_theme: str = Field(description="Tema risiko produk yang ringkas dalam Bahasa Indonesia.")
        owner: str = Field(description="Fungsi pemilik risiko.")
        risk_statement: str = Field(description="Pernyataan risiko sebab-peristiwa-dampak dalam Bahasa Indonesia.")
        likelihood: int = Field(ge=1, le=5)
        impact: int = Field(ge=1, le=5)
        relevance: int = Field(ge=1, le=5)
        velocity: str = Field(description="Lambat, Sedang, atau Cepat.")
        confidence: str = Field(description="Rendah, Sedang, atau Tinggi dengan alasan singkat.")
        internal_evidence: str = Field(description="Evidence internal, atau '-' jika tidak ada.")
        external_evidence: str = Field(description="Evidence eksternal termasuk konteks internet, atau '-' jika tidak ada.")
        recommended_controls: str = Field(description="Kontrol risiko atau perbaikan kontrol yang disarankan.")
        kri: str = Field(description="Key risk indicators yang perlu dipantau.")
        response: str = Field(description="Respons risiko: mitigasi, transfer, terima, hindari, atau monitor.")
        opportunity: str = Field(description="Peluang strategis yang bisa didapat Paragon dari sinyal risiko ini.")
        opportunity_action: str = Field(description="Aksi konkret untuk menangkap peluang sebelum kompetitor bergerak.")
        opportunity_trigger: str = Field(description="Sinyal/timing yang menunjukkan peluang perlu segera dieksekusi.")

    class LLMRiskRegister(BaseModel):
        executive_summary: str
        risks: list[LLMRiskItem]

    baseline_df = analyze_risks(internal_sources, external_signals, min_relevance, settings.draft_risk_count)
    context = build_llm_context(internal_sources, external_signals, baseline_df)
    user_prompt = f"""
Buat draft risk register AI-Augmented ERM untuk risiko produk Paragon.
Kembalikan maksimal {settings.draft_risk_count} risiko material. Prioritaskan risiko dengan evidence jelas dan relevance score >= {min_relevance}.
Hindari risiko yang terlalu mirip satu sama lain; gabungkan risiko yang punya sebab, event, dampak, dan owner yang sama.
Untuk setiap risiko, jelaskan juga opportunity yang bisa ditangkap Paragon, aksi awal yang praktis, dan trigger kapan opportunity itu harus dikejar.

Context:
{context}
"""

    client = OpenAI(api_key=settings.api_key)
    request: dict[str, Any] = {
        "model": settings.model,
        "input": [
            {"role": "system", "content": llm_system_prompt()},
            {"role": "user", "content": user_prompt},
        ],
        "text_format": LLMRiskRegister,
    }
    if settings.reasoning_effort != "none":
        request["reasoning"] = {"effort": settings.reasoning_effort}

    response = client.responses.parse(**request)
    parsed = response.output_parsed
    if not parsed or not parsed.risks:
        return pd.DataFrame(columns=result_columns())

    rows: list[dict[str, Any]] = []
    for risk in parsed.risks:
        likelihood = clamp(risk.likelihood, 1, 5)
        impact = clamp(risk.impact, 1, 5)
        relevance = clamp(risk.relevance, 1, 5)
        score = likelihood * impact
        if relevance < min_relevance:
            continue
        rows.append(
            {
                "Risk Theme": risk.risk_theme,
                "Owner": risk.owner,
                "Risk Statement": risk.risk_statement,
                "Likelihood": likelihood,
                "Impact": impact,
                "Risk Score": score,
                "Level": risk_level(score),
                "Relevance": relevance,
                "Velocity": risk.velocity,
                "Confidence": risk.confidence,
                "Internal Evidence": risk.internal_evidence or "-",
                "External Evidence": risk.external_evidence or "-",
                "Recommended Controls": risk.recommended_controls,
                "KRI": risk.kri,
                "Response": risk.response,
                "Opportunity": risk.opportunity,
                "Opportunity Action": risk.opportunity_action,
                "Opportunity Trigger": risk.opportunity_trigger,
                "Analysis Engine": "OpenAI LLM",
            }
        )

    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=result_columns())
    df = df.sort_values(["Risk Score", "Relevance"], ascending=False).head(settings.draft_risk_count).reset_index(drop=True)
    df.attrs["summary"] = parsed.executive_summary
    return df


def result_columns() -> list[str]:
    return [
        "Risk Theme",
        "Owner",
        "Risk Statement",
        "Likelihood",
        "Impact",
        "Risk Score",
        "Level",
        "Relevance",
        "Velocity",
        "Confidence",
        "Internal Evidence",
        "External Evidence",
        "Recommended Controls",
        "KRI",
        "Response",
        "Opportunity",
        "Opportunity Action",
        "Opportunity Trigger",
    ]


def matrix_risk_level(likelihood: int, impact: int) -> str:
    score = likelihood * impact
    if score >= 20:
        return "High"
    if score >= 15:
        return "Med Hi"
    if score >= 8:
        return "Medium"
    if score >= 4:
        return "Low Med"
    return "Low"


def matrix_cell_class(likelihood: int, impact: int) -> str:
    label = matrix_risk_level(likelihood, impact)
    return {
        "High": "matrix-high",
        "Med Hi": "matrix-medhi",
        "Medium": "matrix-medium",
        "Low Med": "matrix-lowmed",
        "Low": "matrix-low",
    }[label]


def build_heatmap(df: pd.DataFrame) -> pd.DataFrame:
    matrix = pd.DataFrame(0, index=[5, 4, 3, 2, 1], columns=[1, 2, 3, 4, 5])
    if df.empty:
        return matrix
    for _, row in df.iterrows():
        matrix.loc[int(row["Impact"]), int(row["Likelihood"])] += 1
    matrix.index.name = "Impact"
    matrix.columns.name = "Likelihood"
    return matrix


def render_risk_matrix(df: pd.DataFrame, risk_appetite: int) -> None:
    approved_df = normalize_risk_dataframe(df)
    if "Review Decision" in approved_df.columns:
        approved_df = approved_df[
            (approved_df["Review Decision"] == "Setuju")
            & (approved_df["Duplicate Status"] == "Unik")
        ].copy()

    counts: dict[tuple[int, int], list[str]] = {}
    for _, row in approved_df.iterrows():
        likelihood = int(row["Likelihood"])
        impact = int(row["Impact"])
        counts.setdefault((likelihood, impact), []).append(str(row["Risk Theme"]))

    header_cells = "".join(f"<th>{impact}</th>" for impact in range(1, 6))
    rows = []
    likelihood_labels = {
        5: "Very Likely",
        4: "Likely",
        3: "Possible",
        2: "Unlikely",
        1: "Very Unlikely",
    }
    impact_labels = {
        1: "Negligible",
        2: "Minor",
        3: "Moderate",
        4: "Significant",
        5: "Severe",
    }
    for likelihood in range(5, 0, -1):
        cells = []
        for impact in range(1, 6):
            themes = counts.get((likelihood, impact), [])
            score = likelihood * impact
            over_appetite = score > risk_appetite
            count = len(themes)
            title = "<br>".join(themes[:4]) if themes else ""
            appetite_badge = '<span class="appetite-dot">!</span>' if over_appetite else ""
            cells.append(
                f'<td class="{matrix_cell_class(likelihood, impact)}" title="{title}">'
                f'<div class="matrix-count">{count}</div>'
                f'<div class="matrix-label">{matrix_risk_level(likelihood, impact)} {appetite_badge}</div>'
                f"</td>"
            )
        rows.append(
            f'<tr><th class="axis-label">{likelihood}<span>{likelihood_labels[likelihood]}</span></th>'
            + "".join(cells)
            + "</tr>"
        )

    impact_header = "".join(
        f'<div><strong>{idx}</strong><span>{label}</span></div>'
        for idx, label in impact_labels.items()
    )
    st.markdown(
        f"""
        <div class="matrix-wrap">
            <div class="matrix-top-axis">Impact <span>{impact_header}</span></div>
            <div class="matrix-body">
                <div class="matrix-side-axis">Likelihood</div>
                <table class="risk-matrix">
                    <thead><tr><th></th>{header_cells}</tr></thead>
                    <tbody>{''.join(rows)}</tbody>
                </table>
            </div>
            <div class="matrix-legend">
                <span class="legend-item matrix-low">Low</span>
                <span class="legend-item matrix-lowmed">Low Med</span>
                <span class="legend-item matrix-medium">Medium</span>
                <span class="legend-item matrix-medhi">Med Hi</span>
                <span class="legend-item matrix-high">High</span>
                <span class="legend-note">Risk appetite: skor <= {risk_appetite}. Tanda ! berarti di atas appetite.</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption("Risk matrix hanya menghitung risiko yang diberi keputusan `Setuju` dan tidak terindikasi duplikat.")


def style_level(value: str) -> str:
    colors = {
        "Extreme": "background-color: #7f1d1d; color: white",
        "High": "background-color: #b45309; color: white",
        "Medium": "background-color: #0f766e; color: white",
        "Low": "background-color: #475569; color: white",
    }
    return colors.get(value, "")


def dataframe_column_config(columns: list[str]) -> dict[str, Any]:
    config: dict[str, Any] = {}
    for column in columns:
        label = COLUMN_LABELS.get(column, column)
        if column == "Review Decision":
            config[column] = st.column_config.SelectboxColumn(label, options=REVIEW_DECISIONS, required=True)
        elif column in {"Likelihood", "Impact", "Relevance"}:
            config[column] = st.column_config.NumberColumn(label, min_value=1, max_value=5, step=1)
        elif column in {"Risk Score", "Duplicate Score"}:
            config[column] = st.column_config.NumberColumn(label)
        else:
            config[column] = st.column_config.TextColumn(label)
    return config


def normalize_risk_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df.copy()

    normalized = df.copy()
    for column in result_columns():
        if column not in normalized.columns:
            normalized[column] = "-"
    if "Review Decision" not in normalized.columns:
        normalized["Review Decision"] = "Review Ulang"
    if "Review Note" not in normalized.columns:
        normalized["Review Note"] = ""
    for column, default in {
        "Duplicate Status": "Unik",
        "Similar Risk": "-",
        "Duplicate Score": 0,
        "Appetite Status": "",
    }.items():
        if column not in normalized.columns:
            normalized[column] = default

    for column in ["Likelihood", "Impact", "Relevance"]:
        normalized[column] = pd.to_numeric(normalized[column], errors="coerce").fillna(1)
        normalized[column] = normalized[column].map(lambda value: clamp(value, 1, 5))
    normalized["Duplicate Score"] = pd.to_numeric(normalized["Duplicate Score"], errors="coerce").fillna(0).astype(int)

    normalized["Risk Score"] = normalized["Likelihood"] * normalized["Impact"]
    normalized["Level"] = normalized["Risk Score"].map(risk_level)
    normalized["Review Decision"] = normalized["Review Decision"].where(
        normalized["Review Decision"].isin(REVIEW_DECISIONS),
        "Review Ulang",
    )
    return normalized


def editable_columns(df: pd.DataFrame) -> list[str]:
    columns = [
        "Review Decision",
        "Review Note",
        "Duplicate Status",
        "Similar Risk",
        "Duplicate Score",
        "Appetite Status",
        "Risk Theme",
        "Owner",
        "Likelihood",
        "Impact",
        "Risk Score",
        "Level",
        "Relevance",
        "Velocity",
        "Confidence",
        "Risk Statement",
        "Opportunity",
        "Opportunity Action",
        "Opportunity Trigger",
        "Internal Evidence",
        "External Evidence",
        "Recommended Controls",
        "KRI",
        "Response",
    ]
    if "Analysis Engine" in df.columns:
        columns.insert(1, "Analysis Engine")
    return [column for column in columns if column in df.columns]


def render_section_header(number: str, title: str, subtitle: str) -> None:
    st.markdown(
        f"""
        <div class="section-header">
            <div class="section-number">{number}</div>
            <div>
                <div class="section-title">{title}</div>
                <div class="section-subtitle">{subtitle}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_workflow_strip() -> None:
    steps = [
        ("01", "Input", "Dokumen & sinyal"),
        ("02", "Konteks", "Update internet"),
        ("03", "AI Draft", "Analisis risiko"),
        ("04", "Review", "Setuju, ulang, tolak"),
    ]
    cards = "\n".join(
        (
            f'<div class="workflow-card">'
            f'<div class="workflow-number">{number}</div>'
            f'<div class="workflow-title">{title}</div>'
            f'<div class="workflow-caption">{caption}</div>'
            f"</div>"
        )
        for number, title, caption in steps
    )
    st.markdown(f'<div class="workflow-strip">{cards}</div>', unsafe_allow_html=True)


def render_empty_state() -> None:
    st.markdown(
        """
        <div class="empty-state">
            <div class="empty-title">Belum ada draft risiko</div>
            <div class="empty-copy">Lengkapi dokumen, sinyal eksternal, dan konteks internet bila perlu, lalu klik tombol analisis untuk membuat draft yang bisa diedit.</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_decision_summary(df: pd.DataFrame) -> None:
    counts = df["Review Decision"].value_counts().to_dict() if "Review Decision" in df.columns else {}
    duplicate_status = df.get("Duplicate Status", pd.Series(dtype=str)).fillna("Unik")
    duplicate_count = int((duplicate_status != "Unik").sum())
    cards = [
        ("Setuju", counts.get("Setuju", 0), "Masuk Risk Register", "approved"),
        ("Review Ulang", counts.get("Review Ulang", 0), "Butuh klarifikasi", "review"),
        ("Tolak", counts.get("Tolak", 0), "Tidak dimasukkan", "rejected"),
        ("Potensi Duplikat", duplicate_count, "Tidak masuk otomatis", "duplicate"),
    ]
    html = "\n".join(
        (
            f'<div class="decision-card decision-{css_class}">'
            f'<div class="decision-count">{count}</div>'
            f'<div class="decision-label">{label}</div>'
            f'<div class="decision-copy">{copy}</div>'
            f"</div>"
        )
        for label, count, copy, css_class in cards
    )
    st.markdown(f'<div class="decision-grid">{html}</div>', unsafe_allow_html=True)


def risk_tokens(value: str) -> set[str]:
    stopwords = {
        "dan",
        "atau",
        "yang",
        "dengan",
        "risiko",
        "produk",
        "paragon",
        "dapat",
        "pada",
        "untuk",
        "karena",
        "dari",
        "ke",
        "di",
        "atas",
        "serta",
        "dalam",
    }
    words = re.findall(r"[a-zA-Z0-9]+", value.lower())
    return {word for word in words if len(word) > 2 and word not in stopwords}


def similarity_score(left: str, right: str) -> int:
    left_tokens = risk_tokens(left)
    right_tokens = risk_tokens(right)
    if not left_tokens or not right_tokens:
        return 0
    score = len(left_tokens & right_tokens) / len(left_tokens | right_tokens)
    return int(round(score * 100))


def risk_signature(row: pd.Series) -> str:
    return f"{row.get('Risk Theme', '')} {row.get('Risk Statement', '')} {row.get('Owner', '')}"


def apply_appetite_status(df: pd.DataFrame, risk_appetite: int) -> pd.DataFrame:
    result = normalize_risk_dataframe(df)
    result["Appetite Status"] = result["Risk Score"].map(
        lambda score: "Di atas appetite" if int(score) > risk_appetite else "Dalam appetite"
    )
    return result


def apply_duplicate_analysis(df: pd.DataFrame, risk_appetite: int) -> pd.DataFrame:
    result = apply_appetite_status(df, risk_appetite)
    approved_database = load_review_database()
    if not approved_database.empty:
        approved_database = approved_database[
            (approved_database["Review Decision"] == "Setuju")
            & (approved_database["Register Status"] == "Masuk Risk Register")
        ].copy()

    duplicate_statuses: list[str] = []
    similar_risks: list[str] = []
    duplicate_scores: list[int] = []
    seen_signatures: list[tuple[str, str]] = []

    for _, row in result.iterrows():
        current_signature = risk_signature(row)
        best_status = "Unik"
        best_name = "-"
        best_score = 0

        if not approved_database.empty:
            for _, existing in approved_database.iterrows():
                score = similarity_score(current_signature, risk_signature(existing))
                if score > best_score:
                    best_score = score
                    best_name = str(existing.get("Risk Theme", "-"))
                    best_status = "Mirip risk register"

        for seen_name, seen_signature in seen_signatures:
            score = similarity_score(current_signature, seen_signature)
            if score > best_score:
                best_score = score
                best_name = seen_name
                best_status = "Mirip draft lain"

        if best_score < 58:
            best_status = "Unik"
            best_name = "-"

        duplicate_statuses.append(best_status)
        similar_risks.append(best_name)
        duplicate_scores.append(best_score if best_status != "Unik" else 0)
        seen_signatures.append((str(row.get("Risk Theme", "-")), current_signature))

    result["Duplicate Status"] = duplicate_statuses
    result["Similar Risk"] = similar_risks
    result["Duplicate Score"] = duplicate_scores
    duplicate_mask = result["Duplicate Status"] != "Unik"
    untouched_decision = result["Review Decision"].fillna("").isin(["", "Setuju", "Review Ulang"])
    result.loc[duplicate_mask & untouched_decision, "Review Decision"] = "Review Ulang"
    result.loc[duplicate_mask & (result["Review Note"].fillna("") == ""), "Review Note"] = (
        "Potensi duplikat; cek risiko yang mirip sebelum disetujui."
    )
    return result


def render_header() -> None:
    st.set_page_config(page_title=APP_TITLE, page_icon="ERM", layout="wide")
    st.markdown(
        """
        <style>
        :root {
            --rsm-grey: #5E6061;
            --rsm-green: #54B54B;
            --rsm-blue: #3C9DCD;
            --rsm-ink: #263238;
            --rsm-line: #D8DEE4;
            --rsm-soft: #F6F8FA;
            --rsm-blue-dark: #116985;
            --rsm-red: #B42318;
            --rsm-amber: #B54708;
        }
        .stApp {background: #F4F7F9;}
        .block-container {padding-top: .85rem; padding-bottom: 2rem; max-width: 1480px;}
        h1, h2, h3 {letter-spacing: 0 !important; color: var(--rsm-ink);}
        h1 {font-size: 1.8rem !important;}
        h2 {font-size: 1.14rem !important; margin-top: 1.15rem !important;}
        h3 {font-size: .98rem !important; margin-top: .8rem !important;}
        [data-testid="stSidebar"] {background: #FFFFFF; border-right: 1px solid var(--rsm-line);}
        [data-testid="stSidebar"] h2 {color: var(--rsm-grey);}
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {font-size: .88rem;}
        [data-testid="stTextInput"] input, [data-testid="stTextArea"] textarea {
            border-radius: 6px;
            border-color: #C8D1DA;
        }
        div.stButton > button[kind="primary"] {
            background: var(--rsm-blue-dark);
            border: 1px solid var(--rsm-blue-dark);
            color: white;
            border-radius: 6px;
            font-weight: 700;
            box-shadow: 0 6px 16px rgba(17,105,133,.18);
        }
        div.stButton > button {
            border-radius: 6px;
            border: 1px solid var(--rsm-line);
            font-weight: 650;
        }
        [data-testid="stDataFrame"], [data-testid="stDataEditor"] {
            border: 1px solid var(--rsm-line);
            border-radius: 6px;
            overflow: hidden;
            background: white;
        }
        [data-testid="stMetricValue"] {font-size: 1.45rem;}
        [data-testid="stMetricLabel"] {color: #60717B;}
        [data-testid="stMetric"] {
            background: white;
            border: 1px solid var(--rsm-line);
            border-radius: 6px;
            padding: .8rem 1rem;
            box-shadow: 0 4px 14px rgba(38,50,56,.05);
        }
        .rsm-hero {
            background: #FFFFFF;
            border: 1px solid var(--rsm-line);
            border-top: 5px solid var(--rsm-blue-dark);
            border-radius: 6px;
            padding: 1.25rem 1.3rem;
            margin-bottom: 1.1rem;
            display: flex;
            justify-content: space-between;
            gap: 1.2rem;
            align-items: flex-start;
            box-shadow: 0 10px 30px rgba(38,50,56,.08);
            position: relative;
            overflow: hidden;
        }
        .rsm-hero:after {
            content: "";
            position: absolute;
            right: 0;
            top: 0;
            width: 220px;
            height: 5px;
            background: linear-gradient(90deg, var(--rsm-green), var(--rsm-blue));
        }
        .rsm-eyebrow {
            color: var(--rsm-grey);
            font-size: .76rem;
            font-weight: 800;
            letter-spacing: .11rem;
            text-transform: uppercase;
            margin-bottom: .25rem;
        }
        .rsm-title {
            color: var(--rsm-ink);
            font-size: 1.9rem;
            font-weight: 800;
            line-height: 1.18;
        }
        .rsm-subtitle {
            color: #52616B;
            font-size: .95rem;
            margin-top: .35rem;
        }
        .rsm-lockup {
            min-width: 128px;
            display: flex;
            align-items: center;
            justify-content: flex-end;
            gap: .55rem;
        }
        .rsm-bars {
            width: 42px;
            height: 28px;
            display: grid;
            grid-template-columns: 13px 13px 13px;
            gap: 3px;
            align-items: end;
        }
        .rsm-bars span {display: block; height: 10px;}
        .rsm-bars span:nth-child(1) {background: var(--rsm-grey);}
        .rsm-bars span:nth-child(2) {background: var(--rsm-green);}
        .rsm-bars span:nth-child(3) {background: var(--rsm-blue);}
        .rsm-wordmark {
            color: var(--rsm-grey);
            font-size: 2rem;
            font-weight: 900;
            letter-spacing: -.03rem;
        }
        .hero-tags {
            display: flex;
            gap: .45rem;
            flex-wrap: wrap;
            margin-top: .75rem;
        }
        .hero-tag {
            border: 1px solid #D5DEE5;
            background: #F8FAFC;
            color: #42535D;
            border-radius: 999px;
            padding: .22rem .58rem;
            font-size: .76rem;
            font-weight: 700;
        }
        .workflow-strip {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: .75rem;
            margin: .2rem 0 1.15rem;
        }
        .workflow-card {
            background: white;
            border: 1px solid var(--rsm-line);
            border-radius: 6px;
            padding: .85rem .9rem;
            box-shadow: 0 5px 18px rgba(38,50,56,.05);
            position: relative;
        }
        .workflow-card:before {
            content: "";
            position: absolute;
            left: 0;
            top: 0;
            bottom: 0;
            width: 4px;
            background: var(--rsm-blue);
            border-radius: 6px 0 0 6px;
        }
        .workflow-number {
            color: var(--rsm-blue-dark);
            font-size: .75rem;
            font-weight: 900;
            letter-spacing: .08rem;
        }
        .workflow-title {
            color: var(--rsm-ink);
            font-size: 1rem;
            font-weight: 850;
            margin-top: .12rem;
        }
        .workflow-caption {
            color: #60717B;
            font-size: .82rem;
            margin-top: .12rem;
        }
        .section-header {
            display: flex;
            align-items: center;
            gap: .7rem;
            background: #FFFFFF;
            border: 1px solid var(--rsm-line);
            border-radius: 6px;
            padding: .78rem .9rem;
            margin: 1rem 0 .65rem;
            box-shadow: 0 4px 16px rgba(38,50,56,.04);
        }
        .section-number {
            min-width: 38px;
            height: 38px;
            border-radius: 6px;
            background: #E9F5F9;
            color: var(--rsm-blue-dark);
            display: flex;
            align-items: center;
            justify-content: center;
            font-weight: 900;
        }
        .section-title {
            font-size: 1.02rem;
            font-weight: 850;
            color: var(--rsm-ink);
        }
        .section-subtitle {
            font-size: .84rem;
            color: #60717B;
            margin-top: .08rem;
        }
        .empty-state {
            background: white;
            border: 1px dashed #B8C5CE;
            border-radius: 6px;
            padding: 1.4rem 1.2rem;
            margin: .65rem 0 1rem;
            text-align: center;
        }
        .empty-title {
            font-weight: 850;
            color: var(--rsm-ink);
            font-size: 1.05rem;
        }
        .empty-copy {
            color: #60717B;
            font-size: .9rem;
            max-width: 680px;
            margin: .35rem auto 0;
        }
        .decision-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: .7rem;
            margin: .65rem 0 .85rem;
        }
        .decision-card {
            background: white;
            border: 1px solid var(--rsm-line);
            border-radius: 6px;
            padding: .78rem .9rem;
        }
        .decision-approved {border-left: 4px solid var(--rsm-green);}
        .decision-review {border-left: 4px solid var(--rsm-amber);}
        .decision-rejected {border-left: 4px solid var(--rsm-red);}
        .decision-duplicate {border-left: 4px solid var(--rsm-blue);}
        .decision-count {
            font-size: 1.4rem;
            color: var(--rsm-ink);
            font-weight: 900;
            line-height: 1;
        }
        .decision-label {
            margin-top: .26rem;
            color: var(--rsm-ink);
            font-weight: 800;
        }
        .decision-copy {
            color: #60717B;
            font-size: .8rem;
            margin-top: .1rem;
        }
        .matrix-wrap {
            background: white;
            border: 1px solid var(--rsm-line);
            border-radius: 6px;
            padding: 1rem;
            box-shadow: 0 6px 18px rgba(38,50,56,.05);
        }
        .matrix-top-axis {
            margin-left: 110px;
            color: var(--rsm-ink);
            font-weight: 850;
            text-align: center;
            margin-bottom: .45rem;
        }
        .matrix-top-axis > span {
            display: grid;
            grid-template-columns: repeat(5, minmax(0, 1fr));
            gap: .25rem;
            margin-top: .35rem;
            color: #4F5F68;
            font-size: .72rem;
            font-weight: 650;
        }
        .matrix-top-axis span span {
            display: block;
            font-weight: 500;
            color: #6B7880;
        }
        .matrix-body {
            display: grid;
            grid-template-columns: 34px 1fr;
            gap: .45rem;
            align-items: stretch;
        }
        .matrix-side-axis {
            writing-mode: vertical-rl;
            transform: rotate(180deg);
            text-align: center;
            font-weight: 850;
            color: var(--rsm-ink);
            letter-spacing: .04rem;
        }
        .risk-matrix {
            width: 100%;
            border-collapse: collapse;
            table-layout: fixed;
            overflow: hidden;
            border-radius: 6px;
        }
        .risk-matrix th,
        .risk-matrix td {
            border: 1px solid #34424A;
            text-align: center;
            height: 82px;
        }
        .risk-matrix thead th {
            background: #FFFFFF;
            color: #4E5B63;
            height: 38px;
            font-weight: 850;
        }
        .axis-label {
            background: #FFFFFF;
            color: var(--rsm-ink);
            width: 110px;
            font-size: 1rem;
        }
        .axis-label span {
            display: block;
            font-size: .68rem;
            color: #6B7880;
            font-weight: 600;
        }
        .matrix-count {
            font-size: 1.28rem;
            font-weight: 900;
            line-height: 1;
        }
        .matrix-label {
            font-size: .75rem;
            font-weight: 800;
            margin-top: .28rem;
        }
        .matrix-low {background: #00B050; color: #FFFFFF;}
        .matrix-lowmed {background: #92D050; color: #102A16;}
        .matrix-medium {background: #FFFF00; color: #1F2933;}
        .matrix-medhi {background: #FFC000; color: #1F2933;}
        .matrix-high {background: #FF0000; color: #FFFFFF;}
        .appetite-dot {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 18px;
            height: 18px;
            margin-left: .2rem;
            border-radius: 50%;
            background: rgba(255,255,255,.92);
            color: #B42318;
            font-weight: 900;
        }
        .matrix-legend {
            display: flex;
            gap: .45rem;
            flex-wrap: wrap;
            align-items: center;
            margin-top: .8rem;
        }
        .legend-item {
            border: 1px solid rgba(0,0,0,.18);
            border-radius: 4px;
            padding: .18rem .45rem;
            font-size: .74rem;
            font-weight: 800;
        }
        .legend-note {
            color: #60717B;
            font-size: .82rem;
            margin-left: .25rem;
        }
        .risk-note {
            border-left: 5px solid var(--rsm-green);
            padding: .9rem 1rem;
            background: #FFFFFF;
            border-top: 1px solid var(--rsm-line);
            border-right: 1px solid var(--rsm-line);
            border-bottom: 1px solid var(--rsm-line);
            border-radius: 0 6px 6px 0;
            color: #263238;
            margin-bottom: .75rem;
            box-shadow: 0 6px 18px rgba(38,50,56,.05);
        }
        .small-muted {color: #64748b; font-size: .9rem;}
        @media (max-width: 900px) {
            .rsm-hero {flex-direction: column;}
            .workflow-strip, .decision-grid {grid-template-columns: 1fr;}
            .rsm-lockup {justify-content: flex-start;}
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(
        """
        <div class="rsm-hero">
            <div>
                <div class="rsm-eyebrow">AI-Augmented ERM Prototype</div>
                <div class="rsm-title">Paragon Product Risk Intelligence</div>
                <div class="rsm-subtitle">Draft risiko produk berbasis dokumen internal, sinyal eksternal, konteks internet, dan validasi risk owner.</div>
                <div class="hero-tags">
                    <span class="hero-tag">COSO ERM 2017</span>
                    <span class="hero-tag">ISO 31000</span>
                    <span class="hero-tag">Human-in-the-loop</span>
                    <span class="hero-tag">Local SQLite</span>
                </div>
            </div>
            <div class="rsm-lockup" aria-label="RSM brand lockup">
                <div class="rsm-bars"><span></span><span></span><span></span></div>
                <div class="rsm-wordmark">RSM</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    render_workflow_strip()


def render_sidebar() -> tuple[int, bool, EngineSettings]:
    with st.sidebar:
        st.header("Pengaturan")
        st.caption("Isi API key, pilih mode, lalu buat draft analisis.")

        engine = st.radio(
            "Mode analisis",
            options=["OpenAI LLM", "Mesin aturan (offline)"],
            help="OpenAI LLM untuk analisis berbasis AI. Mesin aturan berjalan offline sebagai fallback.",
        )

        env_api_key = os.getenv("OPENAI_API_KEY", "") or streamlit_secret("OPENAI_API_KEY")
        session_api_key = st.session_state.get("openai_api_key", "")
        api_key_input = st.text_input(
            "OpenAI API key",
            type="password",
            placeholder="sk-...",
            help="Disimpan di session lokal Streamlit. Tidak ditulis ke file kecuali Anda memilih simpan terenkripsi.",
        )
        if api_key_input:
            st.session_state["openai_api_key"] = api_key_input.strip()
            session_api_key = api_key_input.strip()

        effective_api_key = session_api_key or env_api_key
        source_label = "session/encrypted storage" if session_api_key else "environment/secrets" if env_api_key else "not set"
        st.caption(f"API key: {mask_api_key(effective_api_key)} ({source_label})")

        with st.expander("Simpan API key lokal (opsional)", expanded=False):
            st.write("Key disimpan terenkripsi di `.erm_local/openai_api_key.enc.json` dan dibuka dengan passphrase lokal.")
            passphrase = st.text_input("Encryption passphrase", type="password")
            col_save, col_load, col_delete = st.columns(3)
            if col_save.button("Save encrypted", width="stretch"):
                try:
                    save_api_key_encrypted(effective_api_key, passphrase)
                    st.success("API key tersimpan terenkripsi secara lokal.")
                except Exception as exc:
                    st.error(str(exc))
            if col_load.button("Load", width="stretch"):
                try:
                    st.session_state["openai_api_key"] = load_api_key_encrypted(passphrase)
                    effective_api_key = st.session_state["openai_api_key"]
                    st.success("API key berhasil dibuka ke session.")
                except Exception as exc:
                    st.error(str(exc))
            if col_delete.button("Delete", width="stretch"):
                delete_encrypted_api_key()
                st.session_state.pop("openai_api_key", None)
                effective_api_key = env_api_key
                st.success("Encrypted API key lokal dihapus.")
            st.caption("Status file: " + ("tersimpan" if encrypted_key_exists() else "belum ada"))

        with st.expander("Parameter draft", expanded=True):
            draft_risk_count = st.slider("Jumlah risiko yang digenerate", 3, 10, 6)
            risk_appetite = st.slider(
                "Risk appetite maksimum",
                1,
                25,
                12,
                help="Risiko dengan skor di atas angka ini ditandai sebagai di atas appetite.",
            )

        with st.expander("Advanced", expanded=False):
            min_relevance = st.slider("Minimum relevance score", 1, 5, 2)
            show_method = st.toggle("Tampilkan metode scoring", value=False)
            model = st.text_input(
                "OpenAI model",
                value=st.session_state.get(
                    "openai_model",
                    os.getenv("OPENAI_MODEL", "") or streamlit_secret("OPENAI_MODEL", DEFAULT_OPENAI_MODEL),
                ),
            )
            st.session_state["openai_model"] = model.strip() or DEFAULT_OPENAI_MODEL
            reasoning_effort = st.selectbox(
                "Reasoning effort",
                options=["none", "low", "medium", "high"],
                index=1,
            )
            fallback_to_rules = st.checkbox("Fallback ke mesin aturan jika LLM error", value=True)

        st.divider()
        st.caption("Untuk demo lokal, API key hanya dipakai saat tombol analisis ditekan.")

    settings = EngineSettings(
        engine=engine,
        api_key=effective_api_key,
        model=st.session_state["openai_model"],
        reasoning_effort=reasoning_effort,
        fallback_to_rules=fallback_to_rules,
        draft_risk_count=draft_risk_count,
        risk_appetite=risk_appetite,
    )
    return min_relevance, show_method, settings


def render_inputs() -> tuple[list[TextSource], list[dict[str, Any]]]:
    left, right = st.columns([1.05, 0.95], gap="large")

    with left:
        render_section_header("01", "Dokumen Internal", "Unggah atau paste evidence internal seperti complaint, QA, RCSA, audit, dan supplier update.")
        uploaded_files = st.file_uploader(
            "Upload dokumen internal",
            type=["txt", "md", "csv", "pdf", "docx"],
            accept_multiple_files=True,
        )
        use_sample_internal = st.checkbox("Gunakan contoh dokumen internal Paragon", value=True)
        pasted_internal = st.text_area(
            "Atau paste ringkasan dokumen",
            height=170,
            placeholder="Contoh: complaint report, QA deviation, supplier update, RCSA, audit finding, sales loss event...",
        )

    with right:
        render_section_header("02", "Sinyal Eksternal", "Pilih contoh sinyal atau tambahkan berita, regulasi, dan isu pasar yang relevan.")
        selected = st.multiselect(
            "Pilih contoh sinyal",
            options=[signal["signal"] for signal in SAMPLE_SIGNALS],
            default=[signal["signal"] for signal in SAMPLE_SIGNALS],
        )
        manual_external = st.text_area(
            "Tambahkan berita/regulasi",
            height=205,
            placeholder="Satu sinyal per baris. Tambahkan [1]-[5] untuk severity, misal: [5] BPOM merilis aturan baru klaim sunscreen...",
        )

    internal_sources: list[TextSource] = []
    for uploaded_file in uploaded_files or []:
        internal_sources.append(read_uploaded_file(uploaded_file))

    if use_sample_internal:
        internal_sources.append(
            TextSource(
                name="sample_internal_product_risk.txt",
                text=clean_text(SAMPLE_INTERNAL_DOCUMENT),
                source_type="Internal sample",
            )
        )

    if clean_text(pasted_internal):
        internal_sources.append(
            TextSource(name="pasted_internal_context", text=clean_text(pasted_internal), source_type="Internal pasted")
        )

    external_signals = [signal for signal in SAMPLE_SIGNALS if signal["signal"] in selected]
    external_signals.extend(parse_external_text(manual_external))
    return internal_sources, external_signals


def render_web_context(settings: EngineSettings) -> list[dict[str, Any]]:
    render_section_header("03", "Konteks Internet", "Perbarui konteks eksternal terkini sebelum membuat draft analisis risiko.")
    updated_this_run = False

    col_left, col_right = st.columns([0.8, 0.2])
    with col_left:
        web_query = st.text_area(
            "Fokus pencarian",
            value=st.session_state.get("web_query", DEFAULT_WEB_QUERY),
            height=140,
        )
        st.session_state["web_query"] = web_query
    with col_right:
        web_severity = st.slider("Severity konteks", 1, 5, 4)
        include_web_context = st.checkbox(
            "Masukkan ke analisis",
            value=bool(st.session_state.get("web_context")),
            help="Jika aktif, ringkasan internet akan diperlakukan sebagai evidence eksternal.",
        )

    if st.button("Update Konteks Internet", width="stretch"):
        try:
            with st.spinner("Mencari dan merangkum konteks internet..."):
                st.session_state["web_context"] = fetch_web_context(settings, web_query)
            updated_this_run = True
            st.success("Konteks internet berhasil diperbarui.")
        except Exception as exc:
            st.error(str(exc))

    web_context = st.session_state.get("web_context")
    if web_context:
        with st.expander(f"Konteks internet terakhir ({web_context['updated_at']})", expanded=True):
            st.markdown(web_context["summary"])
            sources = web_context.get("sources", [])
            if sources:
                st.markdown("**Sumber**")
                for source in sources:
                    st.markdown(f"- [{source['title']}]({source['url']})")
            else:
                st.caption("Sumber eksplisit tidak tersedia dari respons API.")

    if (include_web_context or updated_this_run) and web_context:
        return [
            {
                "source": "Konteks internet terkini",
                "signal": web_context["summary"],
                "severity": web_severity,
            }
        ]
    return []


def render_methodology() -> None:
    with st.expander("Metode scoring prototype", expanded=False):
        st.markdown(
            """
            Prototype ini memiliki dua engine: mesin aturan offline dan mode OpenAI LLM.
            Mesin aturan memakai NLP sederhana dan taksonomi risiko awal. Mode LLM memakai structured output
            agar hasil model langsung masuk ke risk register yang reviewable.

            - **Relevance**: kecocokan kata kunci dan sinyal dengan risk taxonomy produk.
            - **Likelihood**: frekuensi evidence internal ditambah kekuatan sinyal eksternal.
            - **Impact**: baseline impact per risk theme, dinaikkan oleh severity sinyal.
            - **Confidence**: jumlah evidence dan kualitas sinyal yang ditemukan.
            - **Opportunity**: upside yang bisa ditangkap jika Paragon bergerak lebih cepat dari kompetitor.
            - **Opportunity trigger**: sinyal timing yang memicu aksi, misalnya regulasi baru, stockout kompetitor, kenaikan demand, atau perubahan sentiment.
            - **Encrypted key storage**: API key dapat disimpan lokal dalam file terenkripsi dengan passphrase.
            - **Human review**: seluruh output tetap perlu divalidasi owner risiko sebelum masuk risk register formal.
            """
        )


def render_results(
    df: pd.DataFrame,
    internal_sources: list[TextSource],
    external_signals: list[dict[str, Any]],
    risk_appetite: int,
) -> None:
    st.divider()
    render_section_header("04", "Draft Analisis Risiko", "Review dan edit hasil AI sebelum menyimpan keputusan ke database lokal.")

    if df.empty:
        render_empty_state()
        render_saved_register(risk_appetite)
        return

    df = apply_duplicate_analysis(df, risk_appetite)
    extreme_high = int(df["Level"].isin(["Extreme", "High"]).sum())
    top_score = int(df["Risk Score"].max())
    source_count = len(internal_sources) + len(external_signals)

    metric_cols = st.columns(4)
    metric_cols[0].metric("Draft risiko", len(df))
    metric_cols[1].metric("Extreme/High", extreme_high)
    metric_cols[2].metric("Top score", f"{top_score}/25")
    metric_cols[3].metric("Sumber evidence", source_count)

    top = df.iloc[0]
    if df.attrs.get("summary"):
        st.info(df.attrs["summary"])

    st.markdown(
        f"""
        <div class="risk-note">
        <strong>Prioritas utama:</strong> {top["Risk Theme"]}.
        Score {top["Risk Score"]}/25, level {top["Level"]}, owner {top["Owner"]}.
        <br><strong>Peluang:</strong> {top["Opportunity"]}
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.caption(
        "Pilih keputusan review untuk setiap risiko, lalu simpan. "
        "Hanya risiko `Setuju` yang unik/tidak duplikat yang masuk daftar Risk Register."
    )
    edited_df = st.data_editor(
        df[editable_columns(df)],
        key="draft_editor",
        width="stretch",
        hide_index=True,
        num_rows="dynamic",
        disabled=["Risk Score", "Level", "Duplicate Status", "Similar Risk", "Duplicate Score", "Appetite Status"],
        column_config=dataframe_column_config(editable_columns(df)),
    )
    edited_df = apply_appetite_status(edited_df, risk_appetite)
    st.session_state["edited_draft_df"] = edited_df
    render_decision_summary(edited_df)

    action_cols = st.columns([1, 1, 1])
    if action_cols[0].button("Simpan Keputusan Review", type="primary", width="stretch"):
        batch_id, counts = save_review_decisions(edited_df)
        st.success(
            "Keputusan tersimpan ke database lokal "
            f"(`{LOCAL_DB_FILE.name}`), batch {batch_id}. "
            f"Setuju: {counts['Setuju']}, Review ulang: {counts['Review Ulang']}, "
            f"Tolak: {counts['Tolak']}, Duplikat diblokir: {counts['Duplikat']}."
        )
    if action_cols[1].button("Kosongkan Draft", width="stretch"):
        st.session_state.pop("risk_df", None)
        st.session_state.pop("edited_draft_df", None)
        st.rerun()

    csv = edited_df.to_csv(index=False).encode("utf-8")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    action_cols[2].download_button(
        "Download Draft CSV",
        data=csv,
        file_name=f"paragon_product_risk_draft_{timestamp}.csv",
        mime="text/csv",
        width="stretch",
    )

    tab1, tab2, tab3, tab4 = st.tabs(["Evidence", "Risk Matrix", "Opportunity", "Action Plan"])
    with tab1:
        for _, row in edited_df.iterrows():
            with st.expander(f"{row['Risk Theme']} - {row['Level']}"):
                st.write(row["Risk Statement"])
                st.markdown("**Internal evidence**")
                st.write(row["Internal Evidence"])
                st.markdown("**External evidence**")
                st.write(row["External Evidence"])
                st.markdown("**Opportunity**")
                st.write(row["Opportunity"])
                st.markdown("**Opportunity trigger**")
                st.write(row["Opportunity Trigger"])

    with tab2:
        render_risk_matrix(edited_df, risk_appetite)

    with tab3:
        opportunity_cols = ["Risk Theme", "Owner", "Opportunity", "Opportunity Action", "Opportunity Trigger"]
        st.dataframe(
            edited_df[opportunity_cols],
            width="stretch",
            hide_index=True,
            column_config=dataframe_column_config(opportunity_cols),
        )

    with tab4:
        response_cols = [
            "Risk Theme",
            "Owner",
            "Recommended Controls",
            "KRI",
            "Response",
            "Opportunity Action",
        ]
        st.dataframe(
            edited_df[response_cols],
            width="stretch",
            hide_index=True,
            column_config=dataframe_column_config(response_cols),
        )

    render_saved_register(risk_appetite)


def render_saved_register(risk_appetite: int) -> None:
    database_df = load_review_database()
    st.divider()
    render_section_header("05", "Risk Register", "Risiko yang disetujui masuk register, sementara keputusan lain tersimpan sebagai riwayat review.")
    if database_df.empty:
        st.caption("Belum ada risiko yang disimpan. Review draft dulu, lalu klik Simpan Keputusan Review.")
        return

    approved_df = database_df[
        (database_df["Review Decision"] == "Setuju")
        & (database_df["Register Status"] == "Masuk Risk Register")
    ].copy()
    review_df = database_df[database_df["Review Decision"] == "Review Ulang"].copy()
    rejected_df = database_df[database_df["Review Decision"] == "Tolak"].copy()

    metric_cols = st.columns(4)
    metric_cols[0].metric("Masuk register", len(approved_df))
    metric_cols[1].metric("Review ulang", len(review_df))
    metric_cols[2].metric("Ditolak", len(rejected_df))
    metric_cols[3].metric("DB lokal", LOCAL_DB_FILE.name)

    if approved_df.empty:
        st.caption("Belum ada risiko dengan keputusan Setuju.")
    else:
        register_df = normalize_risk_dataframe(approved_df)
        st.dataframe(
            register_df,
            width="stretch",
            hide_index=True,
            column_config=dataframe_column_config(register_df.columns.tolist()),
        )

    with st.expander("Riwayat review dan keputusan", expanded=False):
        st.dataframe(
            database_df,
            width="stretch",
            hide_index=True,
            column_config=dataframe_column_config(database_df.columns.tolist()),
        )

    action_cols = st.columns([1, 1])
    csv = database_df.to_csv(index=False).encode("utf-8")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    action_cols[0].download_button(
        "Download Database Review CSV",
        data=csv,
        file_name=f"paragon_product_risk_review_database_{timestamp}.csv",
        mime="text/csv",
        width="stretch",
    )
    if action_cols[1].button("Hapus Database Lokal", width="stretch"):
        clear_review_database()
        st.success("Database review lokal sudah dikosongkan.")
        st.rerun()

    approved_csv = approved_df.to_csv(index=False).encode("utf-8")
    st.download_button(
        "Download Risk Register CSV",
        data=approved_csv,
        file_name=f"paragon_product_risk_register_{timestamp}.csv",
        mime="text/csv",
    )


def render_source_preview(internal_sources: list[TextSource], external_signals: list[dict[str, Any]]) -> None:
    with st.expander("Preview sumber evidence", expanded=False):
        st.markdown("**Dokumen internal**")
        if not internal_sources:
            st.write("Belum ada dokumen internal.")
        for source in internal_sources:
            st.markdown(f"- `{source.name}` ({source.source_type}), {len(source.text):,} karakter")

        st.markdown("**Sinyal eksternal**")
        if not external_signals:
            st.write("Belum ada sinyal eksternal.")
        for signal in external_signals:
            st.markdown(f"- [{signal.get('severity', 3)}] {signal['source']}: {signal['signal']}")


def main() -> None:
    render_header()
    min_relevance, show_method, settings = render_sidebar()
    internal_sources, external_signals = render_inputs()
    web_signals = render_web_context(settings)
    combined_external_signals = external_signals + web_signals

    render_source_preview(internal_sources, combined_external_signals)
    if show_method:
        render_methodology()

    button_label = "Buat Draft Analisis Risiko"
    if st.button(button_label, type="primary", width="stretch"):
        try:
            with st.spinner("Menyusun draft analisis risiko..."):
                if settings.engine == "OpenAI LLM":
                    st.session_state["risk_df"] = analyze_llm_risks(
                        internal_sources,
                        combined_external_signals,
                        min_relevance,
                        settings,
                    )
                else:
                    st.session_state["risk_df"] = analyze_risks(
                        internal_sources,
                        combined_external_signals,
                        min_relevance,
                        settings.draft_risk_count,
                    )
                    st.session_state["risk_df"].attrs["summary"] = "Mesin aturan offline digunakan untuk draft awal."
        except Exception as exc:
            if settings.fallback_to_rules:
                st.warning(f"Mode LLM gagal: {exc}. Menggunakan mesin aturan offline sebagai fallback.")
                st.session_state["risk_df"] = analyze_risks(
                    internal_sources,
                    combined_external_signals,
                    min_relevance,
                    settings.draft_risk_count,
                )
                st.session_state["risk_df"].attrs["summary"] = "Fallback mesin aturan offline digunakan karena mode LLM gagal."
            else:
                st.error(str(exc))
                return
        st.session_state["sources"] = internal_sources
        st.session_state["signals"] = combined_external_signals

    render_results(
        st.session_state.get("risk_df", pd.DataFrame(columns=result_columns())),
        st.session_state.get("sources", internal_sources),
        st.session_state.get("signals", combined_external_signals),
        settings.risk_appetite,
    )


if __name__ == "__main__":
    main()
