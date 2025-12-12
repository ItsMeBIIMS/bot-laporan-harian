# Bot Laporan Harian Telegram

Bot Telegram untuk otomatisasi laporan harian PS & RE

## Fitur Utama
- Upload target
- Laporan harian
- Edit Group
- Keluar

## Penjelasan Fitur-fitur
- Didalam Fitur Upload Target ada 2 fitur yaitu:
1. Fitur Target PS (Upload Target PS Disini)
2. Fitur Target RE (upload Target RE Disini)
3. kembali (Kembali ke menu sebelumnya)

- DIdalam Fitur Laporan harian ada 2 yaitu:
1. Laporan Harian PS (Memasukkan Angka progres harian masing-masing datel dan dikembalikan dalam bentuk gambar + program to target masing- masing Datel)
2. Laporan harian RE (Upload Ss progress harian dan kemudian otoamtis terbaca oleh  sistem + program to target masing- masingDatel)
3. Kembali (fitur Kembali ke menu sebelumnya)

Jika Ingin Mengganti Nama-nama yang mau di tag di laporan harian/target dan juga  ganti password serta melihat/mengganti id grub/channel yang mw di share di fitur Edit Group ini berikut penjelasannya:
1. Set by chat_id (Fitur yang digunakan untuk mengatur grub/channel mana yang akan di share langsung)
2. Show Current (Fitur yang digunakan untuk melihat id grub sekarang yang terhubung)
   - Nah Khusus Edit Tag (disini kita bisa mengubah nama/orang yang mw ditandai di Laporan harian/Target (dengan memasukkan nama lengkap kemudian id (contoh : Pak Bima Sakti -> setelah itu di arahkan untuk memasukkan username orang tersebut) :
   1. Edit HoD TIF (Mengubah orang yang akan di tag di bgian HoD TIF)
   2. Edit HSA (Disini Mengubah orang-orang yang akan di tag di masing" witel)
   3. Edit GM TA (Mengubah orang yang akan di tag di bgian GM TA)
   4. Edit GM TELKOM (Mengubah orang yang akan di tag di bgian GM TELKOM)

## Setup
1. Buat file `.env`
2. Isi:
   BOT_TOKEN=xxxxx
3. Install dependency:
   pip install -r requirements.txt
4. Jalankan:
   python botdaily.py
