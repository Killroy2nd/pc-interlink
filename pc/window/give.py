# SPDX-License-Identifier: GPL-3.0-or-later
"""Hands the phone app to a phone in the same Wi-Fi: one file at one secret address, only while the code is on the screen."""
import http.server, os, secrets, socket, threading


def my_address():
    """The address of this PC in the network it uses. Nothing is sent for this."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try: s.connect(('192.0.2.1', 9)); return s.getsockname()[0]
    except OSError: return None
    finally: s.close()


class Give:
    def __init__(self, file, name, fetched):
        """`fetched` is called from another thread when a phone has the whole file."""
        a = my_address()
        if not a: raise OSError('no network')
        path = f'/{secrets.token_urlsafe(9)}/{name}'

        class One(http.server.BaseHTTPRequestHandler):
            timeout = 20; server_version = 'x'; sys_version = ''
            def do_GET(self, body=True):
                if not secrets.compare_digest(self.path.encode(), path.encode()): return self.send_error(404)
                with open(file, 'rb') as f:
                    n = os.fstat(f.fileno()).st_size
                    self.send_response(200); self.send_header('Content-Type', 'application/vnd.android.package-archive'); self.send_header('Content-Length', str(n))
                    self.send_header('Content-Disposition', f'attachment; filename="{name}"'); self.send_header('Cache-Control', 'no-store'); self.end_headers()
                    if body: self.copyfile(f, self.wfile); fetched()
            def copyfile(self, f, to):
                while b := f.read(65536): to.write(b)
            def do_HEAD(self): self.do_GET(False)
            def log_message(self, *_): pass

        class Few(http.server.ThreadingHTTPServer):
            daemon_threads = True; room = threading.Semaphore(8)
            def handle_error(self, *_): pass  # a phone that hangs up in the middle
            def process_request(self, r, who):
                if not self.room.acquire(blocking=False): return self.shutdown_request(r)
                super().process_request(r, who)
            def process_request_thread(self, r, who):
                try: super().process_request_thread(r, who)
                finally: self.room.release()
        self.server = Few((a, 0), One); self.url = f'http://{a}:{self.server.server_address[1]}{path}'
        threading.Thread(target=self.server.serve_forever, args=(.2,), daemon=True).start()
    def end(self): threading.Thread(target=lambda: (self.server.shutdown(), self.server.server_close()), daemon=True).start()
