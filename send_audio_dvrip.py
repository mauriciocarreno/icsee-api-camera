#!/usr/bin/env python3
"""
send_audio_dvrip.py — Versión final optimizada para la API.
Envía audio PCM-A a cámaras iCSee/DVRIP usando Media Headers.
"""

import socket
import struct
import hashlib
import json
import subprocess
import sys
import time

# === CONFIGURACIÓN POR DEFECTO ===
DEFAULT_IP   = "192.168.0.137"
CAMERA_PORT  = 34567
USERNAME     = "tooru"
PASSWORD     = "Mauricio301q"

def xm_hash(password: str) -> str:
    h = hashlib.md5(password.encode()).digest()
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    return "".join(chars[(h[i] + h[i+1]) % 62] for i in range(0, 16, 2))

def build_pkt(msgid, payload, sid=0, seq=1):
    """Construye un paquete DVRIP estándar de 20 bytes + payload."""
    if isinstance(payload, (dict, list)):
        body = (json.dumps(payload, separators=(',', ':')) + '\n\x00').encode()
    else:
        body = bytes(payload)
    
    # Header: Head(1), Ver(1), Res(2), SID(4), Seq(4), Total(2), MsgID(2), Len(4)
    hdr = struct.pack('<BBBBIIHHII', 0xff, 0, 0, 0, sid, seq, 0, msgid, len(body), 0)
    return hdr[:20] + body

def recv_pkt(sock: socket.socket):
    """Lee un paquete DVRIP del socket."""
    header = sock.recv(20)
    if not header or len(header) < 20:
        return 0, b''
    msgid = struct.unpack('<H', header[14:16])[0]
    bodylen = struct.unpack('<I', header[16:20])[0]
    body = b''
    while len(body) < bodylen:
        chunk = sock.recv(min(bodylen - len(body), 65536))
        if not chunk: break
        body += chunk
    return msgid, body

def to_pcma(input_file: str) -> bytes:
    """Convierte audio a PCM-A 8kHz Mono usando FFmpeg."""
    print(f"Convirtiendo {input_file}...")
    proc = subprocess.run(
        ['ffmpeg', '-y', '-i', input_file,
         '-vn', '-acodec', 'pcm_alaw', '-ar', '8000', '-ac', '1',
         '-f', 'alaw', 'pipe:1'],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    if proc.returncode != 0:
        print(f"FFmpeg error: {proc.stderr.decode()}", file=sys.stderr)
        sys.exit(1)
    return proc.stdout

def send_audio(audio_pcma: bytes, camera_ip: str) -> bool:
    print(f"Conectando a {camera_ip}...")
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(5)
    try:
        sock.connect((camera_ip, CAMERA_PORT))
    except Exception as e:
        print(f"Error de conexión: {e}")
        return False

    # 1. Login
    login_req = {
        "Name": "Login",
        "UserName": USERNAME,
        "PassWord": xm_hash(PASSWORD),
        "LoginType": "DVRIP-Web",
        "EncryptType": "MD5"
    }
    sock.sendall(build_pkt(1000, login_req))
    rid, body = recv_pkt(sock)
    try:
        resp = json.loads(body.decode('utf-8', 'replace').strip('\x00\n '))
        ret = resp.get('Ret')
        sid_val = resp.get('SessionID', '0x0')
        sid_int = int(sid_val, 16) if isinstance(sid_val, str) else sid_val
        sid_hex = f"0x{sid_int:08x}"
        print(f"Login OK: SID={sid_hex}")
    except:
        print("Error parseando respuesta de Login")
        return False

    # 2. OPTalk Claim
    claim_req = {
        "Name": "OPTalk",
        "SessionID": sid_hex,
        "OPTalk": {
            "Action": "Claim",
            "AudioFormat": {"EncodeType": "G711_ALAW", "SampleRate": 8000}
        }
    }
    sock.sendall(build_pkt(1434, claim_req, sid_int))
    recv_pkt(sock) # Ignoramos respuesta del claim

    # 3. OPTalk Start
    start_req = {
        "Name": "OPTalk",
        "SessionID": sid_hex,
        "OPTalk": {"Action": "Start"}
    }
    sock.sendall(build_pkt(1430, start_req, sid_int))
    # No esperamos respuesta de Start para empezar a transmitir rápido
    
    # 4. Stream de audio con Media Headers
    print(f"Transmitiendo {len(audio_pcma)} bytes...")
    block_size = 320 # 40ms
    start_time = time.time()
    sent_bytes = 0
    
    for i in range(0, len(audio_pcma), block_size):
        block = audio_pcma[i:i+block_size]
        if not block: break
        
        # Media Header (8 bytes): 00 00 01 FA + Codec 0E + ? 02 + Len (Little-endian)
        mhdr = b'\x00\x00\x01\xfa\x0e\x02' + struct.pack('<H', len(block))
        payload = mhdr + block
        
        # Enviamos con MsgID 1432 (TALK_CU_PU_DATA)
        sock.sendall(build_pkt(1432, payload, sid_int, (i//block_size) + 2))
        sent_bytes += len(block)
        
        # Pacing: Control de velocidad para tiempo real
        expected_time = start_time + (sent_bytes / 8000.0)
        sleep_time = expected_time - time.time()
        if sleep_time > 0:
            time.sleep(sleep_time)
            
        # Limpiamos el socket de audio entrante (lo que la cámara nos manda)
        try:
            sock.settimeout(0.001)
            while sock.recv(1024): pass
        except:
            pass

    print("Transmisión finalizada.")
    
    # 5. OPTalk Stop
    try:
        sock.settimeout(1)
        stop_req = {"Name":"OPTalk","SessionID":sid_hex,"OPTalk":{"Action":"Stop"}}
        sock.sendall(build_pkt(1430, stop_req, sid_int))
    except:
        pass

    sock.close()
    return True

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(f"Uso: {sys.argv[0]} <archivo_audio> [ip_camara]")
        sys.exit(1)
        
    audio_file = sys.argv[1]
    ip = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_IP
    
    audio_data = to_pcma(audio_file)
    if send_audio(audio_data, ip):
        print("Éxito.")
    else:
        print("Fallo.")
        sys.exit(1)
