"""Checks that the code runner works for each language: python check_runner.py"""
import os, sys
import requests

URL = os.environ.get("JUDGE0_URL", "https://ce.judge0.com").rstrip("/")
HEADERS = {"X-Auth-Token": os.environ["JUDGE0_TOKEN"]} if os.environ.get("JUDGE0_TOKEN") else {}
TESTS = {
    "C": (50, '#include <stdio.h>\nint main(void){puts("ok");return 0;}'),
    "C++": (54, '#include <iostream>\nint main(){std::cout<<"ok";}'),
    "Java": (62, 'public class Main{public static void main(String[] a){System.out.println("ok");}}'),
    "Python": (71, 'print("ok")'),
}
failed = False
for name, (lang, code) in TESTS.items():
    try:
        r = requests.post(f"{URL}/submissions?base64_encoded=false&wait=true",
                          json={"language_id": lang, "source_code": code}, headers=HEADERS, timeout=30)
        r.raise_for_status()
        good = (r.json().get("stdout") or "").strip() == "ok"
        detail = "" if good else r.json()
    except (requests.RequestException, ValueError) as e:
        good, detail = False, e
    failed |= not good
    print(f"{name:7} {'OK' if good else 'FAILED'} {detail}")
sys.exit(1 if failed else 0)
