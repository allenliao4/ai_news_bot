import os
import re
import json
import feedparser
import anthropic
import yagmail
from urllib.parse import quote
from datetime import datetime
from html import unescape
from dotenv import load_dotenv

# 載入 .env 檔案中的環境變數（API 金鑰、信箱帳密）
load_dotenv()


def fetch_news(keyword, count=5):
    """從 Google News RSS 抓取指定關鍵字的最新新聞"""

    # 組合 Google News RSS 的網址，將關鍵字進行 URL 編碼
    rss_url = (
        f"https://news.google.com/rss/search?"
        f"q={quote(keyword)}&hl=en&gl=US&ceid=US:en"
    )

    # 使用 feedparser 解析 RSS feed
    feed = feedparser.parse(rss_url)

    if not feed.entries:
        print("No news articles found. Please check your network connection.")
        return []

    # 回傳前 N 則新聞
    return feed.entries[:count]


def parse_bullet_points(summary_html):
    """從 Google News RSS 的 summary 欄位中，解析出相關報導來源作為重點"""

    # 移除 HTML 標籤，保留純文字內容
    clean_text = re.sub(r"<[^>]+>", "\n", summary_html)
    clean_text = unescape(clean_text)

    # 將文字依換行拆分，過濾空白行
    lines = [line.strip() for line in clean_text.split("\n") if line.strip()]

    # 過濾掉「Full coverage」等非新聞內容的行
    bullets = [line for line in lines if line.lower() != "full coverage"]

    # 最多回傳 3 個重點
    return bullets[:3]


def fetch_ai_leader_tweets(count=5):
    """從 Google News RSS 搜尋 AI 領袖的社群動態相關報導"""

    query = '"AI" (tweet OR posted OR said) (Sam Altman OR Elon Musk OR Dario Amodei OR Yann LeCun OR Jensen Huang OR Demis Hassabis)'
    return fetch_news(query, count=count)


def save_news_context(entries, tweet_entries, ai_summary):
    """Save today's news data to JSON for the chatbot to use"""
    data = {
        "date": datetime.now().strftime("%B %d, %Y"),
        "ai_summary": ai_summary,
        "articles": [],
        "leader_articles": [],
    }
    for entry in entries:
        summary = getattr(entry, "summary", "")
        bullets = parse_bullet_points(summary) if summary else [entry.title]
        data["articles"].append({
            "title": entry.title,
            "published": entry.published,
            "bullets": bullets,
        })
    if tweet_entries:
        for entry in tweet_entries:
            summary = getattr(entry, "summary", "")
            bullets = parse_bullet_points(summary) if summary else [entry.title]
            data["leader_articles"].append({
                "title": entry.title,
                "published": entry.published,
                "bullets": bullets,
            })
    news_file = os.path.join(os.path.dirname(__file__), "today_news.json")
    with open(news_file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"  News context saved to {news_file}")


