"""MCP stdio adapter. Game RPC and experiment storage stay on this PC."""
import base64, json, sys, threading
from pathlib import Path
from contextlib import nullcontext

import fastjsonschema
from . import engine, world, visuals, lifecycle, architect, builder
from .link import call, exclusive, DATA

POS = {"type":"array","items":{"type":"integer"},"minItems":3,"maxItems":3}
N = lambda lo,hi: {"type":"integer","minimum":lo,"maximum":hi}
TEXT = {"type":"string","minLength":1,"maxLength":180}
def tool(name, description, properties=None, required=()):
    return dict(name=name,description=description,inputSchema=dict(type='object',properties=properties or {},
        required=list(required),additionalProperties=False))

CORE = [
    tool('status','Check lab, active world, game tick, test lock, debugging, operation and stop latch.'),
    tool('freeze','Freeze vanilla simulation. Players can still move.'),
    tool('resume','Resume real time in the isolated world.'),
    tool('step','Advance frozen simulation by exactly 1..200 game ticks. Multiple ticks run at up to 100 TPS. Breakpoints may interrupt.',
         {'ticks':N(1,200)},['ticks']),
    tool('stop','Emergency stop. Cancel stepping and latch against further work until manual reset.'),
    tool('reload','Save and reopen the isolated world. Drops transient undo and recording. Waits for a new integrated server.'),
    tool('progress','Show a new objective and operation in the dashboard.',
         {'objective':TEXT,'operation':TEXT,'attempt':N(0,1000000),'passed':N(0,1000000),'failed':N(0,1000000),'progress':{'type':'number','minimum':0,'maximum':1}},['objective']),
    tool('trace_start','Start bounded block, neighbor, scheduled tick and piston logging in a box. Optional probes sample each game tick. New session clears the previous one.',
         {'min':POS,'max':POS,'positions':{'type':'array','items':POS,'maxItems':64},
          'minPulse':N(1,200),'maxTicks':N(1,12000)},['min','max']),
    tool('trace_read','Read ordered observations and separately marked timing hypotheses. Default is most recent page. Pass after sequence number for forward paging.',
         {'after':N(0,2**53-1),'limit':N(1,1000)}),
    tool('trace_stop','Stop recording, retaining the current timeline.'),
    tool('breakpoint','Replace the active trace breakpoint. Match state changes or sampled outgoing power changes at a probe. With no pos, clear it.',
         {'pos':POS,'kind':{'enum':['state','power'],'type':'string'},'equals':N(0,15)}),
]
TOOLS = lifecycle.TOOLS + CORE + world.TOOLS + engine.TOOLS + visuals.TOOLS + architect.TOOLS + builder.TOOLS
def names(rows):
    return {x['name'] for x in rows}
VALIDATORS = {x['name']:fastjsonschema.compile(x['inputSchema'],use_default=False) for x in TOOLS}
if len(TOOLS)!=len(VALIDATORS):
    raise RuntimeError('Duplicate tool names')
READ = {'status','trace_read','memory_search','memory_get','inspect','scan','sample','materials','compare','checkpoints','stop',
        'decorations','signal_paths','verify_blocks','transform_states','architecture_memory','light_samples','site_survey'} | names(visuals.TOOLS)

READ |= builder.CONTROL

def permission(name):
    path = DATA / ("access-" + name)
    return (DATA.resolve() == DATA and path.is_file() and not path.is_symlink()
            and path.stat().st_size < 64 and path.read_bytes() == f"Redstone AI 26.4.1 {name}".encode())


def execute(name,args):
    if name not in VALIDATORS:
        raise ValueError('No such tool')
    VALIDATORS[name](args)
    if name != "stop" and not permission("enabled"):
        raise RuntimeError("Lab access disabled. The player must opt in locally.")
    if (name in names(visuals.TOOLS) or name == "reference_study"
            or args.get("images") or args.get("references")) and not permission("images"):
        raise RuntimeError("Image access disabled. The player must opt in locally.")
    with (nullcontext() if name in READ else exclusive()):
        if name=='lab_open':
            return lifecycle.open_lab(**args)
        if name=='lab_close':
            return lifecycle.close()
        if name in names(builder.TOOLS):
            return builder.execute(name,args,call,DATA)
        if name in names(architect.TOOLS):
            return architect.execute(name,args,call,DATA)
        if name in names(engine.TOOLS):
            return engine.Engine(DATA,call).execute(name,args)
        if name in names(visuals.TOOLS):
            return visuals.execute(name,args,call,DATA)
        return call(name,args)

