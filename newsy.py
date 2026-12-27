#!/usr/bin/env python3

import argparse
import datetime
import os
import sys
from datetime import timedelta, timezone
import feedparser
from newspaper import Article
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import simpleSplit

# Margins in points (15mm ≈ 42.52pt)
TOP_MARGIN = 42.52
BOTTOM_MARGIN = 42.52
LEFT_MARGIN = 42.52
RIGHT_MARGIN = 42.52
FONT_SIZE_TITLE = 16
FONT_SIZE_SOURCE = 12
FONT_SIZE_BODY = 10
ARTICLE_DAYS = 1

# [ name, url, priority ]
# Higher priority sources come first in the PDF. Sources with equal priority are
# mixed together, newest first.
FEEDS = [
    [ "Pluralistic", "https://pluralistic.net/feed/", 10 ],
    [ "Hackaday", "https://hackaday.com/feed/", 10 ],
    #[ "TheJournal", "https://thejournal.ie/feed/", 5 ],
    [ "TheGuardian", "https://www.theguardian.com/europe/rss", 5 ],
    [ "RTE", "https://rte.ie/feeds/rss/?index=/news/", 5 ],
    [ "Slashdot", "https://rss.slashdot.org/Slashdot/slashdotMain", 5 ],
    [ "TheRegister", "https://www.theregister.com/?lab_viewport=rss", 5],
]

ARTICLES = []

def ensure_aware_utc(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)

def entry_date(entry):
    # The feed's own timestamp is far more reliable than newspaper's guess,
    # which is often missing or truncated to midnight.
    for key in ('published_parsed', 'updated_parsed'):
        t = entry.get(key)
        if t:
            # feedparser normalises *_parsed to UTC
            return datetime.datetime(*t[:6], tzinfo=timezone.utc)
    return None

def fetch_article(url):
    article = Article(url)
    article.download()
    article.parse()
    a = { 'title': article.title, 'publish_date': article.publish_date, 'text': article.text }
    return a

def fetch_feed(feed_url, feed_name=None, priority=0):
    print(f"Processing feed: {feed_name} : {feed_url}")
    d = feedparser.parse(feed_url)
    if not d.entries:
        print(f"  WARNING: no entries (status={d.get('status')}, error={d.get('bozo_exception')})",
              file=sys.stderr)
        return
    cutoff = datetime.datetime.now(timezone.utc) - timedelta(days=ARTICLE_DAYS)
    for entry in d.entries:
        feed_date = entry_date(entry)
        if feed_date and feed_date <= cutoff:
            continue  # too old, don't bother downloading
        try:
            article_data = fetch_article(entry.link)
        except Exception as e:
            print(f"  WARNING: failed to fetch {entry.link}: {e}", file=sys.stderr)
            continue
        if feed_date:
            article_data['publish_date'] = feed_date
        if not article_data['title']:
            article_data['title'] = entry.get('title', '')
        if feed_name:
            article_data['feed_name'] = feed_name
        article_data['priority'] = priority
        print("  Article fetched:", article_data['title'])
        ARTICLES.append(article_data)

def get_sorted_articles():
    now = datetime.datetime.now(timezone.utc)
    recent_articles = []
    for article in ARTICLES:
        pub_date = ensure_aware_utc(article['publish_date'])
        if pub_date and pub_date > now - timedelta(days=ARTICLE_DAYS):
            recent_articles.append(article)
    # Highest priority first, then newest first within the same priority
    recent_articles.sort(key=lambda x: (x['priority'], ensure_aware_utc(x['publish_date'])), reverse=True)
    return recent_articles

def write_article_to_pdf(canvas, article):
    # Write Title text
    canvas.setFont("Helvetica-Bold", FONT_SIZE_TITLE)
    page_width, page_height = canvas._pagesize
    max_width = page_width - LEFT_MARGIN - RIGHT_MARGIN
    x = LEFT_MARGIN
    y = page_height - TOP_MARGIN
    wrapped_title = simpleSplit(article['title'], 'Helvetica-Bold', FONT_SIZE_TITLE, max_width)
    for line in wrapped_title:
        canvas.drawString(x, y, line)
        y -= 20  # line spacing

    # Write Feed name
    canvas.setFont("Helvetica-Oblique", FONT_SIZE_SOURCE)
    canvas.drawString(x, y, f"{article['feed_name']}")
    y -= 20

    # Write Publish Date
    pub_date = ensure_aware_utc(article['publish_date'])
    if pub_date:
        pub_date_str = pub_date.strftime("%Y-%m-%d %H:%M %Z")
        canvas.drawString(x, y, f"{pub_date_str}")
        y -= 20

    # Set up for body text
    canvas.setFont("Helvetica", FONT_SIZE_BODY)
    body_lines = []
    for paragraph in article['text'].split('\n'):
        if paragraph.strip():
            wrapped = simpleSplit(paragraph, 'Helvetica', FONT_SIZE_BODY, max_width)
            body_lines.extend(wrapped)
        else:
            body_lines.append("")

    # Write body lines, start new page if needed
    y -= 10  # small gap after title
    line_height = 15
    for line in body_lines:
        if line == "Advertisement":
            continue  # skip advertisement lines
        line = line.strip()
        if y < BOTTOM_MARGIN:
            canvas.showPage()
            y = page_height - TOP_MARGIN
            canvas.setFont("Helvetica", FONT_SIZE_BODY)
        canvas.drawString(x, y, line)
        y -= line_height
    canvas.showPage()




parser = argparse.ArgumentParser(description="Fetch RSS articles and render them to a PDF.")
parser.add_argument("-o", "--output-dir", default=".",
                    help="directory to write the PDF to (default: current directory)")
args = parser.parse_args()

os.makedirs(args.output_dir, exist_ok=True)

print("Starting ...")
# datestamp
datestamp = datetime.datetime.now().strftime("%Y-%m-%d")
pdf_file = os.path.join(args.output_dir, f"{datestamp}-articles.pdf")
canvas = Canvas(pdf_file)

for name, url, priority in FEEDS:
    fetch_feed(url, feed_name=name, priority=priority)

articles = get_sorted_articles()
if not articles:
    sys.exit(f"No articles from the last {ARTICLE_DAYS} day(s); not writing {pdf_file}")

for article in articles:
    print(f"Writing article: {article['title'], article['feed_name']}")
    write_article_to_pdf(canvas, article)

canvas.save()
