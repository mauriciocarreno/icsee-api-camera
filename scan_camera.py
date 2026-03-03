import socket
import threading
from queue import Queue

target_prefix = "192.168.0."
port = 34567
timeout = 1

def scan_ip(ip, results):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        try:
            s.connect((ip, port))
            results.append(ip)
        except:
            pass

threads = []
results = []

for i in range(1, 255):
    ip = f"{target_prefix}{i}"
    t = threading.Thread(target=scan_ip, args=(ip, results))
    threads.append(t)
    t.start()

for t in threads:
    t.join()

if results:
    print("Found DVRIP device at:")
    for r in results:
        print(r)
else:
    print("No DVRIP device found.")
