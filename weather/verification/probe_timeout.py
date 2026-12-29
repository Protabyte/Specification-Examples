#!/usr/bin/env python3
"""Informed supplemental observation of slow upstream behavior; no exact SLA claim."""
import argparse, copy, http.server, json, os, subprocess, tempfile, threading, time
from pathlib import Path
from verify import ROOT,O,choose_port,await_listen,run_case,typed_equal
class SlowProvider(http.server.ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self):
        super().__init__(("127.0.0.1",0),SlowHandler); self.calls=[]; self.case=None; self.lock=threading.Lock()
    def configure(self,case):
        with self.lock: self.case=case; self.calls=[]
    def read_calls(self):
        with self.lock: return copy.deepcopy(self.calls)
class SlowHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        with self.server.lock:
            self.server.calls.append({"method":self.command,"target":self.path,"body":"","marker":self.headers.get(O["incoming_distinct_marker_header"])})
            case=copy.deepcopy(self.server.case)
        payload=json.dumps(O["cases"][0]["provider"]["body"]).encode()
        try:
            if case["id"]=="stall-headers": time.sleep(3)
            self.send_response(200); self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(payload))); self.end_headers()
            if case["id"]=="drip-body":
                # Four pieces with gaps shorter than idle timeout but total transfer > 2s.
                chunk=(len(payload)+3)//4
                for i in range(0,len(payload),chunk):
                    time.sleep(.8); self.wfile.write(payload[i:i+chunk]); self.wfile.flush()
            else: self.wfile.write(payload)
        except (BrokenPipeError,ConnectionResetError): pass
def main():
    p=argparse.ArgumentParser(); p.add_argument("--output",type=Path,required=True)
    p.add_argument("command",nargs=argparse.REMAINDER); a=p.parse_args(); cmd=a.command[1:] if a.command and a.command[0]=="--" else a.command
    provider=SlowProvider(); t=threading.Thread(target=provider.serve_forever,daemon=True); t.start()
    port=choose_port(); env={**os.environ,"WEATHER_PORT":str(port),"WEATHER_PROVIDER_URL":f"http://127.0.0.1:{provider.server_port}","WEATHER_NOW":str(O["weather_now"]),"PYTHONDONTWRITEBYTECODE":"1"}
    cases=[]
    proc=None
    try:
        with tempfile.TemporaryFile(mode="w+b") as logs:
            proc=subprocess.Popen(cmd,cwd=ROOT,env=env,stdout=logs,stderr=logs)
            if not await_listen(proc,port): raise SystemExit("service did not listen")
            for id in ["stall-headers","drip-body"]:
                case={"id":id,"method":"GET","target":"/weather/00123","expected":{"status":503,"body":{"error":{"code":"PROVIDER_UNAVAILABLE"}},"calls":[{"method":"GET","target":"/observations/00123","body":"","marker":None}]}}
                start=time.monotonic(); result=run_case(port,provider,case); result["observed_elapsed_seconds"]=round(time.monotonic()-start,4); cases.append(result)
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try: proc.wait(3)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait()
        provider.shutdown(); provider.server_close(); t.join(3)
    report={"scope":"Informed supplemental slow-provider check after initial qualification, no precise wall-clock SLA; provider delays exceed two seconds. Structural outcome and call count must match.","command":cmd,"cases":cases,"passed":sum(c["pass"] for c in cases),"total":len(cases)}
    with a.output.open("x") as f: json.dump(report,f,indent=2); f.write("\n")
    for c in cases: print(c["id"],c["pass"],c["observed_elapsed_seconds"],c["actual"])
    return 0 if all(c["pass"] for c in cases) else 1
if __name__=="__main__": raise SystemExit(main())
