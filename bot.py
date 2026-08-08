import requests
import sys
from bs4 import BeautifulSoup

# ================= الإعدادات =================
TELEGRAM_BOT_TOKEN = '8722946890:AAEmH8lmHKnZHSJZA6AGqeLFnGE0BAAo_1w'
CHAT_ID = '996389410'

URLS_TO_CHECK = [
    "https://egy.voxcinemas.com/showtimes?c=city-centre-almaza&m=spider-man-brand-new-day&d=20260815",
    "https://egy.voxcinemas.com/showtimes?c=city-centre-almaza&m=spider-man-brand-new-day&d=20260816"
]
# ============================================

def send_telegram_message(message):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        requests.post(url, json={"chat_id": CHAT_ID, "text": message})
    except:
        pass

def check_stop_command():
    """فحص آخر رسالة مبعوتة للبوت من خلالك"""
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates"
    try:
        res = requests.get(url).json()
        if res.get("ok") and res.get("result"):
            # بنجيب نص آخر رسالة مبعوتة
            last_msg = res["result"][-1].get("message", {}).get("text", "").lower().strip()
            if last_msg in ["stop", "قف", "وقف"]:
                return True
    except:
        pass
    return False

# لو آخر رسالة منك كانت طلب إيقاف، السكريبت هيقفل فوراً
if check_stop_command():
    print("البوت متوقف حالياً بناءً على طلبك.")
    sys.exit()

def check_tickets():
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36"
    }

    for url in URLS_TO_CHECK:
        try:
            response = requests.get(url, headers=headers, timeout=10)
            
            # صمام الأمان: التأكد إن الموقع سامح للبوت بالدخول
            if response.status_code != 200:
                send_telegram_message(f"⚠️ تحذير: موقع السينما حظر البوت (Status: {response.status_code}). لازم تفحص الموقع بنفسك دلوقتي.")
                sys.exit()

            soup = BeautifulSoup(response.text, 'html.parser')
            showtimes = soup.select('.showtimes .showtime')
            
            available_tickets = [t for t in showtimes if 'unavailable' not in t.get('class', [])]
            
            if available_tickets:
                message = f"🚨 إلحق احجز بسرعة! 🚨\nتذاكر فيلم سبايدر مان نزلت في سيتي سنتر ألماظة\nادخل على الرابط ده فوراً:\n{url}"
                send_telegram_message(message)
                
        except Exception as e:
            print(f"حصل خطأ أثناء الفحص: {e}")

check_tickets()
