import os
import sys
import time
import logging
from urllib.parse import urljoin, urlparse, parse_qs
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup

# ================= إعدادات التسجيل (Logging) =================
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ================= الإعدادات والمتغيرات =================
# ⚠️ لازم تتقرا من GitHub Secrets فعلياً (Settings > Secrets and variables > Actions)
# ومتمرش أي default حقيقي هنا - لو الاتنين مش موجودين السكريبت يوقف بدل ما يشتغل بتوكن غلط/مكشوف
TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
CHAT_ID = os.getenv('CHAT_ID')
# اختياري: لو الاتصال المباشر من GitHub Actions اتحجب من الموقع (WAF)، بنعدي عن طريق
# ScraperAPI بدلاً منه. سجل مجاناً على scraperapi.com وحط المفتاح كـ Secret.
SCRAPER_API_KEY = os.getenv('SCRAPER_API_KEY')  # ممكن تسيبه فاضي لو مش محتاجه

if not TELEGRAM_BOT_TOKEN or not CHAT_ID:
    logger.critical("TELEGRAM_BOT_TOKEN أو CHAT_ID مش موجودين كـ environment variables. "
                     "لازم تضيفهم في GitHub Secrets وتمررهم للـ workflow.")
    sys.exit(1)

BASE_URL = "https://egy.voxcinemas.com/showtimes?c=city-centre-almaza&m=spider-man-brand-new-day"
TARGET_DATE_LIMIT = 20260812

# ================= إعدادات الاتصال (Robust Session) =================
def get_secure_session():
    """تهيئة جلسة اتصال تدعم إعادة المحاولة التلقائية في حالة فشل الشبكة"""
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
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1"
    })
    return session

# ================= الدوال الأساسية =================
def send_telegram_message(session, message):
    """إرسال إشعار لتيليجرام مع معالجة الأخطاء"""
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        response = session.post(url, json={"chat_id": CHAT_ID, "text": message}, timeout=10)
        response.raise_for_status()
        logger.info("تم إرسال رسالة تيليجرام بنجاح.")
    except Exception as e:
        logger.error(f"فشل إرسال رسالة تيليجرام: {e}")

def check_stop_command(session):
    """التحقق من أمر التوقف (stop) في آخر رسالة - لازم تكون جايه من الـ CHAT_ID بتاعك تحديدًا"""
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates"
    try:
        res = session.get(url, timeout=10).json()
        if res.get("ok") and res.get("result"):
            # هات آخر رسالة جاية فعلاً من الـ CHAT_ID بتاعك بس، تجاهل أي حد تاني كلم البوت
            my_messages = [
                u["message"] for u in res["result"]
                if u.get("message", {}).get("chat", {}).get("id") == int(CHAT_ID)
            ]
            if my_messages:
                last_msg = my_messages[-1].get("text", "").lower().strip()
                if last_msg in ["stop", "قف", "وقف"]:
                    return True
    except Exception as e:
        logger.warning(f"لم أتمكن من جلب التحديثات من تيليجرام: {e}")
    return False

def fetch_page(session):
    """
    يحاول يجيب الصفحة بالاتصال المباشر الأول (مجاني وبلا حدود).
    لو فشل (زي بلوك الـ WAF لـ IP بتاع GitHub Actions)، وفيه SCRAPER_API_KEY،
    يعدي الطلب عن طريق ScraperAPI كخطة بديلة.
    بيرجع (response, source) أو (None, None) لو الاتنين فشلوا.
    """
    # المحاولة 1: اتصال مباشر عادي
    try:
        response = session.get(BASE_URL, timeout=15)
        return response, "direct"
    except requests.exceptions.RequestException as e:
        logger.warning(f"الاتصال المباشر فشل: {e}")

    # المحاولة 2: عن طريق ScraperAPI (لو متاح مفتاح)
    if SCRAPER_API_KEY:
        try:
            logger.info("بجرب عن طريق ScraperAPI بدل الاتصال المباشر...")
            proxy_url = "http://api.scraperapi.com"
            params = {"api_key": SCRAPER_API_KEY, "url": BASE_URL}
            response = requests.get(proxy_url, params=params, timeout=60)
            return response, "scraperapi"
        except requests.exceptions.RequestException as e:
            logger.error(f"الاتصال عن طريق ScraperAPI فشل برضه: {e}")
    else:
        logger.warning("مفيش SCRAPER_API_KEY متسجل - مش هينفع نعمل fallback.")

    return None, None

