import os
import sys
import logging
from datetime import datetime, timezone, timedelta
from urllib.parse import urljoin, urlparse, parse_qs
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup

# ================= إعدادات التسجيل (Logging) =================
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ================= الإعدادات والمتغيرات =================
TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
CHAT_ID = os.getenv('CHAT_ID')
SCRAPER_API_KEY = os.getenv('SCRAPER_API_KEY')
GITHUB_TOKEN = os.getenv('GITHUB_TOKEN')
GITHUB_REPOSITORY = os.getenv('GITHUB_REPOSITORY')
WORKFLOW_FILE = "run_bot.yml"

if not TELEGRAM_BOT_TOKEN or not CHAT_ID:
    logger.critical("TELEGRAM_BOT_TOKEN أو CHAT_ID مش موجودين في GitHub Secrets.")
    sys.exit(1)

if not SCRAPER_API_KEY:
    logger.critical("SCRAPER_API_KEY مش موجود في GitHub Secrets.")
    sys.exit(1)

BASE_URL = "https://egy.voxcinemas.com/showtimes?c=city-centre-almaza&m=avengers-doomsday"
MOVIE_NAME = "Avengers: Doomsday"
START_CHECKING_DATE = 20261227  # الأحد 27 ديسمبر 2026 (مش هيسحب رصيد ScraperAPI قبل اليوم ده)
TARGET_START_DATE = 20261230    # الأربعاء 30 ديسمبر 2026 (شامل اليوم ده واللي بعده)
CAIRO_TZ = timezone(timedelta(hours=2))


# ================= إعدادات الاتصال =================
def get_secure_session():
    session = requests.Session()
    retry_strategy = Retry(
        total=3,
        backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["HEAD", "GET", "OPTIONS"]
    )
    adapter = HTTPAdapter(max_retries=retry_strategy)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    })
    return session


# ================= دوال تيليجرام و GitHub =================
def send_telegram_message(session, message):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        response = session.post(url, json={"chat_id": CHAT_ID, "text": message}, timeout=10)
        response.raise_for_status()
        logger.info("تم إرسال رسالة تيليجرام بنجاح.")
    except Exception as e:
        logger.error(f"فشل إرسال رسالة تيليجرام: {e}")


def flush_telegram_updates(session):
    """تصفير الرسايل القديمة عند رفع الكود عشان رسالة قديمة متوقفش البوت فوراً"""
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates"
    try:
        res = session.get(url, timeout=10).json()
        updates = res.get("result", [])
        if res.get("ok") and updates:
            last_update_id = updates[-1]["update_id"]
            session.get(url, params={"offset": last_update_id + 1}, timeout=10)
            logger.info(f"تم تصفير {len(updates)} رسالة قديمة من تيليجرام.")
    except Exception as e:
        logger.warning(f"تعذر تصفير رسايل تيليجرام القديمة: {e}")


def disable_github_workflow(session):
    """تعطيل الـ Workflow نهائياً على GitHub Actions عشان ميرجعش يشتغل تاني"""
    if not GITHUB_TOKEN or not GITHUB_REPOSITORY:
        logger.warning("GITHUB_TOKEN أو GITHUB_REPOSITORY غير متاحين لتعطيل الـ Workflow.")
        return False

    url = f"https://api.github.com/repos/{GITHUB_REPOSITORY}/actions/workflows/{WORKFLOW_FILE}/disable"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        res = session.put(url, headers=headers, timeout=15)
        if res.status_code == 204:
            logger.info("تم تعطيل الـ GitHub Actions Workflow نهائياً.")
            return True
        logger.error(f"فشل تعطيل الـ Workflow (Status: {res.status_code}): {res.text}")
    except Exception as e:
        logger.error(f"خطأ أثناء تعطيل الـ Workflow: {e}")
    return False


