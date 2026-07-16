import os
import sys
import json
import time
import asyncio
import shutil
import subprocess
import warnings
import requests
from pathlib import Path
from dotenv import load_dotenv
from PIL import Image, ImageFilter

# โหลด .env เพื่อให้ GEMINI_API_KEY พร้อมใช้งาน
load_dotenv()

# --- Fix 1: บังคับ UTF-8 บน Windows Terminal เพื่อให้ภาษาไทยแสดงถูกต้อง ---
if sys.stdout.encoding and sys.stdout.encoding.lower() != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except AttributeError:
        pass  # Python < 3.7 fallback

# --- Fix 2: ซ่อน ResourceWarning จาก MoviePy internal audio readers ---
warnings.filterwarnings("ignore", category=ResourceWarning)

# --- MoviePy import (รองรับ v1.x และ v2.x) ---
try:
    from moviepy import ImageClip, AudioFileClip
except ImportError:
    try:
        from moviepy.editor import ImageClip, AudioFileClip
    except ImportError:
        print("[X] ข้อผิดพลาด: ไม่พบไลบรารี moviepy กรุณาติดตั้งโดยใช้คำสั่ง: pip install moviepy")
        sys.exit(1)

# --- Fix 3: ใช้ ddgs แทน duckduckgo_search (package ถูกเปลี่ยนชื่อแล้ว) ---
try:
    from ddgs import DDGS
except ImportError:
    try:
        from duckduckgo_search import DDGS
    except ImportError:
        print("[X] ข้อผิดพลาด: ไม่พบไลบรารี ddgs กรุณาติดตั้งโดยใช้คำสั่ง: pip install ddgs")
        sys.exit(1)

# --- Edge-TTS import ---
try:
    import edge_tts
except ImportError:
    print("[X] ข้อผิดพลาด: ไม่พบไลบรารี edge-tts กรุณาติดตั้งโดยใช้คำสั่ง: pip install edge-tts")
    sys.exit(1)

# --- Google GenAI SDK ใหม่ ---
try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:
    print("[X] ข้อผิดพลาด: ไม่พบไลบรารี google-genai กรุณาติดตั้งโดยใช้คำสั่ง: pip install google-genai")
    sys.exit(1)


# ==============================================================
# Step 1: เขียนบทด้วย Gemini API
# ==============================================================

def perform_research(topic, feedback=""):
    """
    ใช้ Gemini API ทำการวิจัยข้อมูลเชิงลึกพร้อมระบุแหล่งอ้างอิง (Citations)
    และบันทึกผลลัพธ์ลงในไฟล์ research_notes.txt
    """
    load_dotenv(override=True)

    # รวบรวม API keys
    api_keys_to_try = []
    gemini_key = os.getenv("GEMINI_API_KEY")
    google_key = os.getenv("GOOGLE_API_KEY")
    if gemini_key:
        api_keys_to_try.append(("GEMINI_API_KEY", gemini_key))
    if google_key and google_key != gemini_key:
        api_keys_to_try.append(("GOOGLE_API_KEY", google_key))

    if not api_keys_to_try:
        print("\n[X] ข้อผิดพลาด: ไม่พบ GEMINI_API_KEY ในไฟล์ .env")
        sys.exit(1)

    models_to_try = [
        "gemini-3.1-flash-lite",
        "gemini-flash-lite-latest",
        "gemini-3-flash-preview",
        "gemini-2.0-flash-lite",
        "gemini-2.0-flash"
    ]

    prompt = f"""
คุณคือครีเอทีฟนักรีเสิร์ชข้อมูลเชิงลึกเกี่ยวกับอนิเมะ มังงะ หรือทฤษฎีที่มีการวิเคราะห์รองรับอย่างน่าเชื่อถือในกลุ่มแฟนคลับ
กรุณารีเสิร์ชข้อมูลเกี่ยวกับหัวข้อ: "{topic}" อย่างละเอียด เพื่อนำมาใช้เขียนบทและทำสคริปต์สั้นสำหรับ TikTok
ให้แบ่งเนื้อหาการรีเสิร์ชออกเป็น 4-5 ส่วน/ฉากหลัก (Scenes) ที่จะนำมาเล่าในคลิป
โดยในแต่ละฉากต้องระบุ "แหล่งอ้างอิง (Citations)" ให้ชัดเจนที่สุด (เช่น มังงะตอนที่..., อนิเมะฉาก..., บทสัมภาษณ์ SBS เล่มที่...)
พร้อมแนบ URL ลิงก์แหล่งข้อมูลจริงบนอินเทอร์เน็ตคู่ไว้ทุกฉากเสมอ (เช่น ลิงก์จาก One Piece Wiki, Fandom wiki, หรือเว็บบอร์ดวิเคราะห์ที่น่าเชื่อถือ)
เพื่อให้ผู้ใช้สามารถกดลิงก์ตามไปตรวจสอบความถูกต้องของข้อมูลดิบได้ทันที
"""

    if feedback:
        prompt += f"\n\n[คำแนะนำเพิ่มเติมจากผู้ใช้สำหรับวิจัย]:\n\"{feedback}\""

    prompt += """

รูปแบบการตอบกลับให้เขียนสรุปเป็นภาษาไทยอย่างละเอียด และแบ่งฉากดังนี้:

[ฉากที่ 1: หัวข้อฉาก]
- ข้อมูลเชิงลึก: (รายละเอียดข้อมูลบทวิเคราะห์)
- แหล่งอ้างอิง (Citations): (มังงะ/อนิเมะ/SBS พิกัดฉาก)
  URL: https://onepiece.fandom.com/wiki/... (ลิงก์จริงที่เกี่ยวข้องกับฉากนี้)

[ฉากที่ 2: หัวข้อฉาก]
...
"""

    import re
    response = None
    last_error = None

    for key_name, api_key in api_keys_to_try:
        # สร้าง client สำหรับ key นี้โดยตรง
        os.environ.pop("GOOGLE_API_KEY", None)
        os.environ.pop("GEMINI_API_KEY", None)
        client = genai.Client(api_key=api_key)

        for model_name in models_to_try:
            success = False
            for attempt in range(1, 3):
                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt
                    )
                    success = True
                    break
                except Exception as api_err:
                    err_str = str(api_err)
                    last_error = api_err

                    if ("limit: 0" in err_str or "404" in err_str
                            or "not found" in err_str.lower()
                            or "PERMISSION_DENIED" in err_str):
                        break

                    if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                        delay = 65
                        m = re.search(r'retryDelay.*?(\d+)s', err_str)
                        if m:
                            delay = int(m.group(1)) + 5
                        if attempt < 2:
                            time.sleep(delay)
                        break
                    break

            if success:
                break
        if response:
            break

    if not response:
        print("\n[X] การรีเสิร์ชข้อมูลล้มเหลวเนื่องจากปัญหา API")
        if last_error:
            raise last_error
        raise RuntimeError("ไม่สามารถเชื่อมต่อ Gemini API เพื่อรีเสิร์ชข้อมูลได้")

    research_text = response.text
    
    # บันทึกไฟล์ research_notes.txt
    try:
        with open("research_notes.txt", "w", encoding="utf-8") as f:
            f.write(research_text)
        print("[v] บันทึกผลการรีเสิร์ชลงใน 'research_notes.txt' เรียบร้อย")
    except Exception as e:
        print(f"[!] ไม่สามารถบันทึกไฟล์ research_notes.txt ได้: {e}")

    return research_text


