# Coal Self-Heating Monitor: Deteksi Dini Swabakar Stockpile Batubara

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/jakawiraantaka/Coal-Temperature-Trend-Monitor/blob/main/M-EWI_Colab.ipynb)
![tests](https://github.com/jakawiraantaka/Coal-Temperature-Trend-Monitor/actions/workflows/tests.yml/badge.svg)

Model komputasi Python untuk **memantau tren suhu stockpile batubara dan mendeteksi dini self-heating (swabakar)** di
coal yard CFSPP Palu-3. Model ini menggabungkan **machine learning (unsupervised)** dan **model first-principle**
(perpindahan panas dan kinetika reaksi). Notebook dapat dijalankan langsung dan *reproducible* di Google Colab
dengan **Runtime → Run all**.

> Dibuat sebagai tugas pengganti UAS. Domain: **Process Safety**, yaitu deteksi anomali proses dan perilaku kebakaran (spontaneous combustion).

---

## Daftar isi
1. [Latar belakang](#1-latar-belakang)
2. [Tujuan](#2-tujuan)
3. [Metodologi](#3-metodologi)
4. [Cara menjalankan di Google Colab](#4-cara-menjalankan-di-google-colab)
5. [Data](#5-data)
6. [Hasil (data contoh)](#6-hasil-data-contoh)
7. [Struktur repositori](#7-struktur-repositori)
8. [Pengujian dan reproducibility](#8-pengujian-dan-reproducibility)
9. [Batasan dan pengembangan](#9-batasan-dan-pengembangan)
10. [Referensi](#10-referensi)

---

## 1. Latar belakang

Batubara, terutama *low-rank* (lignit dan sub-bituminus), bereaksi dengan oksigen udara pada suhu rendah. Reaksi ini
eksotermis. Di dalam tumpukan besar, panas sulit keluar karena konduktivitas termal batubara rendah. Bila laju
pembentukan panas lebih besar daripada laju pelepasan panas, suhu naik makin cepat (*thermal runaway*), dengan
mekanisme yang sama seperti *runaway reaction* di reaktor kimia. Akibatnya bisa berupa **kebakaran stockpile**,
pelepasan **gas CO**, dan risiko **ledakan debu batubara** di coal shed, transfer tower, atau crusher.

Di lapangan, suhu tumpukan dicatat per shift di sheet `LOG`. Tantangannya: membedakan kenaikan suhu yang berbahaya
dari variasi normal (pagi/siang, hujan, aktivitas alat berat), dan memperkirakan seberapa mendesak tindakan yang dibutuhkan.

## 2. Tujuan

1. Membaca dan memeriksa mutu data log suhu secara otomatis (angka salah ketik, kolom bergeser, duplikat, jeda data).
2. Mendeteksi anomali suhu per area dengan **Isolation Forest (unsupervised ML)**, dibandingkan dengan pendekatan statistik 3σ + EWMA.
3. Menilai kerawanan swabakar secara fisika dengan **teori Frank-Kamenetskii**, **neraca energi Semenov**, dan **kinetika Arrhenius**, termasuk estimasi waktu sampai suhu mencapai target.
4. Menggabungkan ketiganya menjadi **prioritas inspeksi terpadu** per area.

## 3. Metodologi

```
LOG (.xlsx) ─► pemeriksaan data ─► tren per area ─┬─► Statistik: batas 3σ + EWMA ────────────┐
                                                   ├─► ML: Isolation Forest (fitur ternormalisasi) ├─► Prioritas terpadu
                                                   └─► Fisika: FK + Semenov + Arrhenius ──────────┘
```

### 3.1 Baseline statistik (pembanding)
Untuk tiap area, 28 pengukuran pertama dipakai sebagai baseline (rata-rata μ dan simpangan baku σ).
Batas atas = μ + 3σ. EWMA (α = 0,3) dipakai untuk menangkap kenaikan bertahap (Montgomery, 2019).

### 3.2 Machine Learning: Isolation Forest (`src/coal_ml.py`)
- **Jenis:** unsupervised, *novelty detection*. Model dilatih hanya pada periode baseline yang dianggap normal, karena data kejadian swabakar berlabel hampir tidak pernah tersedia.
- **Fitur** (dinormalisasi dengan μ dan σ baseline area, sehingga satu model dipakai untuk semua area): `z_suhu`, `z_ewma`, `z_beda_shift_sama`, `z_kemiringan` (laju lokal), `hujan`, `status_basah`.
- **Ambang:** kuantil 98% skor anomali pada data latih. Hanya anomali **sisi panas** (suhu atau kemiringan positif) yang dihitung, karena penurunan suhu setelah hujan memang janggal tetapi tidak berbahaya.
- `random_state = 42`, sehingga hasilnya identik di setiap Run all.

### 3.3 First-principle: self-heating stockpile (`src/coal_physics.py`)

| Persamaan | Bentuk | Fungsi |
|---|---|---|
| Laju panas oksidasi (Arrhenius) | q(T) = q_cal · exp[−E/R · (1/T − 1/T_cal)] | Sumber panas volumetrik (W/m³) |
| Kriteria Frank-Kamenetskii (slab, r = H) | δ = E r² q(Tₐ) / (λ R Tₐ²); runaway bila δ > δc = 0,878 | Tinggi tumpukan / suhu ambien kritis |
| Neraca energi Semenov | ρ cₚ dT/dt = q(T) − (π²/4) λ/H² · (T − Tₐ) | Simulasi transien zona terpanas |
| Ekstrapolasi Arrhenius dari laju terukur (analog TMR) | t = ∫ dT / [r_obs · exp(E/R · (1/T_obs − 1/T))] | Estimasi hari sampai suhu target |

**Kalibrasi:** q_cal diatur sehingga kubus batubara 1 m³ tepat kritis (δc kubus = 2,52) pada suhu kritis swabakar
hasil uji *wire-mesh basket* Wang dkk. (2019): T_CSIT = 81,5 − 12,73·log₁₀V. Sifat termal ρ = 1300 kg/m³,
cₚ = 2720 J/kg·K, dan λ = 0,21 W/m·K diambil dari paper yang sama. Energi aktivasi (default 100 kJ/mol), suhu ambien
(30 °C), dan suhu target (60 °C) dapat diubah di formulir notebook.

**Kategori fisika:** *Kritis* (< 7 hari ke target atau sudah melewati target), *Waspada* (< 30 hari), *Pantau*
(naik signifikan tetapi masih jauh), dan *Stabil*. Laju hanya dipakai bila signifikan secara statistik (t ≥ 2) dan ≥ 0,2 °C/hari.

### 3.4 Prioritas terpadu
Poin per area: statistik *Tinjau* = 1, anomali ML = 1, fisika *Waspada* = 1 / *Kritis* = 2.
**1 Tindakan segera** (fisika *Kritis* atau ≥ 3 poin) · **2 Tinjau** (≥ 1 poin) · **3 Cek data** · **4 Normal**.

## 4. Cara menjalankan di Google Colab

1. Klik badge **Open in Colab** di atas.
2. Klik **Runtime → Run all**. Tidak ada input yang diminta. Notebook memakai **data contoh simulasi** yang dibuat ulang secara deterministik.
3. Hasil tampil berurutan: ③ laporan ringkas, ④ eksplorasi data, ⑤ model ML, ⑥ model fisika, ⑦ prioritas terpadu, ⑧ kesimpulan.

Notebook **berdiri sendiri**: semua kode dari `src/` sudah tertanam di sel ②, jadi tidak perlu clone repo, upload kode,
atau path lokal. Semua paket (pandas, numpy, openpyxl, scikit-learn, matplotlib) sudah tersedia di Colab.

**Memakai data asli:** di formulir ① ganti `SUMBER_DATA` menjadi *Upload file .xlsx* (lalu pilih workbook) atau
*Google Sheets* (lalu tempel link), kemudian Run all lagi.

**Menjalankan di komputer sendiri:**
```bash
pip install -r requirements.txt pytest
pytest -q                                    # 39 tes
python tools/build_notebook.py               # membuat ulang notebook dari src/
```

## 5. Data

| File | Keterangan |
|---|---|
| `data/contoh_coal_management_SIMULASI.xlsx` | Data contoh **simulasi** dengan tata letak sheet `LOG` yang sama dengan workbook asli: 11 area, 45 hari, 2 shift/hari. Isinya sama dengan data yang dibuat notebook (seed = 7). |

Data contoh sengaja berisi **kejadian pemanasan yang diketahui** (*ground truth*) supaya detektor bisa dievaluasi:
**CY 07** mulai memanas pada 8 Nov 2025 (+0,9 °C/hari) dan **CY 08** pada 10 Nov 2025 (+0,35 °C/hari). Data contoh
juga sengaja berisi masalah data: hujan, jeda 3 hari, salah ketik (341 untuk 34,1), koma desimal, teks bukan angka,
catatan ganda, dan data kosong di CY 03.

Struktur kolom sheet `LOG`: tanggal (B), shift (C), cuaca (D–F); untuk tiap area: status K/L/B (kering/lembab/basah),
suhu (°C), dan untuk stockpile CY juga tinggi tumpukan (m). Pemetaan lengkap ada di `AREA_COLUMNS` (`src/coal_ewi.py`).
Data operasional asli **tidak** diunggah ke repositori ini.

## 6. Hasil (data contoh)

Evaluasi pada pengukuran setelah periode baseline:

| Detektor | Presisi | Recall | F1 | Alarm palsu | Kejadian terdeteksi | Rata-rata waktu deteksi |
|---|---|---|---|---|---|---|
| Statistik (3σ + EWMA) | 0,52 | 0,58 | 0,55 | 13 | 2/2 | 51 jam |
| **ML (Isolation Forest)** | **0,80** | 0,50 | **0,62** | **3** | 2/2 | 63 jam |
| Gabungan | 0,50 | 0,58 | 0,54 | 14 | 2/2 | 51 jam |

Prioritas terpadu menempatkan **CY 07** (fisika *Kritis*, ±6 hari ke 60 °C) dan **CY 08** (*Waspada*, ±14 hari) sebagai
**Tindakan segera**, sesuai kejadian yang disisipkan. Model Frank-Kamenetskii menunjukkan bahwa pada ambien 30 °C,
tumpukan di atas ±4,5 m sudah superkritis. Semua tumpukan CY (7–9 m) berada di atas batas ini, sehingga pemadatan,
rotasi stok (FIFO), dan pemantauan suhu rutin tetap dibutuhkan.

**Interpretasi:** ML menurunkan alarm palsu sekitar 4× dibanding batas statistik, dengan waktu deteksi sedikit lebih
lambat. Model fisika menjawab pertanyaan yang tidak bisa dijawab kedua metode lain: *seberapa mendesak* kondisinya.

## 7. Struktur repositori

```
M-EWI_Colab.ipynb            Notebook Colab mandiri (dibuat otomatis dari src/, jangan diedit manual)
src/coal_ewi.py              Impor sheet LOG, pemeriksaan mutu data, tren, baseline 3σ/EWMA, papan status
src/coal_ml.py               Model ML: fitur, Isolation Forest, evaluasi detektor, prioritas terpadu
src/coal_physics.py          Model first-principle: Arrhenius, Frank-Kamenetskii, Semenov, ekstrapolasi
src/coal_plots.py            Grafik matplotlib untuk notebook
src/coal_report.py           Laporan HTML (bisa dibuka di HP) dan file Excel hasil
data/                        Data contoh simulasi (.xlsx)
tests/test_coal_ewi.py       Tes pemeriksaan data dan tren (pytest)
tests/test_models.py         Tes model ML dan fisika (kalibrasi, monotonisitas, reproducibility, evaluasi)
tests/sample_workbook.py     Pembuat workbook simulasi dan label kejadian
tools/build_notebook.py      Membuat notebook dari src/
.github/workflows/tests.yml  Menjalankan tes otomatis setiap push
```

## 8. Pengujian dan reproducibility

- **39 tes otomatis** (`pytest -q`), di antaranya: kalibrasi FK mereproduksi T_CSIT, suhu kritis turun bila tumpukan
  makin tinggi, konsistensi tinggi kritis ↔ suhu kritis, Semenov subkritis/superkritis, hasil ML identik bila dijalankan
  ulang, kedua kejadian simulasi terdeteksi, dan notebook selalu sinkron dengan `src/`.
- Seed tetap: data simulasi `seed = 7`, Isolation Forest `random_state = 42`.
- Notebook sudah diuji dijalankan dari sel pertama sampai terakhir tanpa error, tanpa input pengguna, dan tanpa path lokal.

## 9. Batasan dan pengembangan

- Data contoh adalah **simulasi**. Angka evaluasi menunjukkan cara kerja metode, bukan kinerja di lapangan.
- Model fisika: konduksi saja dan tumpukan homogen. Penguapan atau kondensasi air, aliran udara akibat angin, dan berkurangnya oksigen tidak dimodelkan, sehingga hasilnya berupa estimasi orde besaran.
- Energi aktivasi, suhu target, dan batas hari adalah asumsi ilustratif. Semuanya **bukan ambang bahaya resmi** dan tidak menggantikan prosedur operasi.
- Pengembangan berikutnya: uji laboratorium batubara yang dipakai (wire-mesh basket / R70) untuk E dan q, catatan hotspot nyata untuk validasi, sensor gas CO, dan model 2D/3D (misalnya dengan aliran udara melalui media berpori).

## 10. Referensi

**Literatur dan teori**
1. Frank-Kamenetskii, D. A. (1969). *Diffusion and Heat Transfer in Chemical Kinetics* (2nd ed.). Plenum Press.
2. Semenov, N. N. (1928). Zur Theorie des Verbrennungsprozesses. *Zeitschrift für Physik*, 48, 571–582.
3. Wang, Y., Zhang, X., Zhang, H., & Sasaki, K. (2019). Effects of temperature gradient and particle size on self-ignition temperature of low-rank coal excavated from Inner Mongolia, China. *Royal Society Open Science*, 6(9), 190374. https://doi.org/10.1098/rsos.190374
4. Nalbandian, H. (2010). *Propensity of coal to self-heat* (CCC/172). IEA Clean Coal Centre. https://usea.org/sites/default/files/102010_Propensity%20of%20coal%20to%20self-heat_ccc172.pdf
5. McIntosh, A. C., & Tolputt, T. A. (1990). Critical heat losses to avoid self-heating in coal piles. *Combustion Science and Technology*, 69(4–6), 133–145.
6. Stoessel, F. (2008). *Thermal Safety of Chemical Processes: Risk Assessment and Process Design*. Wiley-VCH. (konsep TMR dan runaway)
7. Liu, F. T., Ting, K. M., & Zhou, Z.-H. (2008). Isolation Forest. *Proceedings of the 8th IEEE International Conference on Data Mining*, 413–422.
8. Montgomery, D. C. (2019). *Introduction to Statistical Quality Control* (8th ed.). Wiley. (diagram kontrol 3σ dan EWMA)

**Standar keselamatan**

9. NFPA 850 (2020). *Recommended Practice for Fire Protection for Electric Generating Plants and High Voltage Direct Current Converter Stations*. National Fire Protection Association.
10. NFPA 120 (2020). *Standard for Fire Prevention and Control in Coal Mines*. National Fire Protection Association.
11. CCPS (2008). *Guidelines for Hazard Evaluation Procedures* (3rd ed.). AIChE / Wiley.

**Dokumentasi pustaka**

12. scikit-learn: [IsolationForest](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.IsolationForest.html) · pandas: https://pandas.pydata.org/docs/ · openpyxl: https://openpyxl.readthedocs.io/ · matplotlib: https://matplotlib.org/

**Repositori rujukan (inspirasi struktur)**

13. riezqa/3DGasDispersionModel · TUDoAD/preHAZOP · Fardinmilani/Hazop-Predict · nesono/fire (GitHub).