def generate_summary_with_claude(entries, tweet_entries=None):
    """呼叫 Claude API，根據新聞內容產生英文 Executive Summary"""

    # 準備新聞資料，組成提示詞給 Claude
    news_data = []
    for i, entry in enumerate(entries, start=1):
        title = entry.title
        summary = getattr(entry, "summary", "")
        bullets = parse_bullet_points(summary) if summary else [title]
        news_data.append(
            f"{i}. {title}\n"
            f"   Published: {entry.published}\n"
            f"   Related: {'; '.join(bullets)}"
        )

    news_text = "\n\n".join(news_data)

    # 準備 AI 領袖推文相關報導
    tweet_section_prompt = ""
    if tweet_entries:
        tweet_data = []
        for i, entry in enumerate(tweet_entries, start=1):
            title = entry.title
            summary = getattr(entry, "summary", "")
            bullets = parse_bullet_points(summary) if summary else [title]
            tweet_data.append(
                f"{i}. {title}\n"
                f"   Published: {entry.published}\n"
                f"   Related: {'; '.join(bullets)}"
            )
        tweet_text = "\n\n".join(tweet_data)
        tweet_section_prompt = f"""

3. An "AI Leaders on Social Media" section: use an <h2> heading "AI Leaders on Social Media", then for each notable leader mention found in the articles below:
   - Use <h3> for the leader's name or headline
   - Use <p> to summarize what they said or posted, including context and significance
   - Focus on extracting the actual statements or opinions from these leaders
   - If a leader is not mentioned in the articles, skip them

Here are the AI leader social media related articles:

{tweet_text}

4"""
    else:
        tweet_section_prompt = "\n3"

    prompt = f"""You are an expert AI industry analyst. Based on the following 5 news articles about Artificial Intelligence from TODAY, please generate a professional English DAILY newsletter in **HTML format** with this exact structure. IMPORTANT: Always refer to the timeframe as "today" — never "this week" or "recently". This is a daily newsletter about today's developments only.

1. An executive summary section with three focused subsections:
   - Use an <h2> heading "Executive Summary"
   - Under <h3 style="color:#e8a838">"Impact on Software Startup Founders"</h3>: analyze how today's news affects software startup founders — opportunities, threats, strategic considerations. Keep it to exactly ONE short paragraph in a <p> tag (3-4 sentences max).
   - Under <h3 style="color:#e8a838">"Talent Market Implications"</h3>: analyze how today's news affects the talent market — talent acquisition, talent retention, talent management, skill shifts, hiring strategy. Keep it to exactly ONE short paragraph in a <p> tag (3-4 sentences max).
   - Under <h3 style="color:#e8a838">"Recommended Actions"</h3>: give concrete, actionable recommendations for a startup founder to stay on top of the trend and not fall behind. Be practical and grounded — do NOT create false urgency or hype that would freak people out. Frame recommendations as smart moves, not panic responses. Use <ul><li> with exactly 3 concise action items (1-2 sentences each).

2. A detailed coverage section: use an <h2> heading "Detailed Coverage", then for each of the 5 articles:
   - Use <h3> for the original headline
   - Use <p> for the source name
   - Use <ul><li> for 2-3 insightful bullet points analyzing the significance, impact, or context (do NOT just repeat the headline — add real analytical value)
{tweet_section_prompt}. Keep the tone professional but accessible, suitable for C-level executives.

IMPORTANT: Output ONLY the HTML fragment (h2, h3, p, ul, li tags). Do NOT include <html>, <head>, <body>, or any wrapper tags. Do NOT use markdown formatting.

STYLING RULES (apply inline styles to EVERY element):
- <h2>: style="color:#56b4e9;margin:16px 0 6px 0;font-size:18px;"
- <h3>: style="color:#e8a838;margin:10px 0 4px 0;font-size:15px;"
- <p>: style="margin:4px 0 8px 0;"
- <ul>: style="margin:4px 0 8px 0;padding-left:20px;"
- <li>: style="margin:2px 0;"
Keep everything compact with minimal spacing. CRITICAL: Do NOT add any blank lines between HTML elements. Output all HTML tags directly adjacent to each other with no empty lines in between.

Here are today's articles:

{news_text}"""

    # 初始化 Anthropic 客戶端（自動讀取 ANTHROPIC_API_KEY 環境變數）
    client = anthropic.Anthropic()

    # 呼叫 Claude API 產生摘要
    print("Calling Claude API to generate Executive Summary...")
    message = client.messages.create(
        model="claude-sonnet-4-5-20250929",
        max_tokens=2000,
        messages=[{"role": "user", "content": prompt}],
    )

    # 回傳 Claude 產生的文字內容
    return message.content[0].text