def generate_script(topic, research_notes, feedback=""):
    """
    ใช้ Gemini API เขียนบท TikTok ภาษาไทยและแบ่งเป็น 4-5 ฉากพร้อม JSON โดยอ้างอิงจากบทวิเคราะห์การรีเสิร์ช
    ลอง GEMINI_API_KEY ก่อน ถ้าทุก model ล้มเหลวค่อยลอง GOOGLE_API_KEY
    """
    load_dotenv(override=True)

    # รวบรวม API keys
    api_keys_to_try = []
    gemini_key = os.getenv("GEMINI_API_KEY")
    google_key = os.getenv("GOOGLE_API_KEY")
    if gemini_key:
        api_keys_to_try.append(("GEMINI_API_KEY", gemini_key))
    if google_key and google_key != gemini_key:
        api_keys_to_try.append(("GOOGLE_API_KEY", google_key))

    if not api_keys_to_try:
        print("\n[X] ข้อผิดพลาด: ไม่พบ GEMINI_API_KEY ในไฟล์ .env")
        sys.exit(1)

    models_to_try = [
        "gemini-3.1-flash-lite",
        "gemini-flash-lite-latest",
        "gemini-3-flash-preview",
        "gemini-2.0-flash-lite",
        "gemini-2.0-flash"
    ]

    prompt = f"""
คุณคือครีเอทีฟเขียนบทสำหรับ TikTok สไตล์ไทยๆ โดยนำข้อมูลการรีเสิร์ชจริงมาเขียนเป็นบทพากย์ที่ตลก กวนๆ ชวนติดตาม ในหัวข้อ: "{topic}"
ความยาวโดยรวมของสคริปต์ต้องประมาณ 45 วินาทีเมื่ออ่านออกเสียง (ไม่สั้นเกินไปและไม่ยาวเกินไป)
ให้แบ่งสคริปต์นี้ออกเป็น 4-5 ฉาก (scenes) ตามข้อมูลการวิจัยด้านล่างนี้:

[ข้อมูลการรีเสิร์ชเชิงลึกและแหล่งอ้างอิง]:
{research_notes}
"""

    if feedback:
        prompt += f"""

[คำแนะนำเพิ่มเติมจากผู้ใช้สำหรับบทพูด]:
"{feedback}"
โปรดปรับปรุงสคริปต์ใหม่ตามคำแนะนำเพิ่มเติมข้างต้นนี้ด้วย
"""

    prompt += """

โปรดเขียนบทพากย์และรายละเอียดของแต่ละฉาก และส่งผลลัพธ์กลับมาในรูปแบบ JSON โครงสร้างดังนี้:
{
  "scenes": [
    {
      "scene_id": 1,
      "text": "บทพากย์ฉากที่ 1 (ภาษาไทยที่พูดแล้วตลก กวนๆ ชวนติดตาม สั้นกระชับเหมาะสำหรับ 1 ฉาก)",
      "exact_reference": "ระบุพิกัดฉากอ้างอิงในผลการรีเสิร์ชอย่างชัดเจนและถูกต้อง เช่น 'Manga Chapter 485 / Anime Episode 377' หรือ 'SBS Volume 50'",
      "image_query": "คำค้นหาภาษาอังกฤษสั้นๆ เจาะจงสำหรับซีนนั้นๆ และต้องต่อท้ายด้วยคำว่า 'anime screenshot' หรือ 'manga panel' เสมอ (เช่น 'Zoro nothing happened anime screenshot' หรือ 'Luffy punch celestial dragon manga panel')"
    }
  ]
}
"""

    import re
    response = None
    last_error = None

    for key_name, api_key in api_keys_to_try:
        print(f"\n[*] กำลังลอง API key: {key_name}...")
        # สร้าง client สำหรับ key นี้โดยตรง
        os.environ.pop("GOOGLE_API_KEY", None)
        os.environ.pop("GEMINI_API_KEY", None)
        client = genai.Client(api_key=api_key)

        for model_name in models_to_try:
            print(f"    -> โมเดล: {model_name}...")
            success = False

            for attempt in range(1, 3):  # ลองสูงสุด 2 ครั้งต่อโมเดล
                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=genai_types.GenerateContentConfig(
                            response_mime_type="application/json"
                        )
                    )
                    success = True
                    break
                except Exception as api_err:
                    err_str = str(api_err)
                    last_error = api_err

                    # โมเดลนี้ถูกปิด หรือไม่มีสิทธิ์ → เปลี่ยนโมเดลทันที
                    if ("limit: 0" in err_str or "404" in err_str
                            or "not found" in err_str.lower()
                            or "PERMISSION_DENIED" in err_str):
                        print(f"       [!] ไม่รองรับหรือโควตา 0 → ข้าม")
                        break

                    # Rate limit ชั่วคราว → รอแล้วลองใหม่
                    if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                        delay = 65
                        m = re.search(r'retryDelay.*?(\d+)s', err_str)
                        if m:
                            delay = int(m.group(1)) + 5
                        if attempt < 2:
                            print(f"       [!] Rate limit → รอ {delay} วินาที...")
                            time.sleep(delay)
                        else:
                            print(f"       [!] Rate limit ยังคงอยู่ → ข้าม")
                        break

                    # ข้อผิดพลาดอื่น → เปลี่ยนโมเดล
                    print(f"       [X] ข้อผิดพลาด: {api_err}")
                    break

            if success:
                print(f"    [v] สำเร็จ! ใช้ {key_name} + {model_name}")
                break

        if response:
            break  # ได้ response แล้ว หยุดลอง key อื่น

    if not response:
        print("\n[X] ทุก API key และโมเดลทำงานล้มเหลวทั้งหมด")
        if last_error:
            raise last_error
        raise RuntimeError("ไม่สามารถเชื่อมต่อ Gemini API ได้")

    try:
        data = json.loads(response.text)
        return data.get("scenes", [])
    except json.JSONDecodeError as e:
        print("[X] เกิดข้อผิดพลาดในการแปลงรูปแบบ JSON จาก Gemini API:", e)
        print("ข้อมูลที่ได้รับ:", response.text)
        raise e


