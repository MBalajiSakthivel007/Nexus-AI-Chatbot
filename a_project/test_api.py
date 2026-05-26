import requests

url = "https://nexus-ai-backend-3yjg.onrender.com/api/auth/status/"
headers = {
    "Origin": "https://nexus-ai-chatbot-ivory.vercel.app"
}
try:
    resp = requests.get(url, headers=headers)
    print(f"Status Code: {resp.status_code}")
    print(f"Headers: {resp.headers}")
except Exception as e:
    print(f"Error: {e}")
