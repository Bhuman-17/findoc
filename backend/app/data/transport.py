"""Bounded JSON transport for fixed provider endpoints; never expose error bodies."""
import json
import time
import httpx

class ProviderHTTPError(RuntimeError):
    def __init__(self,status):
        self.status_code=status
        super().__init__('Provider returned HTTP '+str(status))

def read_json(url,*,params=None,headers=None,max_bytes=4*1024*1024,seconds=25):
    deadline=time.monotonic()+seconds
    raw=bytearray()
    with httpx.Client(timeout=httpx.Timeout(min(12,seconds),connect=min(4,seconds)),follow_redirects=False,headers=headers) as client:
        with client.stream('GET',url,params=params) as response:
            if response.status_code!=200:raise ProviderHTTPError(response.status_code)
            if int(response.headers.get('content-length','0'))>max_bytes:raise ValueError('Provider response too large')
            for chunk in response.iter_bytes():
                raw.extend(chunk)
                if len(raw)>max_bytes or time.monotonic()>deadline:raise ValueError('Provider response exceeded byte/time budget')
    payload=json.loads(raw)
    if not isinstance(payload,dict):raise ValueError('Provider JSON is not an object')
    return payload
