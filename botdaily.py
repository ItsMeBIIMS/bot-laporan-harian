import pytesseract
import pytz
from PIL import Image, ImageEnhance, ImageFilter, ImageOps
import re
import os
import time
import uuid
import io
import json
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram import InputMediaPhoto
from telegram.request import HTTPXRequest
from telegram.error import TimedOut
import asyncio
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters
from datetime import datetime
import os
from dotenv import load_dotenv
load_dotenv()


# Lokasi tesseract
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

stored_image_path = None
parsed_data = {}
# Variabel untuk Target RE
stored_re_image_path = None
parsed_re_data = {}
group_chat_file = "group_id.txt"
password_file = "bot_password.txt"
tags_file = "report_tags.json"

def load_password():
    try:
        if os.path.exists(password_file):
            with open(password_file, "r", encoding="utf-8") as f:
                return f.read().strip()
    except Exception:
        pass
    return "Apayaakowkowkowk"

def save_password(pw: str):
    try:
        with open(password_file, "w", encoding="utf-8") as f:
            f.write(pw)
        return True
    except Exception:
        return False

def load_tags():
    defaults = {
        # Yang Utama 
        "HOD_TIF": {"name": "", "username": ""},
        "GM_TA": {"name": "", "username": ""},
        "GM_TELKOM": {"name": "", "username": ""},
        # HSA 
        "HSA_GORONTALO": {"name": "", "username": ""},
        "HSA_INNER_SULBAGTENG": {"name": "", "username": ""},
        "HSA_KWANDANG": {"name": "", "username": ""},
        "HSA_LUWUK": {"name": "", "username": ""},
        "HSA_MARISA": {"name": "", "username": ""},
        "HSA_MOROWALI": {"name": "", "username": ""},
        "HSA_POSO": {"name": "", "username": ""},
        "HSA_TOLITOLI": {"name": "", "username": ""},
    }
    try:
        if os.path.exists(tags_file):
            with open(tags_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                for k in defaults:
                    if k in data:
                        defaults[k].update(data.get(k) or {})
    except Exception:
        pass
    return defaults

def save_tags(tags: dict):
    try:
        with open(tags_file, "w", encoding="utf-8") as f:
            json.dump(tags, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False
def save_group_id(chat_id: int):
    try:
        with open(group_chat_file, "w", encoding="utf-8") as f:
            f.write(str(chat_id))
    except Exception:
        pass

def load_group_id():
    try:
        with open(group_chat_file, "r", encoding="utf-8") as f:
            return int(f.read().strip())
    except Exception:
        return None


SHARED_MAP_FILE = 'shared_map.json'

def load_shared_map():
    try:
        if os.path.exists(SHARED_MAP_FILE):
            with open(SHARED_MAP_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
    except Exception:
        pass
    return {}

def save_shared_map(m):
    try:
        with open(SHARED_MAP_FILE, 'w', encoding='utf-8') as f:
            json.dump(m, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


async def download_with_retries(photo_file, path, retries=3, backoff=1.0):
    """Download a Telegram file with retries on timeout/network errors."""
    for attempt in range(1, retries + 1):
        try:
            await photo_file.download_to_drive(path)
            return True
        except TimedOut as e:
            if attempt == retries:
                raise
            wait = backoff * attempt
            print(f"[download_with_retries] TimedOut on attempt {attempt}, retrying in {wait}s", flush=True)
            await asyncio.sleep(wait)
        except Exception as e:
            msg = repr(e)
            if 'ReadTimeout' in msg or 'TimedOut' in msg or 'timeout' in msg.lower():
                if attempt == retries:
                    raise
                wait = backoff * attempt
                print(f"[download_with_retries] network error on attempt {attempt}: {e}; retrying in {wait}s", flush=True)
                await asyncio.sleep(wait)
                continue
            raise


async def bot_send_with_retries(send_coro, retries=3, backoff=1.0, *args, **kwargs):
    """Generic wrapper to call a bot send coroutine with retries on timeouts."""
    for attempt in range(1, retries + 1):
        try:
            return await send_coro(*args, **kwargs)
        except TimedOut as e:
            if attempt == retries:
                raise
            wait = backoff * attempt
            print(f"[bot_send_with_retries] TimedOut attempt {attempt}, retrying in {wait}s", flush=True)
            await asyncio.sleep(wait)
        except Exception as e:
            msg = repr(e)
            if 'ReadTimeout' in msg or 'timeout' in msg.lower() or 'TimedOut' in msg:
                if attempt == retries:
                    raise
                wait = backoff * attempt
                print(f"[bot_send_with_retries] network error attempt {attempt}: {e}; retrying in {wait}s", flush=True)
                await asyncio.sleep(wait)
                continue
            raise


async def reply_text_retry(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, **kwargs):
    """Try update.message.reply_text, fallback to context.bot.send_message with retries on timeout."""
    try:
        return await update.message.reply_text(text, **kwargs)
    except TimedOut:
        # fallback
        return await bot_send_with_retries(context.bot.send_message, 3, 1.0, chat_id=update.effective_chat.id, text=text, **kwargs)
    except Exception as e:
        msg = repr(e)
        if 'ReadTimeout' in msg or 'timeout' in msg.lower() or 'TimedOut' in msg:
            return await bot_send_with_retries(context.bot.send_message, 3, 1.0, chat_id=update.effective_chat.id, text=text, **kwargs)
        raise

# ======================================================
# OCR DAN PARSING TARGET
# ======================================================
def extract_target_data(image_path):
    img = Image.open(image_path)

    # === PREPROCESSING ===
    img = img.convert("L")
    img = ImageEnhance.Contrast(img).enhance(2)
    img = ImageEnhance.Brightness(img).enhance(1.2)
    img = img.filter(ImageFilter.MedianFilter(size=3))
    img = img.resize((img.width * 2, img.height * 2))
    img = ImageOps.autocontrast(img)

    custom_config = r"--oem 3 --psm 6"
    text = pytesseract.image_to_string(img, config=custom_config)

    print("\n===== HASIL OCR MENTAH =====\n", text)
    print("=============================\n")

    # Bersih Baris Hasil OCR
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    cleaned_lines = []
    for line in lines:
        line = line.upper()
        line = re.sub(r"[^\w\s]", " ", line)
        line = re.sub(r"\s+", " ", line)
        replacements = {
            "GOR0NTALO": "GORONTALO",
            "LWUK": "LUWUK",
            "LUNUK": "LUWUK",
            "LUWVK": "LUWUK",
            "LUWU K": "LUWUK",
            "MOR0WALI": "MOROWALI",
            "POS0": "POSO",
            "P0SO": "POSO",
            "T0LITOLI": "TOLITOLI",
            "INNER PALU": "INNERPALU",
            "INER PALU": "INNERPALU",
            "MOROWAL": "MOROWALI",
            "TOLITOL": "TOLITOLI"
        }
        for wrong, right in replacements.items():
            line = line.replace(wrong, right)
        cleaned_lines.append(line.strip())

    print("===== BARIS OCR DIBERSIHKAN =====")
    for i, line in enumerate(cleaned_lines):
        print(f"{i+1:02d}: {line}")
    print("=================================\n")

    # Hanya ambil yang 9 angka (Data Target)
    data_lines = [line for line in cleaned_lines if len(re.findall(r"\d+", line)) >= 9]
    print("===== BARIS DATA SAH (9 angka) =====")
    for i, line in enumerate(data_lines):
        print(f"{i+1:02d}: {line}")
    print("====================================\n")

    # Daftar region
    regions = {
        "GORONTALO": ["GORONTALO"],
        "INNERPALU": ["INNERPALU"],
        "KWANDANG": ["KWANDANG", "KUANDANG"],
        "LUWUK": ["LUWUK"],
        "MARISA": ["MARISA"],
        "MOROWALI": ["MOROWALI"],
        "POSO": ["POSO"],
        "TOLITOLI": ["TOLITOLI"],
    }

    result = {
        "New Target HSI": {"Oct": {}, "Nov": {}, "Des": {}},
        "Target PS Daily HSI": {"Oct": {}, "Nov": {}, "Des": {}},
        "Target PI Daily HSI": {"Oct": {}, "Nov": {}, "Des": {}},
    }

    # Parsing tiap baris (yang punya 9 angka)
    for line in data_lines:
        region_found = None
        for key, variants in regions.items():
            if any(v in line for v in variants):
                region_found = key
                break

        nums = re.findall(r"\d+", line)
        if region_found and len(nums) >= 9:
            nums = list(map(int, nums[:9]))
            new_target = nums[0:3]
            ps_target = nums[3:6]
            pi_target = nums[6:9]

            for i, month in enumerate(["Oct", "Nov", "Des"]):
                result["New Target HSI"][month][region_found] = new_target[i]
                result["Target PS Daily HSI"][month][region_found] = ps_target[i]
                result["Target PI Daily HSI"][month][region_found] = pi_target[i]

    # Hitung total tiap bulan
    for cat in result:
        for month in ["Oct", "Nov", "Des"]:
            result[cat][month]["TOTAL"] = sum(result[cat][month].values())

    print("=== HASIL PARSING FINAL ===")
    print(result)
    print("============================\n")
    return result

# ==========================================
# FUNGSI BARU: OCR UNTUK LAPORAN HARIAN RE
# ==========================================
def extract_laporan_re_ocr(image_path):
    img = Image.open(image_path)

    # Preprocessing
    img = img.convert("L")
    img = ImageEnhance.Contrast(img).enhance(2.0)
    img = ImageEnhance.Brightness(img).enhance(1.2)
    img = ImageOps.autocontrast(img)
    
    # OCR
    custom_config = r"--oem 3 --psm 6"
    text = pytesseract.image_to_string(img, config=custom_config)
    
    print("\n===== HASIL OCR LAPORAN RE =====")
    print(text)
    print("================================\n")

    lines = [line.strip().upper() for line in text.splitlines() if line.strip()]
    
    # Mapping nama di gambar -> Key Bot
    mapping = {
        "GORONTALO": "GORONTALO",
        "INNER": "INNER - SULBAGTENG",
        "SULBAGTENG": "INNER - SULBAGTENG",
        "KWANDANG": "KWANDANG",
        "LUWUK": "LUWUK",
        "MARISA": "MARISA",
        "MOROWALI": "MOROWALI",
        "POSO": "POSO",
        "TOLI": "TOLI-TOLI", 
    }

    found_data = {
        "GORONTALO": 0,
        "INNER - SULBAGTENG": 0,
        "KWANDANG": 0,
        "LUWUK": 0,
        "MARISA": 0,
        "MOROWALI": 0,
        "POSO": 0,
        "TOLI-TOLI": 0
    }

    for line in lines:
        detected_region = None
        for key, val in mapping.items():
            if key in line:
                detected_region = val
                break
        
        if detected_region:
            # Ambil semua angka di baris itu
            nums = re.findall(r"\d+", line)
            # Logika: Kolom paling kanan biasanya adalah RE (berdasarkan gambar Datel)
            if nums:
                value = int(nums[-1]) 
                found_data[detected_region] = value

    return found_data

REGION_CROPS = {
    "GORONTALO": (50, 100, 400, 300),
    "INNERPALU": (50, 310, 400, 510),
    "KWANDANG": (50, 520, 400, 720),
    "LUWUK": (50, 730, 400, 930),
    "MARISA": (50, 940, 400, 1140),
    "MOROWALI": (50, 1150, 400, 1350),
    "POSO": (50, 1360, 400, 1560),
    "TOLITOLI": (50, 1570, 400, 1770),
}

SEQUENTIAL_REGIONS = [
    'GORONTALO', 'INNER - SULBAGTENG', 'KWANDANG', 'LUWUK', 'MARISA', 'MOROWALI', 'POSO', 'TOLI-TOLI'
]

# ======================================================
# OCR LAPORAN (untuk fitur lain, tidak diubah)
# ======================================================
def extract_laporan_data(image_path, expected_cols=32):
    """
    Pure DocTR extraction per-region. Does NOT fallback to pytesseract.
    """
    try:
        import numpy as _np
        import cv2
        from doctr.models import ocr_predictor as _ocr_predictor
        from doctr.io import DocumentFile as _DocumentFile
        from PIL import Image as _PILImage
    except Exception as e:
        raise ImportError("docTR (doctr) and OpenCV are required for pure DocTR extraction. Install 'python-doctr' and 'opencv-python'.")

    try:
        model = extract_laporan_data._model
    except AttributeError:
        model = _ocr_predictor(pretrained=True)
        extract_laporan_data._model = model

    def _pil_to_doctr_doc(pil_img):
        buf = io.BytesIO()
        pil_img.save(buf, format="PNG")
        buf.seek(0)
        return _DocumentFile.from_images([buf.getvalue()])

    def _ocr_digits_tesseract(pil_img, cols):
        g = ImageOps.autocontrast(pil_img.convert("L"))
        txt = pytesseract.image_to_string(
            g,
            config="--oem 3 --psm 6 -c tessedit_char_whitelist=0123456789"
        )
        nums = [int(x) for x in re.findall(r"\d+", txt)]
        if len(nums) < cols:
            nums += [0] * (cols - len(nums))
        return nums[:cols]

    pil_full = _PILImage.open(image_path).convert('RGB')
    img_w, img_h = pil_full.size
    print(f"[extract_laporan_data] full image size: {img_w}x{img_h}", flush=True)
    results = []

    for region, (l, t, r, b) in REGION_CROPS.items():
        try:
            ref_h = getattr(extract_laporan_data, '_ref_h', 1800)
            scale_y = img_h / ref_h
            ref_w = getattr(extract_laporan_data, '_ref_w', 1200)
            scale_x = img_w / ref_w

            sl = int(l * scale_x)
            st = int(t * scale_y)
            sr = int(r * scale_x)
            sb = int(b * scale_y)
            sl = max(0, min(sl, img_w - 1))
            st = max(0, min(st, img_h - 1))
            sr = max(sl + 1, min(sr, img_w))
            sb = max(st + 1, min(sb, img_h))

            print(f"[extract_laporan_data] region {region} crop box scaled: ({sl},{st},{sr},{sb})", flush=True)
            crop = pil_full.crop((sl, st, sr, sb))

            arr = _np.array(crop)
            try:
                img_cv = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
                blurred = cv2.GaussianBlur(img_cv, (0, 0), sigmaX=1.0)
                sharpened = cv2.addWeighted(img_cv, 1.5, blurred, -0.5, 0)
                arr_proc = cv2.cvtColor(sharpened, cv2.COLOR_BGR2RGB)
            except Exception:
                arr_proc = arr

            pil_for_doc = _PILImage.fromarray(arr_proc).convert('RGB')
            if pil_for_doc.height < 64:
                scale_up = int((64 / pil_for_doc.height) + 1)
                pil_for_doc = pil_for_doc.resize(
                    (max(1, pil_for_doc.width * scale_up), max(1, pil_for_doc.height * scale_up)),
                    resample=_PILImage.BICUBIC
                )

            print(f"[extract_laporan_data] pil_for_doc type={type(pil_for_doc)} mode={getattr(pil_for_doc,'mode',None)} size={pil_for_doc.size}", flush=True)

            doc = _pil_to_doctr_doc(pil_for_doc)
            pred = model(doc)

            words = []
            try:
                page = pred.pages[0]
                for block in getattr(page, 'blocks', []) or []:
                    for line in getattr(block, 'lines', []) or []:
                        for w in getattr(line, 'words', []) or []:
                            txt = getattr(w, 'value', '')
                            bbox = getattr(w, 'bbox', None) or getattr(w, 'quad', None)
                            if txt and bbox is not None:
                                try:
                                    if isinstance(bbox, (list, tuple)) and len(bbox) == 4 and isinstance(bbox[0], (int, float)):
                                        x0, y0, x1, y1 = bbox
                                    else:
                                        xs = [p[0] for p in bbox]
                                        ys = [p[1] for p in bbox]
                                        x0, x1 = min(xs), max(xs)
                                        y0, y1 = min(ys), max(ys)
                                    cx = (x0 + x1) / 2.0
                                    cy = (y0 + y1) / 2.0
                                except Exception:
                                    cx = cy = 0
                                words.append({'text': txt.strip(), 'cx': cx, 'cy': cy})
            except Exception as e:
                print(f"[extract_laporan_data] parse page words error for {region}: {e}", flush=True)

            if not words:
                print(f"[extract_laporan_data] no words found for region {region}", flush=True)
                cols = expected_cols if expected_cols else 32
                vals = _ocr_digits_tesseract(pil_for_doc, cols)
                results.append({'region': region, 'values': vals})
                continue

            words_sorted = sorted(words, key=lambda w: w['cy'])
            ys = [w['cy'] for w in words_sorted if w['cy'] is not None]
            if not ys:
                cols = expected_cols if expected_cols else 32
                results.append({'region': region, 'values': _ocr_digits_tesseract(pil_for_doc, cols)})
                continue
            gaps = [ys[i+1]-ys[i] for i in range(len(ys)-1)] if len(ys) > 1 else [10]
            median_gap = float(_np.median(gaps)) if gaps else 10.0
            row_groups, current = [], [words_sorted[0]]
            for w in words_sorted[1:]:
                if w['cy'] - current[-1]['cy'] > max(8, median_gap*0.7):
                    row_groups.append(current); current = [w]
                else:
                    current.append(w)
            row_groups.append(current)

            region_rows = []
            for row in row_groups:
                row_sorted_x = sorted(row, key=lambda w: w['cx'])
                nums = []
                for w in row_sorted_x:
                    s = re.sub(r"[^0-9]", "", w['text'])
                    if s:
                        nums.append(int(s))
                region_rows.append(nums)

            print(f"[extract_laporan_data] region {region} extracted rows count: {len(region_rows)}; sample row lengths: {[len(r) for r in region_rows[:3]]}", flush=True)

            values = []
            for nums in region_rows:
                values.extend(nums)
            target_cols = expected_cols if expected_cols else 32
            if len(values) < target_cols:
                values += [0] * (target_cols - len(values))
            elif len(values) > target_cols:
                values = values[:target_cols]

            name = region
            for token in sorted(row_groups[0], key=lambda w: w['cx']):
                if re.search(r"[A-Za-z]", token['text']):
                    name = token['text'].upper()
                    break

            results.append({'region': name, 'values': values})

        except Exception as e:
            print(f"[extract_laporan_data] region {region} exception: {e}", flush=True)
            cols = expected_cols if expected_cols else 32
            values = _ocr_digits_tesseract(crop if 'crop' in locals() else pil_full, cols)
            results.append({'region': region, 'values': values})

    results = [r for r in results if r['region'] != 'TOTAL'] + [r for r in results if r['region'] == 'TOTAL']
    return results

def extract_laporan_via_ppstructure(image_path, expected_cols=31):
    rows = []
    try:
        img = Image.open(image_path).convert('L')
    except Exception as e:
        print(f"[extract_laporan_via_ppstructure] gagal buka image: {e}", flush=True)
        return []

    for region, (left, top, right, bottom) in REGION_CROPS.items():
        try:
            crop = img.crop((left, top, right, bottom))
            name_txt = pytesseract.image_to_string(crop, config="--oem 3 --psm 6 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz -l eng")
            name = re.sub(r"[^A-Za-z0-9\-\s]", " ", name_txt).strip().upper()
            if not name:
                name = region

            num_txt = pytesseract.image_to_string(crop, config="--oem 3 --psm 6 -c tessedit_char_whitelist=0123456789 ")
            nums = [int(x) for x in re.findall(r"\d+", num_txt)]
            if len(nums) < expected_cols:
                nums += [0] * (expected_cols - len(nums))
            elif len(nums) > expected_cols:
                nums = nums[:expected_cols]

            rows.append({"region": name, "values": nums})
        except Exception as e:
            print(f"[extract_laporan_via_ppstructure] region {region} error: {e}", flush=True)

    rows = [r for r in rows if r['region'] != 'TOTAL'] + [r for r in rows if r['region'] == 'TOTAL']
    return rows

# ======================================================
# TEMPLATE LAPORAN HARIAN PS (gambar)
# ======================================================

from PIL import Image as PILImage, ImageDraw, ImageFont
import time

TEMPLATE_PS_PATH = "template_laporan_ps.png"  # samakan persis dengan nama file

# Posisi X sudah disesuaikan untuk gambar 359x341 (kolom PS)
# Y tiap baris dibuat rata dan rapi
PS_TEXT_POS = {
    "GORONTALO":          (320, 61),
    "INNER - SULBAGTENG": (320, 90),
    "KWANDANG":           (320, 121),
    "LUWUK":              (320, 155),
    "MARISA":             (320, 185),
    "MOROWALI":           (320, 223),
    "POSO":               (320, 251),
    "TOLI-TOLI":          (320, 285),
    "TOTAL":              (320, 315),
}

def generate_ps_image_from_template(counts: dict) -> str:
    """
    Generate gambar laporan PS dari template, angka di kolom PS rapi (right-align).
    """
    img = PILImage.open(TEMPLATE_PS_PATH).convert("RGBA")
    draw = ImageDraw.Draw(img)

    # Coba pakai font Arial, fallback ke default
    try:
        font = ImageFont.truetype("arialbd.ttf", 18)
    except Exception:
        try:
            font = ImageFont.truetype("arial.ttf", 18)
        except Exception:
            font = ImageFont.load_default()

    # hitung total
    total_val = sum(counts.get(r, 0) for r in [
        "GORONTALO", "INNER - SULBAGTENG", "KWANDANG", "LUWUK",
        "MARISA", "MOROWALI", "POSO", "TOLI-TOLI"
    ])

    for region, (x_right, y_center) in PS_TEXT_POS.items():
        value = total_val if region == "TOTAL" else counts.get(region, 0)
        text = str(value)

        # ukur teks (textbbox kalau bisa, kalau tidak pakai textsize)
        try:
            bbox = draw.textbbox((0, 0), text, font=font)
            tw = bbox[2] - bbox[0]
            th = bbox[3] - bbox[1]
        except Exception:
            tw, th = draw.textsize(text, font=font)

        # right-align + center vertikal
        x = x_right - tw
        y = int(y_center - th / 2)

        # bersihkan area lama
        draw.rectangle([x - 2, y - 2, x_right + 2, y + th + 2], fill="white")

        draw.text((x, y), text, font=font, fill="black")

    out_path = f"laporan_ps_generated_{int(time.time())}.png"
    img.save(out_path)
    return out_path

# ======================================================
# HANDLER FOTO (gabungan target & laporan lain)
# ======================================================
async def handle_any_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Menangani semua foto yang dikirim user"""
    global stored_image_path, parsed_data, stored_re_image_path, parsed_re_data
    global laporan_image_path, laporan_data

    if not context.user_data.get("authenticated"):
        await reply_text_retry(update, context, "⚠️ Kamu belum login. Silakan masukkan password untuk mengakses bot:")
        return

    photo_file = None
    if update.message.photo:
        photo_file = await update.message.photo[-1].get_file()
    elif update.message.document and update.message.document.mime_type and update.message.document.mime_type.startswith('image'):
        photo_file = await update.message.document.get_file()

    if not photo_file:
        await reply_text_retry(update, context, "⚠️ Tidak menemukan file gambar. Kirim sebagai foto atau file gambar (jpg/png).")
        return

    if context.user_data.get("waiting_image"):
        path = "target_image.jpg"
        await download_with_retries(photo_file, path)
        stored_image_path = path
        parsed_data = extract_target_data(path)
        context.user_data["waiting_image"] = False
        month_buttons = [
            [InlineKeyboardButton("Oktober", callback_data="target_month_oct")],
            [InlineKeyboardButton("November", callback_data="target_month_nov")],
            [InlineKeyboardButton("Desember", callback_data="target_month_des")],
        ]
        await reply_text_retry(update, context, "✅ Gambar target berhasil disimpan dan data target berhasil dibaca!\nSilakan pilih bulan:", reply_markup=InlineKeyboardMarkup(month_buttons))

    elif context.user_data.get("waiting_re_image"):
        path = "target_re_image.jpg"
        await download_with_retries(photo_file, path)
        stored_re_image_path = path
        parsed_re_data = extract_target_data(path)
        context.user_data["waiting_re_image"] = False
        month_buttons = [
            [InlineKeyboardButton("Oktober", callback_data="target_re_month_oct")],
            [InlineKeyboardButton("November", callback_data="target_re_month_nov")],
            [InlineKeyboardButton("Desember", callback_data="target_re_month_des")],
        ]
        await reply_text_retry(update, context, "✅ Gambar target RE berhasil disimpan dan data target berhasil dibaca!\nSilakan pilih bulan:", reply_markup=InlineKeyboardMarkup(month_buttons))

    # ... (Ini akhir dari blok waiting_re_image) ...
    #     await reply_text_retry(update, context, "✅ Gambar target RE berhasil disimpan...", reply_markup=InlineKeyboardMarkup(month_buttons))

    # === [MULAI SALIN DARI SINI] ===
    elif context.user_data.get("waiting_laporan_re_image"):
        # 1. Download Gambar
        path = f"laporan_re_ocr_{int(time.time())}.jpg"
        await download_with_retries(photo_file, path)
        
        # 2. Simpan path agar nanti bisa dikirim balik ke grup
        context.user_data['laporan_saved_update'] = [path]
        
        try:
            await reply_text_retry(update, context, "⏳ Sedang membaca data tabel RE...")
            
            # 3. Panggil fungsi OCR RE (Fungsi yang dibuat di Langkah 1)
            re_counts = extract_laporan_re_ocr(path)
            
            # 4. Simpan hasil hitungan ke memori bot
            context.user_data['laporan_seq_counts'] = re_counts
            context.user_data["waiting_laporan_re_image"] = False
            
            # 5. Langsung buat dan kirim laporan (Fungsi yang dibuat di Langkah 2)
            await finalize_and_send_report(update, context)
            
        except Exception as e:
            print(f"Error OCR RE: {e}")
            await reply_text_retry(update, context, "❌ Gagal membaca gambar. Pastikan gambar tabel Datel jelas.")
    # === [AKHIR SALIN DI SINI] ===

    # ... (Setelah ini adalah baris: elif context.user_data.get("waiting_laporan_image"): ) ...

    elif context.user_data.get("waiting_laporan_image"):
        path = "laporan_image.jpg"
        await download_with_retries(photo_file, path)
        laporan_image_path = path

        try:
            laporan_rows = extract_laporan_data(path)
        except Exception as e:
            laporan_rows = []
            print(f"[handle_any_photo] ERROR extract_laporan_data: {e}", flush=True)

            try:
                from PIL import Image as PILImage
                im = PILImage.open(path)
                print(f"[handle_any_photo] image size: {im.size}, mode: {im.mode}", flush=True)
            except Exception:
                print("[handle_any_photo] gagal membuka image untuk debug", flush=True)

        laporan_data = {r["region"]: r["values"] for r in laporan_rows} if laporan_rows else {}

        if laporan_rows:
            printed = False
            for r in laporan_rows:
                if r.get("region") and r.get("region") != "TOTAL":
                    print("[handle_any_photo] sample row:", r["region"], *r["values"], flush=True)
                    printed = True
                    break
            if not printed:
                print("[handle_any_photo] first row:", laporan_rows[0], flush=True)

            context.user_data["waiting_laporan_image"] = False
            await reply_text_retry(update, context, "✅ Gambar laporan diterima. Hasil OCR tersedia (cek console untuk detail).")
        else:
            context.user_data["waiting_laporan_image"] = False
            print("[handle_any_photo] extract_laporan_data returned empty result", flush=True)
            await reply_text_retry(update, context, "⚠️ Gambar diterima tapi tidak dapat mengekstrak data. Coba kirim gambar yang lebih jelas atau gunakan Update Gambar Laporan lagi.")

    elif context.user_data.get('collecting_laporan'):
        saved = context.user_data.get('laporan_saved', [])
        out_dir = 'saved_laporan'
        os.makedirs(out_dir, exist_ok=True)
        name = f"laporan_{int(time.time())}_{uuid.uuid4().hex[:6]}.jpg"
        path = os.path.join(out_dir, name)
        await download_with_retries(photo_file, path)
        saved.append(path)
        context.user_data['laporan_saved'] = saved
        await reply_text_retry(update, context, f"✅ Gambar laporan disimpan ({len(saved)}/2)")
        if len(saved) >= 2:
            context.user_data['collecting_laporan'] = False
            kb = [[InlineKeyboardButton("📤 Kirimkan", callback_data="send_saved_laporan")]]
            await reply_text_retry(update, context, "✅ 2 gambar sudah disimpan. Tekan Kirimkan untuk mengirim laporan.", reply_markup=InlineKeyboardMarkup(kb))

    # update_collecting sekarang hanya dipakai untuk laporan RE
    if context.user_data.get('update_collecting'):
        saved = context.user_data.get('laporan_saved_update', [])
        out_dir = 'saved_laporan_update'
        os.makedirs(out_dir, exist_ok=True)
        name = f"laporan_update_{int(time.time())}_{uuid.uuid4().hex[:6]}.jpg"
        path = os.path.join(out_dir, name)
        await download_with_retries(photo_file, path)
        saved.append(path)
        context.user_data['laporan_saved_update'] = saved
        await reply_text_retry(update, context, f"✅ Gambar laporan update disimpan ({len(saved)}/2)")
        if len(saved) >= 2:
            context.user_data['update_collecting'] = False
            context.user_data['awaiting_laporan_seq'] = True
            context.user_data['laporan_seq_index'] = 0
            context.user_data['laporan_seq_counts'] = {r: 0 for r in SEQUENTIAL_REGIONS}
            await reply_text_retry(update, context, f"✅ 2 gambar telah disimpan. Sekarang masukkan jumlah untuk {SEQUENTIAL_REGIONS[0]}:")

# ======================================================
# HANDLER BOT
# ======================================================

BOT_PASSWORD = load_password()

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["authenticated"] = False
    await update.message.reply_text("🔒 Masukkan password untuk mengakses bot:")

# ======================================================
# ROUTER TEKS
# ======================================================

# ======================================================
# FUNGSI BARU: GENERATE & KIRIM LAPORAN 
# ======================================================
async def finalize_and_send_report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    counts = context.user_data.get('laporan_seq_counts', {})
    report_type = context.user_data.get('report_type', 'PS')
    
    global parsed_data, parsed_re_data
    
    # 1. Tentukan Region yang Aktif
    # Jika RE, buang POSO. Jika PS, pakai semua.
    if report_type == 'RE':
        display_regions_order = ['GORONTALO', 'INNER - SULBAGTENG', 'KWANDANG', 'LUWUK', 'MARISA', 'MOROWALI', 'TOLI-TOLI']
    else:
        # Urutan Default untuk PS (Masih ada Poso)
        display_regions_order = ['GORONTALO', 'INNER - SULBAGTENG', 'KWANDANG', 'LUWUK', 'MARISA', 'MOROWALI', 'POSO', 'TOLI-TOLI']

    # 2. Hitung Total SULTENG (Hanya jumlahkan region yang aktif)
    ta_sulteng = 0
    sulteng_regions = ['INNER - SULBAGTENG', 'POSO', 'MOROWALI', 'TOLI-TOLI', 'LUWUK']
    
    for r in sulteng_regions:
        # Jika RE, skip Poso
        if report_type == 'RE' and r == 'POSO':
            continue
        ta_sulteng += counts.get(r, 0)

    ta_gorontalo = (
        counts.get('GORONTALO', 0)
        + counts.get('MARISA', 0)
        + counts.get('KWANDANG', 0)
    )

    # Total keseluruhan juga hanya dari region yang aktif di list
    total_val = sum(counts.get(r, 0) for r in display_regions_order)

    def month_bucket_for(dt: datetime) -> str:
        m = dt.month
        if m in (1, 4, 7, 10): return "Oct"
        if m in (2, 5, 8, 11): return "Nov"
        return "Des"

    bucket = month_bucket_for(datetime.now())

    # Mapping Lengkap (Tidak perlu dihapus, nanti difilter pakai display_regions_order)
    REGION_KEY_MAP = {
        'GORONTALO': 'GORONTALO',
        'INNER - SULBAGTENG': 'INNERPALU',
        'KWANDANG': 'KWANDANG',
        'LUWUK': 'LUWUK',
        'MARISA': 'MARISA',
        'MOROWALI': 'MOROWALI',
        'POSO': 'POSO',
        'TOLI-TOLI': 'TOLITOLI',
    }

    def status_emoji(actual: int, target: int) -> str:
        if actual <= 0: return "🔴"
        if actual < target: return "🟡"
        return "🟢"

    target_bucket = {}
    if report_type == "RE":
        try:
            target_bucket = (parsed_re_data or {}).get("Target PI Daily HSI", {}).get(bucket, {}) or {}
        except Exception:
            target_bucket = {}
    else:
        try:
            target_bucket = (parsed_data or {}).get("Target PS Daily HSI", {}).get(bucket, {}) or {}
        except Exception:
            target_bucket = {}

    def format_datetime_id(dt: datetime):
        days = {'Monday': 'Senin', 'Tuesday': 'Selasa', 'Wednesday': 'Rabu', 'Thursday': 'Kamis', 'Friday': 'Jumat', 'Saturday': 'Sabtu', 'Sunday': 'Minggu'}
        months = {1: 'Jan', 2: 'Feb', 3: 'Mar', 4: 'Apr', 5: 'Mei', 6: 'Jun', 7: 'Jul', 8: 'Agu', 9: 'Sep', 10: 'Okt', 11: 'Nov', 12: 'Des'}
        dayname = days.get(dt.strftime('%A'), dt.strftime('%A'))
        day = dt.day
        month = months.get(dt.month, dt.strftime('%b'))
        year = dt.year
        return f"{dayname} {day:02d} {month} {year}"

    now = datetime.now()
    peri = format_datetime_id(now)
    waktu = now.strftime("%H.%M")

    try:
        tags = load_tags()
    except Exception:
        tags = {}

    def tag_line(key, label):
        t = tags.get(key) or {}
        name = t.get('name','').strip()
        username = t.get('username','').strip()
        if name and username: return f"{label} : {name} ({username})\n"
        if name: return f"{label} : {name}\n"
        if username: return f"{label} : {username}\n"
        return f"{label} : \n"

    def region_line(display_name: str) -> str:
        target_key = REGION_KEY_MAP.get(display_name, display_name)
        target_val = int(target_bucket.get(target_key, 0))
        actual_val = int(counts.get(display_name, 0))
        mark = status_emoji(actual_val, target_val)
        
        shown = display_name
        if display_name == "TOLI-TOLI": shown = "TOLI - TOLI"
        elif display_name == "INNER - SULBAGTENG": shown = "INNER SULBAGTENG"
        
        diff = int(actual_val) - int(target_val)
        diff_str = f"+{diff}" if diff > 0 else str(diff)
        return f"{shown} = {actual_val} ({diff_str}){mark} \n"
    
    # Deskripsi Lengkap
    REGION_DESC = {
        "KWANDANG": "✅ HSA Marisa / Kwandang & HoTDa Kwandang  ™️",
        "LUWUK": "✅ HSA Luwuk & HoTDa Luwuk  ™️",
        "POSO": "✅ HSA Poso & HoTDa Poso  ™️",
        "GORONTALO": "✅ HSA Gorontalo & HoTDa Gorontalo  ™️",
        "MARISA": "✅ HSA Marisa & HoTDa Marisa  ™️",
        "MOROWALI": "✅ HSA Poso / Bungku & HoTDa Morowali  ™️",
        "TOLI-TOLI": "✅ HSA Toli - toli & HoTDa Toli - tolis  ™️",
        "INNER - SULBAGTENG": "✅ HSA Palu & HoTDa Inner Sulbagteng  ™️",
    }

    def region_mark(display_name: str) -> str:
        target_key = REGION_KEY_MAP.get(display_name, display_name)
        target_val = int(target_bucket.get(target_key, 0))
        actual_val = int(counts.get(display_name, 0))
        return status_emoji(actual_val, target_val)

    # Generate Baris Wilayah (Looping berdasarkan list yang sudah difilter di atas)
    region_lines_top = "".join(region_line(r) for r in display_regions_order)

    green_lines, yellow_lines, red_lines = [], [], []
    for r in display_regions_order:
        mark = region_mark(r)
        desc = REGION_DESC.get(r)
        if not desc: continue
        if mark == "🟢": green_lines.append(desc)
        elif mark == "🟡": yellow_lines.append(desc)
        else: red_lines.append(desc)

    # Siapkan CC Poso (Hanya muncul jika bukan RE)
    cc_poso = ""
    if report_type != 'RE':
        cc_poso = f"{tag_line('HSA_POSO', 'HSA Poso')}"

    caption = (
        f"REKAP {report_type} HSI INDIBIZ SEG REG / BS WITEL SULBAGTENG\n"
        f"Periode : {peri} | {waktu} WITA\n\n"
        f"Total = {total_val} {report_type}\n\n"
        f"TA / TIF GORONTALO = {ta_gorontalo} \n"
        f"TA / TIF SULTENG = {ta_sulteng} \n\n"
        f"{region_lines_top}"
        "Terimakasih ⭐️\n" + ("\n".join(green_lines) + "\n" if green_lines else "") + "\n"
        "Ditambah lagi Gassnya 💪🏻\n" + ("\n".join(yellow_lines) + "\n" if yellow_lines else "") + "\n"
        "Tetap semangat 🔥\n" + ("\n".join(red_lines) + "\n" if red_lines else "") + "\n"
        "cc : \n"
        f"{tag_line('HSA_GORONTALO', 'HSA Gorontalo')}"
        f"{tag_line('HSA_INNER_SULBAGTENG', 'HSA INNER - SULBAGTENG')}"
        f"{tag_line('HSA_KWANDANG', 'HSA Kwandang')}"
        f"{tag_line('HSA_LUWUK', 'HSA Luwuk')}"
        f"{tag_line('HSA_MARISA', 'HSA Marisa')}"
        f"{tag_line('HSA_MOROWALI', 'HSA Morowali')}"
        f"{cc_poso}" # <-- CC Poso dinamis
        f"{tag_line('HSA_TOLITOLI', 'HSA Toli-Toli')}"
        f"{tag_line('HOD_TIF', 'HoD TIF')}"
        f"{tag_line('GM_TA', 'GM TA')}"
        f"{tag_line('GM_TELKOM', 'GM TELKOM')}"
    )

    saved = context.user_data.get('laporan_saved_update', [])
    
    # Template PS tetap pakai data lengkap
    if report_type == 'PS':
        try:
            img_path = generate_ps_image_from_template(counts)
            saved = [img_path]
            context.user_data['laporan_saved_update'] = saved
        except Exception:
            saved = []

    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("📤 Share", callback_data="share_laporan_update"),
         InlineKeyboardButton("⬅️ Kembali", callback_data="back_to_menu"),
         InlineKeyboardButton("🚪 Keluar", callback_data="exit")]
    ])

    target_chat_id = update.effective_chat.id
    if update.callback_query:
        target_chat_id = update.callback_query.message.chat.id

    if saved:
        try:
            media = [InputMediaPhoto(open(p,'rb')) for p in saved[:2]]
            await context.bot.send_media_group(chat_id=target_chat_id, media=media)
            context.user_data['last_laporan_caption'] = caption
            await context.bot.send_message(chat_id=target_chat_id, text=caption, reply_markup=kb)
        except Exception:
            for p in saved[:2]:
                with open(p,'rb') as f:
                    await context.bot.send_photo(chat_id=target_chat_id, photo=f)
            context.user_data['last_laporan_caption'] = caption
            await context.bot.send_message(chat_id=target_chat_id, text=caption, reply_markup=kb)
    else:
        context.user_data['last_laporan_caption'] = caption
        await context.bot.send_message(chat_id=target_chat_id, text=caption, reply_markup=kb)

    context.user_data.pop('awaiting_laporan_seq', None)
    context.user_data.pop('laporan_seq_index', None)

async def text_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Menangani semua input teks — password dan input lainnya"""
    global BOT_PASSWORD
    
    if context.user_data.get('awaiting_group_id'):
        text = update.message.text.strip()
        try:
            gid = int(text)
            save_group_id(gid)
            context.user_data['awaiting_group_id'] = False
            await update.message.reply_text(f"✅ Group id disimpan: {gid}")
        except Exception:
            await update.message.reply_text(
                "⚠️ Format chat_id tidak valid. Pastikan hanya angka (contoh: -1001234567890)"
            )
        return

    if not context.user_data.get("authenticated"):
        password = update.message.text.strip()
        if password == BOT_PASSWORD:
            context.user_data["authenticated"] = True
            keyboard = [
                [InlineKeyboardButton("📸 Upload Target", callback_data="updte_gmbar")],
                [InlineKeyboardButton("📄 Laporan Harian", callback_data="update_laporan")],
                [InlineKeyboardButton("⚙️ Edit Group", callback_data="edit_group")],
                [InlineKeyboardButton("🚪 Keluar", callback_data="exit")]
            ]
            await update.message.reply_text(
                "✅ Autentikasi berhasil!\n\n📊 Menu Utama:",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        else:
            await update.message.reply_text("❌ Password salah. Coba lagi.")
        return

    if context.user_data.get('awaiting_new_password'):
        newpw = update.message.text.strip()
        if not newpw:
            await update.message.reply_text("⚠️ Password tidak boleh kosong. Masukkan password baru:")
            return
        ok = save_password(newpw)
        if ok:
            BOT_PASSWORD = newpw
            context.user_data['authenticated'] = False
            context.user_data['awaiting_new_password'] = False
            for k in ['waiting_image','waiting_laporan_image','collecting_laporan','update_collecting','laporan_saved_update','laporan_saved','awaiting_laporan_seq','laporan_seq_index','laporan_seq_counts','awaiting_tag_name','awaiting_tag_username','editing_tag_key','editing_tag_name_tmp','last_caption','last_laporan_caption', 'report_type']:
                context.user_data.pop(k, None)
            await update.message.reply_text("✅ Password berhasil diperbarui. Silakan masukkan password baru untuk login kembali:")
        else:
            await update.message.reply_text("❌ Gagal menyimpan password. Coba lagi.")
        return

    if context.user_data.get('awaiting_tag_name'):
        name = update.message.text.strip()
        if not name:
            await update.message.reply_text("⚠️ Nama tidak boleh kosong. Masukkan nama:")
            return
        context.user_data['awaiting_tag_name'] = False
        context.user_data['awaiting_tag_username'] = True
        context.user_data['editing_tag_name_tmp'] = name
        await update.message.reply_text("Masukkan username (contoh: @username) untuk tag ini:")
        return

    if context.user_data.get('awaiting_tag_username'):
        username = update.message.text.strip()
        key = context.user_data.get('editing_tag_key')
        name = context.user_data.get('editing_tag_name_tmp')
        if not key or not name or not username:
            await update.message.reply_text("⚠️ Data tidak lengkap. Coba lagi dari menu Edit Tag.")
            context.user_data.pop('awaiting_tag_username', None)
            context.user_data.pop('editing_tag_key', None)
            context.user_data.pop('editing_tag_name_tmp', None)
            return
        tags = load_tags()
        tags[key] = {"name": name, "username": username}
        save_tags(tags)
        context.user_data.pop('awaiting_tag_username', None)
        context.user_data.pop('editing_tag_key', None)
        context.user_data.pop('editing_tag_name_tmp', None)
        await update.message.reply_text(f"✅ Tag {key} berhasil diperbarui: {name} ({username})")
        return
    
    # ==========================================
    # INPUT SEKUENSIAL LAPORAN HARIAN (PS MANUAL)
    # ==========================================
    if context.user_data.get('awaiting_laporan_seq'):
        idx = context.user_data.get('laporan_seq_index', 0)
        regions = SEQUENTIAL_REGIONS
        if idx >= len(regions):
            context.user_data.pop('awaiting_laporan_seq', None)
            return

        text = update.message.text.strip()
        m = re.match(r"^\D*(\d+)\D*$", text)
        if not m:
            await update.message.reply_text(f"⚠️ Mohon masukkan angka untuk {regions[idx]}. Contoh: 3")
            return
        val = int(m.group(1))
        counts = context.user_data.get('laporan_seq_counts', {r:0 for r in regions})
        counts[regions[idx]] = val
        context.user_data['laporan_seq_counts'] = counts
        idx += 1
        context.user_data['laporan_seq_index'] = idx

        if idx < len(regions):
            await update.message.reply_text(f"Silakan masukkan jumlah untuk {regions[idx]}:")
            return

        # =========================
        # SELESAI INPUT MANUAL -> GENERATE REPORT
        # =========================
        await finalize_and_send_report(update, context)
        return

        # =========================
        # SELESAI INPUT SEMUA REGION
        # =========================

        report_type = context.user_data.get('report_type', 'PS') # Default PS

        ta_gorontalo = (
            counts.get('GORONTALO', 0)
            + counts.get('MARISA', 0)
            + counts.get('KWANDANG', 0)
        )

        ta_sulteng = (
            counts.get('INNER - SULBAGTENG', 0)
            + counts.get('POSO', 0)
            + counts.get('MOROWALI', 0)
            + counts.get('TOLI-TOLI', 0)
            + counts.get('LUWUK', 0)
        )
        total_val = sum(counts.values())

        def month_bucket_for(dt: datetime) -> str:
            m = dt.month
            if m in (1, 4, 7, 10):
                return "Oct"
            if m in (2, 5, 8, 11):
                return "Nov"
            return "Des"

        bucket = month_bucket_for(datetime.now())

        REGION_KEY_MAP = {
            'GORONTALO': 'GORONTALO',
            'INNER - SULBAGTENG': 'INNERPALU',
            'KWANDANG': 'KWANDANG',
            'LUWUK': 'LUWUK',
            'MARISA': 'MARISA',
            'MOROWALI': 'MOROWALI',
            'POSO': 'POSO',
            'TOLI-TOLI': 'TOLITOLI',
        }

        def status_emoji(actual: int, target: int) -> str:
            if actual <= 0:
                return "🔴"
            if actual < target:
                return "🟡"
            return "🟢"

        # Target bucket: PS ambil dari parsed_data, RE ambil dari parsed_re_data
        target_bucket = {}
        if report_type == "RE":
            try:
                target_bucket = (parsed_re_data or {}).get("Target PI Daily HSI", {}).get(bucket, {}) or {}
            except Exception:
                target_bucket = {}
        else:
            try:
                target_bucket = (parsed_data or {}).get("Target PS Daily HSI", {}).get(bucket, {}) or {}
            except Exception:
                target_bucket = {}

        def format_datetime_id(dt: datetime):
            days = {
                'Monday': 'Senin',
                'Tuesday': 'Selasa',
                'Wednesday': 'Rabu',
                'Thursday': 'Kamis',
                'Friday': 'Jumat',
                'Saturday': 'Sabtu',
                'Sunday': 'Minggu'
            }
            months = {
                1: 'Jan', 2: 'Feb', 3: 'Mar', 4: 'Apr', 5: 'Mei', 6: 'Jun',
                7: 'Jul', 8: 'Agu', 9: 'Sep', 10: 'Okt', 11: 'Nov', 12: 'Des'
            }
            dayname = days.get(dt.strftime('%A'), dt.strftime('%A'))
            day = dt.day
            month = months.get(dt.month, dt.strftime('%b'))
            year = dt.year
            return f"{dayname} {day:02d} {month} {year}"

        now = datetime.now()
        peri = format_datetime_id(now)
        waktu = now.strftime("%H.%M")

        try:
            tags = load_tags()
        except Exception:
            tags = {}

        def tag_line(key, label):
            t = tags.get(key) or {}
            name = t.get('name','').strip()
            username = t.get('username','').strip()
            if name and username:
                return f"{label} : {name} ({username})\n"
            if name:
                return f"{label} : {name}\n"
            if username:
                return f"{label} : {username}\n"
            return f"{label} : \n"

        def region_line(display_name: str) -> str:
            target_key = REGION_KEY_MAP.get(display_name, display_name)
            target_val = int(target_bucket.get(target_key, 0))
            actual_val = int(counts.get(display_name, 0))
            mark = status_emoji(actual_val, target_val)
            if display_name == "TOLI-TOLI":
                shown = "TOLI - TOLI"
            elif display_name == "INNER - SULBAGTENG":
                shown = "INNER SULBAGTENG"
            else:
                shown = display_name
            try:
                diff = int(actual_val) - int(target_val)
            except Exception:
                diff = 0
            if diff > 0:
                diff_str = f"+{diff}"
            else:
                diff_str = str(diff)
            return f"{shown} = {actual_val} ({diff_str}){mark} \n"
        
        REGION_DESC = {
            "KWANDANG": "✅ HSA Marisa / Kwandang & HoTDa Kwandang  ™️",
            "LUWUK": "✅ HSA Luwuk & HoTDa Luwuk  ™️",
            "POSO": "✅ HSA Poso & HoTDa Poso  ™️",
            "GORONTALO": "✅ HSA Gorontalo & HoTDa Gorontalo  ™️",
            "MARISA": "✅ HSA Marisa & HoTDa Marisa  ™️",
            "MOROWALI": "✅ HSA Poso / Bungku & HoTDa Morowali  ™️",
            "TOLI-TOLI": "✅ HSA Toli - toli & HoTDa Toli - tolis  ™️",
            "INNER - SULBAGTENG": "✅ HSA Palu & HoTDa Inner Sulbagteng  ™️",
        }

        def region_mark(display_name: str) -> str:
            target_key = REGION_KEY_MAP.get(display_name, display_name)
            target_val = int(target_bucket.get(target_key, 0))
            actual_val = int(counts.get(display_name, 0))
            return status_emoji(actual_val, target_val)

        display_regions_order = [
            'GORONTALO',
            'INNER - SULBAGTENG',
            'KWANDANG',
            'LUWUK',
            'MARISA',
            'MOROWALI',
            'POSO',
            'TOLI-TOLI'
        ]

        region_lines_top = "".join(region_line(r) for r in display_regions_order)

        green_lines = []
        yellow_lines = []
        red_lines = []

        for r in display_regions_order:
            mark = region_mark(r)
            desc = REGION_DESC.get(r)
            if not desc:
                continue  
            if mark == "🟢":
                green_lines.append(desc)
            elif mark == "🟡":
                yellow_lines.append(desc)
            else:
                red_lines.append(desc)

        caption = (
            f"REKAP {report_type} HSI INDIBIZ SEG REG / BS WITEL SULBAGTENG\n"
            f"Periode : {peri} | {waktu} WITA\n\n"
            f"Total = {total_val} {report_type}\n\n"
            f"TA / TIF GORONTALO = {ta_gorontalo} \n"
            f"TA / TIF SULTENG = {ta_sulteng} \n\n"
            f"{region_lines_top}"
            "Terimakasih ⭐️\n"
            + ("\n".join(green_lines) + "\n" if green_lines else "")
            + "\n"
            "Ditambah lagi Gassnya 💪🏻\n"
            + ("\n".join(yellow_lines) + "\n" if yellow_lines else "")
            + "\n"
            "Tetap semangat 🔥\n"
            + ("\n".join(red_lines) + "\n" if red_lines else "")
            + "\n"
            "cc : \n"
            f"{tag_line('HSA_GORONTALO', 'HSA Gorontalo')}"
            f"{tag_line('HSA_INNER_SULBAGTENG', 'HSA INNER - SULBAGTENG')}"
            f"{tag_line('HSA_KWANDANG', 'HSA Kwandang')}"
            f"{tag_line('HSA_LUWUK', 'HSA Luwuk')}"
            f"{tag_line('HSA_MARISA', 'HSA Marisa')}"
            f"{tag_line('HSA_MOROWALI', 'HSA Morowali')}"
            f"{tag_line('HSA_POSO', 'HSA Poso')}"
            f"{tag_line('HSA_TOLITOLI', 'HSA Toli-Toli')}"
            f"{tag_line('HOD_TIF', 'HoD TIF')}"
            f"{tag_line('GM_TA', 'GM TA')}"
            f"{tag_line('GM_TELKOM', 'GM TELKOM')}"
        )

        # =============================
        # Kirim gambar laporan:
        #   - PS : generate gambar dari template
        #   - RE : pakai 2 gambar yang sudah diupload
        # =============================
        saved = context.user_data.get('laporan_saved_update', [])

        if report_type == 'PS':
            try:
                img_path = generate_ps_image_from_template(counts)
                saved = [img_path]
                context.user_data['laporan_saved_update'] = saved
            except Exception as e:
                print(f"[laporan_seq] gagal generate template PS: {e}", flush=True)
                saved = []

        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("📤 Share", callback_data="share_laporan_update"),
             InlineKeyboardButton("⬅️ Kembali", callback_data="back_to_menu"),
             InlineKeyboardButton("🚪 Keluar", callback_data="exit")]
        ])

        if saved:
            try:
                media = [InputMediaPhoto(open(p,'rb')) for p in saved[:2]]
                await update.message.reply_media_group(media)
                context.user_data['last_laporan_caption'] = caption
                await update.message.reply_text(caption, reply_markup=kb)
            except Exception:
                for p in saved[:2]:
                    with open(p,'rb') as f:
                        await update.message.reply_photo(f)
                await update.message.reply_text(caption, reply_markup=kb)
        else:
            context.user_data['last_laporan_caption'] = caption
            await update.message.reply_text(caption, reply_markup=kb)

        context.user_data.pop('awaiting_laporan_seq', None)
        context.user_data.pop('laporan_seq_index', None)
        context.user_data.pop('laporan_seq_counts', None)
        return

# ======================================================
# BUTTON HANDLER
# ======================================================
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    global parsed_data, stored_image_path, parsed_re_data, stored_re_image_path

    if not context.user_data.get("authenticated"):
        try:
            await query.message.reply_text("⚠️ Kamu belum login. Silakan masukkan password untuk mengakses bot:")
        except Exception:
            await context.bot.send_message(chat_id=update.effective_chat.id, text="⚠️ kamu belum login. Silakan masukkan password untuk mengakses bot:")
        return

    if query.data == "update_image":
        await query.message.reply_text("📸 Kirim gambar target PS sekarang.")
        context.user_data["waiting_image"] = True

    elif query.data == "update_re_image":
        await query.message.reply_text("📸 Kirim gambar target RE sekarang.")
        context.user_data["waiting_re_image"] = True

    elif query.data == "share_target":
        group_chat_id = load_group_id()
        if not group_chat_id:
            await query.message.reply_text(
                "⚠️ Belum ada group target yang disetel. Gunakan /setgroup di grup atau /setgroup <chat_id>."
            )
            return 
        try:
            caption = context.user_data.get('last_caption', "Berikut target terbaru.")
            shared = load_shared_map()
            sent_ids = []
            if stored_image_path:
                with open(stored_image_path, "rb") as img_file:
                    sent = await context.bot.send_photo(chat_id=group_chat_id, photo=img_file, caption=caption)
                    sent_ids.append(sent.message_id)
            else:
                sent = await context.bot.send_message(chat_id=group_chat_id, text=caption)
                sent_ids.append(sent.message_id)

            shared_key = f"target:{update.effective_user.id}:{int(time.time())}"
            shared[shared_key] = {"chat_id": group_chat_id, "message_ids": sent_ids}
            save_shared_map(shared)

            kb_del = InlineKeyboardMarkup([[InlineKeyboardButton("🗑️ Hapus di Grup", callback_data=f"delete_shared:{shared_key}")]])
            await query.message.reply_text("✅ Target berhasil di-share ke grup!", reply_markup=kb_del)
        except Exception as e:
            await query.message.reply_text(f"❌ Gagal share: {e}")

    elif query.data == "share_target_re":
        group_chat_id = load_group_id()
        if not group_chat_id:
            await query.message.reply_text(
                "⚠️ Belum ada group target yang disetel. Gunakan /setgroup di grup atau /setgroup <chat_id>."
            )
            return 
        try:
            caption = context.user_data.get('last_caption', "Berikut target RE terbaru.")
            shared = load_shared_map()
            sent_ids = []
            if stored_re_image_path:
                with open(stored_re_image_path, "rb") as img_file:
                    sent = await context.bot.send_photo(chat_id=group_chat_id, photo=img_file, caption=caption)
                    sent_ids.append(sent.message_id)
            else:
                sent = await context.bot.send_message(chat_id=group_chat_id, text=caption)
                sent_ids.append(sent.message_id)

            shared_key = f"target_re:{update.effective_user.id}:{int(time.time())}"
            shared[shared_key] = {"chat_id": group_chat_id, "message_ids": sent_ids}
            save_shared_map(shared)

            kb_del = InlineKeyboardMarkup([[InlineKeyboardButton("🗑️ Hapus di Grup", callback_data=f"delete_shared:{shared_key}")]])
            await query.message.reply_text("✅ Target RE berhasil di-share ke grup!", reply_markup=kb_del)
        except Exception as e:
            await query.message.reply_text(f"❌ Gagal share: {e}")

    elif query.data == "share_laporan_update":
        saved = context.user_data.get('laporan_saved_update', [])
        if not saved or len(saved) < 1:
            await query.message.reply_text("⚠️ Tidak ada gambar laporan yang tersedia untuk di-share.")
            return
        gid = load_group_id()
        if not gid:
            await query.message.reply_text("⚠️ Belum ada group target yang disetel. Gunakan /setgroup di grup atau /setgroup <chat_id>.")
            return
        try:
            shared = load_shared_map()
            sent_ids = []
            for p in saved[:2]:
                with open(p, 'rb') as f:
                    sent = await context.bot.send_photo(chat_id=gid, photo=f)
                    sent_ids.append(sent.message_id)
            last_caption = context.user_data.get('last_laporan_caption')
            if last_caption:
                sent = await context.bot.send_message(chat_id=gid, text=last_caption)
                sent_ids.append(sent.message_id)

            shared_key = f"laporan:{update.effective_user.id}:{int(time.time())}"
            shared[shared_key] = {"chat_id": gid, "message_ids": sent_ids}
            save_shared_map(shared)

            kb_del = InlineKeyboardMarkup([[InlineKeyboardButton("🗑️ Hapus di Grup", callback_data=f"delete_shared:{shared_key}")]])
            await query.message.reply_text("✅ Laporan berhasil di-share ke grup!", reply_markup=kb_del)
        except Exception as e:
            await query.message.reply_text(f"❌ Gagal share ke grup: {e}")

    elif query.data == "back_to_menu":
        keyboard = [
            [InlineKeyboardButton("📸 Upload Target", callback_data="updte_gmbar")],
            [InlineKeyboardButton("📄 Laporan Harian", callback_data="update_laporan")],
            [InlineKeyboardButton("⚙️ Edit Group", callback_data="edit_group")],
            [InlineKeyboardButton("🚪 Keluar", callback_data="exit")],
        ]
        await query.message.reply_text("📊 Menu Utama:", reply_markup=InlineKeyboardMarkup(keyboard))

    elif query.data in ("target_month_oct", "target_month_nov", "target_month_des", "target_re_month_oct", "target_re_month_nov", "target_re_month_des"):
        is_re = query.data.startswith("target_re_")
        
        month_map = {
            "target_month_oct": "Oct",
            "target_month_nov": "Nov",
            "target_month_des": "Des",
            "target_re_month_oct": "Oct",
            "target_re_month_nov": "Nov",
            "target_re_month_des": "Des",
        }
        month = month_map.get(query.data, "Oct")

        if is_re:
            try:
                new_month = (parsed_re_data or {}).get("New Target HSI", {}).get(month, {})
            except Exception:
                new_month = {}
            try:
                re_month = (parsed_re_data or {}).get("Target PI Daily HSI", {}).get(month, {})
            except Exception:
                re_month = {}
        else:
            try:
                new_month = (parsed_data or {}).get("New Target HSI", {}).get(month, {})
            except Exception:
                new_month = {}
            try:
                ps_month = (parsed_data or {}).get("Target PS Daily HSI", {}).get(month, {})
            except Exception:
                ps_month = {}

        regions_order = [
            ("GORONTALO", "Gorontalo"),
            ("INNERPALU", "Innerpalu"),
            ("KWANDANG", "Kwandang"),
            ("LUWUK", "Luwuk"),
            ("MARISA", "Marisa"),
            ("MOROWALI", "Morowali"),
            ("POSO", "Poso"),
            ("TOLITOLI", "Tolitoli"),
        ]

        if is_re:
            title = "📈 *New Target STG RE HSI Witel Sulbagteng*"
        else:
            title = "📈 *New Target STG PS & PI HSI Witel Sulbagteng*"
        
        now = datetime.now()
        date_str = now.strftime("%d/%m/%Y")
        header_line = f"Update {date_str}"

        monthly_total = int(new_month.get("TOTAL", 0)) if isinstance(new_month, dict) else 0
        
        if is_re:
            daily_total = int(re_month.get("TOTAL", 0)) if isinstance(re_month, dict) else 0
        else:
            daily_total = int(ps_month.get("TOTAL", 0)) if isinstance(ps_month, dict) else 0

        try:
            tags = load_tags()
        except Exception:
            tags = {}

        def tag_line(key, label):
            t = tags.get(key) or {}
            name = t.get('name','').strip()
            username = t.get('username','').strip()
            if name and username:
                return f"{label} : {name} ({username})\n"
            if name:
                return f"{label} : {name}\n"
            if username:
                return f"{label} : {username}\n"
            return f"{label} : \n"

        def build_region_lines(data):
            lines = []
            for key, disp in regions_order:
                val = data.get(key, 0) if isinstance(data, dict) else 0
                try:
                    val = int(val)
                except Exception:
                    try:
                        val = int(str(val))
                    except Exception:
                        val = 0
                lines.append(f"{disp} : {val} ")
            return "\n".join(lines)

        monthly_lines = build_region_lines(new_month)
        
        if is_re:
            daily_lines = build_region_lines(re_month)
            unit = "RE"
        else:
            daily_lines = build_region_lines(ps_month)
            unit = "PS"

        caption = (
            f"{title} {header_line}\n\n"
            f"📅 Monthly Target Witel : {monthly_total} {unit}\n\n"
            f"{monthly_lines}\n\n"
            f"📅 Daily Target Witel : {daily_total} {unit}\n\n"
            f"{daily_lines}\n\n"
            "cc : \n"
            f"{tag_line('HSA_GORONTALO', 'HSA Gorontalo')}"
            f"{tag_line('HSA_INNER_SULBAGTENG', 'HSA INNER - SULBAGTENG')}"
            f"{tag_line('HSA_KWANDANG', 'HSA Kwandang')}"
            f"{tag_line('HSA_LUWUK', 'HSA Luwuk')}"
            f"{tag_line('HSA_MARISA', 'HSA Marisa')}"
            f"{tag_line('HSA_MOROWALI', 'HSA Morowali')}"
            f"{tag_line('HSA_POSO', 'HSA Poso')}"
            f"{tag_line('HSA_TOLITOLI', 'HSA Toli-Toli')}"
        )

        if is_re:
            image_path = stored_re_image_path
            share_callback = "share_target_re"
        else:
            image_path = stored_image_path
            share_callback = "share_target"
        
        if image_path and os.path.exists(image_path):
            context.user_data['last_caption'] = caption
            try:
                with open(image_path, 'rb') as f:
                    await query.message.reply_photo(f, caption=caption, reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("📤 Share", callback_data=share_callback)],
                        [InlineKeyboardButton("🔁 Kembali", callback_data="back_to_menu"), InlineKeyboardButton("🚪 Keluar", callback_data="exit")]
                    ]))
            except Exception:
                await query.message.reply_text(caption)
        else:
            context.user_data['last_caption'] = caption
            await query.message.reply_text(caption)

    elif query.data == "edit_group":
        kb = [
            [InlineKeyboardButton("✏️ Set by chat_id", callback_data="edit_set_by_id")],
            [InlineKeyboardButton("🔎 Show current", callback_data="edit_show_current")],
            [InlineKeyboardButton("✳️ Edit Password", callback_data="edit_password")],
            [InlineKeyboardButton("🏷️ Edit Tag", callback_data="edit_tag")],
            [InlineKeyboardButton("❓ Help", callback_data="edit_help")],
            [InlineKeyboardButton("🔙 Kembali", callback_data="back_to_menu")],
        ]
        await query.message.reply_text("Edit Group — pilih opsi:", reply_markup=InlineKeyboardMarkup(kb))

    elif query.data == "edit_set_by_id":
        context.user_data['awaiting_group_id'] = True
        await query.message.reply_text("Kirim chat_id grup (angka) sekarang. Contoh: -1001234567890")

    elif query.data == "edit_password":
        context.user_data['awaiting_new_password'] = True
        await query.message.reply_text("🔒 Masukkan password baru bot sekarang:")

    elif query.data == "edit_tag":
        kb = [
            [InlineKeyboardButton("Edit HoD TIF", callback_data="edit_tag_hod")],
            [InlineKeyboardButton("✳️ Edit HSA", callback_data="edit_hsa")],
            [InlineKeyboardButton("Edit GM TA", callback_data="edit_tag_gmta")],
            [InlineKeyboardButton("Edit GM TELKOM", callback_data="edit_tag_gmtelkom")],
            [InlineKeyboardButton("🔙 Kembali", callback_data="back_to_menu")],
        ]
        await query.message.reply_text("Pilih tag yang ingin diedit:", reply_markup=InlineKeyboardMarkup(kb))

    elif query.data in ("edit_tag_hod", "edit_tag_gmta", "edit_tag_gmtelkom"):
        mapping = {
            'edit_tag_hod': 'HOD_TIF',
            'edit_tag_gmta': 'GM_TA',
            'edit_tag_gmtelkom': 'GM_TELKOM'
        }
        sel = mapping.get(query.data)
        context.user_data['editing_tag_key'] = sel
        context.user_data['awaiting_tag_name'] = True
        await query.message.reply_text("Masukkan nama untuk tag (contoh: Nama Lengkap):")

    elif query.data == "edit_hsa":
        kb = [
            [InlineKeyboardButton("HSA Gorontalo", callback_data="edit_hsa_gorontalo")],
            [InlineKeyboardButton("Inner SULBAGTENG", callback_data="edit_hsa_inner")],
            [InlineKeyboardButton("HSA Kwandang", callback_data="edit_hsa_kwandang")],
            [InlineKeyboardButton("HSA Luwuk", callback_data="edit_hsa_luwuk")],
            [InlineKeyboardButton("HSA Marisa", callback_data="edit_hsa_marisa")],
            [InlineKeyboardButton("HSA Morowali", callback_data="edit_hsa_morowali")],
            [InlineKeyboardButton("HSA Poso", callback_data="edit_hsa_poso")],
            [InlineKeyboardButton("HSA Toli-toli", callback_data="edit_hsa_tolitoli")],
            [InlineKeyboardButton("🔙 Kembali", callback_data="edit_tag")],
        ]
        await query.message.reply_text("Pilih HSA yang ingin diedit:", reply_markup=InlineKeyboardMarkup(kb))

    elif query.data in (
        "edit_hsa_gorontalo", "edit_hsa_inner", "edit_hsa_kwandang", "edit_hsa_luwuk",
        "edit_hsa_marisa", "edit_hsa_morowali", "edit_hsa_poso", "edit_hsa_tolitoli"
    ):
        mapping = {
            'edit_hsa_gorontalo': 'HSA_GORONTALO',
            'edit_hsa_inner': 'HSA_INNER_SULBAGTENG',
            'edit_hsa_kwandang': 'HSA_KWANDANG',
            'edit_hsa_luwuk': 'HSA_LUWUK',
            'edit_hsa_marisa': 'HSA_MARISA',
            'edit_hsa_morowali': 'HSA_MOROWALI',
            'edit_hsa_poso': 'HSA_POSO',
            'edit_hsa_tolitoli': 'HSA_TOLITOLI',
        }
        sel = mapping.get(query.data)
        context.user_data['editing_tag_key'] = sel
        context.user_data['awaiting_tag_name'] = True
        await query.message.reply_text("Masukkan nama untuk tag HSA (contoh: Nama Lengkap):")

    elif query.data == "edit_show_current":
        gid = load_group_id()
        if gid:
            await query.message.reply_text(f"Group id saat ini: {gid}")
        else:
            await query.message.reply_text("Belum ada group id yang Diatur.")

    elif query.data == "edit_help":
        await query.message.reply_text(
            "Cara mendapatkan chat_id: tambahkan bot ke grup lalu jalankan /setgroup di dalam grup.\n"
            "Atau gunakan bot seperti @userinfobot untuk melihat chat id."
        )
    elif query.data == "updte_gmbar":
        upt = [
            [InlineKeyboardButton("📸 Target PS", callback_data="update_image")],
            [InlineKeyboardButton("📸 Target RE", callback_data="update_re_image")],
            [InlineKeyboardButton("🔙 Kembali", callback_data="back_to_menu")],
        ]
        await query.message.reply_text("Pilih jenis target yang mau di-upload:",reply_markup=InlineKeyboardMarkup(upt))

    elif query.data == "update_laporan":
        kb = [
            [InlineKeyboardButton("📄 Laporan Harian PS", callback_data="laporan_harian_ps")],
            [InlineKeyboardButton("✍🏻 Laporan Harian RE", callback_data="laporan_harian_re")],
            [InlineKeyboardButton("🔙 Kembali", callback_data="back_to_menu")],
        ]
        await query.message.reply_text("Pilih jenis laporan harian:", reply_markup=InlineKeyboardMarkup(kb))

    elif query.data == "laporan_harian_ps":
        # PS: LANGSUNG input angka (tanpa kirim 2 gambar)
        context.user_data['report_type'] = 'PS'
        context.user_data['laporan_seq_index'] = 0
        context.user_data['laporan_seq_counts'] = {r: 0 for r in SEQUENTIAL_REGIONS}
        context.user_data['awaiting_laporan_seq'] = True
        await query.message.reply_text(
            f"📄 Input Laporan Harian PS.\nSilakan masukkan jumlah untuk {SEQUENTIAL_REGIONS[0]}:"
        )

    elif query.data == "laporan_harian_re":
        # RE: Mode Otomatis (1 Gambar)
        context.user_data['waiting_laporan_re_image'] = True  
        context.user_data['report_type'] = 'RE'
        context.user_data['laporan_saved_update'] = [] 
        
        await query.message.reply_text(
            "✍🏻 Silakan kirim 1 Gambar Laporan RE"
        )

    elif query.data == "exit":
        try:
            context.user_data['authenticated'] = False
            for k in [
                'waiting_image','waiting_laporan_image','collecting_laporan','update_collecting',
                'laporan_saved_update','laporan_saved','awaiting_laporan_seq','laporan_seq_index',
                'laporan_seq_counts','awaiting_tag_name','awaiting_tag_username','editing_tag_key',
                'editing_tag_name_tmp','awaiting_new_password','awaiting_group_id','last_caption',
                'last_laporan_caption', 'report_type'
            ]:
                context.user_data.pop(k, None)
        except Exception:
            pass
        await query.message.reply_text("👋 Kamu Sudah Keluar Silahkan Masukkan Password Lagi Untuk Memulai:")

    elif query.data and query.data.startswith('delete_shared:'):
        key = query.data.split(':', 1)[1]
        shared = load_shared_map()
        info = shared.get(key)
        if not info:
            await query.message.reply_text("⚠️ Tidak menemukan record share untuk dihapus.")
            return
        chat_id = info.get('chat_id')
        msg_ids = info.get('message_ids', []) or []
        failed = []
        for mid in msg_ids:
            try:
                await context.bot.delete_message(chat_id=chat_id, message_id=mid)
            except Exception as e:
                failed.append(mid)
        if key in shared:
            shared.pop(key, None)
            save_shared_map(shared)

        if not failed:
            await query.message.reply_text("✅ Berhasil Menghapus Pesan Yang Dikirim ke Grup.")
        else:
            await query.message.reply_text(f"⚠️ Beberapa pesan gagal dihapus: {failed}")

