# Paragon Product Risk Intelligence Prototype

Prototype ini menerjemahkan kebutuhan AI-Augmented ERM pada slide menjadi satu fungsi demo: analisis risiko produk berdasarkan dokumen internal perusahaan dan sinyal eksternal seperti berita perang, kenaikan minyak, aturan BPOM, isu halal, dan percakapan pasar.

## Apa yang Dibuat

1. **Document intake**
   - Upload `txt`, `md`, `csv`, `pdf`, atau `docx`.
   - Paste ringkasan dokumen internal seperti complaint report, QA deviation, RCSA, audit finding, supplier update, atau incident log.

2. **External signal intake**
   - Sinyal contoh: geopolitik/perang, harga minyak, regulasi BPOM, halal supplier, dan reputasi pasar.
   - User bisa menambah berita atau regulasi manual per baris, dengan severity `[1]` sampai `[5]`.

3. **Konteks internet**
   - Tombol `Update Konteks Internet` untuk mencari konteks terbaru terkait Paragon product, industri kosmetik, BPOM, halal, komoditas, dan logistik.
   - Ringkasan internet bisa dimasukkan sebagai evidence eksternal sebelum draft analisis dibuat.
   - Sumber web ditampilkan jika tersedia dari respons API.

4. **Product risk intelligence engine**
   - Mode rules engine offline untuk keyword matching, evidence extraction, dan scoring.
   - Mode OpenAI LLM untuk menghasilkan risk register terstruktur berbasis dokumen dan sinyal.
   - Risk taxonomy awal:
     - Regulatory and BPOM Compliance
     - Raw Material and Cost Volatility
     - Supply Chain Disruption
     - Quality and Product Safety
     - Halal and Ethical Compliance
     - Brand Reputation and Market Trust

5. **ERM output**
   - Draft risk analysis yang bisa dilihat dan diedit dulu.
   - Tombol `Simpan ke Risk Register` setelah risk owner setuju dengan draft.
   - Likelihood x impact score 5x5.
   - Evidence internal dan eksternal.
   - Owner risiko, KRI, recommended controls, dan response.
   - Download CSV untuk dibahas dengan risk owner.

## Cara Menjalankan Lokal

```bash
python3 -m pip install -r requirements.txt
streamlit run app.py
```

## Mengambil Data Putusan SETPP

Utilitas `setpp_putusan_downloader.py` mengambil daftar putusan dari endpoint SETPP,
menyimpan JSON, lalu mengunduh PDF putusan.

Uji coba ringan 1 halaman dan 5 PDF:

```bash
python3 setpp_putusan_downloader.py --max-pages 1 --download-limit 5
```

Jika situs meminta sesi browser, gunakan Chrome untuk mengambil cookie:

```bash
python3 setpp_putusan_downloader.py --browser-cookie --max-pages 1 --download-limit 5
```

Untuk hanya mengambil JSON tanpa PDF:

```bash
python3 setpp_putusan_downloader.py --download-limit 0
```

Untuk mengunduh semua PDF setelah JSON berhasil:

```bash
python3 setpp_putusan_downloader.py --download-limit -1
```

Jika sudah punya data JSON berisi `id` dan `flris`, gunakan downloader tanpa Selenium:

```bash
/opt/homebrew/bin/python3 download_setpp_from_json.py --out-dir pdfs
```

Untuk memakai file JSON sendiri:

```bash
/opt/homebrew/bin/python3 download_setpp_from_json.py --json putusan_data.json --out-dir pdfs
```

Untuk download ke external hard drive `TaxDispute` dengan retry/resume:

```bash
/Users/sintzu/Python/.venv/bin/python download_setpp_to_external.py --json putusan_data.json --download-dir /Volumes/TaxDispute/pdf_setpp2
```

## Menggunakan OpenAI API Key

Ada dua opsi lokal:

1. **Session only**
   - Isi API key di sidebar aplikasi.
   - Key hanya tersimpan di session Streamlit selama aplikasi berjalan.

