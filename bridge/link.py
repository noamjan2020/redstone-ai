"""Framed loopback calls. Session identity is private to each bridge process."""
import json, secrets, socket, struct, os, time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
SESSION = secrets.token_hex(16)

def _read(sock, size):
    buf = bytearray()
    while len(buf)<size:
        chunk=sock.recv(min(size-len(buf),65536))
        if not chunk:
            raise RuntimeError("Lab disconnected. Check status before retrying any write.")
        buf.extend(chunk)
    return buf

def call(name, args):
    payload = json.dumps(dict(name=name, args=args, session=SESSION),allow_nan=False,separators=(',',':')).encode()
    if len(payload)>2_097_152:
        raise ValueError('Payload too large. Split batch.')
    try:
        endpoint = json.loads((DATA/'endpoint.json').read_bytes())
        with socket.create_connection(('127.0.0.1',int(endpoint['port'])), timeout=4) as sock:
            sock.settimeout(85)
            sock.sendall(endpoint['key'].encode('ascii')+struct.pack('!I',len(payload))+payload)
            n, = struct.unpack('!I',_read(sock,4))
            if not 0<n<=8_388_608:
                raise RuntimeError('Invalid reply length')
            reply = json.loads(_read(sock,n))
    except (OSError, KeyError, json.JSONDecodeError) as e:
        raise RuntimeError('Lab unavailable. Start the isolated client and wait for Creative mode. Check status before retrying writes.') from e
    if 'error' in reply:
        raise RuntimeError(reply['error'])
    return reply['result']

@contextmanager
def exclusive():
    """Serialize experiments across Codex windows. Windows releases locks on exit."""
    import msvcrt
    DATA.mkdir(exist_ok=True)
    with (DATA/'experiment.lock').open('a+b') as f:
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as e:
            raise RuntimeError('An experiment is active. Use status or stop.') from e
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK,1)

