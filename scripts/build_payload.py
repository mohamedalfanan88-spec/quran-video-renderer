import json, os, random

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

TAGS = "#قرآن #quran #قرآن_كريم #quranrecitation #آيات #تلاوة #اسلام #islam #fyp #اكسبلور"

slot = os.environ["SLOT"]
d = json.load(open("/tmp/ayah.json"))["data"]
text = d[0]["text"]
# Al-Quran Cloud prepends the basmala to ayah 1 of most surahs, but the ayah audio does not contain it.
if d[0]["numberInSurah"] == 1 and d[0]["surah"]["number"] != 1 and text.startswith("\u0628\u0650\u0633\u0652\u0645\u0650"):
    text = text.split(" ", 4)[4]
ref = d[0]["surah"]["name"] + " - الآية " + str(d[0]["numberInSurah"])
random.seed(slot)
clips = random.sample(CLIPS, 3)
title = ref + " | قرآن كريم"
desc = text + "\n\n" + ref + "\n" + TAGS

json.dump(
    {
        "text": text,
        "audio": d[1]["audio"],
        "ref": ref,
        "video_url": ",".join(clips),
        "title": title,
        "description": desc,
    },
    open("/tmp/payload.json", "w"),
    ensure_ascii=False,
)
open("meta.txt", "w").write(title + "\n\n" + desc)
print("payload ready for", ref)
