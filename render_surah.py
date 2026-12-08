#!/usr/bin/env python3
"""Render a complete-surah Quran short.

Differences from render.py (the old one-ayah renderer):
  * the unit of content is a whole surah (or a full ayah range), not one ayah
  * the video length equals the real recitation length (no +1.5s padding)
  * every ayah gets its own subtitle event that starts and ends with that
    ayah's audio, so the text never runs past the recitation
  * the surah name and the ayah number sit at the top, clear of TikTok's
    caption area
  * the text is checked against a second mushaf source before rendering and
    the render is refused on any mismatch or missing ayah

Usage:
  python3 render_surah.py 112
  python3 render_surah.py 94 --start 5 --end 6
  python3 render_surah.py 112 --check-only
"""
import argparse
import json
import os
import random
import re
import subprocess
import sys
import urllib.request

W, H = 1080, 1920
FONT = "Amiri"
GAP = 0.35  # breath between ayat, kept free of text
AUDIO_BASE = "https://cdn.islamic.network/quran/audio/128/ar.alafasy/{}.mp3"

CLIPS = [
    "https://cdn.pixabay.com/video/2023/08/05/174695-852018327_large.mp4",
    "https://cdn.pixabay.com/video/2023/12/09/192576-892942889_large.mp4",
    "https://cdn.pixabay.com/video/2024/03/11/203768-922186965_large.mp4",
    "https://cdn.pixabay.com/video/2024/04/17/208297_large.mp4",
    "https://cdn.pixabay.com/video/2024/04/22/209004_large.mp4",
    "https://cdn.pixabay.com/video/2024/06/11/216199_large.mp4",
    "https://cdn.pixabay.com/video/2024/07/07/219843_large.mp4",
    "https://cdn.pixabay.com/video/2024/07/08/220160_large.mp4",
    "https://cdn.pixabay.com/video/2024/08/30/228847_large.mp4",
    "https://cdn.pixabay.com/video/2025/03/12/264272_large.mp4",
    "https://cdn.pixabay.com/video/2025/03/15/264963_large.mp4",
    "https://cdn.pixabay.com/video/2025/06/13/285663_large.mp4",
    "https://cdn.pixabay.com/video/2025/08/20/298643_large.mp4",
    "https://cdn.pixabay.com/video/2025/10/04/307864_large.mp4",
    "https://cdn.pixabay.com/video/2026/10/27/385408_large.mp4",
]


# ---------------------------------------------------------------- helpers
def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "quran-renderer/2.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "quran-renderer/2.0"})
    with urllib.request.urlopen(req, timeout=180) as r, open(dest, "wb") as f:
        f.write(r.read())


def run(cmd):
    subprocess.run(cmd, check=True)


def duration_of(path):
    out = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
         "-of", "csv=p=0", path],
        check=True, capture_output=True, text=True).stdout.strip()
    return float(out)


def normalise(text):
    """Strip diacritics/pause marks and unify letter forms for comparison."""
    text = text.replace("\u0671", "\u0627").replace("\u0649", "\u064a")
    text = text.replace("\u0629", "\u0647")
    text = re.sub("[\u064b-\u0652\u0670\u06d6-\u06ed\u0640\u06dd\u08f0-\u08f2]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def speech_end(path):
    """Where the recitation actually stops in an ayah clip (trailing silence cut)."""
    proc = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", path, "-af",
         "silencedetect=noise=-40dB:d=0.25", "-f", "null", "-"],
        capture_output=True, text=True)
    dur = duration_of(path)
    starts = [float(m) for m in re.findall(r"silence_start: ([\d.]+)", proc.stderr)]
    if starts and dur - starts[-1] < 2.0:
        return min(dur, starts[-1] + 0.15)
    return dur


def ass_time(seconds):
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


