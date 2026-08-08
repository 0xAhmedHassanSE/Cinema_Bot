import os
import sys
import time
import logging
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup

# ================= إعدادات التسجيل (Logging) =================
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ================= الإعدادات والمتغيرات =================
# قراءة البيانات الحساسة من متغيرات البيئة (GitHub Secrets)
TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '8722946890:AAEmH8lmHKnZHSJZA6AGqeLFnGE0BAAo_1w')
CHAT_ID = os.getenv('CHAT_ID', '996389410')

BASE_URL = "https://egy.voxcinemas.com/showtimes?c=city-centre-almaza&m=spider-man-brand-new-day"
TARGET_DATE_LIMIT = 20260812

# ================= إعدادات الاتصال (Robust Session) =================
def get_secure_session():
    """تهيئة جلسة اتصال تدعم إعادة المحاولة التلقائية في حالة فشل الشبكة"""
    session = requests.Session()
    # المحاولة 3 مرات في حالة أخطاء السيرفر (500, 502, 503, 504)
    retry_strategy = Retry(
        total=3,
        backoff_factor=1, 
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["HEAD", "GET", "OPTIONS"]
    )
    adapter = HTTPAdapter(max_retries=retry_strategy)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    
    # Headers احترافية لتجنب الحظر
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
    """التحقق من أمر التوقف (stop) في آخر رسالة"""
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates"
    try:
        res = session.get(url, timeout=10).json()
        if res.get("ok") and res.get("result"):
            last_msg = res["result"][-1].get("message", {}).get("text", "").lower().strip()
            if last_msg in ["stop", "قف", "وقف"]:
                return True
    except Exception as e:
        logger.warning(f"لم أتمكن من جلب التحديثات من تيليجرام: {e}")
    return False

def check_tickets():
    """الدالة الرئيسية لفحص الموقع واستخراج البيانات"""
    session = get_secure_session()

    if check_stop_command(session):
        logger.info("البوت متوقف حالياً بناءً على أمر الإيقاف (Stop).")
        sys.exit(0)

    try:
        logger.info(f"جاري فحص الرابط: {BASE_URL}")
        response = session.get(BASE_URL, timeout=15)
        
        # التأكد من صحة الاستجابة
        if response.status_code != 200:
            error_msg = f"⚠️ تحذير: موقع السينما أرجع حالة غير طبيعية (Status: {response.status_code})."
            logger.error(error_msg)
            send_telegram_message(session, error_msg)
            sys.exit(1)

        soup = BeautifulSoup(response.text, 'html.parser')
        date_links = soup.select('.date-filter ol li a')
        new_dates_found = set() # استخدمنا Set لمنع تكرار الروابط
        
        for link in date_links:
            href = link.get('href', '')
            if 'd=' in href:
                date_str = href.split('d=')[-1][:8]
                if date_str.isdigit() and int(date_str) > TARGET_DATE_LIMIT:
                    if href.startswith('/'):
                        href = "https://egy.voxcinemas.com" + href
                    new_dates_found.add(href)
        
        if new_dates_found:
            logger.info(f"تم العثور على {len(new_dates_found)} أيام جديدة!")
            msg = f"🚨 إلحق بسرعة يا أحمد! 🚨\nالسينما نزلت أيام جديدة لفيلم سبايدر مان!\n\nالروابط اللي فتحت:\n"
            for u in sorted(list(new_dates_found)):
                msg += f"{u}\n"
            
            send_telegram_message(session, msg)
        else:
            logger.info("لم يتم العثور على أيام جديدة بعد 12 أغسطس.")
            
    except requests.exceptions.RequestException as e:
        logger.error(f"خطأ في الشبكة أثناء الاتصال بالموقع: {e}")
        # لا نرسل رسالة لتيليجرام هنا لتجنب الإزعاج وقت التقطيع المؤقت للشبكة
    except Exception as e:
        logger.critical(f"خطأ غير متوقع: {e}")

if __name__ == "__main__":
    check_tickets()
