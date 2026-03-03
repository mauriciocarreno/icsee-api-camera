
import requests
import re

def probe_onvif(ip):
    url = f"http://{ip}:8899/onvif/device_service"
    headers = {'Content-Type': 'application/soap+xml'}
    
    # GetCapabilities
    body = """<?xml version="1.0" encoding="utf-8"?>
    <soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope" xmlns:tds="http://www.onvif.org/ver10/device/wsdl">
      <soap:Body><tds:GetCapabilities><tds:Category>All</tds:Category></tds:GetCapabilities></soap:Body>
    </soap:Envelope>"""
    
    try:
        r = requests.post(url, data=body, headers=headers, timeout=5)
    except Exception as e:
        print("Error probing capabilities:", e)
        return

    # GetStreamUri
    body_uri = """<?xml version="1.0" encoding="utf-8"?>
    <soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope" xmlns:trt="http://www.onvif.org/ver10/media/wsdl">
      <soap:Body>
        <trt:GetStreamUri>
          <trt:StreamSetup>
            <trt:Stream>RTP-Unicast</trt:Stream>
            <trt:Transport><trt:Protocol>RTSP</trt:Protocol></trt:Transport>
          </trt:StreamSetup>
          <trt:ProfileToken>Profile_1</trt:ProfileToken>
        </trt:GetStreamUri>
      </soap:Body>
    </soap:Envelope>"""
    
    try:
        r = requests.post(f"http://{ip}:8899/onvif/media_service", data=body_uri, headers=headers, timeout=5)
        print("Stream URI Response:", r.status_code)
        # Search for RTSP XML content
        print("Response Snippet:", r.text[:1000])
        uri = re.search(r'rtsp://[0-9\.]+[:0-9]*/[a-zA-Z0-9_/&\.\?=]+', r.text)
        if uri:
            print("Detected RTSP URI:", uri.group(0))
        else:
            print("RTSP URI not found.")
    except Exception as e:
        print("Error getting Stream URI:", e)

if __name__ == "__main__":
    probe_onvif("192.168.0.137")
