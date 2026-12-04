# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Peter Kokosharov (see LICENSE)
# AI models: openai/gpt-5.4
import base64, hashlib, os, socket, struct, threading, time, unittest
import kktest

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

def _recv_exact(sock, n):
    b=b''
    while len(b)<n:
        c=sock.recv(n-len(b))
        if not c: raise EOFError()
        b+=c
    return b

def ws_connect(port):
    s=socket.create_connection(("127.0.0.1", port), timeout=2)
    key=base64.b64encode(os.urandom(16)).decode()
    req=(f"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
         f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {key}\r\n\r\n").encode()
    s.sendall(req)
    resp=b""
    while b"\r\n\r\n" not in resp:
        resp += s.recv(4096)
    assert b"101" in resp
    accept = base64.b64encode(hashlib.sha1((key+GUID).encode()).digest()).decode()
    assert accept.encode() in resp
    return s

def ws_send(sock, opcode, payload=b""):
    hdr = bytearray([0x80|opcode])
    mask = os.urandom(4)
    n=len(payload)
    if n<126: hdr.append(0x80|n)
    elif n<65536: hdr.append(0x80|126); hdr += struct.pack("!H",n)
    else: hdr.append(0x80|127); hdr += struct.pack("!Q",n)
    hdr += mask
    masked = bytes(b ^ mask[i%4] for i,b in enumerate(payload))
    sock.sendall(bytes(hdr)+masked)

def ws_recv(sock):
    b0,b1 = _recv_exact(sock,2)
    fin = b0&0x80 != 0
    op = b0&0x0F
    n = b1&0x7F
    if n==126: n=struct.unpack("!H",_recv_exact(sock,2))[0]
    elif n==127: n=struct.unpack("!Q",_recv_exact(sock,8))[0]
    data=_recv_exact(sock,n) if n else b''
    return op, data

class Ws(unittest.TestCase):
    def test_echo_text_binary(self):
        from kikokernel import load
        k=load(str(kktest.lib_path()))
        srv=k.server("127.0.0.1",0)
        def worker():
            req=srv.accept(timeout_ms=2000)
            ws=req.websocket()
            while True:
                m=ws.recv(timeout_ms=2000)
                if m is None: break
                if m==("timeout",None): continue
                kind,data=m
                if kind==1: ws.send_text(data.decode())
                else: ws.send_bytes(data)
            ws.free()
        t=threading.Thread(target=worker, daemon=True); t.start()
        s=ws_connect(srv.port)
        ws_send(s,1,b"hello")
        op,data=ws_recv(s)
        self.assertEqual((op,data),(1,b"hello"))
        ws_send(s,2,b"\x00\x01\x02")
        op,data=ws_recv(s)
        self.assertEqual((op,data),(2,b"\x00\x01\x02"))
        ws_send(s,8,struct.pack("!H",1000))
        s.close()
        t.join(timeout=2)
        srv.free()

if __name__ == '__main__':
    unittest.main()
