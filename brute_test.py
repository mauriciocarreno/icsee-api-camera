import subprocess
import time
import requests
import os
import signal

def run_brute_test():
    print("Stopping existing processes...")
    subprocess.run("fuser -k 3012/tcp 1986/tcp 8556/tcp", shell=True, stderr=subprocess.DEVNULL)
    time.sleep(2)

    print("Starting go2rtc with brute-force config...")
    go_proc = subprocess.Popen(["./go2rtc", "-c", "go2rtc.yaml"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    
    time.sleep(10)
    
    targets = ["camera137_t1", "camera137_t2", "camera234_t1", "camera234_t2"]
    
    for target in targets:
        print(f"\n--- TESTING TARGET: {target} ---")
        try:
            # First probe to initialize the stream
            requests.get(f"http://localhost:1986/api/streams?src={target}", timeout=5)
            time.sleep(2)
            
            # Then push audio
            print(f"Pushing audio to {target}...")
            with open("test.mp3", "rb") as f:
                # We'll use the ffmpeg pipe approach but via a sub-shell to keep it simple
                cmd = f"ffmpeg -re -i test.mp3 -acodec pcm_alaw -ar 8000 -ac 1 -f wav - | curl -s -X POST --data-binary @- 'http://localhost:1986/api/push?dst={target}&backchannel=1'"
                subprocess.run(cmd, shell=True)
            
            time.sleep(5)
        except Exception as e:
            print(f"Error testing {target}: {e}")

    print("\n--- FINAL LOG ANALYSIS ---")
    os.kill(go_proc.pid, signal.SIGINT)
    stdout, _ = go_proc.communicate()
    
    # Buscamos trazas de dvrip exitosas o fallidas
    lines = stdout.split("\n")
    for line in lines:
        if "[dvrip]" in line or "error" in line.lower() or "talk" in line.lower():
            print(line)

if __name__ == "__main__":
    run_brute_test()
