import httpx

def list_free():
    res = httpx.get("https://openrouter.ai/api/v1/models").json()
    free_models = [m["id"] for m in res["data"] if "free" in m["id"].lower()]
    print(free_models)

if __name__ == "__main__":
    list_free()
