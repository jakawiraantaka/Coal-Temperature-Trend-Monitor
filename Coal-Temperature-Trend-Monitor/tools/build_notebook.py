"""Build M-EWI_Colab.ipynb from the code in src/ and tests/sample_workbook.py.

The notebook is self-contained: users only open it and click Run all. It does
not need the GitHub repo, a clone, or uploaded .py files.

Developers: edit src/*.py, then run
    python tools/build_notebook.py
and commit the regenerated notebook. A test checks that both stay in sync.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK = ROOT / "M-EWI_Colab.ipynb"


def _strip(text: str, drop_patterns: list[str]) -> str:
    lines = []
    for line in text.splitlines():
        if any(re.match(p, line) for p in drop_patterns):
            continue
        lines.append(line)
    return "\n".join(lines).strip() + "\n"


MODULES = ["coal_ewi", "coal_physics", "coal_ml", "coal_plots", "coal_report"]


def program_source() -> str:
    drop = [r"^from __future__ import annotations", r"^from coal_\w+ import"]
    blocks = []
    for name in MODULES:
        code = _strip((ROOT / "src" / f"{name}.py").read_text(encoding="utf-8"), drop)
        blocks.append(f"# ======================= src/{name}.py =======================\n{code}")
    sample_text = (ROOT / "tests" / "sample_workbook.py").read_text(encoding="utf-8")
    sample_body = sample_text[sample_text.index("SHIFTS = "):sample_text.index('if __name__ == "__main__":')]
    return (
        '#@title ② Program (tidak perlu dibuka atau diubah) { display-mode: "form" }\n'
        "from __future__ import annotations\n"
        "# Dibuat otomatis dari src/*.py dan tests/sample_workbook.py oleh tools/build_notebook.py.\n"
        "# Ubah kode di file-file itu, bukan di sini.\n\n"
        + "\n".join(blocks) +
        "\n# ======================= workbook simulasi (tests/sample_workbook.py) =======================\n"
        "import random\nfrom openpyxl import Workbook\n\n"
        f"{sample_body.strip()}\n\n"
        'print("Program siap.")\n'
    )


REPO = "jakawiraantaka/Coal-Temperature-Trend-Monitor"

INTRO = f"""# Coal Self-Heating Monitor: Deteksi Dini Swabakar Stockpile Batubara

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/{REPO}/blob/main/M-EWI_Colab.ipynb)

**Domain Process Safety, deteksi anomali proses dan perilaku kebakaran.** Batubara (terutama *low-rank*) yang ditimbun di
stockpile bereaksi dengan oksigen pada suhu rendah dan melepaskan panas. Bila panas yang terbentuk lebih besar daripada
yang terbuang, suhu naik makin cepat (*thermal runaway*) dan dapat berujung pada **swabakar (spontaneous combustion)**.
Bahayanya meliputi kebakaran, gas CO, dan risiko ledakan debu di coal shed atau conveyor.

Notebook ini memodelkan suhu stockpile CFSPP Palu-3 dengan tiga pendekatan yang saling melengkapi:

| # | Pendekatan | Metode | Pertanyaan yang dijawab |
|---|---|---|---|
| 1 | Statistik (baseline) | Batas 3σ + EWMA per area | Apakah suhu keluar dari kebiasaan area itu? |
| 2 | **Machine Learning (unsupervised)** | **Isolation Forest** (novelty detection) | Apakah *pola* suhu, laju, dan konteksnya janggal? |
| 3 | **First-principle** | **Frank-Kamenetskii + neraca energi Semenov + kinetika Arrhenius** | Apakah tumpukan secara fisika rawan swabakar, dan berapa lama lagi suhu mencapai target? |

### Cara menjalankan
Klik **Runtime → Run all**. Secara default notebook memakai **data contoh simulasi** yang dibuat ulang secara
deterministik (seed tetap), sehingga hasilnya **reproducible** tanpa upload file dan tanpa path lokal.
Untuk data asli, ganti `SUMBER_DATA` di formulir ① (upload .xlsx atau Google Sheets).

