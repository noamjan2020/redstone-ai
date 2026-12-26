package redstoneai;

import com.google.gson.*;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.*;
import net.fabricmc.fabric.api.event.lifecycle.v1.*;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.TitleScreen;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.Difficulty;
import net.minecraft.world.level.*;
import net.minecraft.world.level.levelgen.WorldOptions;
import net.minecraft.world.level.levelgen.presets.WorldPresets;
import net.minecraft.world.level.storage.LevelResource;

import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicBoolean;

/** Explicitly opted-in, single-player integrated server. All level access is on its own thread. */
public final class Lab implements ClientModInitializer {
    static final String WORLD = "RedstoneAI-Lab";
    static final Path ROOT = net.fabricmc.loader.api.FabricLoader.getInstance().getGameDir().toAbsolutePath().normalize().resolve("..").normalize();
    public static final Path DATA = ROOT.resolve("data");
    static final Path SAVE = ROOT.resolve("lab/saves").resolve(WORLD);
    static final Path MARKER = SAVE.resolve(".redstone-ai");
    private static boolean opening;
    private static volatile MinecraftServer server;
    private static volatile JsonObject snapshot = new JsonObject();
    private static volatile long seen;
    private static volatile long lastWork;
    private static final int IDLE_SECONDS=Math.clamp(Integer.getInteger("redstoneai.idleSeconds",300),30,86400);
    private static boolean placeViewer;
    private static boolean loadingDecorations;
    private static LocalLink link;
    private static boolean fresh;
    private static WorldTools tools;
    private static Trace trace;
    private static String tester;
    private static long heartbeat;
    private static final Set<net.minecraft.core.BlockPos> inputs = new HashSet<>();
    private static final JsonObject progress = new JsonObject();
    private static String region="[-48,16,-48] to [47,79,47]";
    private static long generation;
    private static final Set<String> READ = Set.of("status","stop","sample","signal_paths","trace_read","scan","materials","compare","inspect","checkpoints","verify_blocks","transform_states","decorations","light_samples");
    private static long revision;
    private static final Map<WorldTools.Box, JsonObject> scans=new LinkedHashMap<>();
    public static void invalidate(Level level) {
        var s=server;
        if (s!=null && level instanceof ServerLevel world && s.isSameThread() && world==s.overworld()) {
            revision++;
            if (!scans.isEmpty()) scans.clear();
        }
    }
    private static JsonObject worldCall(ServerLevel level,String op,JsonObject a) throws Exception {
        if (op.equals("light_samples")) {
            var points=a.getAsJsonArray("positions");
            WorldTools.require(points.size()<=512,"Too many light samples");
            JsonArray out=new JsonArray();
            for (var point:points) {
                var p=WorldTools.pos(point);
                out.add(WorldTools.json("pos",point,"block",level.getBrightness(LightLayer.BLOCK,p),
                    "sky",level.getBrightness(LightLayer.SKY,p),"empty",level.isEmptyBlock(p)));
            }
            return WorldTools.json("samples",out,"tick",level.getGameTime());
        }
        if(!op.equals("scan") || WorldTools.flag(a,"signals",false)) return tools.handle(op,a);
        var key=WorldTools.Box.of(a);
        var cached=scans.get(key);
        if(cached!=null) {
            JsonObject result=new JsonObject();
            for(var e:cached.entrySet()) result.add(e.getKey(),e.getValue());
            result.addProperty("tick",level.getGameTime());
            result.addProperty("cached",true);
            return result;
        }
        var result=tools.handle(op,a);
        if (result.getAsJsonArray("runs").size()<=4096) {
            if (scans.size()>=6) scans.remove(scans.keySet().iterator().next());
            scans.put(key,result);
        }
        return result;
    }
    private static volatile boolean authorized;
    private static volatile CompletableFuture<JsonObject> reload;
    private static MinecraftServer departing;
    private static CompletableFuture<JsonObject> advance;
    private static long target;
    private static final AtomicBoolean stopped = new AtomicBoolean();
    private static final Path STOP_MARKER=DATA.resolve("emergency.stop");

