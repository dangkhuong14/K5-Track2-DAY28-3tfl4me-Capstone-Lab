import os
import httpx


async def request(path, code=None):
    async with httpx.AsyncClient(timeout=30) as client:
        headers = {'Authorization': 'Bearer ' + os.environ['SANDBOX_TOKEN']}
        url = 'http://sandbox-runner:8000' + path
        response = await client.get(url, headers=headers) if code is None else await client.post(url, headers=headers, json={'code': code})
        response.raise_for_status()
        return response.json()