def content(name,result):
    blocks=[{'type':'text','text':json.dumps(result,ensure_ascii=False,allow_nan=False,separators=(',',':'))}]
    if name in names(visuals.TOOLS) | names(architect.TOOLS):
        media=result.get('images',[]) or ([result['image']] if 'image' in result else [])
        if media and not permission("images"):
            raise RuntimeError("Image access disabled.")
        total=0
        for path in media[:12]:
            file=Path(path).resolve(strict=True)
            if file.parent not in (DATA/'images',DATA/'gallery',DATA/'references'):
                raise ValueError('Out of scope image')
            mime={'.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp'}.get(file.suffix.lower())
            if not mime: raise ValueError('Unsupported image')
            total+=file.stat().st_size
            if total>16_000_000:
                blocks.append({'type':'text','text':'Attachment size limit reached. Inspect remaining local paths.'})
                break
            blocks.append({'type':'image','mimeType':mime,'data':base64.b64encode(file.read_bytes()).decode()})
    return {'content':blocks,'structuredContent':result}

def dispatch(request):
    method=request.get('method')
    params=request.get('params',{})
    if method=='initialize':
        requested=params.get('protocolVersion')
        return dict(protocolVersion=requested if requested in ('2025-11-25','2025-06-18','2025-03-26','2024-11-05') else '2025-06-18',
                    capabilities={'tools':{'listChanged':False}},serverInfo={'name':'redstone-ai','version':'0.3.0-beta.1'},
                    instructions='Start with lab_open {}. Use the dedicated lab only. Survey and checkpoint first. Work inside [-48,16,-48]..[47,79,47]. Preserve existing work. Ask the player before changing modes or closing the game. Never enable permissions or reset a stop for the player.')
    if method=='ping': return {}
    if method=='tools/list': return {'tools':TOOLS}
    if method=='tools/call':
        try:
            name=params['name']
            return content(name,execute(name,params.get('arguments',{})))
        except Exception as e:
            return {'content':[{'type':'text','text':str(e)[:1600] or type(e).__name__}],'isError':True}
    raise LookupError('Unsupported method')

def main():
    # Single writer preserves newline framing. A parallel control path allows emergency stop.
    from concurrent.futures import ThreadPoolExecutor
    lock=threading.Lock()
    def send(message):
        with lock:
            print(json.dumps(message,ensure_ascii=True,allow_nan=False,separators=(',',':')),flush=True)
    def serve(msg):
        response={'jsonrpc':'2.0','id':msg['id']}
        try:
            response['result']=dispatch(msg)
        except LookupError:
            response['error']={'code':-32601,'message':'Method not found'}
        except Exception:
            response['error']={'code':-32602,'message':'Invalid parameters'}
        send(response)
    def heartbeat():
        while not done.wait(12):
            if permission("enabled") and (DATA/'endpoint.json').is_file():
                try: call("ping",{})
                except RuntimeError: pass
    done=threading.Event()
    threading.Thread(target=heartbeat,daemon=True).start()
    busy=threading.BoundedSemaphore(4)
    with ThreadPoolExecutor(max_workers=2) as pool:
        while line:=sys.stdin.buffer.readline(2_200_001):
            if len(line)>2_200_000: return
            try:
                msg=json.loads(line)
                if not isinstance(msg,dict) or 'id' not in msg: continue
                if msg.get('method')=='tools/call' and msg.get('params',{}).get('name') not in ('stop','status'):
                    if busy.acquire(blocking=False):
                        pool.submit(serve,msg).add_done_callback(lambda _:busy.release())
                    else:
                        send({'jsonrpc':'2.0','id':msg['id'],'error':{'code':-32000,'message':'Bridge busy'}})
                else:
                    serve(msg)
            except (ValueError,TypeError,AttributeError):
                send({'jsonrpc':'2.0','id':None,'error':{'code':-32700,'message':'Invalid request'}})

if __name__=='__main__':
    main()

