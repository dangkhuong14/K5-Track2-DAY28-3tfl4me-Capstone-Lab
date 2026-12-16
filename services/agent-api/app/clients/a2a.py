import os
import uuid
import httpx


async def ask(question):
    async with httpx.AsyncClient(timeout=180) as client:
        response = await client.post('http://research-agent:8000/',
            headers={'Authorization': 'Bearer ' + os.environ['A2A_TOKEN']},
            json={'jsonrpc': '2.0', 'id': uuid.uuid4().hex, 'method': 'message/send',
                  'params': {'message': {'role': 'user', 'messageId': uuid.uuid4().hex,
                            'parts': [{'kind': 'text', 'text': question}]}}})
        response.raise_for_status()
        body = response.json()
        if 'error' in body:
            raise ValueError('Research failed')
        return body['result']
