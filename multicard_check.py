"""
Multicard token so'rovini tekshirish (serverda ishlatiladi):

    python multicard_check.py

Backend bilan bir xil ID/secret ishlatiladi (.env: MULTICARD_APPLICATION_ID, MULTICARD_SECRET).
Bazaga tegmaydi, to'lov yaratmaydi. Secret va token ekranga chiqarilmaydi —
natijani Multicard'ga bemalol yuborish mumkin.
"""
import re
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv

load_dotenv()  # utils.py import qilinishidan oldin bo'lishi shart

from django_app.app_payments.utils import APPLICATION_ID, MULTICARD_AUTH_URL, SECRET_KEY


def hide(text):
    text = re.sub(r'("token"\s*:\s*")[^"]+', r"\1***", text)
    return text.replace(SECRET_KEY, "***") if SECRET_KEY else text


def server_ip():
    try:
        return requests.get("https://api.ipify.org", timeout=10).text.strip()
    except requests.RequestException:
        return "aniqlanmadi"


def main():
    if not APPLICATION_ID or not SECRET_KEY:
        print(".env da MULTICARD_APPLICATION_ID yoki MULTICARD_SECRET yo'q")
        return
    print("Time (UTC):    ", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"))
    print("Server IP:     ", server_ip())
    print("Request:        POST", MULTICARD_AUTH_URL)
    print("application_id:", APPLICATION_ID, f"({len(APPLICATION_ID)} chars)")
    print("secret:         ***")
    print("-" * 60)
    try:
        response = requests.post(
            MULTICARD_AUTH_URL,
            json={"application_id": APPLICATION_ID, "secret": SECRET_KEY},
            timeout=20,
        )
    except requests.RequestException as error:
        print("CONNECTION ERROR:", hide(repr(error)))
        return

    print("Response: HTTP", response.status_code)
    for name, value in response.headers.items():
        if name.lower() != "set-cookie":
            print(f"  {name}: {value}")
    print("Body:", hide(response.text))
    print("-" * 60)
    print("NATIJA:", "token olindi, ishlayapti" if response.status_code == 200 else "token olinmadi")


if __name__ == "__main__":
    main()
