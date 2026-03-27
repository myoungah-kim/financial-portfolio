"""
One-time script to register a Korean brokerage account with CODEF and get a connectedId.

Works for any supported brokerage — just enter the organization code when prompted.
  미래에셋증권 org code: 0238  (already registered)
  한국투자증권 org code: look up at https://codef.io supported institutions list

Usage:
    .venv/bin/python tracker/register_codef_account.py

Required .env variables:
    CODEF_CLIENT_ID, CODEF_CLIENT_SECRET  – from https://codef.io/#/account/keys
    CODEF_PUBLIC_KEY                      – RSA public key from the same page

After running, paste the printed connectedId into .env:
  For 미래에셋증권: CODEF_MIRAE_CONNECTED_ID=...
  For 한국투자증권: CODEF_KIS_CONNECTED_ID=...
"""

import os
import json
import base64
import urllib.parse
import requests
from dotenv import load_dotenv

load_dotenv()

CLIENT_ID = os.environ["CODEF_CLIENT_ID"]
CLIENT_SECRET = os.environ["CODEF_CLIENT_SECRET"]
PUBLIC_KEY = os.environ["CODEF_PUBLIC_KEY"]

token_url = 'https://oauth.codef.io/oauth/token'
codef_account_create_url = 'https://development.codef.io/v1/account/create'
codef_account_update_url = 'https://development.codef.io/v1/account/update'


def request_token(url, client_id, client_secret):
    return requests.post(
        url,
        data={"grant_type": "client_credentials", "scope": "read"},
        auth=(client_id, client_secret),
    )


def rsa_encrypt(public_key_b64, plaintext):
    try:
        from Crypto.PublicKey import RSA
        from Crypto.Cipher import PKCS1_v1_5 as Cipher_PKCS1_v1_5
    except ImportError:
        raise SystemExit("Missing dependency. Run: .venv/bin/pip install pycryptodome")

    # key_der = base64.b64decode(public_key_b64)
    # pub_key = RSA.import_key(key_der)
    # cipher = PKCS1_v1_5.new(pub_key)
    # encrypted = cipher.encrypt(plaintext.encode("utf-8"))
    # return base64.b64encode(encrypted).decode("utf-8")

    keyDER = base64.b64decode(public_key_b64)
    keyPub = RSA.importKey(keyDER)
    cipher = Cipher_PKCS1_v1_5.new(keyPub)
    cipher_text = cipher.encrypt(plaintext.encode())
    encryptedData = base64.b64encode(cipher_text).decode("utf-8")
    print('encryptedData = ' + encryptedData)

    return encryptedData



def http_sender(url, token, body, method='POST'):
    headers = {
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + token,
    }
    fn = requests.put if method == 'PUT' else requests.post
    response = fn(url, headers=headers, data=urllib.parse.quote(str(json.dumps(body))))
    print('response.status_code = ' + str(response.status_code))
    print('response.text = ' + urllib.parse.unquote_plus(response.text))
    return response


def read_cert_file_as_b64(path: str) -> str:
    """Read a certificate file (.der or .key) and return it as a base64 string."""
    with open(path, 'rb') as f:
        return base64.b64encode(f.read()).decode('utf-8')


if __name__ == "__main__":
    print("CODEF 계정 등록 / 업데이트")
    print("기관코드 예시: 미래에셋증권=0238 / 한국투자증권=0243")
    print()

    MODE       = input("작업 선택 — create (신규) / update (기존 수정) [update]: ").strip().lower() or "update"
    ORG_CODE   = input("기관코드 (organization code):                          ").strip()
    LOGIN_TYPE = input("로그인 방식 — 0 (인증서) / 1 (ID+비밀번호) [0]:       ").strip() or "0"
    BROK_ID    = input("증권사 로그인 ID:                                       ").strip()
    BROK_PW    = input("비밀번호 (인증서 비밀번호 or 로그인 비밀번호):          ").strip()

    if LOGIN_TYPE == "0":
        DER_PATH = input("DerFile 경로 (signCert.der):                        ").strip()
        KEY_PATH = input("KeyFile 경로 (signPri.key):                         ").strip()

    print("\n[1/4] Getting CODEF access token...")
    response_oauth = request_token(token_url, CLIENT_ID, CLIENT_SECRET)
    if response_oauth.status_code == 200:
        token = json.loads(response_oauth.text)['access_token']
        print('access_token = ' + token)
    else:
        raise SystemExit('토큰발급 오류: ' + response_oauth.text)

    print("\n[2/4] Encrypting password with CODEF RSA public key...")
    encrypted_pw = rsa_encrypt(PUBLIC_KEY, BROK_PW)

    account_entry = {
        "countryCode":  "KR",
        "businessType": "ST",
        "clientType":   "A",
        "organization": ORG_CODE,
        "loginType":    LOGIN_TYPE,
        "id":           BROK_ID,
        "password":     encrypted_pw,
    }

    if LOGIN_TYPE == "0":
        print("\n[3/4] Reading and base64-encoding certificate files...")
        der_b64 = read_cert_file_as_b64(DER_PATH)
        key_b64 = read_cert_file_as_b64(KEY_PATH)
        print(f"  DerFile: {len(der_b64)} chars (b64)")
        print(f"  KeyFile: {len(key_b64)} chars (b64)")
        account_entry["certType"] = "1"   # 공인인증서
        account_entry["derFile"]  = der_b64
        account_entry["keyFile"]  = key_b64
    else:
        print("\n[3/4] Skipped (loginType 1 — no certificate files needed)")

    if MODE == "update":
        CONNECTED_ID = os.environ.get("CODEF_KIS_CONNECTED_ID", "").strip()
        if not CONNECTED_ID:
            CONNECTED_ID = input("업데이트할 connectedId: ").strip()
        body = {"connectedId": CONNECTED_ID, "accountList": [account_entry]}
        print(f"\n[4/4] Updating connectedId={CONNECTED_ID} for org={ORG_CODE}...")
        response = http_sender(codef_account_update_url, token, body)
    else:
        body = {"accountList": [account_entry]}
        print(f"\n[4/4] Creating new account for org={ORG_CODE}...")
        response = http_sender(codef_account_create_url, token, body)

    raw = urllib.parse.unquote_plus(response.text)
    if not raw.strip():
        raise SystemExit(f"Empty response (HTTP {response.status_code}) — check URL or credentials")
    result = json.loads(raw)
    connected_id = result.get("connectedId") or result.get("data", {}).get("connectedId")
    if connected_id:
        print(f"\n✓ connectedId: {connected_id}")
        if MODE == "create":
            print(f"\nAdd this to your .env file:")
            print(f"CODEF_KIS_CONNECTED_ID={connected_id}   # if org={ORG_CODE} is 한국투자증권")
    else:
        print("\nconnectedId not found in response — check the full response above.")
