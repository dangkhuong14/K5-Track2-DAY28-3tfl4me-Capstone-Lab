"""Stdlib streamable-HTTP MCP client. Never prints authorization headers."""
import argparse
import json
import os
import urllib.request

class MCPClient:
    def __init__(self, url, token, jwt_token=None):
        self.url = url
        self.headers = {'Authorization': 'Bearer ' + token,
            'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}
        if jwt_token:
            for alias in ('mcp_data', 'mcp_knowledge', 'mcp_actions'):
                self.headers['x-mcp-' + alias + '-authorization'] = 'Bearer ' + jwt_token
        self.sequence = 0
        result = self.rpc('initialize', {'protocolVersion': '2025-03-26', 'capabilities': {},
            'clientInfo': {'name': 'day28-probe', 'version': '1.0'}})
        self.headers['MCP-Protocol-Version'] = result['protocolVersion']
        self.rpc('notifications/initialized', notification=True)

    def rpc(self, method, params=None, notification=False):
        self.sequence += 1
        body = {'jsonrpc': '2.0', 'method': method}
        if not notification:
            body['id'] = self.sequence
        if params is not None:
            body['params'] = params
        req = urllib.request.Request(self.url, data=json.dumps(body).encode('utf-8'), headers=self.headers)
        with urllib.request.urlopen(req, timeout=180) as response:
            if response.headers.get('Mcp-Session-Id'):
                self.headers['Mcp-Session-Id'] = response.headers['Mcp-Session-Id']
            text = response.read().decode('utf-8')
        if notification or not text:
            return None
        if text.lstrip().startswith('data:') or 'event: message' in text:
            messages = [json.loads(line[5:].strip()) for line in text.splitlines() if line.startswith('data:')]
            message = next(item for item in messages if item.get('id') == self.sequence)
        else:
            message = json.loads(text)
        if 'error' in message:
            raise RuntimeError('MCP JSON-RPC error: ' + str(message['error']))
        return message['result']

    def tools(self):
        return self.rpc('tools/list')['tools']

    def call(self, name, arguments):
        return self.rpc('tools/call', {'name': name, 'arguments': arguments})

def tool_value(result):
    if result.get('isError'):
        raise RuntimeError('MCP tool returned an error')
    structured = result.get('structuredContent')
    if structured is not None:
        return structured.get('result', structured)
    texts = [part['text'] for part in result.get('content', []) if part.get('type') == 'text']
    values = [json.loads(text) for text in texts]
    return values[0] if len(values) == 1 else values

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url')
    parser.add_argument('--tool')
    parser.add_argument('--args', default='{}')
    args = parser.parse_args()
    client = MCPClient(args.url, os.environ['MCP_TOKEN'], os.environ.get('MCP_USER_JWT'))
    print(json.dumps(client.call(args.tool, json.loads(args.args)) if args.tool else client.tools(), ensure_ascii=False))