2. **Encrypted local storage**
   - Isi API key dan passphrase minimal 8 karakter.
   - Klik `Save encrypted`.
   - Key disimpan di `.erm_local/openai_api_key.enc.json`.
   - Untuk membuka ulang, masukkan passphrase lalu klik `Load`.

Alternatif untuk server lokal:

```bash
export OPENAI_API_KEY="sk-..."
export OPENAI_MODEL="gpt-5.4-mini"
streamlit run app.py
```

File `.erm_local/` sudah masuk `.gitignore` agar API key terenkripsi tidak ikut version control.
Passphrase tidak disimpan, jadi jika passphrase hilang, API key terenkripsi tidak bisa dibuka.

## Alur Review

1. Isi dokumen internal dan sinyal eksternal.
2. Opsional: klik `Update Konteks Internet` untuk menambahkan konteks eksternal terbaru.
3. Klik `Buat Draft Analisis Risiko`.
4. Review dan edit draft langsung di tabel.
5. Pilih keputusan per risiko: `Setuju`, `Review Ulang`, atau `Tolak`.
6. Klik `Simpan Keputusan Review` untuk menyimpan ke database SQLite lokal.
7. Risiko dengan keputusan `Setuju` muncul di Risk Register; keputusan lain tersimpan di riwayat review.
8. Download draft, database review, atau risk register dalam format CSV.

## Database Lokal

Keputusan review disimpan ke file SQLite lokal:

```text
.erm_local/risk_register.sqlite3
```

Folder `.erm_local/` sudah masuk `.gitignore`. Database ini tetap berada di mesin lokal dan tidak dikirim ke layanan eksternal.

## Tampilan RSM

UI memakai gaya consulting yang merujuk identitas publik RSM: warna abu-abu, hijau, dan biru pada logo RSM, dengan header ringkas dan tabel kerja yang lebih formal. Untuk dokumen produksi, logo resmi tetap sebaiknya diganti dengan aset brand yang disetujui RSM.

## Deploy Murah

Pilihan tercepat:

- **Streamlit Community Cloud**: paling cocok untuk demo upload dokumen dan dashboard cepat.
- **Hugging Face Spaces**: cocok jika nanti ingin menambahkan model NLP open-source.
- **Vercel**: cocok jika dibuat ulang sebagai Next.js frontend dengan API route untuk AI backend.
- **VPS kecil**: cocok untuk demo internal yang butuh kontrol akses lebih baik.

## Arsitektur Prototype

```mermaid
flowchart LR
    A[Internal Documents] --> C[Risk Intelligence Engine]
    B[External Signals] --> C
    I[Internet Context] --> C
    H[OpenAI API Key or Rules Mode] --> C
    C --> D[Risk Register Draft]
    C --> E[Likelihood Impact Matrix]
    C --> F[KRI and Controls]
    D --> G[Human Review by Risk Owner]
```

## Versi Produksi yang Perlu Ditambahkan

- Konektor dokumen ke SharePoint, Google Drive, ERP, HRIS, complaint system, dan QA system.
- External signal pipeline untuk berita, BPOM, BPJPH, komoditas, kurs, social listening, dan supplier alert.
- LLM/RAG untuk membaca dokumen panjang dan mengekstrak risk events dengan sitasi.
- Model klasifikasi untuk memetakan event ke taxonomy risiko Paragon.
- Workflow human validation sebelum masuk risk register formal.
- Role based access, audit log, encryption, data retention policy, dan SSO.
- Dashboard KRI real-time dan auto-escalation.

## Batasan Demo

Prototype ini belum melakukan live scraping berita atau regulasi. Sinyal eksternal masih dipilih dari contoh atau diinput manual. LLM mode membantu membaca konteks dan menyusun risk register yang lebih natural, tetapi output tetap perlu validasi risk owner sebelum menjadi risk register formal.
