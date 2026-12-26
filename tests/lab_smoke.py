"""Opt-in live integration suite. Uses a checked empty box and restores it afterwards."""
import sys, time, secrets
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from bridge.server import execute as use
from bridge.link import DATA,call
from bridge.engine import Engine

AREA = dict(min=[-22,60,-21],max=[-9,65,-14])
BOX = dict(min=[-21,60,-20],max=[-16,63,-18])
def at(i,z=-19): return [i-20,61,z]
L,R,O=at(0),at(1),at(2)
def part(p,s): return dict(pos=p,state=s)
def check(ok,why):
    if not ok: raise AssertionError(why)
    print("OK",why,flush=True)
def denied(fn,why):
    try: fn()
    except (RuntimeError,ValueError) as e:
        check(why in str(e),f"{why} ({str(e)[:80]})")
        return
    raise AssertionError("Accepted forbidden request")
def inspect(p): return use("inspect",dict(pos=p))
def step(n=1): return use("step",dict(ticks=n))
def lever(on): return use("input",dict(pos=L,on=on))
def restore(n): use("restore",dict(name=n))
def save(key): use("checkpoint",dict(**BOX,name=key))

def run():
    initial=use("status",{})
    check(initial['world']=="RedstoneAI-Lab" and initial["active"] and not initial["stopped"],"active isolated lab")
    check(not initial.get("recording") and not initial["testing"],"no active experiment or trace")
    use("freeze",{})
    check(use("materials",AREA)["count"]==0 and not use("decorations",AREA)["decorations"],"fixture area is empty")
    key='tmp_suite_'+secrets.token_hex(6)
    use("checkpoint",dict(**AREA,name=key))
    try:
        use("fill",dict(min=at(0)[:1]+[60,-19],max=at(3)[:1]+[60,-19],state="smooth_stone"))
        use("build",dict(blocks=[part(L,"lever[face=floor]"),part(R,"repeater[facing=west,delay=1]"),
                                 part(O,"redstone_lamp")]))
        case=dict(**BOX,ticks=6,inputs=[dict(tick=1,pos=L,on=True)],checks=[
            dict(tick=0,through=4,pos=O,properties={"lit":"false"}),
            dict(tick=5,through=6,pos=O,properties={"lit":"true"})],integrity=[L,R,O])
        args=dict(objective="Four-tick signal rise",scenario=case)
        best=use("optimize",dict(**args,tune=[R],metric="latency",attempts=3,apply=True))
        check([r["passed"] for r in best["attempts"]]==[False,True,False] and best["applied"],"early, correct and late timing distinguished")
        check("delay=2" in inspect(R)["state"],"winning design applied")
        fail=use("memory_get",dict(id=best["attempts"][0]["id"]))["summary"]
        check(fail["failures"] and fail["inferred"],"observations and failure inference stored separately")
        check(use("replay_test",dict(id=best["attempts"][0]["id"]))["passed"],"failed scenario passes on repair")
        before=use("status",{})["generation"]
        result=use(
            "run_test",{**args,"scenario":dict(**case,repeats=2,reload=True)})
        check(result["passed"] and all(t["reloadChanges"]==0 for t in result["trials"])
              and use("status",{})["generation"]==before+2,"two complete save, reload and retest cycles")
        check(use("memory_get",dict(id=result["id"],section="trace"))["trace"],"persistent change log")
        design=use("remember_component",dict(**BOX,objective="Delay stage"))
        use("reuse_design",dict(id=design["id"],dest=[-15,60,-20]))
        check("delay=2" in inspect(at(7))["state"],"blueprint reuse at new coordinates")
        use("fill",dict(min=[-15,60,-20],max=[-10,63,-18],state="air"))
        save(key+"_timer")
        call("test_begin",{"inputs":[L]})
        try:
            denied(lambda:call("build",{"blocks":[part(R,'air')]}),"Experiment locked")
            denied(lambda:call("input",{"pos":O}),"Undeclared input")
            denied(lambda:call("resume",{}),"Experiment locked")
            denied(lambda:call("undo",{}),"Experiment locked")
            check(lever(True)["changed"],"declared lever allowed")
        finally:
            call("test_end",{})
        restore(key+"_timer")
        plain=[]
        lever(True)
        for i in range(5):
            step()
            plain.append(use("sample",dict(positions=[L,R,O]))["values"])
        restore(key+"_timer")
        start=use("trace_start",dict(**BOX,positions=[L,R,O]))["tick"]
        use("breakpoint",dict(pos=R,kind="power",equals=15))
        lever(True)
        measured=step(20)
        check(measured["tick"]==start+4 and measured["frozen"] and measured["hit"]["power"]==15,
              "power breakpoint ends a 20-tick run at tick four")
        step()
        events=use("trace_read",dict(limit=1000))["events"]
        check(all(a["seq"]<b["seq"] for a,b in zip(events,events[1:])),"event sequence ordered")
        states=[e for e in events if e['event']=='state']
        check([e['pos'] for e in states]==[L,R,O],"palette writes in lever, repeater, lamp order")
        check({"scheduled","neighbor","state","sample"} <= {e['event'] for e in events},"scheduled and neighbor events")
        for i,frame in enumerate(plain,1):
            rows=[e for e in events if e["tick"]==start+i and e["event"]=="sample"]
            if [e["state"] for e in rows]!=[v["state"] for v in frame] or [e["power"] for e in rows]!=[v["power"] for v in frame]:
                raise AssertionError("Trace differs from vanilla run")
        check(True,"same states and power over five ticks with logging off and on")
        use("trace_stop",{})
        restore(key+"_timer")
        use("trace_start",dict(**BOX,positions=[L]))
        use("breakpoint",dict(pos=O))
        lever(True)
        check(step(18)["hit"]["pos"]==O,"state breakpoint")
        use("trace_stop",{})
        restore(key+"_timer")
        def interrupted(name,params):
            output=call(name,params)
            if name=="input":
                call("stop",{})
            return output
        denied(lambda:Engine(DATA,interrupted).execute("run_test",args),"Recovery pending")
        check(use("status",{})["stopped"],"emergency stop latched")
        denied(lambda:lever(False),"Emergency stop latched")
        pending=use("memory_search",{})["pending"]
        check(len(pending)==1,"recovery recorded after stop")
        call("reset_stop",{})  # Local opt-in test recovery, not an MCP action.
        use("recover_experiment",dict(token=pending[0]["token"]))
        check(use("compare",dict(name=key+"_timer"))["changed"]==0,"interrupted trial recovered")
        use("build",dict(blocks=[part(R,"piston[facing=east]"),part(O,"stone")]))
        use("trace_start",dict(**BOX,positions=[L,R],minPulse=2))
        lever(True)
        check(any(e["kind"]=="event" for e in inspect(R)["pending"]),"piston event queued")
        step()
        check(inspect(at(3))["moving"]["state"]=="minecraft:stone","moving block entity inspected")
        lever(False)
        step(4)
        events=use("trace_read",dict(limit=1000))["events"]
        counts=Counter(e["event"] for e in events)
        check(counts["piston_request"] and counts["piston_result"] and counts["shortPulse"],"piston result and short pulse")
        check(any(e.get("accepted") for e in events),"vanilla accepted piston event")
        use("trace_stop",{})
        restore(key+"_timer")
        use("trace_start",dict(**BOX,positions=[L],maxTicks=3))
        lever(True)
        lever(False)
        step(4)
        trace=use("trace_read",dict(limit=1000))
        check(trace["status"]=="tick limit" and any(e["event"]=="multipleWrites" for e in trace["events"]),"same-tick conflict warning and bounded recording")
        restore(key+"_timer")
        use("build",dict(blocks=[part(L,"barrel"),part(R,"comparator[facing=west]")]))
        use("inventory",dict(pos=L,count=64,item="stone",slot=0))
        step(4)
        check(inspect(R)["comparatorOutput"]>0,"comparator reads a full stack in a barrel")
        restore(key+"_timer")
        use("build",dict(blocks=[part(R,"observer[facing=west]")]))
        lever(True)
        check(inspect(R)["pending"],"observer response scheduled")
        step(2)
        check("powered=true" in inspect(R)["state"],"observer pulse observed")
        restore(key+"_timer")
        use("build",dict(blocks=[part(R,"redstone_torch")]))
        check(inspect(R)["power"]>0,"torch power")
        use("resume",{})
        time.sleep(0.3)
        check(use("freeze",{})["frozen"],"real-time mode refrozen")
    finally:
        status=use("status",{})
        if status.get('recording'): use('trace_stop',{})
        if not status["stopped"]:
            restore(key)
            check(use("compare",dict(name=key))["changed"]==0,"fixture restored")
            for name in (key,key+"_timer"):
                use("drop_checkpoint",dict(name=name))
            if not initial["frozen"]: use("resume",{})

if __name__=='__main__': run()