    static boolean permission(String name) {
        try {
            Path game = net.fabricmc.loader.api.FabricLoader.getInstance().getGameDir().toAbsolutePath().normalize();
            if (!game.equals(ROOT.resolve("lab")) || !game.toRealPath().equals(ROOT.toRealPath().resolve("lab")) ||
                    !DATA.toRealPath().equals(ROOT.toRealPath().resolve("data"))) return false;
            Path marker = DATA.resolve("access-" + name);
            return Files.isRegularFile(marker, LinkOption.NOFOLLOW_LINKS) && Files.size(marker) < 64 &&
                   Files.readString(marker).equals("Redstone AI 26.4.1 " + name);
        } catch (java.io.IOException e) { return false; }
    }

    @Override public void onInitializeClient() {
        if (!permission("enabled") ||
            !Minecraft.getInstance().gameDirectory.toPath().toAbsolutePath().normalize().equals(ROOT.resolve("lab"))) return;
        ClientTickEvents.END_CLIENT_TICK.register(mc -> {
            if (!opening && mc.isGameLoadFinished() && mc.gui.screen() instanceof TitleScreen && mc.gui.overlay()==null) {
                opening = true;
                open(mc);
            }
        });
        Visuals.install();
        installServerHooks();
        ClientLifecycleEvents.CLIENT_STOPPING.register(mc -> { if(link!=null) link.close(); });
    }

    static void installServerHooks() {
        ServerLifecycleEvents.SERVER_STARTED.register(Lab::joined);
        ServerLifecycleEvents.SERVER_STOPPING.register(Lab::leaving);
        ServerTickEvents.END_SERVER_TICK.register(Lab::tick);
    }

    static boolean validateSave() throws Exception {
            if (!permission("enabled")) throw new IllegalStateException("Lab access is disabled");
            Path dir = SAVE.getParent();
            Files.createDirectories(dir);
            if (!dir.toRealPath().equals(ROOT.toRealPath().resolve("lab/saves"))) throw new IllegalStateException("Lab path redirected");
            fresh = !Files.exists(SAVE, LinkOption.NOFOLLOW_LINKS);
            if (!fresh && (!Files.isRegularFile(MARKER,LinkOption.NOFOLLOW_LINKS) ||
                !SAVE.toRealPath().equals(dir.toRealPath().resolve(WORLD)) ||
                !Files.readString(MARKER).equals("RedstoneAI 26.4.1"))) throw new IllegalStateException("Unmarked world refused");
            Files.createDirectories(DATA);
            if(!DATA.toRealPath().equals(ROOT.toRealPath().resolve("data"))) throw new IllegalStateException("Data path redirected");
            authorized = true;
            return fresh;
    }

    private static void open(Minecraft mc) {
        try {
            validateSave();
            if (fresh) {
                var settings = new LevelSettings(WORLD, GameType.CREATIVE,
                    new LevelSettings.DifficultySettings(Difficulty.PEACEFUL,false,false),true,WorldDataConfiguration.DEFAULT);
                mc.createWorldOpenFlows().createFreshLevel(WORLD,settings,new WorldOptions(527039L,false,false),
                    registry -> registry.getOrThrow(WorldPresets.FLAT).value().createWorldDimensions(),mc.gui.screen());
            } else {
                mc.createWorldOpenFlows().openWorld(WORLD,() -> { authorized=false; mc.gui.setScreen(new TitleScreen()); });
            }
        } catch(Exception e) {
            authorized=false;
            System.err.println("[RedstoneAI] "+e);
            if (reload!=null) reload.completeExceptionally(e);
        }
    }