# ---------------------------------------------------------------- content
def fetch_surah(number, start=None, end=None):
    data = get_json(f"https://api.alquran.cloud/v1/surah/{number}/quran-uthmani")["data"]
    name = data["name"]
    total = data["numberOfAyahs"]
    ayat = []
    for a in data["ayahs"]:
        if start and a["numberInSurah"] < start:
            continue
        if end and a["numberInSurah"] > end:
            continue
        text = a["text"]
        # alquran.cloud prepends the basmala to ayah 1; the per-ayah audio does not
        # contain it. Match on the normalised form: some surahs return "بِّسْمِ"
        # (shadda before kasra), which a raw startswith() misses.
        if a["numberInSurah"] == 1 and number not in (1, 9) and normalise(text).startswith("بسم"):
            text = text.split(" ", 4)[4]
        ayat.append({
            "num": a["numberInSurah"],
            "global": a["number"],
            "text": text,
        })
    if not ayat:
        raise SystemExit("no ayat selected")
    return name, total, ayat


def verify(number, ayat, name, total):
    """Compare every ayah with a second mushaf source. Returns list of problems."""
    problems = []
    second = get_json(
        f"https://api.quran.com/api/v4/quran/verses/uthmani?chapter_number={number}"
    )["verses"]
    by_key = {v["verse_key"]: v["text_uthmani"] for v in second}
    if len(second) != total:
        problems.append(f"عدد آيات السورة في المصدر التاني {len(second)} != {total}")
    for a in ayat:
        key = f"{number}:{a['num']}"
        other = by_key.get(key)
        if other is None:
            problems.append(f"{key}: مش موجود في المصدر التاني")
        elif normalise(other) != normalise(a["text"]):
            problems.append(f"{key}: النص مختلف\n  عندنا: {a['text']}\n  المصدر: {other}")
    nums = [a["num"] for a in ayat]
    if nums != list(range(nums[0], nums[0] + len(nums))):
        problems.append("أرقام الآيات مش متسلسلة")
    if nums[0] != 1 or nums[-1] != total:
        problems.append(f"المقطع مش السورة كاملة ({nums[0]}..{nums[-1]} من {total})")
    return problems


# ---------------------------------------------------------------- subtitles
def font_size_for(text):
    words = len(text.split())
    if words <= 6:
        return 120
    if words <= 10:
        return 104
    if words <= 14:
        return 88
    if words <= 20:
        return 74
    return 64


def build_ass(name, ayat, spans, path, video_total):
    header = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {W}\nPlayResY: {H}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        # Alignment 8 = top centre: clear of TikTok's caption and buttons
        f"Style: Head,{FONT},72,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,"
        "0,0,0,0,100,100,1,0,1,4,2,8,60,60,150,-1\n"
        f"Style: AyahNo,{FONT},50,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,"
        "0,0,0,0,100,100,1,0,1,3,1,8,60,60,260,-1\n"
        f"Style: Ayah,{FONT},96,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,"
        "0,0,0,0,100,100,1,0,1,5,2,5,80,80,60,-1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, "
        "Effect, Text\n"
    )
    lines = []
    total = video_total
    lines.append(
        f"Dialogue: 0,{ass_time(0)},{ass_time(total)},Head,,0,0,0,,{name}"
    )
    for a, (start, end, _) in zip(ayat, spans):
        fs = font_size_for(a["text"])
        lines.append(
            f"Dialogue: 0,{ass_time(start)},{ass_time(end)},AyahNo,,0,0,0,,"
            f"الآية {a['num']}"
        )
        lines.append(
            f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Ayah,,0,0,0,,"
            f"{{\\fs{fs}}}{a['text']}"
        )
    with open(path, "w", encoding="utf-8") as f:
        f.write(header + "\n".join(lines) + "\n")