# ==============================================================
# Step 2: ดาวน์โหลดรูปภาพผ่าน DuckDuckGo / DDGS
# ==============================================================

def create_placeholder_image(path):
    """สร้างภาพพื้นหลังสีเทาเข้มเพื่อใช้แทนกรณีดาวน์โหลดไม่สำเร็จ"""
    img = Image.new("RGB", (1080, 1920), color=(30, 30, 30))
    img.save(path)


def download_images_for_scenes(scenes, assets_dir):
    """
    ค้นหาและดาวน์โหลดรูปภาพจาก DuckDuckGo ตามคำค้นหาของแต่ละฉาก
    หากพบปัญหาเครือข่าย/Timeout จะพยายามดัดแปลงคำค้นหาให้สั้นลงและดาวน์โหลดใหม่
    หากค้นหาไม่สำเร็จจริงๆ จะปล่อยว่างไว้ (ไม่สร้าง placeholder ในโฟลเดอร์) เพื่อให้ผู้ใช้นำรูปมาวางเองได้ง่ายขึ้น
    """
    for i, scene in enumerate(scenes):
        scene_id = scene["scene_id"]
        original_query = scene["image_query"]
        dest_path = assets_dir / f"scene_{scene_id}.jpg"

        # เคลียร์ไฟล์เก่าถ้ามีค้าง
        if dest_path.exists():
            try:
                dest_path.unlink()
            except Exception:
                pass

        print(f"-> กำลังค้นหารูปสำหรับฉากที่ {scene_id} [คำค้นหา: '{original_query}']...")
        success = False

        # คำค้นหาสำรองที่จะลองในกรณีหมดเวลา (timeout) หรือไม่เจอภาพ
        words = original_query.split()
        simplified_query = " ".join(words[:4]) if len(words) > 4 else f"{original_query} photo"
        short_query = " ".join(words[:2]) if len(words) > 2 else original_query

        queries_to_try = [original_query, simplified_query, short_query]

        for q_idx, query in enumerate(queries_to_try):
            if success:
                break
            
            # หลีกเลี่ยง rate limit
            time.sleep(2.5)
            
            if q_idx > 0:
                print(f"   [!] ลองค้นหาใหม่ฉากที่ {scene_id} ด้วยคำอื่น: '{query}'...")

            try:
                with DDGS() as ddgs:
                    results = list(ddgs.images(query, max_results=8))

                if not results:
                    continue

                for r in results:
                    img_url = r.get("image")
                    if not img_url:
                        continue
                    try:
                        headers = {
                            "User-Agent": (
                                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                "AppleWebKit/537.36 (KHTML, like Gecko) "
                                "Chrome/120.0.0.0 Safari/537.36"
                            )
                        }
                        resp = requests.get(img_url, headers=headers, timeout=8, stream=True)
                        if resp.status_code == 200 and "image" in resp.headers.get("content-type", "").lower():
                            with open(dest_path, "wb") as f:
                                resp.raw.decode_content = True
                                shutil.copyfileobj(resp.raw, f)

                            # ตรวจสอบความถูกต้องของไฟล์รูปภาพ
                            with Image.open(dest_path) as img_check:
                                img_check.verify()

                            print(f"   [v] ดาวน์โหลดสำเร็จ: assets/scene_{scene_id}.jpg")
                            success = True
                            break
                    except Exception:
                        if dest_path.exists():
                            try:
                                dest_path.unlink()
                            except Exception:
                                pass
                        continue

            except Exception as e:
                # บันทึก Error ล็อกย่อไว้ และข้ามไปลอง query ถัดไป
                err_msg = str(e)
                short_err = err_msg[:120] + "..." if len(err_msg) > 120 else err_msg
                print(f"   [!] ค้นหาด้วยคำนี้ล้มเหลว (ลองรอบถัดไป): {short_err}")
                continue

        if not success:
            print(f"   [!] ไม่สามารถค้นหา/ดาวน์โหลดรูปฉากที่ {scene_id} ได้โดยอัตโนมัติ")
            print(f"       -> สามารถหาเซฟรูปภาพมาวางเองในชื่อ assets/scene_{scene_id}.jpg (หรือ .png) ได้")


