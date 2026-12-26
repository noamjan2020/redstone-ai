package redstoneai;

import com.google.gson.*;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.piston.PistonBaseBlock;
import net.minecraft.world.level.block.state.BlockState;
import java.util.*;

import static redstoneai.WorldTools.*;

/** Scoped, non-cancelling observations. Never asks for neighbor power inside a vanilla update. */
public final class Trace {
    private static volatile Trace active;
    private static final int CAP=16384, PER_TICK=4096;
    private final ServerLevel level;
    private final net.minecraft.world.level.levelgen.structure.BoundingBox bounds;
    private final List<BlockPos> probes=new ArrayList<>();
    private final Map<BlockPos,Integer> previous=new HashMap<>();
    private final Map<BlockPos,Long> rising=new HashMap<>();
    private final Map<BlockPos,Integer> changes=new HashMap<>();
    private final Deque<JsonObject> rows=new ArrayDeque<>();
    private final Deque<String> recent=new ArrayDeque<>();
    private final int minPulse,maxTicks;
    private long serial, discarded, time=-1, lastSample=-1;
    private final long start;
    private int budget;
    private BlockPos watch;
    private String kind;
    private int match;
    private JsonObject hit;
    private boolean pause;
    private String reason="recording";

    Trace(ServerLevel level, JsonObject a) {
        this.level=level;
        bounds=Box.of(a).bounds();
        start=level.getGameTime();
        minPulse=a.has("minPulse")?integer(a.get("minPulse")):2;
        maxTicks=a.has("maxTicks")?integer(a.get("maxTicks")):1200;
        require(minPulse>=1 && minPulse<=200 && maxTicks>=1 && maxTicks<=12000,"Invalid recording limits");
        if (a.has("positions")) {
            var arr=a.getAsJsonArray("positions");
            require(arr.size()<=64,"At most 64 probes");
            for (var e:arr) {
                BlockPos p=pos(e);
                require(bounds.isInside(p),"Probe outside recording");
                if (!probes.contains(p)) probes.add(p);
            }
        }
        active=this;
        sample();
    }

    public static boolean enabled(){return active!=null;}
    private boolean accept(Level l,BlockPos p) {
        if (l!=level || !level.getServer().isSameThread() || !bounds.isInside(p)) return false;
        long tick=level.getGameTime();
        if (tick!=time) { time=tick; budget=0; changes.clear(); }
        if (++budget>PER_TICK) {discarded++; return false;}
        return true;
    }
    private void append(JsonObject row) {
        row.addProperty("seq",++serial);
        row.addProperty("tick",level.getGameTime());
        if (rows.size()>=CAP) {rows.removeFirst(); discarded++;}
        rows.addLast(row);
        if (row.has("pos") && !row.get("event").getAsString().equals("neighbor")) {
            if (recent.size()==10) recent.removeFirst();
            recent.addLast("T"+level.getGameTime()+" #"+serial+"  "+row.get("event").getAsString()+" "+row.get("pos")+
                (row.has("power")?"  "+row.get("power")+"/15":""));
        }
    }
    private void trigger(JsonObject row) {
        if(hit!=null) return;
        hit=row;
        pause=true;
    }
    public static void change(Level l,BlockPos p,BlockState old,BlockState next,int flags) {
        Trace t=active;
        if(t==null || old==next || !t.accept(l,p)) return;
        var row=json("event","state","pos",xyz(p),"before",state(old),"after",state(next),"flags",flags);
        t.append(row);
        if (p.equals(t.watch) && "state".equals(t.kind)) t.trigger(row);
        if(t.changes.merge(p.immutable(),1,Integer::sum)==2)
            t.append(json("event","multipleWrites","evidence","inferred","pos",xyz(p),
                "reason","Multiple state writes in a game tick. Inspect ordering for a potential conflict."));
    }
    public static void event(Level l,BlockPos p,String name,Block block,Boolean result,int a,int b) {
        Trace t=active;
        if(t==null || !t.accept(l,p)) return;
        String type=block instanceof PistonBaseBlock && (name.equals("request")||name.equals("result"))?"piston_"+name:name;
        var row=json("event",type,"pos",xyz(p),"block",id(block));
        if (name.equals("neighbor")) row.addProperty("moving",a!=0);
        else if(!name.equals("scheduled")) { row.addProperty("type",a); row.addProperty("data",b); }
        if(result!=null) row.addProperty("accepted",result);
        t.append(row);
    }

    void sample() {
        long tick=level.getGameTime();
        if(active!=this || tick==lastSample) return;
        lastSample=tick;
        for(var p:probes) {
            int power=power(level,p);
            Integer old=previous.put(p,power);
            var row=json("event","sample","pos",xyz(p),"power",power,
                "incoming",level.getBestNeighborSignal(p),"state",state(level.getBlockState(p)));
            append(row);
            if(old==null || old==power) continue;
            if(p.equals(watch) && "power".equals(kind) && (match<0 || match==power)) trigger(row);
            if(old==0) rising.put(p,tick);
            if(power==0 && rising.containsKey(p)) {
                long width=tick-rising.remove(p);
                if(width<minPulse) append(json("event","shortPulse","evidence","inferred","pos",xyz(p),
                    "ticks",width,"minimum",minPulse));
            }
        }
        if(tick-start>=maxTicks) end("tick limit");
    }

    boolean pauseRequested() {boolean result=pause; pause=false; return result;}
    void end(String reason) {if (active==this) active=null; this.reason=reason;}
    JsonObject breakpoint(JsonObject a) {
        require(active==this,"Start recording first");
        BlockPos p=a.has("pos")?pos(a.get("pos")):null;
        String k=a.has("kind")?string(a,"kind"):"state";
        int v=a.has("equals")?integer(a.get("equals")):-1;
        require(p==null || bounds.isInside(p),"Breakpoint outside recording");
        require(k.equals("state") || (k.equals("power") && (p==null || probes.contains(p))),"Power breakpoints need a sampled probe");
        require(v<16 && v>=-1 && (v<0 || k.equals("power")),"equals requires a power breakpoint");
        watch=p; kind=k; match=v; hit=null; pause=false;
        return json("armed",p!=null,"kind",k);
    }
    JsonObject read(JsonObject args) {
        int n=args.has("limit")?integer(args.get("limit")):128;
        require(n>0 && n<=1000,"Use 1..1000 records");
        long after=args.has("after")?args.get("after").getAsLong():Math.max(0,serial-n);
        JsonArray events=new JsonArray();
        for(var row:rows) {
            if(row.get("seq").getAsLong()<=after) continue;
            events.add(row);
            if(events.size()>=n) break;
        }
        var result=json("events",events,"latest",serial,"discarded",discarded,"status",reason,
            "defaultEvidence","observed","start",start,"probes",probes.size());
        if(hit!=null) result.add("hit",hit);
        return result;
    }
    void describe(JsonObject status) {
        status.addProperty("recording",this==active);
        status.add("timeline",LocalLink.GSON.toJsonTree(recent));
        if(hit!=null) status.add("hit",hit);
    }
}