def build_newsletter(ai_summary, keyword):
    """將 Claude 產生的 AI 摘要組合成 HTML 電子報格式"""

    today = datetime.now().strftime("%B %d, %Y")

    return f"""\
<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#1a1a2e;font-family:Arial,Helvetica,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background-color:#1a1a2e;padding:20px 0;">
    <tr><td align="center">
      <table width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;">
        <!-- Header -->
        <tr><td style="background:linear-gradient(135deg,#0a2a4a,#1a3a5c);padding:24px 40px;text-align:center;border-radius:8px 8px 0 0;">
          <h1 style="margin:0;color:#f0f0f0;font-size:24px;letter-spacing:1px;">Daily AI Insights</h1>
          <p style="margin:6px 0 0;color:#b0b0b0;font-size:13px;">{today}</p>
        </td></tr>
        <!-- Content -->
        <tr><td style="background-color:#16213e;padding:24px 36px;line-height:1.6;color:#d4d4e4;font-size:14px;border-left:1px solid #2a2a4a;border-right:1px solid #2a2a4a;">
          {ai_summary}
        </td></tr>
        <!-- Dig More Button -->
        <tr><td style="background-color:#16213e;padding:16px 36px;text-align:center;border-left:1px solid #2a2a4a;border-right:1px solid #2a2a4a;">
          <p style="color:#b0b0b0;font-size:12px;margin:0 0 10px 0;">Want to explore today's news further?</p>
          <a href="http://127.0.0.1:5000" style="display:inline-block;padding:10px 28px;background-color:#56b4e9;color:#0a0a1a;text-decoration:none;border-radius:6px;font-size:14px;font-weight:bold;">Dig More</a>
        </td></tr>
        <!-- Footer -->
        <tr><td style="background-color:#0f0f23;padding:16px 36px;text-align:center;font-size:11px;color:#808080;border-radius:0 0 8px 8px;border:1px solid #2a2a4a;border-top:none;">
          Generated on {today} | Keyword: {keyword}<br>
          Powered by Claude AI
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""


def send_email(subject, body):
    """使用 yagmail 透過 Gmail 寄送電子報"""

    # 從環境變數取得 Gmail 帳號與應用程式密碼
    gmail_user = os.getenv("GMAIL_USER")
    gmail_password = os.getenv("GMAIL_PASSWORD")

    if not gmail_user or not gmail_password:
        print("ERROR: GMAIL_USER or GMAIL_PASSWORD not set in .env")
        return False

    # 初始化 yagmail SMTP 客戶端
    yag = yagmail.SMTP(gmail_user, gmail_password)

    # 寄送郵件給自己
    print(f"Sending email to {gmail_user}...")
    yag.send(
        to=gmail_user,
        subject=subject,
        contents=body,
    )

    print("Email sent successfully!")
    return True


def main():
    # 設定搜尋關鍵字
    keyword = "Artificial Intelligence"

    # 步驟 1：抓取 Google News RSS 新聞
    print("Step 1: Fetching Google News RSS feed...")
    entries = fetch_news(keyword, count=5)
    if not entries:
        return

    print(f"  Found {len(entries)} articles.\n")

    # 步驟 1.5：抓取 AI 領袖推文相關報導
    print("Step 1.5: Fetching AI leader social media coverage...")
    tweet_entries = fetch_ai_leader_tweets(count=5)
    print(f"  Found {len(tweet_entries)} leader-related articles.\n")

    # 步驟 2：呼叫 Claude API 產生英文摘要
    print("Step 2: Generating AI-powered summary...")
    ai_summary = generate_summary_with_claude(entries, tweet_entries=tweet_entries)

    # 步驟 2.5：儲存新聞資料供 chatbot 使用
    print("Step 2.5: Saving news context for chatbot...")
    save_news_context(entries, tweet_entries, ai_summary)

    # 步驟 3：組合電子報內容
    newsletter = build_newsletter(ai_summary, keyword)

    # 印出電子報內容供預覽
    print("\n" + newsletter + "\n")

    # 步驟 4：透過 Gmail 寄送電子報
    print("Step 3: Sending email...")
    today = datetime.now().strftime("%B %d, %Y")
    subject = f"[Daily AI Insights] - {today}"
    send_email(subject, newsletter)

    # 步驟 5：啟動 Dig More chatbot 伺服器
    print("\nStep 4: Starting Dig More chatbot server...")
    from chat_server import start_server
    start_server()


if __name__ == "__main__":
    main()