# ==============================================================
# Utilities
# ==============================================================

def open_folder(folder_path):
    """เปิดโฟลเดอร์โดยอัตโนมัติตามระบบปฏิบัติการ"""
    path = Path(folder_path).resolve()
    try:
        if sys.platform == "win32":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.run(["open", str(path)])
        else:
            subprocess.run(["xdg-open", str(path)])
    except Exception as e:
        print(f"[!] ไม่สามารถเปิดโฟลเดอร์อัตโนมัติ: {e}")
        print(f"    กรุณาเปิดด้วยตนเองที่: {path}")


def run_tts(text, output_file, voice):
    """แปลงบทพูดภาษาไทยเป็น MP3 ด้วย Edge-TTS"""
    async def _synthesize():
        communicate = edge_tts.Communicate(text, voice)
        await communicate.save(str(output_file))

    asyncio.run(_synthesize())


def find_image_for_scene(scene_id, assets_dir):
    """
    ค้นหาไฟล์รูปภาพในโฟลเดอร์ assets
    รองรับ .jpg .jpeg .png .webp .bmp ทั้ง lowercase และ uppercase
    """
    for ext in [".jpg", ".jpeg", ".png", ".webp", ".bmp"]:
        for variant in [ext, ext.upper()]:
            p = assets_dir / f"scene_{scene_id}{variant}"
            if p.exists():
                return p

    # fallback: ค้นหาจากชื่อ stem
    for f in assets_dir.iterdir():
        if f.is_file() and f.stem.lower() == f"scene_{scene_id}":
            return f

    return None


# ==============================================================
# Step 3-5: ประกอบร่างวิดีโอ
# ==============================================================