> Semua tanda dan estimasi di notebook ini bersifat **pendukung keputusan untuk memprioritaskan inspeksi**. Ini bukan ambang bahaya resmi dan tidak menggantikan prosedur operasi."""

SETTINGS = """#@title ① Pengaturan (default sudah siap untuk Run all) { display-mode: "form" }
SUMBER_DATA = "Data contoh (simulasi)"  #@param ["Data contoh (simulasi)", "Upload file .xlsx", "Google Sheets"]
#@markdown Isi hanya jika memilih **Google Sheets**:
LINK_GOOGLE_SHEETS = ""  #@param {type:"string"}

#@markdown ---
#@markdown **Model statistik**
JEDA_PANJANG_JAM = 24  #@param {type:"number"}
PENGUKURAN_BASELINE = 28  #@param {type:"integer"}
BOBOT_EWMA = 0.3  #@param {type:"slider", min:0.1, max:0.9, step:0.05}
LEBAR_BATAS_SIGMA = 3.0  #@param {type:"number"}
HARI_TERBARU = 7  #@param {type:"integer"}
KELENGKAPAN_MINIMUM_PCT = 80  #@param {type:"number"}
HARI_DI_GRAFIK = 30  #@param {type:"integer"}
HENTIKAN_JIKA_KOLOM_BERGESER = True  #@param {type:"boolean"}

#@markdown **Model machine learning (Isolation Forest)**
JUMLAH_POHON = 300  #@param {type:"integer"}
KUANTIL_AMBANG_ML = 0.02  #@param {type:"slider", min:0.005, max:0.1, step:0.005}

#@markdown **Model first-principle**
SUHU_AMBIEN_C = 30.0  #@param {type:"number"}
ENERGI_AKTIVASI_KJ_MOL = 100.0  #@param {type:"number"}
SUHU_TARGET_C = 60.0  #@param {type:"number"}

#@markdown **Keluaran**
UNDUH_HASIL_OTOMATIS = False  #@param {type:"boolean"}"""

