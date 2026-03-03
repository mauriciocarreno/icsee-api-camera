#!/usr/bin/env python3
"""
send_audio_dvrip_v3.py — Versión con Media Header (0x000001FA).
"""

import socket
import struct
import hashlib
import json
import subprocess
import sys
import time

# === CONFIGURACIÓN ===
DEFAULT_IP   = "192.168.0.137"
CAMERA_PORT  = 34567
USERNAME     = "tooru"
PASSWORD     = "Mauricio301q"

# MsgIDs
MSG_LOGIN        = 1000
MSG_OPTALK_CLAIM = 1434
MSG_OPTALK_START = 1430
MSG_OPTALK_DATA  = 1432

SEQ = [0]

def xm_hash(password: str) -> str:
    h = hashlib.md5(password.encode()).digest()
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    return "".join(chars[(h[i] + h[i+1]) % 62] for i in range(0, 16, 2))

def build_pkt(msgid: int, payload, session: int = 0) -> bytes:
    SEQ[0] += 1
    if isinstance(payload, (dict, list)):
        body = (json.dumps(payload, separators=(',', ':')) + '\n\x00').encode()
    else:
        body = bytes(payload)
    
    hdr = (bytes([0xff, 0x00, 0x00, 0x00]) +
           struct.pack('<I', session) +
           struct.pack('<I', SEQ[0]) +
           bytes([0x00, 0x00]) +
           struct.pack('<H', msgid) +
           struct.pack('<I', len(body)))
    return hdr + body

def recv_pkt(sock: socket.socket, timeout: float = 5.0):
    sock.settimeout(timeout)
    header = b''
    while len(header) < 20:
        chunk = sock.recv(20 - len(header))
        if not chunk:
            raise ConnectionError("Connection closed")
        header += chunk
    
    msgid   = struct.unpack('<H', header[14:16])[0]
    bodylen = struct.unpack('<I', header[16:20])[0]
    
    body = b''
    while len(body) < bodylen:
        chunk = sock.recv(min(bodylen - len(body), 65536))
        if not chunk:
            raise ConnectionError("Connection closed during body")
        body += chunk
    return msgid, body

def jrpc(sock, msgid, req_dict, session=0):
    print(f"-> Sending MsgID {msgid}: {req_dict}")
    sock.sendall(build_pkt(msgid, req_dict, session))
    # We might receive multiple packets (e.g. audio from camera)
    # We loop until we find the response MsgID (usually msgid + 1)
    target_rid = msgid + 1
    start_wait = time.time()
    while time.time() - start_wait < 5:
        rid, rbody = recv_pkt(sock)
        if rid == target_rid:
            try:
                resp = json.loads(rbody.decode('utf-8', 'replace').strip('\x00\n '))
                print(f"<- Received MsgID {rid}: {resp}")
                return rid, resp
            except:
                print(f"<- Received MsgID {rid} (non-JSON body)")
                return rid, rbody
        else:
            print(f"<- Received unexpected MsgID {rid}, ignoring...")
    return None, {}

def to_pcma(input_file: str) -> bytes:
    print(f"Converting '{input_file}' to PCM-A...")
    proc = subprocess.run(
        ['ffmpeg', '-y', '-i', input_file,
         '-vn', '-acodec', 'pcm_alaw', '-ar', '8000', '-ac', '1',
         '-f', 'alaw', 'pipe:1'],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    return proc.stdout

def send_audio(audio_pcma: bytes, camera_ip: str) -> bool:
    print(f"Connecting to {camera_ip}...")
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(10)
    sock.connect((camera_ip, CAMERA_PORT))

    # 1. Login
    rid, R = jrpc(sock, MSG_LOGIN, {
        'EncryptType': 'MD5', 'LoginType': 'DVRIP-Web',
        'Name': 'Login', 'PassWord': xm_hash(PASSWORD), 'UserName': USERNAME
    })
    sid = int(R.get('SessionID', '0x0'), 16) if isinstance(R.get('SessionID'), str) else R.get('SessionID', 0)

    # 2. Claim
    jrpc(sock, MSG_OPTALK_CLAIM, {
        'Name': 'OPTalk', 'SessionID': f'0x{sid:08X}',
        'OPTalk': {'Action': 'Claim', 'AudioFormat': {'EncodeType': 'G711_ALAW', 'SampleRate': 8000}}
    }, sid)

    # 3. Start
    jrpc(sock, MSG_OPTALK_START, {
        'Name': 'OPTalk', 'SessionID': f'0x{sid:08X}',
        'OPTalk': {'Action': 'Start'}
    }, sid)

    # 4. Stream with Media Header
    print("Streaming audio with Media Header...")
    block_size = 320
    # Media Header: Signature(4) + unknown(2) + length(2)
    # Signature for audio = \xfa\x01\x00\x00 (0x000001FA)
    # Unknown = \x0e\x02
    
    start_time = time.time()
    sent_bytes = 0
    for i in range(0, len(audio_pcma), block_size):
        block = audio_pcma[i:i+block_size]
        # Signature: 0x00, 0x00, 0x01, 0xFA (Big-Endian as seen in camera packets)
        media_hdr = b'\x00\x00\x01\xfa\x0e\x02' + struct.pack('<H', len(block))
        payload = media_hdr + block
        
        sock.sendall(build_pkt(MSG_OPTALK_DATA, payload, sid))
        sent_bytes += len(block)
        
        # Pacing
        expected = start_time + (sent_bytes / 8000.0)
        time.sleep(max(0, expected - time.time()))

    print(f"Done. Sent {sent_bytes} bytes.")
    sock.close()
    return True

if __name__ == "__main__":
    ip = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_IP
    audio = to_pcma(sys.argv[1])
    send_audio(audio, ip)
