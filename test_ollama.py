import asyncio
import httpx

async def main():
    url = "http://localhost:11434/api/chat"
    payload = {
        "model": "qwen2.5-coder:7b",
        "messages": [{"role": "user", "content": "hi"}],
        "stream": False
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json=payload)
            print(resp.status_code)
            print(resp.text)
    except Exception as e:
        print(f"Failed to connect to localhost: {e}")

    url2 = "http://127.0.0.1:11434/api/chat"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url2, json=payload)
            print(resp.status_code)
            print(resp.text)
    except Exception as e:
        print(f"Failed to connect to 127.0.0.1: {e}")

asyncio.run(main())