# ======================================================
# MAIN
# ======================================================
def main():
    try:
        import importlib
        import apscheduler.util as _aps_util

        def _coerce_tz(tz=None):
            try:
                if tz is None:
                    return pytz.UTC
                pytz_tzinfo_type = getattr(pytz, 'tzinfo', type(pytz.UTC))
                if isinstance(tz, pytz_tzinfo_type):
                    return tz
            except Exception:
                pass
            return pytz.UTC

        try:
            _aps_util.get_localzone = lambda: pytz.UTC
        except Exception:
            pass
        try:
            _aps_util.astimezone = _coerce_tz
        except Exception:
            pass

        candidates = [
            'apscheduler.schedulers.base',
            'apscheduler.schedulers.asyncio',
            'apscheduler.schedulers',
        ]
        for modname in candidates:
            try:
                mod = importlib.import_module(modname)
                if hasattr(mod, 'get_localzone'):
                    try:
                        setattr(mod, 'get_localzone', lambda: pytz.UTC)
                    except Exception:
                        pass
                if hasattr(mod, 'astimezone'):
                    try:
                        setattr(mod, 'astimezone', _coerce_tz)
                    except Exception:
                        pass
            except Exception:
                pass

    except Exception as _e:
        print(f"[main] warning: could not patch apscheduler timezone helpers: {_e}", flush=True)

    BOT_TOKEN = os.getenv("BOT_TOKEN")
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN belum diset di environment variable")

    app = ApplicationBuilder().token(BOT_TOKEN).build()

    try:
        app.job_queue.scheduler.configure(timezone=pytz.UTC)
    except Exception:
        pass
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_router))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.PHOTO, handle_any_photo))
    app.add_handler(MessageHandler(filters.Document.IMAGE, handle_any_photo))

    async def setgroup_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.effective_chat and update.effective_chat.type in ("group", "supergroup") and not context.args:
            gid = update.effective_chat.id
            save_group_id(gid)
            await update.message.reply_text(f"✅ Group id otomatis disimpan: {gid}")
            return
        if not context.args:
            await update.message.reply_text("Gunakan: /setgroup <chat_id>")
            return
        try:
            gid = int(context.args[0])
            save_group_id(gid)
            await update.message.reply_text(f"✅ Group id telah disimpan: {gid}")
        except Exception:
            await update.message.reply_text("Format chat_id tidak valid.")

    async def getgroup_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
        gid = load_group_id()
        if gid:
            await update.message.reply_text(f"Group id saat ini: {gid}")
        else:
            await update.message.reply_text("Belum ada group id yang Diatur.")

    app.add_handler(CommandHandler("setgroup", setgroup_cmd))
    app.add_handler(CommandHandler("getgroupid", getgroup_cmd))
    app.run_polling()


if __name__ == "__main__":
    main()