def make_vertical_composite(image_path, temp_output_path, target_w=1080, target_h=1920):
    """
    ประกอบภาพแนวตั้ง 1080x1920 พร้อม Blurred Background
    ไม่ว่าภาพต้นฉบับจะเป็นแนวตั้ง แนวนอน หรือสัดส่วนอื่น ก็ไม่ยืดเบี้ยว
    """
    try:
        with Image.open(image_path) as raw:
            img = raw.convert("RGB")

        img_w, img_h = img.size
        ar = img_w / img_h
        target_ar = target_w / target_h

        # --- พื้นหลังเบลอ ---
        if ar > target_ar:
            bg_h = target_h
            bg_w = int(target_h * ar)
        else:
            bg_w = target_w
            bg_h = int(target_w / ar)

        bg = img.resize((bg_w, bg_h), Image.Resampling.LANCZOS)
        left = (bg_w - target_w) // 2
        top = (bg_h - target_h) // 2
        bg = bg.crop((left, top, left + target_w, top + target_h))
        bg = bg.filter(ImageFilter.GaussianBlur(radius=60))

        # --- ภาพหลักตรงกลาง ---
        scale = min(target_w / img_w, target_h / img_h)
        fg_w = int(img_w * scale)
        fg_h = int(img_h * scale)
        fg = img.resize((fg_w, fg_h), Image.Resampling.LANCZOS)

        paste_x = (target_w - fg_w) // 2
        paste_y = (target_h - fg_h) // 2
        bg.paste(fg, (paste_x, paste_y))

        bg.save(temp_output_path, "JPEG", quality=95)
        return True

    except Exception as e:
        print(f"[X] เกิดข้อผิดพลาดในการประกอบภาพ {image_path}: {e}")
        return False


def make_video_clip(composite_image_path, audio_path, output_video_path):
    """
    รวมภาพ + เสียงเป็นวิดีโอ MP4 แนวตั้ง 1080x1920 โดยใช้ MoviePy
    ความยาววิดีโอ = ความยาวเสียงพากย์เป๊ะๆ ไม่มี subtitle
    Fix: รองรับ MoviePy v1.x (set_*) และ v2.x (with_*)
    """
    audio = None
    video = None
    try:
        audio = AudioFileClip(str(audio_path))
        duration = audio.duration

        video = ImageClip(str(composite_image_path))
        # รองรับทั้ง 2 version
        if hasattr(video, "with_duration"):
            video = video.with_duration(duration)
            video = video.with_audio(audio)
        else:
            video = video.set_duration(duration)
            video = video.set_audio(audio)

        print(f"-> กำลังเรนเดอร์: {output_video_path.name} (ความยาว {duration:.2f} วินาที)...")

        temp_audio_file = str(output_video_path.parent / f"_tmp_audio_{output_video_path.stem}.m4a")
        video.write_videofile(
            str(output_video_path),
            fps=24,
            codec="libx264",
            audio_codec="aac",
            temp_audiofile=temp_audio_file,
            remove_temp=True,
            logger=None,
        )
        print(f"[v] เรนเดอร์เสร็จ -> {output_video_path.name}")
        return True

    except Exception as e:
        print(f"[X] เกิดข้อผิดพลาดในการเรนเดอร์ {output_video_path.name}: {e}")
        return False

    finally:
        # Fix: ปิด resource ให้ครบเพื่อหยุด ResourceWarning จาก MoviePy
        try:
            if video is not None:
                video.close()
        except Exception:
            pass
        try:
            if audio is not None:
                audio.close()
        except Exception:
            pass


# ==============================================================
# Helper: Granular Revision Helpers
# ==============================================================

