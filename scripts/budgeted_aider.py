"""Run Aider with a loopback-only, budgeted OpenAI-compatible DeepSeek endpoint."""
import json
import os
import secrets
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from deepseek_budget import guarded_response


def main(args):
    models = {'deepseek-chat': 'deepseek-flash', 'deepseek-reasoner': 'deepseek-v4-pro',
              'deepseek-flash': 'deepseek-flash', 'deepseek-v4-pro': 'deepseek-v4-pro'}
    model = models[os.environ.get('AIDER_BUDGET_MODEL', 'deepseek-flash').removeprefix('deepseek/')]
    provider_key = os.environ['DEEPSEEK_API_KEY']
    local_key = secrets.token_hex(32)
    failures = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path != '/v1/chat/completions' or self.headers.get('Authorization') != 'Bearer ' + local_key:
                self.send_error(403)
                return
            try:
                length = int(self.headers['Content-Length'])
                if not 0 < length <= 4_000_000:
                    raise ValueError('Unexpected request size')
                payload = json.loads(self.rfile.read(length))
                answer = json.dumps(guarded_response(provider_key, payload)).encode()
            except Exception as exc:
                failures.append(type(exc).__name__)
                self.send_error(400, 'Budgeted provider request failed')
                return
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

    with HTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        env = os.environ.copy()
        env.pop('DEEPSEEK_API_KEY')
        env.update(OPENAI_API_KEY=local_key, OPENAI_API_BASE=f'http://127.0.0.1:{server.server_port}/v1')
        try:
            result = subprocess.run(['aider', '--model', 'openai/' + model, '--openai-api-base',
                                     env['OPENAI_API_BASE'], *args], env=env)
        finally:
            server.shutdown()
            thread.join()
    return result.returncode or int(bool(failures))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