RUN = r'''#@title ③ Jalankan (tidak perlu diubah) { display-mode: "form" }
import html as _html
import traceback
import zipfile
from IPython.display import HTML, display
from openpyxl.utils.exceptions import InvalidFileException


def _kotak(judul, isi, warna="#e8590c", latar="#fff4ec"):
    display(HTML(f"<div style='border-left:5px solid {warna};background:{latar};padding:12px 16px;"
                 f"margin:8px 0;font-family:sans-serif;font-size:15px;line-height:1.5;color:#222'>"
                 f"<b>{judul}</b><br>{isi}</div>"))


def _berhenti(judul, isi):
    _kotak("Berhenti: " + judul, isi)


def _ambil_data():
    folder = Path("/content") if Path("/content").exists() else Path(".")
    if SUMBER_DATA == "Upload file .xlsx":
        from google.colab import files
        print("Klik tombol 'Choose Files' di bawah, lalu pilih workbook Coal Management (.xlsx).")
        uploaded = files.upload()
        if not uploaded:
            raise ValueError("BELUM_ADA_FILE")
        name = next(iter(uploaded))
        if Path(name).suffix.lower() not in (".xlsx", ".xlsm"):
            raise ValueError("BUKAN_XLSX:" + name)
        return folder / name if (folder / name).exists() else Path(name)
    if SUMBER_DATA == "Google Sheets":
        if not LINK_GOOGLE_SHEETS.strip():
            raise ValueError("LINK_KOSONG")
        print("Login Google diminta sekali per sesi. Pilih akun yang punya akses ke sheet.")
        return download_google_sheet(LINK_GOOGLE_SHEETS, folder / "coal_management.xlsx")
    path = build_demo_workbook(folder / "contoh_coal_management_SIMULASI.xlsx")  # seed tetap: reproducible
    print("Memakai workbook SIMULASI (bukan data asli).")
    return path


def jalankan():
    print("1/4  Mengambil data …")
    try:
        input_file = _ambil_data()
    except ValueError as err:
        if str(err) == "BELUM_ADA_FILE":
            return _berhenti("belum ada file", "Tidak ada file yang dipilih. Klik ▶ di kiri sel ③ untuk mencoba lagi.")
        if str(err) == "LINK_KOSONG":
            return _berhenti("link Google Sheets kosong",
                             "Tempel link di formulir ①, atau ganti SUMBER_DATA ke <b>Upload file .xlsx</b>. Lalu Run all lagi.")
        if str(err).startswith("BUKAN_XLSX:"):
            return _berhenti("file bukan .xlsx",
                             f"File <b>{_html.escape(str(err).split(':', 1)[1])}</b> bukan workbook Excel. "
                             "Dari Google Sheets: <i>File › Download › Microsoft Excel (.xlsx)</i>, lalu klik ▶ di sel ③ untuk upload lagi.")
        return _berhenti("link tidak dikenali", _html.escape(str(err)))
    except PermissionError as err:
        return _berhenti("tidak ada akses ke Google Sheets",
                         _html.escape(str(err)) + "<br>Cara termudah: di Google Sheets pilih <i>File › Download › Microsoft Excel (.xlsx)</i>, "
                         "lalu ganti SUMBER_DATA ke <b>Upload file .xlsx</b>.")
    except Exception as err:
        return _berhenti("gagal mengambil data",
                         f"{_html.escape(type(err).__name__)}: {_html.escape(str(err))}<br>Coba pilih <b>Upload file .xlsx</b>.")
    print(f"     ✓ {Path(input_file).name}")

    print("2/4  Memeriksa dan menghitung …")
    settings = Settings(
        gap_hours=float(JEDA_PANJANG_JAM), baseline_readings=int(PENGUKURAN_BASELINE), ewma_alpha=float(BOBOT_EWMA),
        sigma=float(LEBAR_BATAS_SIGMA), recent_days=int(HARI_TERBARU),
        min_completeness_pct=float(KELENGKAPAN_MINIMUM_PCT), strict_layout=bool(HENTIKAN_JIKA_KOLOM_BERGESER),
    )
    try:
        outputs = build_monitoring_outputs(input_file, settings)
    except LayoutError as err:
        return _berhenti("tata letak kolom di sheet LOG berubah",
                         _html.escape(str(err)).replace("\n", "<br>") +
                         "<br><br>Jika yakin datanya benar, matikan <b>HENTIKAN_JIKA_KOLOM_BERGESER</b> di formulir ①, lalu Run all lagi.")
    except (zipfile.BadZipFile, InvalidFileException, OSError) as err:
        return _berhenti("file tidak bisa dibuka",
                         f"{_html.escape(str(err))}<br>Pastikan file adalah workbook .xlsx yang utuh. "
                         "Dari Google Sheets: <i>File › Download › Microsoft Excel (.xlsx)</i>.")
    except ValueError as err:
        return _berhenti("isi workbook tidak sesuai", _html.escape(str(err)))
    except Exception as err:
        detail = _html.escape(traceback.format_exc()[-1500:])
        return _berhenti("kesalahan tak terduga",
                         f"{_html.escape(type(err).__name__)}: {_html.escape(str(err))}<br>Kirim pesan ini ke pengembang."
                         f"<details><summary>Detail teknis</summary><pre style='font-size:12px'>{detail}</pre></details>")
    global OUTPUTS, MODELS, EVENTS
    EVENTS = demo_events() if SUMBER_DATA.startswith("Data contoh") else None
    props = CoalProps(ambient_c=float(SUHU_AMBIEN_C), activation_energy_kj_mol=float(ENERGI_AKTIVASI_KJ_MOL),
                      target_c=float(SUHU_TARGET_C))
    ml_settings = MLSettings(n_estimators=int(JUMLAH_POHON), train_quantile=float(KUANTIL_AMBANG_ML))
    models = build_model_outputs(outputs, props, ml_settings, EVENTS)
    OUTPUTS, MODELS = outputs, models
    board = outputs["area_status"]["status_tinjau"].value_counts()
    print(f"     ✓ {len(outputs['log'])} catatan shift · Tinjau {board.get('Tinjau', 0)} · "
          f"Cek data {board.get('Cek data', 0)} · Normal {board.get('Normal', 0)}")

    print("3/4  Menyimpan laporan …")
    folder = Path("/content/output") if Path("/content").exists() else Path("output")
    paths = save_all(outputs, folder, chart_days=int(HARI_DI_GRAFIK), models=models)
    for path in paths.values():
        print(f"     ✓ {path.name}")

    print("4/4  Mengunduh …")
    if UNDUH_HASIL_OTOMATIS:
        try:
            from google.colab import files
            for path in paths.values():
                files.download(str(path))
            print("     ✓ Jika unduhan tidak muncul, klik 'Allow' di address bar, atau ambil di panel Files › output.")
        except Exception:
            print(f"     File tersimpan di folder: {folder}")
    else:
        print(f"     Unduh otomatis dimatikan. File ada di panel Files › {folder.name}.")

    _kotak("Selesai", "Ringkasan laporan ada di bawah ini; analisis model ada di sel ④–⑦.", warna="#1f7a32", latar="#eef8f0")
    display(HTML(paths["report"].read_text(encoding="utf-8")))


jalankan()'''

