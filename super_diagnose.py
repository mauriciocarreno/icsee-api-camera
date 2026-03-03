#!/usr/bin/env python3
import socket, struct, hashlib, json, subprocess, sys, time

# Config
IP = "192.168.0.137"
PORT = 34567
USER = "tooru"
PASS = "Mauricio301q"

def xm_hash(p):
    h = hashlib.md5(p.encode()).digest()
    c = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    return "".join(c[(h[i] + h[i+1]) % 62] for i in range(0, 16, 2))

def build_pkt(msgid, payload, sid=0, seq=1):
    if isinstance(payload, (dict, list)):
        body = (json.dumps(payload, separators=(',', ':')) + '\n\x00').encode()
    else:
        body = bytes(payload)
    hdr = struct.pack('<BBBBIIHHII', 0xff, 0, 0, 0, sid, seq, 0, msgid, len(body), 0)
    # DVRIP header is 20 bytes: ff, 00, 00, 00 (4) + sid (4) + seq (4) + total (2) + msgid (2) + len (4)
    # wait, the struct.pack above is 1+1+1+1+4+4+2+2+4 = 20. Correct.
    return hdr[:20] + body

def recv_pkt(s):
    h = s.recv(20)
    if not h: return 0, b''
    msgid = struct.unpack('<H', h[14:16])[0]
    blen = struct.unpack('<I', h[16:20])[0]
    b = s.recv(blen)
    return msgid, b

def run_test():
    s = socket.socket()
    s.settimeout(5)
    s.connect((IP, PORT))
    
    # Login
    s.sendall(build_pkt(1000, {"Name":"Login","UserName":USER,"PassWord":xm_hash(PASS),"LoginType":"DVRIP-Web","EncryptType":"MD5"}))
    rid, b = recv_pkt(s)
    print(f"Login response raw: {b}")
    R = json.loads(b.decode('utf-8', 'replace').strip('\x00\n '))
    print(f"Login response JSON: {R}")
    sid_val = R.get('SessionID', 0)
    sid_int = int(sid_val, 16) if isinstance(sid_val, str) else sid_val
    sid_hex = f"0x{sid_int:08x}" # lowercase hex
    print(f"Logged in. SID={sid_hex}")

    # Claim
    s.sendall(build_pkt(1434, {"Name":"OPTalk","SessionID":sid_hex,"OPTalk":{"Action":"Claim","AudioFormat":{"EncodeType":"G711_ALAW","SampleRate":8000}}}, sid_int))
    recv_pkt(s) # skip response

    # Start
    s.sendall(build_pkt(1430, {"Name":"OPTalk","SessionID":sid_hex,"OPTalk":{"Action":"Start"}}, sid_int))
    rid_s, b_s = recv_pkt(s)
    print(f"Start response: MsgID={rid_s}, body={b_s}")
    
    print("Handshake done. Starting stream...")
    # Prepare audio
    audio = subprocess.run(['ffmpeg', '-i', 'test.mp3', '-acodec', 'pcm_alaw', '-ar', '8000', '-ac', '1', '-f', 'alaw', 'pipe:1'], stdout=subprocess.PIPE).stdout
    
    start_time = time.time()
    for i in range(0, len(audio), 320):
        block = audio[i:i+320]
        # Media Header (8 bytes)
        # Signature 00 00 01 FA + Codec 0E + ? 02 + Len (Little-endian 320 = 40 01)
        mhdr = b'\x00\x00\x01\xfa\x0e\x02\x40\x01'
        payload = mhdr + block
        
        # Send with MsgID 1432
        s.sendall(build_pkt(1432, payload, sid_int, i//320 + 2))
        
        # Also try sending with MsgID 1412 in parallel? No, let's just wait and see.
        time.sleep(0.035) # slightly faster than 40ms to avoid buffer underrun
        
        # Drain incoming audio from camera to avoid buffer issues
        try:
            s.settimeout(0.001)
            while True:
                rid, rb = recv_pkt(s)
                if not rid: break
        except:
            pass

    print("Done.")
    s.close()

run_test()
