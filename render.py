#!/usr/bin/env python3
"""Render a vertical Quran Shorts video and upload it to YouTube (private).

Input: path to a JSON payload:
  text (ayah), audio (mp3 url), ref (surah - ayah label),
  video_url (optional background), title, description
Secrets (env, optional): YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN
If the YouTube secrets are missing the video is only kept as an artifact.
"""
import json
import os
import subprocess
import sys
import urllib.request
import urllib.parse

W, H = 1080, 1920
FONT = "Amiri"


def run(cmd):
    subprocess.run(cmd, check=True)


def download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "quran-renderer/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        f.write(r.read())


def ffprobe_duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
         "-of", "csv=p=0", path],
        check=True, capture_output=True, text=True).stdout.strip()
    return float(out)


def ass_time(seconds):
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def build_ass(text, duration, path, ref=""):
    # keep Quran pause marks attached to the preceding word
    raw = text.split()
    words = []
    for w in raw:
        if words and all(not c.isalpha() for c in w):
            words[-1] += " " + w
        else:
            words.append(w)
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= 3:
            chunks.append(" ".join(cur))
            cur = []
    if cur:
        chunks.append(" ".join(cur))
    # phrase-by-phrase sync: each chunk shows for a share of the audio
    # duration proportional to its length, so text follows the recitation
    weights = [max(len(c), 1) for c in chunks]
    total_w = sum(weights) or 1
    header = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {W}\nPlayResY: {H}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Ayah,{FONT},120,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,"
        "0,0,0,0,100,100,1,0,1,4,2,5,70,70,60,-1\n"
        f"Style: Ref,{FONT},48,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,"
        "0,0,0,0,100,100,1,0,1,3,1,2,40,40,70,-1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, "
        "Effect, Text\n"
    )
    lines = []
    t = 0.0
    for i, chunk in enumerate(chunks):
        d = duration * weights[i] / total_w
        lines.append(
            f"Dialogue: 0,{ass_time(t)},{ass_time(t + d)},"
            f"Ayah,,0,0,0,,{chunk}"
        )
        t += d
    if ref:
        lines.append(
            f"Dialogue: 0,{ass_time(0)},{ass_time(duration)},Ref,,0,0,0,,{ref}"
        )
    with open(path, "w", encoding="utf-8") as f:
        f.write(header + "\n".join(lines) + "\n")


def render(payload):
    download(payload["audio"], "audio.mp3")
    duration = ffprobe_duration("audio.mp3") + 1.5
    build_ass(payload["text"], duration, "subs.ass", payload.get("ref", ""))
    # video_url may be a comma-separated list of clips; they are chained
    # (never looped) to cover the audio duration. If the chain is still
    # short, the last clip is slowed down to fill the remaining time.
    video_urls = [u.strip() for u in (payload.get("video_url") or "").split(",")
                  if u.strip()]
    if video_urls:
        paths = []
        for i, u in enumerate(video_urls):
            p = f"bg{i}.mp4"
            download(u, p)
            paths.append(p)
        durs = [ffprobe_duration(p) for p in paths]
        n = len(paths)
        parts = []
        labels = []
        total = sum(durs)
        for i in range(n):
            extra = ""
            if i == n - 1 and total < duration:
                factor = (duration - sum(durs[:n - 1])) / max(durs[i], 0.1)
                extra = f"setpts={factor:.3f}*PTS,"
            parts.append(
                f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
                f"crop={W}:{H},setsar=1,fps=30,{extra}format=yuv420p[v{i}]")
            labels.append(f"[v{i}]")
        parts.append("".join(labels) + f"concat=n={n}:v=1:a=0[cat]")
        parts.append(
            "[cat]drawbox=x=0:y=0:w=iw:h=ih:color=black@0.25:t=fill,"
            "ass=subs.ass[v]")
        cmd = ["ffmpeg", "-y"]
        for p in paths:
            cmd += ["-i", p]
        cmd += ["-i", "audio.mp3",
                "-filter_complex", ";".join(parts),
                "-map", "[v]", "-map", f"{n}:a", "-t", f"{duration:.2f}",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
                "out.mp4"]
        run(cmd)
    else:
        run([
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", f"color=c=0x0b3d2e:s={W}x{H}:d={duration:.2f}",
            "-i", "audio.mp3",
            "-filter_complex", "[0:v]ass=subs.ass[v]",
            "-map", "[v]", "-map", "1:a", "-t", f"{duration:.2f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", "out.mp4",
        ])


def yt_upload(payload):
    cid = os.environ.get("YT_CLIENT_ID")
    secret = os.environ.get("YT_CLIENT_SECRET")
    refresh = os.environ.get("YT_REFRESH_TOKEN")
    if not (cid and secret and refresh):
        print("YouTube secrets missing; keeping video as artifact only.")
        return
    data = urllib.parse.urlencode({
        "client_id": cid, "client_secret": secret,
        "refresh_token": refresh, "grant_type": "refresh_token",
    }).encode()
    with urllib.request.urlopen("https://oauth2.googleapis.com/token", data) as r:
        token = json.load(r)["access_token"]
    size = os.path.getsize("out.mp4")
    meta = json.dumps({
        "snippet": {
            "title": payload["title"],
            "description": payload["description"],
            "categoryId": "27",
        },
        "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False},
    }).encode()
    req = urllib.request.Request(
        "https://www.googleapis.com/upload/youtube/v3/videos"
        "?uploadType=resumable&part=snippet,status",
        data=meta, method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(size),
        })
    with urllib.request.urlopen(req) as r:
        location = r.headers["Location"]
    with open("out.mp4", "rb") as f:
        body = f.read()
    req = urllib.request.Request(location, data=body, method="PUT",
                                 headers={"Content-Type": "video/mp4"})
    with urllib.request.urlopen(req) as r:
        resp = json.load(r)
    print("Uploaded: https://youtu.be/" + resp["id"])


def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        payload = json.load(f)
    render(payload)
    yt_upload(payload)


if __name__ == "__main__":
    main()
