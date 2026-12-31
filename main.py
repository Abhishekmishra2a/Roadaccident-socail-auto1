import os
import json
import time
import textwrap
import feedparser
import requests
from datetime import datetime, timezone
from google import genai
from PIL import Image, ImageDraw, ImageFont

# ---------------- CONFIG ----------------
HISTORY_FILE = "history.json"
LOGO_FILE = "roadaccidents_logo.png"
X_POSTER_FILE = "x_poster.png"
LINKEDIN_POSTER_FILE = "linkedin_poster.png"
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

# True = LinkedIn har run par aayega
# False = LinkedIn sirf subah ~10 AM aur shaam ~6 PM IST (04:00 & 12:00 UTC) par aayega
SEND_LINKEDIN_EVERY_RUN = True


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
    seen_titles = {
        item.get("title", "").lower().strip()
        for item in history
        if isinstance(item, dict)
    }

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
We need TWO DISTINCT content styles from the same Indian road accident/safety news:
- For X (Twitter): Crisp, factual NEWS ALERT & safety breakdown.
- For LinkedIn: Deep, reflective THOUGHT LEADERSHIP post (NOT a news summary!).

Input News:
Headline: {news['title']}
Summary: {news['summary']}
Source: {news['source_name']} ({news['source_handle']})

Return ONLY a valid JSON object (no markdown fences) with these exact keys:
1. "x_poster_tag": 2-3 word uppercase badge for news poster (e.g., "ROAD ALERT", "HIGHWAY WATCH", "SAFETY UPDATE").
2. "x_poster_headline": Short, punchy factual news headline (max 10 words).
3. "x_poster_subtext": 1 crisp supporting line (max 18 words) about safety/accountability.
4. "linkedin_poster_tag": 2-3 word uppercase badge for thought poster (e.g., "SAFETY THOUGHT", "POLICY LENS", "DEEP INSIGHT").
5. "linkedin_poster_headline": A bold, thought-provoking statement or question (max 10 words) inspired by the news.
6. "linkedin_poster_subtext": 1 crisp reflection line (max 18 words) about systemic change, road design, or mindset.
7. "x_post": Powerful LONG-FORM X NEWS post (140-220 words):
   - Strong, respectful opening hook highlighting the incident/road safety news (🇮🇳).
   - Brief factual context ({source_tag_instruction}).
   - 3 numbered points (1️⃣, 2️⃣, 3️⃣) covering key safety lapses, infrastructure/enforcement questions, or actionable driver/pedestrian precautions.
   - Short closing insight + Repost/Comment CTA asking people to share for safer roads.
   - Tag 2-3 relevant official/news handles (pick accurately from: @MORTHIndia, @NHAI_Official, @nitin_gadkari, {news['source_handle']}).
   - End with:
     Stay safe. Demand safer roads.
     𝕏 {X_HANDLE}
   - 4-5 hashtags (#RoadSafety #IndiaRoadAccidents #RoadAccidents #HighwaySafety #DriveSafeIndia).
   - NO external URLs inside "x_post".
8. "x_reply": 3-line FIRST REPLY containing links:
   Track live road accident data & report hazards:
   🌐 {DASHBOARD_URL}
   💼 {LINKEDIN_URL}
   📸 {INSTAGRAM_HANDLE}
9. "linkedin_post": High-engagement LinkedIn THOUGHT LEADERSHIP post (180-240 words):
   - DO NOT just retell the news headline. Start with a bold contrarian or reflective opening line inspired by the pattern behind this news.
   - Use 1 brief line to connect the thought to the broader reality on Indian roads (you may briefly reference {news['source_name']} or the type of incident, without turning it into a news report).
   - Break down the REAL root cause (e.g., road engineering vs. driver behavior, enforcement gaps, night visibility, pedestrian neglect, or emergency response).
   - Give 2-3 crisp bullet takeaways on what policymakers, engineers, or everyday citizens should rethink.
   - End with a strong, specific discussion question inviting professionals, urban planners, and commuters to share their view in the comments.
   - Add 1 subtle closing line: Data & safety insights: {DASHBOARD_URL}
   - 4-5 professional hashtags (#RoadSafety #UrbanMobility #InfrastructureIndia #PublicPolicy #SafeRoadsIndia).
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
                    config={"response_mime_type": "application/json"},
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
    return json.loads(raw.strip(), strict=False)


def load_font(size, bold=False):
    dejavu_bold = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    dejavu_reg = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    lib_bold = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
    lib_reg = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"

    candidates = [
        dejavu_bold if bold else dejavu_reg,
        lib_bold if bold else lib_reg,
    ]
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def create_branded_poster(
    output_path, badge, headline, subtext, footer_left, is_thought=False
):
    W, H = 1200, 675
    bg_color = (18, 28, 42) if is_thought else (22, 24, 29)
    accent_color = (56, 189, 248) if is_thought else (255, 193, 7)
    top_left_strip = (14, 165, 233) if is_thought else (220, 53, 69)

    img = Image.new("RGB", (W, H), bg_color)
    draw = ImageDraw.Draw(img)

    # Top strip
    draw.rectangle([0, 0, W // 2, 10], fill=top_left_strip)
    draw.rectangle([W // 2, 0, W, 10], fill=accent_color)

    # Outer border
    draw.rectangle([30, 35, W - 30, H - 35], outline=(70, 80, 95), width=2)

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
    draw.text(
        (brand_x, 82),
        "INDIA ROAD ACCIDENTS",
        font=load_font(28, bold=True),
        fill=(255, 255, 255),
    )
    subtitle = (
        "LinkedIn • Road Safety Perspective"
        if is_thought
        else f"{X_HANDLE}  •  roadaccidents.in"
    )
    draw.text((brand_x, 120), subtitle, font=load_font(20), fill=(200, 205, 215))

    # Badge pill
    badge_font = load_font(22, bold=True)
    badge_text = badge.upper()[:22]
    bbox = draw.textbbox((0, 0), badge_text, font=badge_font)
    bw = bbox[2] - bbox[0] + 40
    draw.rounded_rectangle([65, 210, 65 + bw, 256], radius=22, fill=accent_color)
    draw.text((85, 220), badge_text, font=badge_font, fill=(18, 24, 32))

    # Main Headline
    head_font = load_font(48, bold=True)
    wrapped_head = textwrap.fill(headline, width=32)
    draw.multiline_text(
        (65, 290), wrapped_head, font=head_font, fill=(255, 255, 255), spacing=14
    )

    # Subtext
    sub_font = load_font(26)
    wrapped_sub = textwrap.fill(subtext, width=62)
    draw.multiline_text(
        (65, 485), wrapped_sub, font=sub_font, fill=(210, 215, 225), spacing=10
    )

    # Footer bar
    draw.line([65, H - 90, W - 65, H - 90], fill=(70, 80, 95), width=2)
    draw.text((65, H - 72), footer_left, font=load_font(20), fill=(175, 180, 190))
    footer_right = (
        "Join the discussion" if is_thought else "Share for safer Indian roads"
    )
    draw.text(
        (W - 350, H - 72),
        footer_right,
        font=load_font(20, bold=True),
        fill=accent_color,
    )

    img.save(output_path)
    return output_path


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


def should_send_linkedin():
    if SEND_LINKEDIN_EVERY_RUN:
        return True
    now_utc = datetime.now(timezone.utc)
    return now_utc.hour in (4, 12) and now_utc.minute < 30


# ---------------- MAIN ----------------
def main():
    history = load_history()
    news = fetch_latest_news(history)
    if not news:
        print("No new road safety news found right now.")
        return

    print(f"Selected News: {news['title']} | Source: {news['source_name']}")
    content = generate_posts(news)

    # 1. X (Twitter) News Poster & Drafts
    x_poster_path = create_branded_poster(
        X_POSTER_FILE,
        content.get("x_poster_tag", "ROAD ALERT"),
        content.get("x_poster_headline", news["title"][:65]),
        content.get("x_poster_subtext", "Stay alert. Follow traffic rules. Save lives."),
        f"Source: {news['source_name']}",
        is_thought=False,
    )
    send_telegram_photo(x_poster_path, f"🐦 X NEWS POSTER:\n{news['title']}")
    send_telegram_text(f"🐦 X POST (News Draft - Copy-Paste):\n\n{content['x_post']}")
    send_telegram_text(f"💬 X FIRST REPLY (Paste Under Tweet):\n\n{content['x_reply']}")

    # 2. LinkedIn Thought Poster & Draft
    if should_send_linkedin():
        li_poster_path = create_branded_poster(
            LINKEDIN_POSTER_FILE,
            content.get("linkedin_poster_tag", "SAFETY THOUGHT"),
            content.get(
                "linkedin_poster_headline",
                "Why are preventable crashes still treated as routine?",
            ),
            content.get(
                "linkedin_poster_subtext",
                "Safer roads start with better design, enforcement, and accountability.",
            ),
            "roadaccidents.in  •  Thought Leadership",
            is_thought=True,
        )
        send_telegram_photo(
            li_poster_path,
            f"💼 LINKEDIN THOUGHT POSTER:\n{content.get('linkedin_poster_headline', '')}",
        )
        send_telegram_text(
            f"💼 LINKEDIN POST (Thought Leadership Draft):\n\n{content['linkedin_post']}"
        )

    history.append(
        {
            "date": datetime.now(timezone.utc).isoformat(),
            "title": news["title"],
            "link": news["link"],
        }
    )
    save_history(history)
    print("Done! X News & LinkedIn Thought drafts sent to Telegram.")


if __name__ == "__main__":
    main()
