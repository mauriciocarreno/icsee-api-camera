import subprocess
import time
import requests
import os
import signal

def run_test():
    print("Stopping existing processes...")
    subprocess.run("fuser -k 3012/tcp 1986/tcp 8556/tcp", shell=True, stderr=subprocess.DEVNULL)
    time.sleep(2)

    print("Starting server.js...")
    server_proc = subprocess.Popen(["node", "server.js"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    
    # Wait for server and go2rtc to be ready
    time.sleep(15)
    
    print("Checking health...")
    try:
        r = requests.get("http://localhost:3012/health", timeout=5)
        print(f"Health Response: {r.status_code} - {r.text}")
    except Exception as e:
        print(f"Health Check Failed: {e}")

    print("Performing push...")
    try:
        with open("test.mp3", "rb") as f:
            r = requests.post("http://localhost:3012/play-audio", files={"audio": f}, timeout=30)
            print(f"Push Response: {r.status_code} - {r.text}")
    except Exception as e:
        print(f"Push Failed: {e}")

    print("Waiting for logs...")
    time.sleep(10)

    print("--- SERVER & GO2RTC LOGS ---")
    # Kill and read remaining output
    os.kill(server_proc.pid, signal.SIGINT)
    stdout, _ = server_proc.communicate()
    print(stdout)

if __name__ == "__main__":
    run_test()
