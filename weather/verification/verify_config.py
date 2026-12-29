#!/usr/bin/env python3
"""Supplemental invalid-configuration startup check (no provider calls)."""
import argparse, json, os, subprocess, tempfile
from pathlib import Path
from verify import ROOT,HERE,digest,choose_port
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("command",nargs=argparse.REMAINDER)
    a=p.parse_args(); cmd=a.command[1:] if a.command and a.command[0]=="--" else a.command
    pin=(HERE/"config-oracle.sha256").read_text().split()[0]
    file=HERE/"config-oracle.json"
    if digest(file)!=pin: raise SystemExit("config oracle mismatch")
    oracle=json.loads(file.read_text())
    results=[]
    for c in oracle["cases"]:
        env={**os.environ,"WEATHER_PORT":str(choose_port()),"WEATHER_NOW":"1700000000","WEATHER_PROVIDER_URL":"http://127.0.0.1:12345"}
        if c["value"] is None: env.pop(c["parameter"],None)
        else: env[c["parameter"]]=c["value"]
        with tempfile.TemporaryFile(mode="w+b") as log:
            proc=subprocess.Popen(cmd,cwd=ROOT,env=env,stdout=log,stderr=log)
            try: exit_code=proc.wait(1.5); exited=True
            except subprocess.TimeoutExpired:
                exited=False; proc.terminate()
                try: proc.wait(2)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait()
                exit_code=None
            log.seek(0)
            results.append({"case":c,"exited":exited,"exit_code":exit_code,"pass":exited and exit_code!=0,"log_tail":log.read().decode(errors="replace")[-800:]})
    report={"command":cmd,"oracle_sha256":pin,"results":results,"passed":sum(r["pass"] for r in results),"total":len(results)}
    with a.output.open("x") as fo: json.dump(report,fo,indent=2); fo.write("\n")
    print(report["passed"],"/",report["total"])
    for r in results:
        if not r["pass"]: print("FAIL",r["case"]["id"],r["log_tail"])
    return 0 if report["passed"]==report["total"] else 1
if __name__=="__main__": raise SystemExit(main())