def _revise_single_scene_text(scene, research_notes, topic):
    """
    ส่งบทพากย์ฉากเดียวไปให้ Gemini แก้ไขตามทิศทางที่ผู้ใช้กำหนด
    คืนค่า text ใหม่ หรือ text เดิมถ้าแก้ไขไม่สำเร็จ
    """
    load_dotenv(override=True)
    import re

    api_keys_to_try = []
    gemini_key = os.getenv("GEMINI_API_KEY")
    google_key = os.getenv("GOOGLE_API_KEY")
    if gemini_key:
        api_keys_to_try.append(("GEMINI_API_KEY", gemini_key))
    if google_key and google_key != gemini_key:
        api_keys_to_try.append(("GOOGLE_API_KEY", google_key))

    if not api_keys_to_try:
        print("[X] ไม่พบ API key — ไม่สามารถแก้บทได้")
        return scene["text"]

    models_to_try = [
        "gemini-3.1-flash-lite",
        "gemini-flash-lite-latest",
        "gemini-2.0-flash-lite",
        "gemini-2.0-flash",
    ]

    sys.stdout.flush()
    direction = input(
        f"\n> ต้องการให้ Gemini แก้บทฉากที่ {scene['scene_id']} อย่างไร?\n  "
        f"(เช่น 'ตลกกว่านี้', 'สั้นกระชับกว่านี้', 'เป็นทางการกว่านี้')\n> "
    ).strip()
    if not direction:
        print("[!] ไม่ได้ระบุทิศทาง → คงบทเดิมไว้")
        return scene["text"]

    prompt = f"""คุณคือครีเอทีฟเขียนบท TikTok ภาษาไทย
หัวข้อคลิป: "{topic}"
ข้อมูลอ้างอิงฉากนี้: {scene.get("exact_reference", "ไม่ระบุ")}
บทพากย์เดิม: "{scene["text"]}"

ผู้ใช้ต้องการให้แก้ไขบทนี้โดย: "{direction}"

โปรดเขียนบทพากย์ใหม่ให้เหมาะกับ TikTok (ภาษาไทย ตลก กวนๆ ชวนติดตาม)
ความยาวใกล้เคียงเดิม ห้ามเปลี่ยนข้อเท็จจริงหรือเนื้อหาหลัก
ตอบกลับมาเป็นบทพากย์ใหม่ข้อความเดียว ไม่ต้องมีคำอธิบาย"""

    response = None
    for key_name, api_key in api_keys_to_try:
        client = genai.Client(api_key=api_key)
        for model_name in models_to_try:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt
                )
                break
            except Exception as e:
                err_str = str(e)
                if ("limit: 0" in err_str or "404" in err_str
                        or "not found" in err_str.lower()
                        or "PERMISSION_DENIED" in err_str):
                    continue
                continue
        if response:
            break

    if not response:
        print("[X] แก้ไขบทล้มเหลว → คงบทเดิมไว้")
        return scene["text"]

    new_text = response.text.strip().strip('"').strip("'")
    print(f"[v] บทใหม่ฉากที่ {scene['scene_id']}: {new_text[:80]}...")
    return new_text


def _print_scenes_summary(scenes, assets_dir):
    """แสดงสรุปสถานะทุกฉากบน Terminal"""
    print("\n" + "=" * 60)
    print("   [สรุปสถานะปัจจุบันทุกฉาก]")
    print("=" * 60)
    for scene in scenes:
        sid = scene["scene_id"]
        img_path = find_image_for_scene(sid, assets_dir)
        img_status = f"assets/{img_path.name}" if img_path else "[!] ไม่มีภาพ"
        print(f"\n[ฉากที่ {sid}]")
        print(f"   บทพากย์   : {scene['text']}")
        print(f"   พิกัดฉาก  : {scene.get('exact_reference', 'ไม่ระบุ')}")
        print(f"   คำค้นภาพ  : {scene['image_query']}")
        print(f"   ไฟล์ภาพ   : {img_status}")
        print("-" * 50)


def _interactive_revision_menu(scenes, assets_dir, topic, research_notes):
    """
    Loop Menu สำหรับตรวจทานและแก้ไขฉากแบบ Granular
    รองรับ: y (อนุมัติ), t [n] (แก้บทฉากนั้น), i [n] (เปลี่ยนภาพฉากนั้น), r (สร้างใหม่ทั้งหมด)
    คืนค่า: 'y' หรือ 'r'
    """
    while True:
        _print_scenes_summary(scenes, assets_dir)

        print("\n" + "─" * 60)
        print("  คำสั่งที่ใช้ได้:")
        print("    y           → อนุมัติทั้งหมด เริ่มเรนเดอร์วิดีโอ")
        print("    t [เลขฉาก]  → แก้ไขบทพากย์เฉพาะฉากนั้น  เช่น: t 2")
        print("    i [เลขฉาก]  → เปลี่ยนภาพเฉพาะฉากนั้น    เช่น: i 3")
        print("    r           → ล้างทิ้ง เขียนบทใหม่ทั้งหมดตั้งแต่แรก")
        print("─" * 60)

        sys.stdout.flush()
        raw = input("> คำสั่ง: ").strip()
        if not raw:
            continue

        parts = raw.lower().split()
        cmd = parts[0]

        # --- y: อนุมัติ ---
        if cmd == "y":
            return "y"

        # --- r: สร้างใหม่ทั้งหมด ---
        if cmd == "r":
            return "r"

        # --- t [n]: แก้บทพากย์เฉพาะฉาก ---
        if cmd == "t":
            if len(parts) < 2 or not parts[1].isdigit():
                print("[X] รูปแบบไม่ถูกต้อง ตัวอย่าง: t 2")
                continue
            target_id = int(parts[1])
            target_scene = next((s for s in scenes if s["scene_id"] == target_id), None)
            if not target_scene:
                print(f"[X] ไม่พบฉากที่ {target_id} กรุณาตรวจสอบเลขฉากอีกครั้ง")
                continue
            new_text = _revise_single_scene_text(target_scene, research_notes, topic)
            target_scene["text"] = new_text  # แก้ไข state ตรงๆ
            print(f"[v] อัปเดตบทฉากที่ {target_id} เรียบร้อย")
            continue

        # --- i [n]: เปลี่ยนภาพเฉพาะฉาก ---
        if cmd == "i":
            if len(parts) < 2 or not parts[1].isdigit():
                print("[X] รูปแบบไม่ถูกต้อง ตัวอย่าง: i 3")
                continue
            target_id = int(parts[1])
            target_scene = next((s for s in scenes if s["scene_id"] == target_id), None)
            if not target_scene:
                print(f"[X] ไม่พบฉากที่ {target_id}")
                continue

            sys.stdout.flush()
            new_query = input(
                f"\n> กรอกคีย์เวิร์ดค้นหาภาพใหม่สำหรับฉากที่ {target_id}\n"
                f"  (คำค้นเดิม: '{target_scene['image_query']}')\n"
                f"  (กด Enter เพื่อใช้คำค้นเดิม): "
            ).strip()

            if not new_query:
                new_query = target_scene["image_query"]
            else:
                # บังคับให้มีคำ anime screenshot / manga panel ต่อท้าย
                kw = new_query.lower()
                if "anime screenshot" not in kw and "manga panel" not in kw:
                    new_query += " anime screenshot"
                target_scene["image_query"] = new_query

            print(f"\n[*] กำลังดาวน์โหลดภาพใหม่ฉากที่ {target_id} [คำค้นหา: '{new_query}']...")

            # ลบภาพเก่าของฉากนี้
            dest_path = assets_dir / f"scene_{target_id}.jpg"
            for ext in [".jpg", ".jpeg", ".png", ".webp", ".bmp"]:
                p = assets_dir / f"scene_{target_id}{ext}"
                if p.exists():
                    try:
                        p.unlink()
                    except Exception:
                        pass

            # ดาวน์โหลดภาพใหม่เฉพาะฉากนั้น
            download_images_for_scenes([target_scene], assets_dir)
            print(f"[v] อัปเดตภาพฉากที่ {target_id} เรียบร้อย")
            continue

        print(f"[X] ไม่รู้จักคำสั่ง '{raw}' — ลองใหม่อีกครั้ง")