def extract_date_from_href(href):
    """استخراج التاريخ (YYYYMMDD) من الرابط بشكل آمن باستخدام parse_qs بدل split الهش"""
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
    """الدالة الرئيسية لفحص الموقع واستخراج البيانات"""
    session = get_secure_session()

    if check_stop_command(session):
        logger.info("البوت متوقف حالياً بناءً على أمر الإيقاف (Stop).")
        sys.exit(0)

    try:
        logger.info(f"جاري فحص الرابط: {BASE_URL}")
        response, source = fetch_page(session)

        if response is None:
            error_msg = "⚠️ فشل الاتصال بالموقع تمامًا (مباشر و ScraperAPI الاتنين)."
            logger.error(error_msg)
            send_telegram_message(session, error_msg)
            sys.exit(1)

        logger.info(f"نجح الاتصال عن طريق: {source}")

        if response.status_code != 200:
            error_msg = f"⚠️ تحذير: موقع السينما أرجع حالة غير طبيعية (Status: {response.status_code}, عن طريق: {source})."
            logger.error(error_msg)
            send_telegram_message(session, error_msg)
            sys.exit(1)

        soup = BeautifulSoup(response.text, 'html.parser')
        date_links = soup.select('.date-filter ol li a')

        # ====== نقطة تشخيص مهمة جداً ======
        # لو مفيش أي روابط تواريخ خالص (مش بس جديدة)، ده مش معناه "مفيش أيام جديدة"
        # ده معناه غالباً إن الـ selector مبقاش بيلاقي حاجة (الموقع اتغير أو بيحمّل
        # التواريخ بجافاسكريبت بعد التحميل) - وده لازم تتنبه له فوراً مش بعد فوات الأوان
        if len(date_links) == 0:
            warning_msg = (
                "🛑 تحذير مهم: السكريبت مبقاش بيلاقي أي روابط تواريخ خالص في الصفحة "
                "(مش بس مفيش جديد - مفيش حاجة أصلاً). "
                "غالباً الموقع غيّر الـ HTML structure أو بيحمّل التواريخ بجافاسكريبت. "
                "لازم تتأكد يدوياً دلوقتي، البوت ممكن يكون بيفشل بصمت من غير ما يبعتلك حاجة."
            )
            logger.warning(warning_msg)
            send_telegram_message(session, warning_msg)
            return

        new_dates_found = set()
        for link in date_links:
            href = link.get('href', '')
            date_str = extract_date_from_href(href)
            if date_str and int(date_str) > TARGET_DATE_LIMIT:
                if href.startswith('/'):
                    href = urljoin("https://egy.voxcinemas.com", href)
                new_dates_found.add(href)

        if new_dates_found:
            logger.info(f"تم العثور على {len(new_dates_found)} أيام جديدة!")
            msg = "🚨 إلحق بسرعة يا أحمد! 🚨\nالسينما نزلت أيام جديدة لفيلم سبايدر مان!\n\nالروابط اللي فتحت:\n"
            for u in sorted(new_dates_found):
                msg += f"{u}\n"
            send_telegram_message(session, msg)
        else:
            logger.info(f"لقيت {len(date_links)} تاريخ متاح، بس ولا واحد بعد 12 أغسطس لسه.")

    except requests.exceptions.RequestException as e:
        logger.error(f"خطأ في الشبكة أثناء الاتصال بالموقع: {e}")
    except Exception as e:
        logger.critical(f"خطأ غير متوقع: {e}")

if __name__ == "__main__":
    check_tickets()