# ---------------------------------------------------------------- render
def render(name, ayat, spans, workdir=".", clip_urls=None):
    os.makedirs(workdir, exist_ok=True)
    os.chdir(workdir)

    audio_files = []
    for i, a in enumerate(ayat):
        p = f"ayah{i + 1}.mp3"
        if not (os.path.exists(p) and os.path.getsize(p) > 1000):
            download(AUDIO_BASE.format(a["global"]), p)
        audio_files.append(p)

    # one continuous recitation with a short breath between ayat, plus a
    # silent tail so the last ayah is not clipped (no text is drawn over it)
    run(["ffmpeg", "-y", "-f", "lavfi", "-i",
         "anullsrc=r=44100:cl=mono", "-t", str(GAP), "-c:a", "libmp3lame",
         "-b:a", "128k", "silence.mp3"])
    with open("concat.txt", "w", encoding="utf-8") as f:
        for i, p in enumerate(audio_files):
            if i:
                f.write("file 'silence.mp3'\n")
            f.write(f"file '{p}'\n")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt",
         "-af", "apad=pad_dur=0.9", "-c:a", "aac", "-b:a", "160k", "audio.m4a"])
    total = duration_of("audio.m4a")

    build_ass(name, ayat, spans, "subs.ass", total)

    random.seed(sum(a["global"] for a in ayat))
    clips = clip_urls or random.sample(CLIPS, 3)
    paths = []
    for i, u in enumerate(clips):
        p = f"bg{i}.mp4"
        if not (os.path.exists(p) and os.path.getsize(p) > 100000):
            download(u, p)
        paths.append(p)
    durs = [duration_of(p) for p in paths]

    parts, labels = [], []
    total_bg = sum(durs)
    for i, d in enumerate(durs):
        extra = ""
        if i == len(paths) - 1 and total_bg < total:
            factor = (total - sum(durs[:-1])) / max(d, 0.1)
            extra = f"setpts={factor:.4f}*PTS,"
        parts.append(
            f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
            f"crop={W}:{H},setsar=1,fps=30,{extra}format=yuv420p[v{i}]")
        labels.append(f"[v{i}]")
    parts.append("".join(labels) + f"concat=n={len(paths)}:v=1:a=0[cat]")
    parts.append(
        "[cat]drawbox=x=0:y=0:w=iw:h=ih:color=black@0.22:t=fill,"
        "ass=subs.ass[v]")

    cmd = ["ffmpeg", "-y"]
    for p in paths:
        cmd += ["-i", p]
    cmd += ["-i", "audio.m4a",
            "-filter_complex", ";".join(parts),
            "-map", "[v]", "-map", f"{len(paths)}:a",
            "-t", f"{total:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
            "out.mp4"]
    run(cmd)
    return total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("surah", type=int)
    ap.add_argument("--start", type=int, default=None)
    ap.add_argument("--end", type=int, default=None)
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--workdir", default=".")
    ap.add_argument("--clips", default=None,
                    help="comma separated background clip URLs (default: 3 random)")
    args = ap.parse_args()
    args.workdir = os.path.abspath(args.workdir)

    name, total_ayat, ayat = fetch_surah(args.surah, args.start, args.end)
    problems = verify(args.surah, ayat, name, total_ayat)
    if problems:
        print("فشل الفحص قبل الرندر:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print(f"الفحص نجح: {name} — {len(ayat)} آية، مطابقة لمصدرين.")
    if args.check_only:
        return

    # measure each ayah's audio, then place the text on its own span
    os.makedirs(args.workdir, exist_ok=True)
    spans, t = [], 0.0
    for i, a in enumerate(ayat):
        p = os.path.join(args.workdir, f"ayah{i + 1}.mp3")
        if not (os.path.exists(p) and os.path.getsize(p) > 1000):
            download(AUDIO_BASE.format(a["global"]), p)
        d = duration_of(p)
        speech = speech_end(p)
        spans.append((t, t + speech, t + d))
        t += d + (GAP if i < len(ayat) - 1 else 0.0)
    print("مدد الآيات:", [round(s[1] - s[0], 2) for s in spans],
          "الإجمالي:", round(t, 2))

    render(name, ayat, spans, args.workdir,
           [u.strip() for u in args.clips.split(",")] if args.clips else None)
    print("تم:", os.path.join(args.workdir, "out.mp4"))

    title = f"{name} كاملة | قرآن كريم"
    desc = (f"{name} — {len(ayat)} آيات كاملة\n\n"
            "#قرآن #quran #قرآن_كريم #quranrecitation #آيات #تلاوة #اسلام #islam #fyp #اكسبلور")
    with open(os.path.join(args.workdir, "meta.txt"), "w", encoding="utf-8") as f:
        f.write(title + "\n\n" + desc + "\n")
    print("العنوان:", title)


if __name__ == "__main__":
    main()