    private static void joined(MinecraftServer s) {
        if (!authorized || s.isDedicatedServer() || s.isPublished() ||
            !s.getWorldPath(LevelResource.ROOT).toAbsolutePath().normalize().equals(SAVE)) return;
        try {
            if (fresh) Files.writeString(MARKER,"RedstoneAI 26.4.1",StandardOpenOption.CREATE_NEW);
            if (!(s instanceof Windowless)) placeViewer=fresh || !Files.exists(DATA.resolve("viewer.initialized"));
            lastWork=System.nanoTime();
            if (!Files.isRegularFile(MARKER)) return;
            if (Files.exists(STOP_MARKER,LinkOption.NOFOLLOW_LINKS)) stopped.set(true);
            s.tickRateManager().setFrozen(true);
            if (link==null) link=new LocalLink(DATA);
            tools=new WorldTools(s.overworld(),DATA);
            generation++;
            loadingDecorations = s instanceof Windowless;
            server=s;
            System.out.println("[RedstoneAI] Isolated lab loaded");
        } catch(Exception e) { e.printStackTrace(); }
    }

    private static void leaving(MinecraftServer s) {
        if (s!=server) return;
        authorized=false;
        server=null;
        tester=null;
        tools=null;
        scans.clear();
        if(trace!=null) trace.end("disconnect");
        trace=null;
        inputs.clear();
        snapshot=new JsonObject();
        if (advance!=null) advance.completeExceptionally(new IllegalStateException("Disconnected"));
        advance=null;
        if (reload==null && link!=null) { link.close(); link=null; }
    }
    private static boolean safe(MinecraftServer s) {
        if (s==null || s!=server || !authorized || s.isPublished() || !s.isSingleplayer()) return false;
        if (s instanceof Windowless) return s.getPlayerCount()==0 && s.getWorldData().getGameType()==GameType.CREATIVE;
        if (s.getPlayerCount()!=1) return false;
        var player=s.getPlayerList().getPlayers().getFirst();
        return player.level()==s.overworld() && player.isCreative();
    }

    private static void tick(MinecraftServer s) {
        if (s!=server) return;
        if (!safe(s)) { snapshot=new JsonObject(); return; }
        if (fresh && s instanceof Windowless) fresh=false;
        if (s instanceof Windowless h && tester==null && advance==null &&
                System.nanoTime()-lastWork > IDLE_SECONDS*1_000_000_000L) {
            lastWork=System.nanoTime();
            System.out.println("[RedstoneAI] Idle timeout. Saving and exiting.");
            h.finish(false);
            return;
        }
        // Block chunks become available before the entity store finishes reading.
        // The windowless lab explicitly tickets the 36 work chunks for its lifetime.
        if (loadingDecorations) {
            for (int x=-3;x<=2;x++) for (int z=-3;z<=2;z++) {
                if (!s.overworld().areEntitiesLoaded(ChunkPos.pack(x,z))) return;
            }
            loadingDecorations=false;
        }
        if (placeViewer && !(s instanceof Windowless)) {
            var player=s.getPlayerList().getPlayers().getFirst();
            player.getAbilities().flying=true;
            player.onUpdateAbilities();
            player.teleportTo(s.overworld(),1.5,27,5.5,Set.of(),180,30,true);
            fresh=false;
            placeViewer=false;
            try { Files.writeString(DATA.resolve("viewer.initialized"),"1", StandardOpenOption.CREATE_NEW); }
            catch (java.io.IOException e) { System.err.println("[RedstoneAI] Viewer marker: "+e.getMessage()); }
        }
        if (tester!=null && System.nanoTime()-heartbeat>30_000_000_000L) control("stop");
        if(trace!=null && Trace.enabled()) {
            trace.sample();
            if (trace.pauseRequested()) {
                var tm=s.tickRateManager();
                tm.stopStepping(); tm.setTickRate(20); tm.setFrozen(true);
                if(advance!=null) advance.complete(state(s));
                advance=null;
            }
        }
        long t=s.overworld().getGameTime();
        if (advance!=null && (t>=target || advance.isDone() || stopped.get())) {
            s.tickRateManager().stopStepping();
            s.tickRateManager().setTickRate(20);
            if (t==target && !stopped.get()) advance.complete(state(s));
            else advance.completeExceptionally(new IllegalStateException("Stepping interrupted at "+t));
            advance=null;
        }
        snapshot=state(s);
        if (reload!=null && s!=departing) { reload.complete(status()); reload=null; departing=null; }
    }
    private static JsonObject state(MinecraftServer s) {
        JsonObject j = new JsonObject();
        j.addProperty("version","26.4.1");
        j.addProperty("revision",revision);
        j.addProperty("modVersion","0.3.0-beta.1");
        j.addProperty("mode",s instanceof Windowless?"headless":"visual");
        if (s instanceof Windowless) j.addProperty("idleTimeoutSeconds",IDLE_SECONDS);
        j.addProperty("heapUsedMiB",(Runtime.getRuntime().totalMemory()-Runtime.getRuntime().freeMemory())/1048576);
        j.addProperty("heapLimitMiB",Runtime.getRuntime().maxMemory()/1048576);
        j.addProperty("active",true);
        j.addProperty("generation",generation);
        j.addProperty("canUndo",tools.canUndo());
        if(trace!=null) trace.describe(j);
        j.addProperty("testing",tester!=null);
        j.addProperty("region",region);
        j.add("checkpoints", LocalLink.GSON.toJsonTree(tools.names()));
        for(var e:progress.entrySet()) j.add(e.getKey(),e.getValue());
        j.addProperty("world",WORLD);
        j.addProperty("tick",s.overworld().getGameTime());
        j.addProperty("frozen",s.tickRateManager().isFrozen());
        j.addProperty("stopped",stopped.get());
        j.addProperty("connected",System.nanoTime()-seen<30_000_000_000L);
        return j;
    }
    public static JsonObject status(){return snapshot.deepCopy();}
    public static boolean active(){return snapshot.has("active");}
    public static void control(String action){submit(action,new JsonObject(),"local");}

