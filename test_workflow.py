import os
import sys
import shutil
import warnings
from pathlib import Path

# ซ่อน ResourceWarning จาก MoviePy internal
warnings.filterwarnings("ignore", category=ResourceWarning)

# บังคับ UTF-8 เพื่อให้ภาษาไทยแสดงถูกต้องใน Windows Terminal
if sys.stdout.encoding and sys.stdout.encoding.lower() != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except AttributeError:
        pass

try:
    from generator import (
        download_images_for_scenes,
        run_tts,
        find_image_for_scene,
        make_vertical_composite,
        make_video_clip
    )
except ImportError as e:
    print(f"[X] ไม่สามารถ import จาก generator.py ได้: {e}")
    sys.exit(1)


def run_test():
    print("=" * 60)
    print(" *** Mock Pipeline Test - ทดสอบระบบทุกขั้นตอน ***")
    print("=" * 60)

    assets_dir = Path("assets_test")
    output_dir = Path("output_test")

    # เคลียร์โฟลเดอร์ทดสอบเก่าทิ้งก่อน
    if assets_dir.exists():
        shutil.rmtree(assets_dir)
    if output_dir.exists():
        shutil.rmtree(output_dir)

    assets_dir.mkdir()
    output_dir.mkdir()

    # จำลองข้อมูลฉากจาก Gemini (พิกัดและคำค้นภาพสกรีนช็อต/มังงะจริง)
    mock_scenes = [
        {
            "scene_id": 1,
            "text": "สวัสดีครับทุกคน วันนี้เรามาทดสอบระบบสร้างคลิปอัตโนมัติกันเลย",
            "exact_reference": "Manga Chapter 1 / Anime Episode 1",
            "image_query": "funny anime character surprised face anime screenshot"
        },
        {
            "scene_id": 2,
            "text": "ถ้าชอบคลิปแบบนี้ อย่าลืมกดไลก์และกดติดตามเป็นกำลังใจด้วยนะครับ",
            "exact_reference": "Manga Chapter 2 / Anime Episode 2",
            "image_query": "cute cat thumbs up cartoon manga panel"
        }
    ]

    # ===============================
    # Step 1/4: ดาวน์โหลดรูปภาพ
    # ===============================
    print("\n[ขั้นที่ 1/4] ทดสอบการดาวน์โหลดรูปภาพจาก DuckDuckGo...")
    download_images_for_scenes(mock_scenes, assets_dir)

    all_ok = True
    for scene in mock_scenes:
        img_path = find_image_for_scene(scene["scene_id"], assets_dir)
        if img_path and img_path.exists():
            size_kb = img_path.stat().st_size // 1024
            print(f"   [v] ฉากที่ {scene['scene_id']}: {img_path.name} ({size_kb} KB)")
        else:
            print(f"   [X] ไม่พบไฟล์ภาพฉากที่ {scene['scene_id']}!")
            all_ok = False

    if not all_ok:
        print("\n[X] Step 1 ล้มเหลว — หยุดการทดสอบ")
        sys.exit(1)

    # ===============================
    # Step 2/4: TTS เสียงพากย์
    # ===============================
    print("\n[ขั้นที่ 2/4] ทดสอบการสร้างเสียงพากย์ด้วย Edge-TTS...")
    voice = "th-TH-NiwatNeural"
    for scene in mock_scenes:
        sid = scene["scene_id"]
        audio_path = assets_dir / f"scene_{sid}.mp3"
        print(f"   -> พากย์เสียงฉากที่ {sid}...")
        try:
            run_tts(scene["text"], audio_path, voice)
        except Exception as e:
            print(f"   [X] TTS ฉากที่ {sid} ล้มเหลว: {e}")
            sys.exit(1)

        if audio_path.exists() and audio_path.stat().st_size > 0:
            size_kb = audio_path.stat().st_size // 1024
            print(f"   [v] ฉากที่ {sid}: scene_{sid}.mp3 ({size_kb} KB)")
        else:
            print(f"   [X] ไฟล์เสียงฉากที่ {sid} ไม่ถูกสร้างหรือว่างเปล่า!")
            sys.exit(1)

    # ===============================
    # Step 3/4: Pillow Blurred Background
    # ===============================
    print("\n[ขั้นที่ 3/4] ทดสอบการประกอบภาพ Blurred Background ด้วย Pillow...")
    for scene in mock_scenes:
        sid = scene["scene_id"]
        img_path = find_image_for_scene(sid, assets_dir)
        temp_path = assets_dir / f"temp_composite_{sid}.jpg"
        ok = make_vertical_composite(img_path, temp_path)
        if ok and temp_path.exists():
            size_kb = temp_path.stat().st_size // 1024
            print(f"   [v] ฉากที่ {sid}: temp_composite_{sid}.jpg ({size_kb} KB)")
        else:
            print(f"   [X] ประกอบภาพฉากที่ {sid} ไม่สำเร็จ!")
            sys.exit(1)

    # ===============================
    # Step 4/4: MoviePy Render
    # ===============================
    print("\n[ขั้นที่ 4/4] ทดสอบการเรนเดอร์วิดีโอด้วย MoviePy...")
    for scene in mock_scenes:
        sid = scene["scene_id"]
        temp_path = assets_dir / f"temp_composite_{sid}.jpg"
        audio_path = assets_dir / f"scene_{sid}.mp3"
        output_path = output_dir / f"scene_{sid}.mp4"

        ok = make_video_clip(temp_path, audio_path, output_path)
        if ok and output_path.exists() and output_path.stat().st_size > 0:
            size_kb = output_path.stat().st_size // 1024
            print(f"   [v] ฉากที่ {sid}: scene_{sid}.mp4 ({size_kb} KB)")
        else:
            print(f"   [X] เรนเดอร์วิดีโอฉากที่ {sid} ไม่สำเร็จ!")
            sys.exit(1)

    # ล้าง temp composite files
    for scene in mock_scenes:
        p = assets_dir / f"temp_composite_{scene['scene_id']}.jpg"
        if p.exists():
            p.unlink()

    print("\n" + "=" * 60)
    print(" [v] ผ่านทุกขั้นตอน! Pipeline ทำงานสมบูรณ์ 100%")
    print(f"     ไฟล์ตัวอย่าง: {output_dir.resolve()}")
    print("=" * 60)

    # ล้างโฟลเดอร์ทดสอบหลังจบ
    shutil.rmtree(assets_dir, ignore_errors=True)
    shutil.rmtree(output_dir, ignore_errors=True)
    print("[*] ลบโฟลเดอร์ทดสอบชั่วคราวเรียบร้อย")


if __name__ == "__main__":
    run_test()