GUARD = 'if "MODELS" not in globals():\n    print("Sel ③ belum berhasil. Perbaiki pesan di sel ③ lalu Run all lagi.")\nelse:\n'


def _guarded(title: str, body: str) -> str:
    return f'#@title {title}\n' + GUARD + "\n".join("    " + line if line else "" for line in body.strip().splitlines()) + "\n"


EDA_MD = """## ④ Eksplorasi data

Grafik di bawah menampilkan suhu semua area per shift. Dua area yang paling diprioritaskan diberi warna. Pada data
simulasi, garis titik-titik menandai awal kejadian pemanasan yang sengaja disisipkan (*ground truth*), sehingga
setiap detektor bisa dievaluasi secara objektif."""

EDA = _guarded("Grafik suhu per area", """
import matplotlib.pyplot as plt
top = MODELS["integrated"]["area"].head(2).tolist()
plot_eda(OUTPUTS["temperature_trends"], top, EVENTS)
plt.show()
display(OUTPUTS["quality_overall"])
""")

ML_MD = r"""## ⑤ Model Machine Learning: Isolation Forest (unsupervised)

**Mengapa unsupervised?** Kejadian swabakar yang terverifikasi dan berlabel hampir tidak pernah tersedia. Karena itu,
model dilatih hanya dari **periode baseline** tiap area (diasumsikan operasi normal). Setelah itu model menilai seberapa
janggal setiap pengukuran baru (*novelty detection*).

**Fitur** (dinormalisasi dengan rata-rata μ dan simpangan baku σ baseline area itu, sehingga satu model bisa dipakai
untuk semua area):

| Fitur | Rumus | Makna fisik |
|---|---|---|
| `z_suhu` | (T − μ)/σ | Seberapa panas dibanding kebiasaan |
| `z_ewma` | (EWMA − μ)/σ | Kenaikan bertahap |
| `z_beda_shift_sama` | (T − T shift sama sebelumnya)/σ | Perubahan harian tanpa efek pagi/siang |
| `z_kemiringan` | kemiringan regresi 6 pengukuran / σ | Laju pemanasan lokal |
| `hujan`, `status_basah` | 0/1 | Konteks: air memengaruhi suhu dan oksidasi |

**Ambang** diambil dari kuantil skor pada data latih, misalnya 2% teratas. Hanya anomali di **sisi panas**
(suhu atau kemiringan positif) yang dihitung untuk keselamatan, karena penurunan suhu setelah hujan juga janggal tetapi tidak berbahaya."""

ML = _guarded("Skor anomali ML dan evaluasi", """
import matplotlib.pyplot as plt
top = MODELS["integrated"]["area"].head(2).tolist()
plot_ml_scores(MODELS["ml_table"], MODELS["ml_threshold"], top)
plt.show()
print(f"Ambang skor: {MODELS['ml_threshold']:.3f}  ·  pengukuran latih (baseline): {int(MODELS['ml_table']['in_baseline'].sum())}")
if MODELS["evaluation"] is not None:
    print("Evaluasi terhadap kejadian simulasi (setelah periode baseline):")
    display(MODELS["evaluation"])
else:
    print("Evaluasi hanya tersedia untuk data contoh (label kejadian diketahui).")
""")

