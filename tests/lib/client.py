import json
import urllib.request
import urllib.error
import uuid


class Client:
    def __init__(self, env, role='analyst'):
        self.role = role
        self.token = ''
        self.token = self.request('/auth/login', {'username': role, 'password': env[role.upper() + '_PASSWORD']})['access_token']

    def request(self, path, body=None, status=200):
        headers = {'Content-Type': 'application/json'}
        if self.token:
            headers['Authorization'] = 'Bearer ' + self.token
        req = urllib.request.Request('http://127.0.0.1:28101' + path,
            data=None if body is None else json.dumps(body).encode('utf-8'), headers=headers)
        try:
            response = urllib.request.urlopen(req, timeout=240)
        except urllib.error.HTTPError as exc:
            assert exc.code == status, f'{path}: HTTP {exc.code}, expected {status}'
            return None
        with response:
            assert response.status == status
            return json.load(response)

    def tool(self, name, **args):
        return self.request('/tools/call', {'tool': name, 'args': args})['result']

    def chat(self, message, thread_id=None):
        return self.request('/chat', {'message': message, 'thread_id': thread_id or uuid.uuid4().hex})

    def resume(self, result, approve, status=200):
        return self.request('/chat/resume', {'thread_id': result['thread_id'], 'approve': approve}, status)
