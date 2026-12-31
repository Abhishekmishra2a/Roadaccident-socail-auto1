import os
import json
import time
import textwrap
import feedparser
import requests
from datetime import datetime
from google import genai
from PIL import Image, ImageDraw, ImageFont

# ---------------- CONFIG ----------------
HISTORY_FILE = "history.json"
LOGO_FILE = "roadaccidents_logo.png"
POSTER_FILE = "poster.png"
WEBSITE_URL = "https://roadaccidents.in/"
DASHBOARD_URL = "https://roadaccidents.in/dashboard"
LINKEDIN_URL = "https://www.linkedin.com/company/roadaccidents"
X_HANDLE = "@IN_RoadAccident"
INSTAGRAM_HANDLE = "@roadaccidents.in"

RSS_FEEDS = [
    "https://news.google.com/rss/search?q=road+accident+India+OR+highway+crash+India&hl=en-IN&gl=IN&ceid=IN:en",
    "https://news.google.com/rss/search?q=NHAI+road+safety+India+OR+traffic+accident+death+India&hl=en-IN&gl=IN&ceid=IN:en",
    "https://news.google.com/rss/search?q=MoRTH+road+safety+OR+pedestrian+accident+India&hl=en-IN&gl=IN&ceid=IN:en",
]

SOURCE_HANDLES = {
    "ani": "@ANI",
    "pti": "@PTI_News",
    "times of india": "@timesofindia",
    "hindustan times": "@htTweets",
    "indian express": "@IndianExpress",
    "ndtv": "@ndtv",
    "india today": "@IndiaToday",
    "economic times": "@EconomicTimes",
    "the hindu": "@the_hindu",
    "livemint": "@livemint",
    "mint": "@livemint",
    "news18": "@CNNnews18",
    "zee news": "@ZeeNews",
    "aaj tak": "@aajtak",
    "abp": "@ABPNews",
}

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]


# ---------------- HELPERS ----------------
def load_history():
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_history(history):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history[-200:], f, indent=2, ensure_ascii=False)


def detect_source_handle(title, source_obj=None):
    source_name = ""
    if source_obj and hasattr(source_obj, "title"):
        source_name = source_obj.title
    elif " - " in title:
        source_name = title.rsplit(" - ", 1)[-1]

    low = source_name.lower()
    for key, handle in SOURCE_HANDLES.items():
        if key in low:
            return source_name.strip(), handle
    return source_name.strip() or "News Desk", ""


def fetch_latest_news(history):
    seen_links = {item.get("link") for item in history if isinstance(item, dict)}
    seen_titles = {item.get("title", "").lower().strip() for item in history if isinstance(item, dict)}

    for url in RSS_FEEDS:
        feed = feedparser.parse(url)
        for entry in feed.entries[:15]:
            title_clean = entry.title.strip()
            if entry.link not in seen_links and title_clean.lower() not in seen_titles:
                source_name, source_handle = detect_source_handle(
                    title_clean, getattr(entry, "source", None)
                )
                return {
                    "title": title_clean,
                    "link": entry.link,
                    "summary": getattr(entry, "summary", ""),
                    "source_name": source_name,
                    "source_handle": source_handle,
                }
    return None


def generate_posts(news):
    client = genai.Client(api_key=GEMINI_API_KEY)
    source_tag_instruction = (
        f"Tag the news source ({news['source_name']}) using {news['source_handle']}."
        if news["source_handle"]
        else f"Mention the news source ({news['source_name']}) naturally."
    )

    prompt = f"""
You are the chief social media strategist for 'India Road Accidents' ({X_HANDLE}, {WEBSITE_URL}).
This is a high-reach road safety awareness account. Create a factual, engaging post from this Indian road accident/safety news:

Headline: {news['title']}
Summary: {news['summary']}
Source: {news['source_name']} ({news['source_handle']})

Return ONLY a valid JSON object (no markdown fences) with these exact keys:
1. "poster_tag": 2-3 word uppercase badge (e.g., "ROAD ALERT", "SAFETY FIRST", "HIGHWAY WATCH").
2. "poster_headline": Short, punchy graphic headline (max 10 words).
3. "poster_subtext": 1 crisp supporting line (max 18 words) about safety/accountability.
4. "x_post": Powerful LONG-FORM X post (140-220 words):
   - Strong, respectful opening hook highlighting the incident/road safety risk (🇮🇳).
   - Brief factual context ({source_tag_instruction}).
   - 3 numbered points (1️⃣, 2️⃣, 3️⃣) covering key safety lapses, infrastructure/enforcement questions, or actionable driver/pedestrian precautions.
   - Short closing insight + Repost/Comment CTA asking people to share for safer roads.
   - Tag 2-3 relevant official/news handles (pick accurately from: @MORTHIndia, @NHAI_Official, @nitin_gadkari, {news['source_handle']}).
   - End with:
     Stay safe. Demand safer roads.
     𝕏 {X_HANDLE}
   - 4-5 hashtags (#RoadSafety #IndiaRoadAccidents #RoadAccidents #HighwaySafety #DriveSafeIndia).
   - NO external URLs inside "x_post".
5. "x_reply": 3-line FIRST REPLY containing links:
   Track live road accident data & report hazards:
   🌐 {DASHBOARD_URL}
   💼 {LINKEDIN_URL}
   📸 {INSTAGRAM_HANDLE}
6. "linkedin_post": Professional LinkedIn post (140-180 words) with short paragraphs, practical road safety/policy takeaway, a discussion question at the end, and 4-5 hashtags.
"""

    models_to_try = ["gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-2.0-flash"]
    response = None
    last_error = None

    for model_name in models_to_try:
        for attempt in range(2):
            try:
                print(f"Trying model: {model_name} (attempt {attempt + 1})")
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                )
                break
            except Exception as e:
                last_error = e
                print(f"Failed with {model_name}: {e}")
                time.sleep(5)
        if response is not None:
            break

    if response is None:
        raise last_error

    raw = response.text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    return json.loads(raw.strip())