PHYS_MD = r"""## ⑥ Model First-Principle: self-heating stockpile batubara

**1. Laju panas oksidasi (Arrhenius)**
$$q(T) = q_{cal}\,\exp\!\left[-\frac{E}{R}\left(\frac{1}{T}-\frac{1}{T_{cal}}\right)\right]\quad [\mathrm{W/m^3}]$$

**2. Kriteria swabakar Frank-Kamenetskii** untuk slab dengan tebal-setengah $r$ (alas tanah dianggap adiabatik, jadi $r = H$):
$$\delta = \frac{E\,r^2\,q(T_a)}{\lambda\,R\,T_a^2},\qquad \delta > \delta_c = 0{,}878 \Rightarrow \text{superkritis (runaway)}$$

**3. Neraca energi Semenov** (model lumped untuk zona terpanas):
$$\rho c_p \frac{dT}{dt} = q(T) - \frac{\beta\lambda}{H^2}(T - T_a),\qquad \beta = \pi^2/4$$

**4. Ekstrapolasi Arrhenius dari laju terukur**, sama dengan konsep *time to maximum rate* (TMR) pada runaway reaction:
$$\frac{dT}{dt}(T) = r_{obs}\exp\!\left[\frac{E}{R}\left(\frac{1}{T_{obs}}-\frac{1}{T}\right)\right]\;\Rightarrow\; t_{target}=\int_{T_{obs}}^{T_{target}}\frac{dT}{dT/dt}$$

**Kalibrasi.** $q_{cal}$ diatur agar kubus batubara 1 m³ tepat kritis ($\delta_c$ kubus = 2,52) pada suhu kritis swabakar
hasil uji wire-mesh basket Wang dkk. (2019): $T_{CSIT} = 81{,}5 - 12{,}73\log_{10}V$. Nilai ρ = 1300 kg/m³, $c_p$ = 2720 J/kg·K,
dan λ = 0,21 W/m·K diambil dari paper yang sama. Energi aktivasi E adalah asumsi yang bisa diubah di formulir ①.

**Cara membaca hasilnya.** Grafik FK menunjukkan tinggi tumpukan maksimum yang masih aman secara fisika. Simulasi Semenov
memperlihatkan bahwa dengan konduksi saja, tumpukan superkritis butuh waktu bulanan sampai tahunan untuk mencapai target.
Kalau data menunjukkan kenaikan dalam hitungan hari, berarti ada mekanisme tambahan (aliran udara/angin ke dalam
tumpukan, retakan, batubara segar). Karena itu, estimasi waktu operasional diambil dari **laju terukur yang
diekstrapolasi dengan kinetika Arrhenius** (langkah 4). Laju hanya dipakai bila signifikan secara statistik (t ≥ 2).

**Batasan:** model hanya memperhitungkan konduksi dan menganggap tumpukan homogen. Penguapan air, aliran udara oleh angin,
dan berkurangnya oksigen tidak dimodelkan. Hasilnya berupa estimasi orde besaran."""

PHYS = _guarded("Grafik model fisika", """
import matplotlib.pyplot as plt
p = MODELS["props"]
plot_fk_critical(p, MODELS["physics"]); plt.show()
print(f"Tinggi tumpukan maksimum yang masih subkritis pada {p.ambient_c:g} °C: {critical_height_m(p.ambient_c, p):.1f} m")
plot_semenov(p); plt.show()
top = MODELS["physics"]["area"].iloc[0]
plot_arrhenius_projection(OUTPUTS["temperature_trends"], MODELS["physics"], top, p); plt.show()
display(MODELS["physics"])
display(MODELS["props_table"])
""")

INTEG_MD = """## ⑦ Prioritas terpadu

Ketiga pendekatan digabung menjadi satu urutan inspeksi:
- **1 Tindakan segera**: kategori fisika *Kritis*, atau minimal tiga poin dari (statistik *Tinjau* = 1, anomali ML = 1, fisika *Waspada* = 1 / *Kritis* = 2).
- **2 Tinjau**: minimal satu poin.
- **3 Cek data** / **4 Normal**."""

INTEG = _guarded("Tabel prioritas terpadu", """
display(MODELS["integrated"])
""")