def check_stop_command(session):
    """لو بعتّ أي رسالة للبوت من الـ CHAT_ID بتاعك، يقف ويعطل الـ Workflow نهائياً"""
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates"
    try:
        res = session.get(url, timeout=10).json()
        updates = res.get("result", [])
        if res.get("ok") and updates:
            my_messages = [
                u for u in updates
                if u.get("message", {}).get("chat", {}).get("id") == int(CHAT_ID)
            ]
            if my_messages:
                last_update_id = updates[-1]["update_id"]
                session.get(url, params={"offset": last_update_id + 1}, timeout=10)

                disabled = disable_github_workflow(session)
                if disabled:
                    send_telegram_message(
                        session,
                        "🛑 تم استلام رسالتك وإيقاف البوت وتعطيل الـ Workflow نهائياً على GitHub.\n"
                        "لو حبيت تشغله تاني، ادخل على تبويب Actions في المستودع واضغط Enable workflow."
                    )
                else:
                    send_telegram_message(
                        session,
                        "🛑 تم استلام رسالتك وإيقاف الفحص، لكن تعذر تعطيل الـ Workflow تلقائياً — عطّله يدوياً من تبويب Actions."
                    )
                return True
    except Exception as e:
        logger.warning(f"لم أتمكن من جلب التحديثات من تيليجرام: {e}")
    return False


# ================= فحص موقع السينما =================
def fetch_page():
    try:
        proxy_url = "http://api.scraperapi.com"
        params = {"api_key": SCRAPER_API_KEY, "url": BASE_URL}
        return requests.get(proxy_url, params=params, timeout=60)
    except requests.exceptions.RequestException as e:
        logger.error(f"الاتصال عن طريق ScraperAPI فشل: {e}")
        return None


def extract_date_from_href(href):
    try:
        query = parse_qs(urlparse(href).query)
        d_values = query.get('d')
        if d_values:
            date_str = d_values[0][:8]
            if date_str.isdigit() and len(date_str) == 8:
                return date_str
    except Exception:
        pass
    return None


def check_tickets():
    session = get_secure_session()

    if check_stop_command(session):
        logger.info("تم إيقاف البوت بناءً على رسالة المستخدم.")
        sys.exit(0)

    today_cairo = int(datetime.now(CAIRO_TZ).strftime("%Y%m%d"))
    if today_cairo < START_CHECKING_DATE:
        logger.info(
            f"لسه مجاش ميعاد بداية الفحص ({START_CHECKING_DATE}) - اليوم بتوقيت القاهرة {today_cairo}. "
            f"تم تخطي الفحص بدون استهلاك رصيد ScraperAPI."
        )
        return

    try:
        logger.info(f"جاري فحص الرابط: {BASE_URL}")
        response = fetch_page()

        if response is None:
            error_msg = "⚠ فشل الاتصال بالموقع عن طريق ScraperAPI (اتأكد من رصيد الحساب)."
            logger.error(error_msg)
            send_telegram_message(session, error_msg)
            sys.exit(1)

        if response.status_code != 200:
            error_msg = f"⚠ تحذير: موقع السينما أرجع حالة غير طبيعية (Status: {response.status_code})."
            logger.error(error_msg)
            send_telegram_message(session, error_msg)
            sys.exit(1)

        soup = BeautifulSoup(response.text, 'html.parser')
        date_links = soup.select('.date-filter ol li a')

        if len(date_links) == 0:
            logger.info(f"فيلم {MOVIE_NAME} لسه منزلش مواعيد حجز في ألماظة.")
            return

        available_dates = set()
        for link in date_links:
            href = link.get('href', '')
            date_str = extract_date_from_href(href)
            if not date_str:
                continue
            if TARGET_START_DATE is None or int(date_str) >= TARGET_START_DATE:
                if href.startswith('/'):
                    href = urljoin("https://egy.voxcinemas.com", href)
                available_dates.add(href)

        if available_dates:
            logger.info(f"تم العثور على {len(available_dates)} أيام متاحة!")
            msg = (
                f"🚨 إلحق بسرعة يا أحمد! 🚨\n"
                f"مواعيد حجز فيلم {MOVIE_NAME} نزلت في فوكس سينما ألماظة!\n\n"
                f"الروابط المتاحة:\n"
            )
            for u in sorted(available_dates):
                msg += f"{u}\n"
            msg += "\n💬 ابعت أي رسالة هنا للبوت عشان يقف نهائياً."
            send_telegram_message(session, msg)
        else:
            logger.info(f"لقيت {len(date_links)} تاريخ متاح، بس ولا واحد من بداية {TARGET_START_DATE} لسه.")

    except requests.exceptions.RequestException as e:
        logger.error(f"خطأ في الشبكة أثناء الاتصال بالموقع: {e}")
    except Exception as e:
        logger.critical(f"خطأ غير متوقع: {e}")


if __name__ == "__main__":
    if "--flush" in sys.argv:
        flush_telegram_updates(get_secure_session())
    else:
        check_tickets()