# ==============================================================
# Main Flow
# ==============================================================

def main():
    print("=" * 60)
    print(" *** ยินดีต้อนรับสู่ระบบผลิตคลิป TikTok อัตโนมัติ ***")
    print(" ***       Modular Scene Video Generator              ***")
    print("=" * 60)

    assets_dir = Path("assets")
    output_dir = Path("output")
    assets_dir.mkdir(exist_ok=True)
    output_dir.mkdir(exist_ok=True)

    # Fix: เพิ่ม flush ก่อน input ทุกครั้งเพื่อป้องกัน prompt ไม่แสดงบน Windows
    # เลือกเสียงพากย์
    print("\nเลือกผู้พากย์เสียงภาษาไทย (Edge-TTS):")
    print("  1) นิวัฒน์ [ชาย] - th-TH-NiwatNeural   (แนะนำ: ตลก กวนๆ)")
    print("  2) เปรมวดี [หญิง] - th-TH-PremwadeeNeural (แนะนำ: เล่าเรื่อง นุ่มนวล)")
    sys.stdout.flush()
    voice_choice = input("เลือกหมายเลข (กด Enter = ใช้เสียงนิวัฒน์): ").strip()
    voice = "th-TH-PremwadeeNeural" if voice_choice == "2" else "th-TH-NiwatNeural"
    print(f"[*] ใช้เสียง: {voice}")
    sys.stdout.flush()

    # รับหัวข้อ
    sys.stdout.flush()
    topic = input("\nป้อนหัวข้อ/ไอเดียคลิป (เช่น 'สถิติการหลงทางของโซโร'): ").strip()
    if not topic:
        print("[X] ข้อผิดพลาด: หัวข้อต้องไม่ว่างเปล่า")
        return

    scenes = []
    feedback = ""
    while True:
        # --- Step 0: รีเสิร์ชข้อมูลเชิงลึก ---
        if feedback:
            print(f"\n[ขั้นตอนที่ 0] กำลังให้ Gemini ทำการรีเสิร์ชข้อมูลใหม่ตามคำแนะนำเพิ่มเติม...")
        else:
            print(f"\n[ขั้นตอนที่ 0] กำลังให้ Gemini ทำการรีเสิร์ชข้อมูลเชิงลึกสำหรับหัวข้อ: '{topic}'...")
        try:
            research_notes = perform_research(topic, feedback=feedback)
        except Exception as e:
            print(f"[X] เกิดข้อผิดพลาดในขั้นตอนรีเสิร์ช: {e}")
            return

        # --- Step 1: Gemini เขียนบท ---
        if feedback:
            print(f"\n[ขั้นตอนที่ 1] กำลังให้ Gemini ปรับปรุงบทตามคำแนะนำเพิ่มเติม...")
        else:
            print(f"\n[ขั้นตอนที่ 1] กำลังให้ Gemini เขียนบทสำหรับหัวข้อ: '{topic}'...")
        try:
            scenes = generate_script(topic, research_notes, feedback=feedback)
            if not scenes:
                print("[X] Gemini ไม่ส่งข้อมูลฉากกลับมา ลองใหม่...")
                return
            print(f"[v] ได้รับบทแล้ว ({len(scenes)} ฉากย่อย)")
        except Exception as e:
            print(f"[X] เกิดข้อผิดพลาดในขั้นตอนเขียนบท: {e}")
            return

        # --- Step 2: ดาวน์โหลดภาพ ---
        print(f"\n[ขั้นตอนที่ 2] กำลังค้นหาและดาวน์โหลดรูปภาพ...")
        download_images_for_scenes(scenes, assets_dir)

        # --- Step 3: Human-in-the-Loop (Interactive Revision Menu) ---
        print("\n" + "=" * 60)
        print("   [ขั้นตอนที่ 3] หยุดตรวจงาน - Human-in-the-Loop")
        print("=" * 60)
        print(f"\nหัวข้อคลิป: {topic}")
        print("[*] กำลังเปิดโฟลเดอร์ /assets ให้ตรวจเช็กรูปภาพ...")
        open_folder(assets_dir)


        # --- Interactive Revision Menu ---
        choice = _interactive_revision_menu(scenes, assets_dir, topic, research_notes)

        if choice == "y":
            break
        elif choice == "r":
            # แก้บทใหม่ทั้งหมด (Fallback)
            sys.stdout.flush()
            print("\nป้อนคำแนะนำเพิ่มเติมเพื่อให้ Gemini ปรับปรุงบทพูดและการวิจัย:")
            print("  (เช่น 'ขอให้บทตลกและกวนๆ กว่านี้อีก', 'เน้นฉากหลงทางเยอะๆ', 'ใช้คำพูดวัยรุ่น')")
            feedback = input("> คำแนะนำเพิ่มเติม (หรือกด Enter เพื่อสุ่มสร้างบทใหม่ปกติ): ").strip()

            print("\n[*] กำลังลบภาพเก่าเพื่อเริ่มเขียนบทใหม่...")
            for f in assets_dir.iterdir():
                if f.is_file() and f.stem.lower().startswith("scene_"):
                    try:
                        f.unlink()
                    except Exception:
                        pass

    # --- Step 4: TTS ---
    print(f"\n[ขั้นตอนที่ 4] กำลังแปลงบทพากย์เป็นเสียงด้วย Edge-TTS...")
    for scene in scenes:
        sid = scene["scene_id"]
        audio_path = assets_dir / f"scene_{sid}.mp3"
        print(f"-> พากย์เสียงฉากที่ {sid}...")
        try:
            run_tts(scene["text"], audio_path, voice)
            size_kb = audio_path.stat().st_size // 1024
            print(f"   [v] บันทึกเสียงสำเร็จ: scene_{sid}.mp3 ({size_kb} KB)")
        except Exception as e:
            print(f"   [X] ข้อผิดพลาดในการสร้างเสียงฉากที่ {sid}: {e}")
            return

    # --- Step 5: Render ---
    print(f"\n[ขั้นตอนที่ 5] เริ่มเรนเดอร์วิดีโอแยกฉาก 1080x1920 (9:16)...")
    success_count = 0

    for scene in scenes:
        sid = scene["scene_id"]
        audio_path = assets_dir / f"scene_{sid}.mp3"
        image_path = find_image_for_scene(sid, assets_dir)

        # หากไม่มีรูปภาพจริงๆ ให้สร้างภาพสีเทาเข้ม (placeholder) ขึ้นมาในรอบนี้เพื่อให้ไม่ติดขัด
        if not image_path:
            fallback_image = assets_dir / f"scene_{sid}.jpg"
            print(f"[!] ไม่พบรูปภาพสำหรับฉากที่ {sid} -> ระบบจะสร้างภาพสีเทาเข้มแทนโดยอัตโนมัติ")
            create_placeholder_image(fallback_image)
            image_path = fallback_image

        if not audio_path.exists():
            print(f"[X] ไม่พบไฟล์เสียงฉากที่ {sid} (ข้ามฉากนี้)")
            continue

        temp_composite = assets_dir / f"_tmp_composite_{sid}.jpg"
        if not make_vertical_composite(image_path, temp_composite):
            print(f"[X] ไม่สามารถประกอบภาพฉากที่ {sid} ได้ (ข้ามฉากนี้)")
            continue

        output_path = output_dir / f"scene_{sid}.mp4"
        ok = make_video_clip(temp_composite, audio_path, output_path)

        if temp_composite.exists():
            temp_composite.unlink()

        if ok:
            success_count += 1

    print("\n" + "=" * 60)
    print(f" [v] เสร็จสมบูรณ์! เรนเดอร์สำเร็จ {success_count}/{len(scenes)} ฉากย่อย")
    print(f"     ไฟล์วิดีโออยู่ที่: {output_dir.resolve()}")
    print("=" * 60)
    open_folder(output_dir)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[!] หยุดการทำงานโดยผู้ใช้")
        sys.exit(0)