CONCLUSION_MD = """## ⑧ Kesimpulan, batasan, dan referensi

**Kesimpulan (pada data contoh):** ketiga pendekatan sama-sama menempatkan **CY 07** dan **CY 08** di prioritas teratas,
sesuai kejadian yang disisipkan. Isolation Forest menghasilkan alarm palsu jauh lebih sedikit daripada batas 3σ + EWMA.
Batas statistik bereaksi sedikit lebih cepat, sehingga gabungan keduanya saling melengkapi. Model fisika menambahkan
estimasi *berapa lama lagi* suhu mencapai target. Model ini juga menunjukkan bahwa pada ambien tropis, tumpukan
setinggi 7–9 m sudah berada di atas tinggi kritis Frank-Kamenetskii, sehingga pemadatan, rotasi stok (FIFO), dan
pemantauan rutin tetap dibutuhkan.

**Batasan:** data contoh adalah simulasi. Ambang hari, suhu target, dan energi aktivasi adalah asumsi ilustratif yang
perlu divalidasi dengan uji laboratorium (misalnya uji wire-mesh basket atau R70) dan catatan kejadian hotspot nyata.

**Referensi utama** (lengkapnya di README):
1. Frank-Kamenetskii, D. A. (1969). *Diffusion and Heat Transfer in Chemical Kinetics* (2nd ed.). Plenum Press.
2. Semenov, N. N. (1928). Zur Theorie des Verbrennungsprozesses. *Zeitschrift für Physik*, 48, 571–582.
3. Wang, Y., Zhang, X., Zhang, H., & Sasaki, K. (2019). Effects of temperature gradient and particle size on self-ignition temperature of low-rank coal excavated from Inner Mongolia, China. *Royal Society Open Science*, 6, 190374. https://doi.org/10.1098/rsos.190374
4. Liu, F. T., Ting, K. M., & Zhou, Z.-H. (2008). Isolation Forest. *Proc. IEEE ICDM*, 413–422.
5. Montgomery, D. C. (2019). *Introduction to Statistical Quality Control* (8th ed.). Wiley.
6. Stoessel, F. (2008). *Thermal Safety of Chemical Processes: Risk Assessment and Process Design*. Wiley-VCH.
7. NFPA 850 (2020). *Recommended Practice for Fire Protection for Electric Generating Plants*; NFPA 120 (2020). *Standard for Fire Prevention and Control in Coal Mines*."""

GITHUB_NOTE = """## Catatan untuk pengelola

- Notebook ini **berdiri sendiri**: semua kode ada di sel ②. Tidak perlu clone repo atau upload kode.
- Kode aslinya ada di `src/`. Setelah kode diubah, jalankan `python tools/build_notebook.py` untuk membuat ulang notebook ini.
- Sebelum menyimpan ke GitHub (**File → Save a copy in GitHub**), klik **Edit → Clear all outputs** dan kosongkan `LINK_GOOGLE_SHEETS`."""


def build_notebook() -> dict:
    cells = [("markdown", INTRO, None), ("code", SETTINGS, "form"), ("code", program_source(), "form"),
             ("code", RUN, "form"),
             ("markdown", EDA_MD, None), ("code", EDA, "form"),
             ("markdown", ML_MD, None), ("code", ML, "form"),
             ("markdown", PHYS_MD, None), ("code", PHYS, "form"),
             ("markdown", INTEG_MD, None), ("code", INTEG, "form"),
             ("markdown", CONCLUSION_MD, None), ("markdown", GITHUB_NOTE, None)]
    nb = {"nbformat": 4, "nbformat_minor": 5, "cells": [],
          "metadata": {"colab": {"provenance": []}, "kernelspec": {"name": "python3", "display_name": "Python 3"},
                       "language_info": {"name": "python"}}}
    for i, (kind, src, view) in enumerate(cells):
        cell = {"cell_type": kind, "id": f"cell-{i}", "metadata": {}, "source": src.splitlines(True)}
        if kind == "code":
            cell.update(execution_count=None, outputs=[])
            if view == "form":
                cell["metadata"]["cellView"] = "form"
        nb["cells"].append(cell)
    return nb


def render() -> str:
    return json.dumps(build_notebook(), indent=1, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    NOTEBOOK.write_text(render(), encoding="utf-8")
    print("Notebook dibuat:", NOTEBOOK)
    sys.exit(0)
