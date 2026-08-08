import requests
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
    payload = {
        "chat_id": CHAT_ID,
        "text": message
    }
    try:
        requests.post(url, json=payload)
    except Exception as e:
        print(f"حصل خطأ في إرسال رسالة تيليجرام: {e}")

def check_tickets():
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36"
    }

    for url in URLS_TO_CHECK: 
        try:
            response = requests.get(url, headers=headers)
            soup = BeautifulSoup(response.text, 'html.parser')
            
            showtimes = soup.select('.showtimes .showtime')
            available_tickets = [t for t in showtimes if 'unavailable' not in t.get('class', [])]
            
            if available_tickets:
                message = f"🚨 إلحق احجز بسرعة! 🚨\nتذاكر فيلم سبايدر مان نزلت في سيتي سنتر ألماظة\nادخل على الرابط ده فوراً:\n{url}"
                send_telegram_message(message)
                print(f"تم إرسال إشعار: التذاكر متاحة للرابط {url}")

        except Exception as e:
            print(f"حصلت مشكلة أثناء فحص الرابط: {e}")

check_tickets()