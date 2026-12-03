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


def program_source() -> str:
    core = _strip((ROOT / "src" / "coal_ewi.py").read_text(encoding="utf-8"),
                  [r"^from __future__ import annotations"])
    report = _strip((ROOT / "src" / "coal_report.py").read_text(encoding="utf-8"),
                    [r"^from __future__ import annotations", r"^from coal_ewi import"])
    sample_text = (ROOT / "tests" / "sample_workbook.py").read_text(encoding="utf-8")
    sample_body = sample_text[sample_text.index("SHIFTS = "):sample_text.index('if __name__ == "__main__":')]
    return (
        '#@title ② Program (tidak perlu dibuka atau diubah) { display-mode: "form" }\n'
        "from __future__ import annotations\n"
        "# Dibuat otomatis dari src/coal_ewi.py, src/coal_report.py dan tests/sample_workbook.py\n"
        "# oleh tools/build_notebook.py. Ubah kode di file-file itu, bukan di sini.\n\n"
        "# ======================= src/coal_ewi.py =======================\n"
        f"{core}\n"
        "# ======================= src/coal_report.py =======================\n"
        f"{report}\n"
        "# ======================= workbook simulasi =======================\n"
        "import random\nfrom openpyxl import Workbook\n\n"
        f"{sample_body.strip()}\n\n"
        'print("Program siap.")\n'
    )


INTRO = """# Coal Trend Monitor

Memantau tren suhu batubara per area dari sheet `LOG` workbook Coal Management CFSPP Palu-3.

### Cara pakai
1. Isi formulir **① Pengaturan** di bawah. Cukup pilih sumber data.
2. Klik menu **Runtime → Run all** (atau tekan Ctrl+F9).
3. Jika memilih *Upload file .xlsx*, klik tombol **Choose Files** yang muncul di bagian paling bawah, lalu pilih workbook.

Laporan tampil di bawah sel ③. Laporan HTML (bisa dibuka di HP) dan file Excel juga terunduh otomatis.

> Tanda **Tinjau** bersifat statistik, yaitu dibandingkan dengan riwayat area itu sendiri. Ini **bukan** ambang bahaya resmi, bukan skor M-EWI, dan tidak menggantikan prosedur operasi."""

SETTINGS = """#@title ① Pengaturan: isi, lalu klik Runtime → Run all { display-mode: "form" }
SUMBER_DATA = "Upload file .xlsx"  #@param ["Upload file .xlsx", "Google Sheets", "Workbook contoh (simulasi)"]
#@markdown Isi hanya jika memilih **Google Sheets**:
LINK_GOOGLE_SHEETS = ""  #@param {type:"string"}

#@markdown ---
#@markdown **Pengaturan analisis** (biarkan default jika ragu)
JEDA_PANJANG_JAM = 24  #@param {type:"number"}
PENGUKURAN_BASELINE = 28  #@param {type:"integer"}
BOBOT_EWMA = 0.3  #@param {type:"slider", min:0.1, max:0.9, step:0.05}
LEBAR_BATAS_SIGMA = 3.0  #@param {type:"number"}
HARI_TERBARU = 7  #@param {type:"integer"}
KELENGKAPAN_MINIMUM_PCT = 80  #@param {type:"number"}
HARI_DI_GRAFIK = 30  #@param {type:"integer"}
HENTIKAN_JIKA_KOLOM_BERGESER = True  #@param {type:"boolean"}
UNDUH_HASIL_OTOMATIS = True  #@param {type:"boolean"}"""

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
    path = build_demo_workbook(folder / "contoh_coal_management_SIMULASI.xlsx")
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
    board = outputs["area_status"]["status_tinjau"].value_counts()
    print(f"     ✓ {len(outputs['log'])} catatan shift · Tinjau {board.get('Tinjau', 0)} · "
          f"Cek data {board.get('Cek data', 0)} · Normal {board.get('Normal', 0)}")

    print("3/4  Menyimpan laporan …")
    folder = Path("/content/output") if Path("/content").exists() else Path("output")
    paths = save_all(outputs, folder, chart_days=int(HARI_DI_GRAFIK))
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

    _kotak("Selesai", "Laporan lengkap ada di bawah ini.", warna="#1f7a32", latar="#eef8f0")
    display(HTML(paths["report"].read_text(encoding="utf-8")))


jalankan()'''

GITHUB_NOTE = """## Catatan untuk pengelola

- Notebook ini **berdiri sendiri**: semua kode ada di sel ②. Tidak perlu repo, clone, atau upload kode.
- Kode aslinya ada di `src/coal_ewi.py` dan `src/coal_report.py`. Jika kode diubah, jalankan `python tools/build_notebook.py` untuk membuat ulang notebook ini.
- Sebelum menyimpan notebook ke GitHub (**File → Save a copy in GitHub**): klik **Edit → Clear all outputs** dan kosongkan `LINK_GOOGLE_SHEETS`, supaya data operasional dan link tidak ikut tersimpan."""


def build_notebook() -> dict:
    cells = [("markdown", INTRO, None), ("code", SETTINGS, "form"), ("code", program_source(), "form"),
             ("code", RUN, "form"), ("markdown", GITHUB_NOTE, None)]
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
