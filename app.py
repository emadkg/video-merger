import os
import subprocess
import uuid
import requests
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI()


class MergeRequest(BaseModel):
    video_url: str
    image_url: str
    audio_url: str


def download_file(url: str, path: str):
    r = requests.get(url, stream=True, timeout=60)
    r.raise_for_status()
    with open(path, "wb") as f:
        for chunk in r.iter_content(chunk_size=8192):
            f.write(chunk)


def get_duration(file_path: str) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        file_path,
    ]
    result = subprocess.run(cmd, stdout=subprocess.PIPE, text=True, check=True)
    return float(result.stdout.strip())


@app.post("/merge")
def merge_media(data: MergeRequest):
    job_id = str(uuid.uuid4())
    vid_in = f"/tmp/{job_id}_vid.mp4"
    img_in = f"/tmp/{job_id}_img.jpg"
    aud_in = f"/tmp/{job_id}_aud.wav"
    out_file = f"/tmp/{job_id}_final.mp4"

    try:
        # 1. دانلود فایل‌ها
        download_file(data.video_url, vid_in)
        download_file(data.image_url, img_in)
        download_file(data.audio_url, aud_in)

        # 2. محاسبه دقیق طول ویدیو و صدا
        vid_dur = get_duration(vid_in)
        aud_dur = get_duration(aud_in)
        img_dur = max(aud_dur - vid_dur, 1.0)
        fps = 30
        img_frames = int(img_dur * fps)

        # 3. اجرای FFmpeg: قطع صدای ویدیو + زوم آرام روی عکس + چسباندن و گذاشتن نریشن
        filter_complex = (
            f"[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,setsar=1,fps={fps}[v0];"
            f"[1:v]scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,setsar=1,"
            f"zoompan=z='min(zoom+0.0005,1.15)':d={img_frames}:"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps={fps}[v1];"
            f"[v0][v1]concat=n=2:v=1:a=0[vout]"
        )

        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            vid_in,
            "-loop",
            "1",
            "-t",
            str(img_dur),
            "-i",
            img_in,
            "-i",
            aud_in,
            "-filter_complex",
            filter_complex,
            "-map",
            "[vout]",
            "-map",
            "2:a",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-shortest",
            out_file,
        ]
        subprocess.run(cmd, check=True)

        return FileResponse(
            out_file, media_type="video/mp4", filename="final_reel.mp4"
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
