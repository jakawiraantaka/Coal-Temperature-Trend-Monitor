[README.md](https://github.com/user-attachments/files/35814572/README.md)
# Coal-Temperature-Trend-Monitor
Membaca trend suhu batubara sehingga mengetahui di bagian mana butuh tinjauan dan tindakan segera
# Coal Trend Monitor | Colab + GitHub

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/USERNAME/coal-trend-monitor/blob/main/M-EWI_Colab.ipynb)
![tests](https://github.com/USERNAME/coal-trend-monitor/actions/workflows/tests.yml/badge.svg)

Prototipe Python untuk membaca sheet `LOG` dari workbook Coal Management CFSPP Palu-3, memeriksa mutu data, menghitung tren suhu per area, lalu membuat laporan yang langsung menunjukkan area mana yang perlu dilihat dan alasannya.

> **Batas penggunaan.** Tanda **Tinjau** bersifat statistik: setiap area dibandingkan dengan periode baseline-nya sendiri. Tanda ini bukan ambang bahaya resmi, bukan skor M-EWI, dan tidak menggantikan prosedur operasi. Kolom `#1 (%)` dan `#2 (%)` dipertahankan sebagai sensor generik sampai jenis instrumennya dikonfirmasi.

## Cara pakai

Notebook `M-EWI_Colab.ipynb` **berdiri sendiri**: semua kode sudah ada di dalamnya. Tidak perlu repo, clone, atau upload file kode.

1. Buka notebook di Colab: klik badge **Open in Colab** di atas, **atau** buka [colab.research.google.com](https://colab.research.google.com) › **File › Upload notebook** › pilih `M-EWI_Colab.ipynb`.
2. Di formulir **① Pengaturan**, pilih sumber data (default: *Upload file .xlsx*).
3. Klik **Runtime → Run all**. Jika memakai upload, klik **Choose Files** yang muncul di bawah sel ③ dan pilih workbook.

Pilihan sumber data:
- **Upload file .xlsx** (paling sederhana): dari Google Sheets, pilih *File › Download › Microsoft Excel (.xlsx)*.
- **Google Sheets**: tempel link; login Google diminta sekali per sesi. Rumus dihitung oleh Google saat ekspor.
- **Workbook contoh (simulasi)**: untuk mencoba tanpa data asli.

Jika ada masalah, notebook tidak menampilkan traceback panjang. Masalah tampil sebagai kotak **"Berhenti: …"** berisi langkah perbaikannya.

## Apa yang dihasilkan

Laporan tampil langsung di Colab, lalu dua file terunduh otomatis:

| File | Isi |
|---|---|
| `laporan_suhu_batubara_<tanggal>.html` | Laporan satu file, tanpa internet, nyaman dibuka di HP: ringkasan kalimat, papan status per area, peta suhu harian, grafik per area, mutu data, dan cara membaca. |
| `data_suhu_batubara_<tanggal>.xlsx` | Sheet `Ringkasan`, `Status area`, `Mutu data`, `Masalah data`, `Mutu per area`, `Suhu harian maks`, `Tren suhu`, `Pengaturan`. |

### Cara membaca laporan

- **Papan status** diurutkan dari yang paling perlu perhatian:
  - **Tinjau**: suhu, atau rata-rata bergeraknya (EWMA), melewati batas baseline area itu dalam 2 pengukuran terakhir.
  - **Cek data**: kelengkapan 7 hari terakhir di bawah 80%, data terlambat, atau baseline belum cukup.
  - **Normal**: tidak ada tanda di atas.
- **Tren** membandingkan dengan **shift yang sama sebelumnya** (biasanya kemarin), supaya beda suhu pagi dan siang tidak terbaca sebagai kenaikan.
- **Baseline** adalah 28 pengukuran pertama tiap area. **Batas atas** = rata-rata + 3 × simpangan baku. **EWMA** menangkap kenaikan bertahap yang tidak terlihat dari satu titik.
- **Jeda panjang** (lebih dari 24 jam antar-pengukuran) ditandai, dan garis grafiknya diputus, karena laju dari jeda panjang tidak sebanding dengan laju antar-shift.
- Semua angka pengaturan bisa diubah di formulir notebook.

## Pemeriksaan data otomatis

Setiap masalah dilaporkan dengan nomor baris dan kolom Excel, bukan dibuang diam-diam:

| Masalah | Penanganan |
|---|---|
| Koma desimal (`35,5`), satuan (`35 °C`) | Dikonversi, dicatat sebagai info |
| Teks yang bukan angka (`35 C?`) | Dianggap kosong, dicatat sebagai peringatan |
| Nilai di luar rentang fisik (misalnya suhu 355) | Tidak dipakai, dicatat sebagai peringatan (kemungkinan salah ketik) |
| Catatan ganda untuk tanggal dan shift yang sama | Digabung (angka dirata-rata), dicatat; tidak ada lagi laju tak hingga |
| Format shift berbeda (`6:00 - 12:00`, `06.00-12.00`, shift malam) | Dibaca otomatis; shift yang tidak dikenali dicatat |
| Kolom bergeser (ada kolom disisipkan atau dihapus) | Diperiksa dari judul kolom **dan** pola nilainya; proses dihentikan dengan pesan yang jelas |

## Isi proyek

```
M-EWI_Colab.ipynb            notebook Colab mandiri (dibuat otomatis, jangan diedit manual)
src/coal_ewi.py              impor, pemeriksaan data, tren, status area, ringkasan
src/coal_report.py           laporan HTML dan file Excel
tools/build_notebook.py      membuat notebook dari src/
tests/test_coal_ewi.py       tes otomatis (pytest)
tests/sample_workbook.py     pembuat workbook simulasi untuk tes dan demo
.github/workflows/tests.yml  menjalankan tes setiap push
```

Ubah kode di `src/`, bukan di notebook. Setelah itu jalankan `python tools/build_notebook.py` untuk membuat ulang notebook. Jika lupa, tes `test_notebook_is_in_sync_with_src` akan gagal sebagai pengingat.

Jika tata letak sheet `LOG` berubah secara resmi, sesuaikan `AREA_COLUMNS` (dan bila perlu `AREA_HEADER_ALIASES`) di `src/coal_ewi.py`, lalu jalankan tes.

## Memasang di GitHub

GitHub bersifat opsional untuk pemakaian sehari-hari, tetapi berguna sebagai arsip kode dan untuk tes otomatis.

1. Buat repository baru bernama `coal-trend-monitor`, lalu unggah seluruh isi folder ini.
2. Ganti `USERNAME` di badge README dengan nama akun GitHub Anda.
3. Jangan unggah workbook operasional atau file hasil; `.gitignore` sudah mengecualikan `.xlsx`, `.csv`, dan folder `output/`.
4. Simpan perubahan notebook dari Colab dengan **File → Save a copy in GitHub**.
5. Jika memakai token untuk push dari Colab, simpan di Colab Secrets dengan nama `GH_TOKEN`. Jangan tulis token di kode.

Repository boleh **publik atau privat**; notebook tidak mengambil apa pun dari repo.

## Menjalankan tes di komputer sendiri

```bash
pip install -r requirements.txt pytest
pytest -q                                   # 28 tes
python tools/build_notebook.py              # buat ulang notebook setelah mengubah src/
python tests/sample_workbook.py demo.xlsx   # membuat workbook simulasi
```

## Pengembangan tahap berikutnya

Sebelum membuat skor M-EWI:
1. Konfirmasi arti dan satuan `#1 (%)` / `#2 (%)`.
2. Tambahkan pengukuran moisture yang tervalidasi.
3. Tetapkan ambang suhu dan laju kenaikan yang disetujui.
4. Kumpulkan catatan hotspot dan kejadian self-heating yang terverifikasi, dengan tanggal dan area, untuk mengevaluasi apakah tanda statistik benar-benar mendahului kejadian.
