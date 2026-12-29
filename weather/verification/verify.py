#!/usr/bin/env python3
"""Independent black-box tests of the pinned local teaching contract."""
from __future__ import annotations
import argparse
import copy
import hashlib
import http.client
import http.server
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
ORACLE=HERE/"oracle.json"
PIN=(HERE/"oracle.sha256").read_text().split()[0]
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
if digest(ORACLE)!=PIN: raise SystemExit("oracle digest mismatch")
O=json.loads(ORACLE.read_text())
for file,key in [("CONTRACT.md","contract_sha256"),("weather.feature","feature_sha256")]:
    if digest(ROOT/"specification"/file)!=O[key]: raise SystemExit("contract/feature digest mismatch")

class Provider(http.server.ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self):
        super().__init__(("127.0.0.1",0),ProviderHandler)
        self.case=None
        self.calls=[]
        self.lock=threading.Lock()
    def configure(self,case):
        with self.lock:
            self.case=copy.deepcopy(case)
            self.calls=[]
    def read_calls(self):
        with self.lock: return copy.deepcopy(self.calls)

class ProviderHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_GET(self):
        n=int(self.headers.get("Content-Length","0"))
        body=self.rfile.read(n).decode("utf8",errors="replace")
        with self.server.lock:
            self.server.calls.append({"method":self.command,"target":self.path,"body":body,"marker":self.headers.get(O["incoming_distinct_marker_header"])})
            case=copy.deepcopy(self.server.case)
        if case is None: self.send_error(500); return
        fixture=case["provider"]
        if fixture["mode"]=="disconnect":
            self.close_connection=True
            self.connection.shutdown(socket.SHUT_RDWR)
            return
        payload=fixture["body"].encode("utf8") if fixture["raw"] else json.dumps(fixture["body"]).encode("utf8")
        self.send_response(fixture["status"])
        self.send_header("Content-Type","application/json")
        for name,value in fixture["headers"].items(): self.send_header(name,value)
        self.send_header("Content-Length",str(len(payload)))
        self.end_headers()
        try: self.wfile.write(payload)
        except (BrokenPipeError,ConnectionResetError): pass
    do_POST=do_GET

def choose_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        return s.getsockname()[1]
def await_listen(proc,port):
    deadline=time.monotonic()+7
    while time.monotonic()<deadline:
        if proc.poll() is not None: return False
        try:
            with socket.create_connection(("127.0.0.1",port),timeout=.1): return True
        except OSError: time.sleep(.05)
    return False

def typed_equal(a,b):
    if isinstance(a,bool) or isinstance(b,bool): return type(a)==type(b) and a==b
    if isinstance(a,(float,int)) and isinstance(b,(float,int)): return a==b
    if type(a)!=type(b): return False
    if isinstance(a,dict): return a.keys()==b.keys() and all(typed_equal(v,b[k]) for k,v in a.items())
    if isinstance(a,list): return len(a)==len(b) and all(typed_equal(x,y) for x,y in zip(a,b))
    return a==b

def run_case(port,provider,case):
    provider.configure(case)
    got=None
    try:
        c=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
        try:
            c.request(case["method"],case["target"],headers={O["incoming_distinct_marker_header"]:"not-for-provider"})
            response=c.getresponse()
            raw=response.read().decode("utf8")
            content_type=response.headers.get("Content-Type","").split(";",1)[0].strip().lower()
            try: decoded=json.loads(raw,parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
            except ValueError: decoded={"invalid_json":raw[:2000]}
            got={"status":response.status,"content_type":content_type,"body":decoded}
        finally: c.close()
    except (OSError,http.client.HTTPException,UnicodeError) as exc: got={"transport_error":str(exc)}
    got["calls"]=provider.read_calls()
    expected=case["expected"]
    checks={"status":got.get("status")==expected["status"],"json_content_type":got.get("content_type")=="application/json","body":typed_equal(got.get("body"),expected["body"]),"provider_calls":typed_equal(got["calls"],expected["calls"])}
    return {"id":case["id"],"expected":expected,"actual":got,"checks":checks,"pass":all(checks.values())}

def run(command, label):
    provider=Provider()
    thread=threading.Thread(target=provider.serve_forever,daemon=True)
    thread.start()
    port=choose_port()
    env={**os.environ,"WEATHER_PORT":str(port),"WEATHER_PROVIDER_URL":f"http://127.0.0.1:{provider.server_port}","WEATHER_NOW":str(O["weather_now"]),"PYTHONDONTWRITEBYTECODE":"1"}
    report={"label":label,"oracle_sha256":PIN,"command":command,"toolchain":[],"cases":[]}
    proc=None
    # Record bounded logs for diagnosis without writing new source files.
    try:
        with tempfile.TemporaryFile(mode="w+b") as logs:
            try:
                proc=subprocess.Popen(command,cwd=ROOT,env=env,stdout=logs,stderr=logs)
            except OSError as exc:
                report["startup_error"]=str(exc)
                return report
            if not await_listen(proc,port): report["startup_error"]="service did not listen"
            else:
                report["cases"]=[run_case(port,provider,c) for c in O["cases"]]
            if proc.poll() is None:
                proc.terminate()
                try: proc.wait(3)
                except subprocess.TimeoutExpired:
                    proc.kill(); proc.wait(3)
            logs.seek(0)
            report["process_log_tail"]=logs.read().decode("utf8",errors="replace")[-4000:]
    finally:
        if proc is not None and proc.poll() is None: proc.kill(); proc.wait()
        provider.shutdown(); provider.server_close(); thread.join(3)
    report["summary"]={"passed":sum(x["pass"] for x in report["cases"]),"failed":sum(not x["pass"] for x in report["cases"]),"expected":len(O["cases"])}
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--label",required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("command",nargs=argparse.REMAINDER)
    a=p.parse_args()
    cmd=a.command[1:] if a.command and a.command[0]=="--" else a.command
    if not cmd: p.error("service command required")
    result=run(cmd,a.label)
    with a.output.open("x") as outf: json.dump(result,outf,indent=2); outf.write("\n")
    print(json.dumps({k:v for k,v in result.items() if k not in ("cases","process_log_tail")}))
    for case in result["cases"]:
        if not case["pass"]: print("FAIL",case["id"],case["checks"],json.dumps(case["actual"])[:1000])
    raise SystemExit(0 if result.get("summary",{}).get("passed")==len(O["cases"]) else 1)