    static CompletableFuture<JsonObject> submit(String op, JsonObject a, String session) {
        var future=new CompletableFuture<JsonObject>();
        var s=server;
        if (s==null) return CompletableFuture.failedFuture(new IllegalStateException("No lab available"));
        if (!session.equals("local")) seen=System.nanoTime();
        if (op.equals("ping")) return CompletableFuture.completedFuture(status());
        lastWork=System.nanoTime();
        if (op.equals("stop")) stopped.set(true);
        s.execute(() -> {
            try {
                if (future.isDone()) return;
                if (!safe(s)) throw new IllegalStateException("Requires private single-player Creative overworld");
                if (!Set.of("stop","close_lab").contains(op) && !permission("enabled"))
                    throw new IllegalStateException("Lab access is disabled");
                if (loadingDecorations && !op.equals("stop") && !op.equals("close_lab"))
                    throw new IllegalStateException("Work area decorations are loading");
                var tm=s.tickRateManager();
                if (stopped.get() && !Set.of("stop","status","reset_stop","close_lab").contains(op))
                    throw new IllegalStateException("Emergency stop latched");
                if (advance!=null && !Set.of("status","stop","freeze").contains(op)) throw new IllegalStateException("Stepping");
                if (tester!=null) {
                    boolean owner=tester.equals(session);
                    if (!READ.contains(op) && !(owner && Set.of("step","input","test_end").contains(op)))
                        throw new IllegalStateException("Experiment locked. Only declared inputs may change.");
                    if (op.equals("input") && !inputs.contains(WorldTools.pos(a.get("pos"))))
                        throw new IllegalStateException("Undeclared input");
                    if (owner) heartbeat=System.nanoTime();
                }
                if (a.has("min") && a.has("max")) {
                    var b=WorldTools.Box.of(a);
                    region=a.get("min")+" to "+a.get("max");
                }
                switch(op) {
                    case "trace_start" -> {
                        trace=new Trace(s.overworld(),a);
                        progress.addProperty("operation","Recording");
                    }
                    case "trace_read","trace_stop","breakpoint" -> {
                        if (trace==null) throw new IllegalStateException("Start a trace first");
                        if(op.equals("trace_stop")) trace.end("stopped");
                        future.complete(op.equals("breakpoint")?trace.breakpoint(a):trace.read(a));
                        return;
                    }
                    case "test_begin" -> {
                        if (trace!=null && Trace.enabled()) trace.end("automated test started");
                        inputs.clear();
                        for(JsonElement p:a.getAsJsonArray("inputs")) {
                            var pos=WorldTools.pos(p);
                            var block=s.overworld().getBlockState(pos).getBlock();
                            if(!(block instanceof net.minecraft.world.level.block.LeverBlock ||
                                  block instanceof net.minecraft.world.level.block.ButtonBlock))
                                throw new IllegalArgumentException("Input must be an existing lever or button");
                            inputs.add(pos);
                        }
                        tm.setFrozen(true);
                        tester=session;
                        heartbeat=System.nanoTime();
                    }
                    case "test_end" -> { inputs.clear(); tester=null; tm.setFrozen(true); }
                    case "progress" -> {
                        for (String k:List.of("objective","operation","progress","passed","failed","attempt")) {
                            if (a.has(k) && a.get(k).isJsonPrimitive() && a.get(k).toString().length()<512) progress.add(k,a.get(k));
                        }
                    }
                    case "status" -> {}
                    case "stop","freeze" -> {
                        if (op.equals("stop")) { tester=null; inputs.clear(); }
                        tm.setFrozen(true); tm.stopStepping(); tm.setTickRate(20);
                        if (advance!=null) advance.completeExceptionally(new IllegalStateException("Cancelled"));
                        advance=null;
                        if(op.equals("stop") && !Files.exists(STOP_MARKER,LinkOption.NOFOLLOW_LINKS))
                            Files.writeString(STOP_MARKER,"Emergency stop is active.",StandardOpenOption.CREATE_NEW);
                    }
                    case "reset_stop" -> {
                        Files.deleteIfExists(STOP_MARKER);
                        stopped.set(false);
                    }
                    case "resume" -> tm.setFrozen(false);
                    case "step" -> {
                        int n=a.get("ticks").getAsInt();
                        if (n<1 || n>200 || !tm.isFrozen()) throw new IllegalArgumentException("Freeze first, then step 1..200 ticks");
                        if (n>1) tm.setTickRate(100);
                        target=s.overworld().getGameTime()+n;
                        if (!tm.stepGameIfPaused(n)) { tm.setTickRate(20); throw new IllegalStateException("Step failed"); }
                        advance=future;
                        return;
                    }
                    case "capture" -> {
                        if (!permission("images")) throw new IllegalStateException("Images require local opt-in");
                        if(s instanceof Windowless) throw new IllegalStateException("Camera needs visual mode. Diagrams work headless.");
                        Visuals.capture(a).whenComplete((v,e) -> {
                            if(e!=null) future.completeExceptionally(e); else future.complete(v);
                        });
                        return;
                    }
                    case "reload","close_lab" -> {
                        if (!s.saveEverything(false,true,true)) throw new IllegalStateException("Could not confirm world save");
                        if(op.equals("reload")) { departing=s; reload=future; } else future.complete(state(s));
                        if(s instanceof Windowless h) {
                            h.finish(op.equals("reload"));
                            return;
                        }
                        var mc=Minecraft.getInstance();
                        mc.execute(() -> {
                            if (mc.getSingleplayerServer()!=s) return;
                            if(op.equals("close_lab")) mc.stop();
                            else { mc.disconnectWithSavingScreen(); open(mc); }
                        });
                        return;
                    }
                    default -> {
                        var value=worldCall(s.overworld(),op,a);
                        if (tester==null && !op.equals("drop_checkpoint") && !READ.contains(op)) {
                            progress.addProperty("operation",op+" complete");
                            progress.addProperty("progress",1);
                        }
                        future.complete(value);
                        return;
                    }
                }
                future.complete(state(s));
            } catch (Exception e) { future.completeExceptionally(e); }
        });
        return future.orTimeout(70,TimeUnit.SECONDS);
    }
}

