"""Run from project root using Python 3.12 + httpx. Unique IDs isolate runs."""
import argparse, asyncio, csv, json, math, os, platform, statistics, time, uuid
from pathlib import Path
import httpx

PORT_BASE = int(os.getenv('POC_PORT_BASE', '8200'))
PORTS = {mode:PORT_BASE+i for i,mode in enumerate('abcd',1)}
TERMINAL = {"succeeded","failed","interrupted"}
def url(mode): return f"http://127.0.0.1:{PORTS[mode]}"
def p95(values):
    return round(sorted(values)[math.ceil(.95*len(values))-1],3) if values else None
def mean(values):
    return round(statistics.mean(values),3) if values else None
def save_csv(path, rows):
    if not rows: return
    with path.open("w",newline="",encoding="utf-8-sig") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

async def wait_task(client, base, task_id, deadline, poll=.25):
    while time.monotonic() < deadline:
        try:
            r=await client.get(f"{base}/tasks/{task_id}",timeout=3)
            if r.status_code==200:
                row=r.json()
                if row["status"] in TERMINAL: return row
        except httpx.HTTPError: pass
        await asyncio.sleep(poll)
    return {"status":"unresolved"}

async def batch(client,mode,n,rep,duration):
    base=url(mode)
    started=time.monotonic()
    stop=asyncio.Event()
    business=[]
    async def probe():
        while not stop.is_set():
            t=time.monotonic()
            try:
                r=await client.get(base+"/trips/1",timeout=5)
                business.append({"ms":(time.monotonic()-t)*1000,"ok":r.status_code==200})
            except httpx.HTTPError:
                business.append({"ms":(time.monotonic()-t)*1000,"ok":False})
            await asyncio.sleep(.25)
    async def one():
        task_id=uuid.uuid4().hex
        t=time.monotonic()
        status_code=None; err=""
        try:
            r=await client.post(base+"/tasks",json={"task_id":task_id,"duration":duration},timeout=duration*n+60)
            status_code=r.status_code
            if r.status_code>=400: err=r.text[:200]
        except httpx.HTTPError as exc: err=str(exc)
        submit_ms=(time.monotonic()-t)*1000
        row=await wait_task(client,base,task_id,t+duration*n+60)
        create, start, finish=[row.get(k) for k in ("created","started","finished")]
        return dict(mode=mode,concurrency=n,round=rep,task_id=task_id,http_code=status_code,
            submission_ms=round(submit_ms,3),observed_completion_ms=round((time.monotonic()-t)*1000,3),
            queue_ms=round((start-create)*1000,3) if start and create else None,
            execution_ms=round((finish-start)*1000,3) if finish and start else None,
            server_completion_ms=round((finish-create)*1000,3) if finish and create else None,
            status=row["status"],attempts=row.get("attempts"),error=err or row.get("error") or "")
    prober=asyncio.create_task(probe())
    rows=await asyncio.gather(*(one() for _ in range(n)))
    elapsed=time.monotonic()-started
    stop.set();await prober
    ok=[r for r in rows if r["status"]=="succeeded"]
    summary=dict(mode=mode,concurrency=n,round=rep,submitted=n,
        acknowledged=sum(r["http_code"] in (200,202) for r in rows),succeeded=len(ok),
        success_rate=len(ok)/n,submission_p95_ms=p95([r["submission_ms"] for r in rows]),
        completion_mean_ms=mean([r["server_completion_ms"] for r in ok if r["server_completion_ms"] is not None]),
        queue_mean_ms=mean([r["queue_ms"] for r in ok if r["queue_ms"] is not None]),
        execution_mean_ms=mean([r["execution_ms"] for r in ok if r["execution_ms"] is not None]),
        throughput_per_second=round(len(ok)/elapsed,3),business_p95_ms=p95([r["ms"] for r in business if r["ok"]]),
        business_error_count=sum(not r["ok"] for r in business),business_samples=len(business))
    return rows,summary,[dict(mode=mode,concurrency=n,round=rep,**r) for r in business]

async def main(args):
    if args.duration <= 0 or args.duration > 25 or args.rounds < 1 or any(n<1 for n in args.levels):
        raise ValueError('Invalid duration/rounds/levels')
    out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    raw=[];summaries=[];probes=[];env={}
    async with httpx.AsyncClient(trust_env=False, limits=httpx.Limits(max_connections=150,max_keepalive_connections=30)) as client:
        for m in args.modes:
            response=await client.get(url(m)+"/health");response.raise_for_status()
            env[m]=response.json()
            if not args.allow_smoke and env[m]["storage"]!="postgres": raise RuntimeError("real PostgreSQL required; use --allow-smoke only for labeled smoke")
            # warm-up to exclude initial connection/import overhead, then drain.
            warm=await batch(client,m,1,0,min(args.duration,1))
            if warm[1]["succeeded"]!=1: raise RuntimeError(f"warm-up failed: {m}")
        (out/"environment.json").write_text(json.dumps({"platform":platform.platform(),"python":platform.python_version(),
            "duration":args.duration,"levels":args.levels,"rounds":args.rounds,"services":env,
            "ports":PORTS,"note":"Real HTTP/storage, synthetic I/O task; not real AI"},indent=2))
        # Rotate order by repetition; no overlapping measured groups.
        for rep in range(1,args.rounds+1):
            order=args.modes[rep%len(args.modes):]+args.modes[:rep%len(args.modes)]
            for n in args.levels:
                for m in order:
                    rows,summary,probe=await batch(client,m,n,rep,args.duration)
                    raw.extend(rows);summaries.append(summary);probes.extend(probe)
                    print(summary,flush=True)
                    save_csv(out/"performance_raw.csv",raw)
                    save_csv(out/"performance_summary.csv",summaries)
                    save_csv(out/"business_probes.csv",probes)
    (out/"environment.json").write_text(json.dumps({"platform":platform.platform(),"python":platform.python_version(),
        "duration":args.duration,"levels":args.levels,"rounds":args.rounds,"services":env,
        "note":"I/O mock; not real LLM; SQLite output is smoke only"},indent=2))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--modes",nargs="+",choices=list(PORTS),default=list(PORTS))
    p.add_argument("--levels",nargs="+",type=int,default=[1,5,10,20,50]);p.add_argument("--rounds",type=int,default=3)
    p.add_argument("--duration",type=float,default=20);p.add_argument("--output",default="results/performance")
    p.add_argument("--allow-smoke",action="store_true");asyncio.run(main(p.parse_args()))
