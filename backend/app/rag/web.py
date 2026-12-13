import hashlib
import ipaddress
import os
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup

from app.models import now


def permitted(url, hosts):
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        if not host or parsed.scheme != "https" or parsed.port not in (443, None) or parsed.username or parsed.password:
            return False
        if host not in hosts or "." not in host or host.endswith((".localhost", ".local", ".internal")):
            return False
        try:
            ipaddress.ip_address(host)
        except ValueError:
            return True
    except ValueError:
        pass
    return False


async def page(client, url, hosts):
    if not permitted(url, hosts):
        return None
    async with client.stream("GET", url, timeout=4, follow_redirects=False) as response:
        if response.status_code != 200 or "text/html" not in response.headers.get("content-type", ""):
            return None
        body = bytearray()
        async for chunk in response.aiter_bytes():
            body.extend(chunk)
            if len(body) > 1_000_000:
                return None
    soup = BeautifulSoup(bytes(body), "html.parser")
    for node in soup(["script", "style", "nav", "header", "footer", "aside", "noscript"]):
        node.decompose()
    main = soup.find("article") or soup.find("main") or soup.body
    return main.get_text(" ", strip=True)[:3000] if main else None


async def search(client, city, places):
    key = os.getenv("BRAVE_SEARCH_API_KEY", "").strip()
    hosts = {host.strip().lower() for host in os.getenv("TRIPWISE_WEB_HOSTS", "").split(",") if host.strip()}
    if not key or not hosts:
        return [], "网络检索未配置"
    records = []
    seen = set()
    failed = False
    for place in places[:3]:
        try:
            response = await client.get("https://api.search.brave.com/res/v1/web/search", timeout=4,
                headers={"X-Subscription-Token": key}, params={
                    "q": f'{city} {place["name"]} 开放时间 临时闭馆 预约 ' +
                         "(" + " OR ".join(f"site:{host}" for host in sorted(hosts)[:5]) + ")",
                    "count": 4})
            response.raise_for_status()
            for hit in response.json().get("web", {}).get("results", [])[:4]:
                url = hit.get("url", "")
                if url in seen:
                    continue
                seen.add(url)
                text = await page(client, url, hosts)
                if text and any(name in text for name in (place["name"], *place["aliases"])):
                    records.append(dict(id="web-" + hashlib.sha256(url.encode()).hexdigest()[:24],
                        place_id=place["id"], text=text, source=url, retrieved_at=now().isoformat(),
                        valid_from=None, valid_to=None, verified=False, score=None))
                    break
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            failed = True
    return records, "部分网络资料获取失败" if failed else (None if records else "未获取适用的网络资料")


def merge(local, web):
    seen = set()
    result = []
    for record in sorted([*local, *web], key=lambda item: (
            0 if item["verified"] else 1, -(item.get("score") or 0))):
        key = (record["place_id"], record["text"].strip())
        if key not in seen:
            seen.add(key)
            result.append(record)
    return result