def load_font(size, bold=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def create_branded_poster(badge, headline, subtext, source_name):
    W, H = 1200, 675
    bg_color = (22, 24, 29)  # Dark asphalt road theme
    img = Image.new("RGB", (W, H), bg_color)
    draw = ImageDraw.Draw(img)

    # Top road-safety yellow/red warning strip
    draw.rectangle([0, 0, W // 2, 10], fill=(220, 53, 69))       # Alert Red
    draw.rectangle([W // 2, 0, W, 10], fill=(255, 193, 7))       # Safety Yellow

    # Outer border
    draw.rectangle([30, 35, W - 30, H - 35], outline=(70, 75, 85), width=2)

    # Circular logo
    if os.path.exists(LOGO_FILE):
        logo = Image.open(LOGO_FILE).convert("RGBA").resize((110, 110))
        mask = Image.new("L", (110, 110), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, 110, 110), fill=255)
        img.paste(logo, (65, 65), mask)
        brand_x = 195
    else:
        brand_x = 65

    # Brand header
    draw.text((brand_x, 82), "INDIA ROAD ACCIDENTS", font=load_font(28, bold=True), fill=(255, 255, 255))
    draw.text((brand_x, 120), f"{X_HANDLE}  •  roadaccidents.in", font=load_font(20), fill=(200, 205, 215))

    # Badge pill
    badge_font = load_font(22, bold=True)
    badge_text = badge.upper()[:22]
    bbox = draw.textbbox((0, 0), badge_text, font=badge_font)
    bw = bbox[2] - bbox[0] + 40
    draw.rounded_rectangle([65, 210, 65 + bw, 256], radius=22, fill=(255, 193, 7))
    draw.text((85, 220), badge_text, font=badge_font, fill=(22, 24, 29))

    # Main Headline
    head_font = load_font(50, bold=True)
    wrapped_head = textwrap.fill(headline, width=32)
    draw.multiline_text((65, 290), wrapped_head, font=head_font, fill=(255, 255, 255), spacing=14)

    # Subtext
    sub_font = load_font(26)
    wrapped_sub = textwrap.fill(subtext, width=62)
    draw.multiline_text((65, 485), wrapped_sub, font=sub_font, fill=(210, 215, 225), spacing=10)

    # Footer bar
    draw.line([65, H - 90, W - 65, H - 90], fill=(70, 75, 85), width=2)
    draw.text((65, H - 72), f"Source: {source_name}", font=load_font(20), fill=(175, 180, 190))
    draw.text((W - 350, H - 72), "Share for safer Indian roads", font=load_font(20, bold=True), fill=(255, 193, 7))

    img.save(POSTER_FILE)
    return POSTER_FILE


def send_telegram_photo(image_path, caption):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
    with open(image_path, "rb") as photo:
        r = requests.post(
            url,
            data={"chat_id": TELEGRAM_CHAT_ID, "caption": caption[:1024]},
            files={"photo": photo},
            timeout=30,
        )
    print(f"Telegram Photo Status: {r.status_code}")
    r.raise_for_status()


def send_telegram_text(text):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "disable_web_page_preview": True,
    }
    r = requests.post(url, json=payload, timeout=20)
    print(f"Telegram Text Status: {r.status_code}")
    r.raise_for_status()


# ---------------- MAIN ----------------
def main():
    history = load_history()
    news = fetch_latest_news(history)
    if not news:
        print("No new road safety news found right now.")
        return

    print(f"Selected News: {news['title']} | Source: {news['source_name']}")
    content = generate_posts(news)

    poster_path = create_branded_poster(
        content.get("poster_tag", "ROAD ALERT"),
        content.get("poster_headline", news["title"][:65]),
        content.get("poster_subtext", "Stay alert. Follow traffic rules. Save lives."),
        news["source_name"],
    )

    send_telegram_photo(poster_path, f"🖼️ POSTER FOR:\n{news['title']}")
    send_telegram_text(f"🐦 X POST (Blue-Tick Copy-Paste):\n\n{content['x_post']}")
    send_telegram_text(f"💬 X FIRST REPLY (Paste Under Tweet):\n\n{content['x_reply']}")
    send_telegram_text(f"💼 LINKEDIN POST:\n\n{content['linkedin_post']}")

    history.append({
        "date": datetime.utcnow().isoformat(),
        "title": news["title"],
        "link": news["link"],
    })
    save_history(history)
    print("Done! Poster and drafts sent to Telegram.")


if __name__ == "__main__":
    main()
