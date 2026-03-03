#!/usr/bin/env python3
"""
send_audio_dvrip_v2.py — Versión mejorada para enviar audio a cámaras DVRIP.
Implementa correcciones sugeridas:
1. Header version 0x00 (en lugar de 0x01).
2. Espera respuesta de OPTalk Start.
3. JSON de OPTalk Claim más completo.
4. Bloques de audio de 160 bytes (20ms).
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
MSG_OPTALK_CLAIM = 1434  # OPTalkClaim
MSG_OPTALK_START = 1430  # OPTalkStart
MSG_OPTALK_DATA  = 1432  # OPTalkData (frames de audio)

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
    
    # Header 20 bytes: 0xFF, Version (0x00, 0x00, 0x00), Session, Seq, Total, MsgID, BodyLen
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
    rid, rbody = recv_pkt(sock)
    try:
        resp = json.loads(rbody.decode('utf-8', 'replace').strip('\x00\n '))
        print(f"<- Received MsgID {rid}: {resp}")
        return rid, resp
    except Exception as e:
        print(f"<- Received MsgID {rid} (failed to parse JSON): {rbody[:100]}")
        return rid, {}

def to_pcma(input_file: str) -> bytes:
    print(f"Converting '{input_file}' to PCM-A 8kHz mono...")
    proc = subprocess.run(
        ['ffmpeg', '-y', '-i', input_file,
         '-vn', '-acodec', 'pcm_alaw', '-ar', '8000', '-ac', '1',
         '-f', 'alaw', 'pipe:1'],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    if proc.returncode != 0:
        print("FFmpeg error:", proc.stderr.decode()[-500:], file=sys.stderr)
        sys.exit(1)
    return proc.stdout

def send_audio(audio_pcma: bytes, camera_ip: str) -> bool:
    print(f"Connecting to {camera_ip}:{CAMERA_PORT}...")
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(10)
    try:
        sock.connect((camera_ip, CAMERA_PORT))
    except Exception as e:
        print(f"Connection failed: {e}")
        return False

    # 1. Login
    rid, R = jrpc(sock, MSG_LOGIN, {
        'EncryptType': 'MD5', 'LoginType': 'DVRIP-Web',
        'Name': 'Login', 'PassWord': xm_hash(PASSWORD), 'UserName': USERNAME
    })
    if R.get('Ret') not in (100, 200, 515):
        print("Login failed.")
        sock.close()
        return False
    
    sid_str = R.get('SessionID', '0x0')
    sid = int(sid_str, 16) if isinstance(sid_str, str) else int(sid_str)

    # 2. OPTalk Claim
    rid, R = jrpc(sock, MSG_OPTALK_CLAIM, {
        'Name': 'OPTalk',
        'SessionID': f'0x{sid:08X}',
        'OPTalk': {
            'Action': 'Claim',
            'AudioFormat': {
                'EncodeType': 'G711_ALAW',
                'BitRate': 128,
                'SampleBit': 8,
                'SampleRate': 8000
            }
        }
    }, sid)
    if R.get('Ret') != 100:
        print("OPTalk Claim failed.")
        sock.close()
        return False

    # 3. OPTalk Start
    rid, R = jrpc(sock, MSG_OPTALK_START, {
        'Name': 'OPTalk',
        'SessionID': f'0x{sid:08X}',
        'OPTalk': {
            'Action': 'Start'
        }
    }, sid)
    if R.get('Ret') != 100:
        print("OPTalk Start failed.")
        # Some cameras might return 100 in rid=1431
        if R.get('Ret') is None:
             print("Warning: No Ret code in Start response, continuing anyway...")
        else:
             sock.close()
             return False

    # 4. Stream audio blocks
    print(f"Streaming {len(audio_pcma)} bytes...")
    block_size = 160  # 20ms @ 8kHz
    sent_bytes = 0
    # Use a small delay to simulate real-time
    interval = 0.020 
    
    start_time = time.time()
    for i in range(0, len(audio_pcma), block_size):
        block = audio_pcma[i:i+block_size]
        # MsgID 1432 for data
        sock.sendall(build_pkt(MSG_OPTALK_DATA, block, sid))
        sent_bytes += len(block)
        
        # Real-time pacing
        expected_time = start_time + (sent_bytes / 8000.0)
        sleep_time = expected_time - time.time()
        if sleep_time > 0:
            time.sleep(sleep_time)
            
    print(f"Sent {sent_bytes} bytes.")

    # 5. OPTalk Stop
    try:
        jrpc(sock, MSG_OPTALK_START, {
            'Name': 'OPTalk',
            'SessionID': f'0x{sid:08X}',
            'OPTalk': {
                'Action': 'Stop'
            }
        }, sid)
    except:
        pass

    sock.close()
    return True

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <file.mp3> [ip]")
        sys.exit(1)
    
    ip = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_IP
    audio = to_pcma(sys.argv[1])
    if send_audio(audio, ip):
        print("Success.")
    else:
        print("Failed.")
