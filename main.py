import os
import re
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

    prompt = f"""You are an expert AI industry analyst. Based on the following 5 news articles about Artificial Intelligence, please generate a professional English newsletter in **HTML format** with this exact structure:

1. An executive summary section: use an <h2> heading "Executive Summary" followed by a <p> paragraph (3-4 sentences summarizing today's key AI developments).

2. A detailed coverage section: use an <h2> heading "Detailed Coverage", then for each of the 5 articles:
   - Use <h3> for the original headline
   - Use <p> for the source name
   - Use <ul><li> for 2-3 insightful bullet points analyzing the significance, impact, or context (do NOT just repeat the headline — add real analytical value)
{tweet_section_prompt}. Keep the tone professional but accessible, suitable for C-level executives.

IMPORTANT: Output ONLY the HTML fragment (h2, h3, p, ul, li tags). Do NOT include <html>, <head>, <body>, or any wrapper tags. Do NOT use markdown formatting.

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
<body style="margin:0;padding:0;background-color:#f4f4f7;font-family:Arial,Helvetica,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background-color:#f4f4f7;padding:20px 0;">
    <tr><td align="center">
      <table width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;">
        <!-- Header -->
        <tr><td style="background:linear-gradient(135deg,#1a2a6c,#2d4aa8);padding:30px 40px;text-align:center;border-radius:8px 8px 0 0;">
          <h1 style="margin:0;color:#ffffff;font-size:26px;letter-spacing:1px;">Daily AI Insights</h1>
          <p style="margin:8px 0 0;color:#cfd8ef;font-size:14px;">{today}</p>
        </td></tr>
        <!-- Content -->
        <tr><td style="background-color:#ffffff;padding:30px 40px;line-height:1.7;color:#333333;font-size:15px;border-left:1px solid #e0e0e0;border-right:1px solid #e0e0e0;">
          {ai_summary}
        </td></tr>
        <!-- Footer -->
        <tr><td style="background-color:#f0f0f3;padding:20px 40px;text-align:center;font-size:12px;color:#888888;border-radius:0 0 8px 8px;border:1px solid #e0e0e0;border-top:none;">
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

    # 步驟 3：組合電子報內容
    newsletter = build_newsletter(ai_summary, keyword)

    # 印出電子報內容供預覽
    print("\n" + newsletter + "\n")

    # 步驟 4：透過 Gmail 寄送電子報
    print("Step 3: Sending email...")
    today = datetime.now().strftime("%B %d, %Y")
    subject = f"[Daily AI Insights] - {today}"
    send_email(subject, newsletter)


if __name__ == "__main__":
    main()
