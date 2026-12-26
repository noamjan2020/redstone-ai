package redstoneai;

import com.google.gson.*;
import net.minecraft.commands.arguments.blocks.BlockStateParser;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.Container;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.block.*;
import net.minecraft.world.level.block.entity.*;
import net.minecraft.world.level.block.piston.*;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.levelgen.structure.BoundingBox;

import java.nio.file.Path;
import java.util.*;
import net.minecraft.world.level.block.state.properties.Property;


/** All entry points, including restore, run on the integrated server thread. */
public final class WorldTools {
    private static final Gson JSON = new Gson();
    private static final int SCAN_CAP = 32768;
    private static final int EDIT_CAP = 8192;
    private static final Set<String> ITEMS = Set.of("stone", "cobblestone", "paper", "redstone", "stick",
        "iron_ingot", "dirt", "diamond", "gold_ingot", "snowball", "wooden_sword");
    private final ServerLevel level;
    private final WorldArchive archive;
    private final Deque<WorldArchive.Snapshot> undo = new ArrayDeque<>();
    private final Deque<WorldArchive.Snapshot> redo = new ArrayDeque<>();

    public WorldTools(ServerLevel level, Path data) throws Exception {
        this.level = level;
        this.archive = new WorldArchive(level, data);
    }

    public boolean canUndo() { return !undo.isEmpty(); }
    public List<String> names() { return archive.names(); }

    static void require(boolean ok, String message) {
        if (!ok) throw new IllegalArgumentException(message);
    }

    static int integer(JsonElement field) {
        require(field != null && field.isJsonPrimitive() && field.getAsJsonPrimitive().isNumber(), "Expected integer");
        return field.getAsBigDecimal().intValueExact();
    }

    static String string(JsonObject o, String key) {
        JsonElement v = o.get(key);
        require(v != null && v.isJsonPrimitive() && v.getAsJsonPrimitive().isString(), "Expected string: " + key);
        return v.getAsString();
    }

    static boolean flag(JsonObject o, String key, boolean fallback) {
        if (!o.has(key)) return fallback;
        require(o.get(key).isJsonPrimitive() && o.getAsJsonPrimitive(key).isBoolean(), "Expected boolean: " + key);
        return o.get(key).getAsBoolean();
    }

    static JsonObject json(Object... args) {
        JsonObject o = new JsonObject();
        for (int i = 0; i < args.length; i += 2) {
            Object value = args[i + 1];
            o.add((String)args[i], value instanceof JsonElement e ? e : JSON.toJsonTree(value));
        }
        return o;
    }

    static int[] xyz(BlockPos p) { return new int[]{p.getX(), p.getY(), p.getZ()}; }

    static BlockPos checked(BlockPos p) {
        require(p.getX() >= -48 && p.getX() < 48 && p.getZ() >= -48 && p.getZ() < 48
                && p.getY() >= 16 && p.getY() < 80, "Outside Redstone AI lab: " + p);
        return p;
    }

    static BlockPos pos(JsonElement val) {
        require(val != null && val.isJsonArray() && val.getAsJsonArray().size()==3, "Expected [x,y,z]");
        JsonArray a = val.getAsJsonArray();
        return checked(new BlockPos(integer(a.get(0)), integer(a.get(1)), integer(a.get(2))));
    }

    record Box(BlockPos min, BlockPos max) {
        Box {
            checked(min); checked(max);
            require(min.getX() <= max.getX() && min.getY() <= max.getY() && min.getZ() <= max.getZ(), "min exceeds max");
            require((max.getX()-min.getX()+1)*(max.getY()-min.getY()+1)*(max.getZ()-min.getZ()+1) <= SCAN_CAP,
                    "Bounding box exceeds 32768 cells. Split this operation.");
        }
        static Box of(JsonObject a) { return new Box(pos(a.get("min")), pos(a.get("max"))); }
        static Box of(Collection<BlockPos> points) {
            BoundingBox b = BoundingBox.encapsulatingPositions(points).orElseThrow();
            return new Box(new BlockPos(b.minX(),b.minY(),b.minZ()), new BlockPos(b.maxX(),b.maxY(),b.maxZ()));
        }
        int dx() { return max.getX()-min.getX()+1; }
        int dy() { return max.getY()-min.getY()+1; }
        int dz() { return max.getZ()-min.getZ()+1; }
        int size() { return dx()*dy()*dz(); }
        int[] dimensions() { return new int[]{dx(),dy(),dz()}; }
        BlockPos at(int i) { return min.offset(i%dx(), i/(dx()*dz()), (i/dx())%dz()); }
        BoundingBox bounds() { return BoundingBox.fromCorners(min, max); }
        Box halo() {
            // Save nearby attachments, wires and scheduled ticks for undo.
            for (int r = 2; r > 0; --r) {
                if ((dx()+2*r)*(dy()+2*r)*(dz()+2*r) > SCAN_CAP) continue;
                return new Box(new BlockPos(Math.max(-48,min.getX()-r),Math.max(16,min.getY()-r),Math.max(-48,min.getZ()-r)),
                    new BlockPos(Math.min(47,max.getX()+r),Math.min(79,max.getY()+r),Math.min(47,max.getZ()+r)));
            }
            return this;
        }
        JsonObject info() { return json("min",xyz(min),"max",xyz(max),"dimensions",dimensions(),"volume",size()); }
    }

    public JsonObject handle(String name, JsonObject a) throws Exception {
        require(level.getServer().isSameThread(), "World call outside the server thread");
        return switch (name) {
            case "scan" -> scan(Box.of(a), false, flag(a,"signals",false));
            case "materials" -> scan(Box.of(a), true, false);
            case "inspect" -> inspect(pos(a.get("pos")));
            case "signal_paths" -> WorldPaths.trace(level, a);
            case "sample" -> sample(a.getAsJsonArray("positions"));
            case "build", "verify_blocks" -> build(a, name.equals("verify_blocks"));
            case "transform_states" -> WorldPlacement.transformStates(level,a);
            case "set_sign", "set_banner", "decorate", "decorations", "clear_decorations" -> decor(name,a);
            case "fill" -> fill(Box.of(a), parse(string(a,"state")),WorldPlacement.architectural(a));
            case "input" -> input(a, pos(a.get("pos")));
            case "inventory" -> inventory(a, pos(a.get("pos")));
            case "copy", "import_structure" -> transform(a, name.equals("copy"));
            case "checkpoint", "export_structure" -> archive.save(Box.of(a), string(a,"name"),
                name.equals("export_structure"), flag(a,"overwrite",false));
            case "checkpoints" -> json("names",names());
            case "drop_checkpoint" -> archive.dropTemp(string(a,"name"));
            case "compare" -> archive.compare(archive.load(string(a,"name")));
            case "restore" -> restore(archive.load(string(a,"name")), null, undo);
            case "undo" -> restore(undo.peekFirst(), undo, redo);
            case "redo" -> restore(redo.peekFirst(), redo, undo);
            default -> throw new IllegalArgumentException("Unknown world tool: " + name);
        };
    }

    static String id(Block b) { return BuiltInRegistries.BLOCK.getKey(b).toString(); }
    static String state(BlockState s) { return BlockStateParser.serialize(s); }

    static BlockState allowed(BlockState s) { return WorldPlacement.allowed(s); }

    private BlockState parse(String text) throws Exception { return WorldPlacement.parse(level,text).blockState(); }

    public static int power(ServerLevel level, BlockPos p) {
        return level.getBlockState(p).getOwnSignal(level,p);
    }

    private JsonObject value(BlockPos p) {
        BlockState s = level.getBlockState(p);
        return json("state",state(s),"power",s.getOwnSignal(level,p),"bestNeighborSignal",level.getBestNeighborSignal(p));
    }

    private JsonObject sample(JsonArray positions) {
        require(positions != null && !positions.isEmpty() && positions.size() <= 512, "Expected 1..512 positions");
        JsonArray values = new JsonArray();
        for (JsonElement e : positions) values.add(value(pos(e)));
        return json("values",values,"tick",level.getGameTime());
    }

    private JsonObject scan(Box box, boolean cost, boolean signals) {
        JsonObject result = box.info();
        Map<BlockState,Integer> palette = new LinkedHashMap<>();
        Map<String,Integer> counts = new TreeMap<>(), items = new TreeMap<>();
        JsonArray runs = new JsonArray(), strengths = new JsonArray();
        int previous = -1, length = 0, count = 0;
        for (int i=0; i<box.size(); ++i) {
            BlockPos p = box.at(i);
            BlockState s = level.getBlockState(p);
            if (signals) {
                int strength = s.getOwnSignal(level,p);
                if (strength>0) strengths.add(JSON.toJsonTree(new int[]{i,strength}));
            }
            if (cost) {
                if (s.isAir()) continue;
                count++;
                counts.merge(id(s.getBlock()),1,Integer::sum);
                var item = s.getBlock().asItem();
                if (item != Items.AIR && !s.is(Blocks.PISTON_HEAD)) {
                    items.merge(BuiltInRegistries.ITEM.getKey(item).toString(),1,Integer::sum);
                }
            } else {
                int index = palette.computeIfAbsent(s,k -> palette.size());
                if (index != previous) {
                    if (length > 0) runs.add(JSON.toJsonTree(new int[]{length,previous}));
                    previous = index; length = 0;
                }
                ++length;
            }
        }
        if (cost) {
            result.addProperty("count",count);
            result.add("materials",JSON.toJsonTree(counts));
            result.add("itemEstimate",JSON.toJsonTree(items));
        } else {
            runs.add(JSON.toJsonTree(new int[]{length,previous}));
            result.addProperty("order","x,z,y");
            result.add("runs",runs);
            if (signals) result.add("signals",strengths);
            result.add("palette",JSON.toJsonTree(palette.keySet().stream().map(WorldTools::state).toList()));
        }
        result.addProperty("tick",level.getGameTime());
        return result;
    }

    private JsonObject inspect(BlockPos p) {
        BlockState s = level.getBlockState(p);
        JsonObject out = value(p);
        out.add("pos",JSON.toJsonTree(xyz(p)));
        out.addProperty("tick",level.getGameTime());
        out.addProperty("canSurvive",s.canSurvive(level,p));
        out.addProperty("conductor",s.isRedstoneConductor(level,p));
        out.addProperty("pushReaction",s.getPistonPushReaction().name());
        out.add("pending",archive.pending(new Box(p,p)));
        BlockEntity be = level.getBlockEntity(p);
        WorldDecor.describe(be,out);
        if (be instanceof ComparatorBlockEntity c) out.addProperty("comparatorOutput",c.getOutputSignal());
        if (be instanceof PistonMovingBlockEntity moving) {
            out.add("moving",json("state",state(moving.getMovedState()),"progress",moving.getProgress(1F),
                "extending",moving.isExtending(),"direction",moving.getMovementDirection().getName(),
                "source",moving.isSourcePiston()));
        }
        if (s.getBlock() instanceof PistonBaseBlock && !s.getValue(PistonBaseBlock.EXTENDED)) {
            PistonStructureResolver resolver = new PistonStructureResolver(level,p,s.getValue(BlockStateProperties.FACING),true);
            boolean movable = resolver.resolve();
            out.add("inferredExtension",json("potentiallyBlocked",!movable,
                "push",resolver.getToPush().stream().map(WorldTools::xyz).toList(),
                "destroy",resolver.getToDestroy().stream().map(WorldTools::xyz).toList()));
        }
        if (be instanceof Container c) {
            out.addProperty("slots",c.getContainerSize());
            if (be instanceof RandomizableContainerBlockEntity r && r.getLootTable()!=null) {
                out.addProperty("inventoryUnavailable","Loot table has not been generated");
            } else {
                JsonArray occupied = new JsonArray();
                for(int i=0;i<c.getContainerSize();++i) {
                    ItemStack stack = c.getItem(i);
                    if (!stack.isEmpty()) occupied.add(json("slot",i,
                        "item",BuiltInRegistries.ITEM.getKey(stack.getItem()).toString(),"count",stack.getCount(),
                        "max",stack.getMaxStackSize()));
                }
                out.add("inventory",occupied);
            }
        }
        JsonObject faces = new JsonObject();
        JsonArray inferred = new JsonArray();
        for (Direction d : Direction.values()) {
            BlockPos q = p.relative(d);
            BlockState other = level.getBlockState(q);
            int weak = s.getSignal(level,p,d.getOpposite());
            int strong = s.getDirectSignal(level,p,d.getOpposite());
            int incoming = level.getSignal(q,d);
            JsonObject face = json("pos",xyz(q),"state",state(other),"incoming",incoming,
                "weakOut",weak,"strongOut",strong,"receivedByNeighbor",level.getSignal(p,d.getOpposite()));
            faces.add(d.getName(),face);
            if (incoming > 0 || weak > 0 || strong > 0 || other.isSignalSource() || other.hasAnalogOutputSignal())
                inferred.add(d.getName());
        }
        out.add("faces",faces);
        out.add("inferredCandidateNeighbors",inferred);
        return out;
    }

    private void remember(Deque<WorldArchive.Snapshot> stack, WorldArchive.Snapshot snap) {
        if (stack == undo) redo.clear();
        stack.addFirst(snap);
        long bytes = stack.stream().mapToLong(WorldArchive.Snapshot::bytes).sum();
        while (stack.size()>12 || (bytes > 16L*1024*1024 && stack.size()>1))
            bytes -= stack.removeLast().bytes();
    }

    private JsonObject restore(WorldArchive.Snapshot target, Deque<WorldArchive.Snapshot> from,
                               Deque<WorldArchive.Snapshot> to) {
        require(target != null,"No more history");
        WorldArchive.Snapshot prior = archive.capture(target.box());
        try {
            archive.apply(target);
        } catch (RuntimeException problem) {
            archive.apply(prior);
            throw problem;
        }
        if (from != null) from.removeFirst();
        if (from == null) remember(undo,prior);
        else {
            // Undo and redo exchange entries. Do not clear the remainder of redo.
            to.addFirst(prior);
            long bytes = to.stream().mapToLong(WorldArchive.Snapshot::bytes).sum();
            while (bytes > 16L*1024*1024 && to.size()>1) bytes -= to.removeLast().bytes();
        }
        JsonObject result = target.box().info();
        result.addProperty("restored",target.box().size());
        result.addProperty("undoDepth",undo.size());
        result.addProperty("redoDepth",redo.size());
        return result;
    }

    private JsonObject input(JsonObject a, BlockPos p) {
        BlockState s = level.getBlockState(p);
        boolean changed;
        if (s.getBlock() instanceof LeverBlock lever) {
            boolean old = s.getValue(LeverBlock.POWERED);
            changed = old != flag(a,"on",!old);
            if (changed) lever.pull(s,level,p,null);
        } else if (s.getBlock() instanceof ButtonBlock button) {
            require(flag(a,"on",true),"Vanilla buttons release on their scheduled tick");
            changed = !s.getValue(ButtonBlock.POWERED);
            if (changed) button.press(s,level,p,null);
        } else throw new IllegalArgumentException("External input must be a lever or button");
        JsonObject result = value(p);
        result.addProperty("changed",changed);
        return result;
    }

    private JsonObject inventory(JsonObject a, BlockPos p) {
        BlockEntity be = level.getBlockEntity(p);
        if (!(be instanceof Container c)) throw new IllegalArgumentException("Expected a container");
        require(!(be instanceof RandomizableContainerBlockEntity r) || r.getLootTable()==null,
            "Cannot edit a sealed loot container");
        int slot = integer(a.get("slot")), count = integer(a.get("count"));
        require(slot>=0 && slot<c.getContainerSize() && count>=0 && count<=64,"Invalid slot or count");
        ItemStack stack = ItemStack.EMPTY;
        if(count>0) {
            String item = string(a,"item");
            if(item.startsWith("minecraft:")) item = item.substring(10);
            require(ITEMS.contains(item),"Unsupported inventory item");
            stack = new ItemStack(BuiltInRegistries.ITEM.getOptional(Identifier.parse("minecraft:"+item)).orElseThrow(),count);
            require(count<=c.getMaxStackSize(stack) && c.canPlaceItem(slot,stack),"Stack not accepted by slot");
        }
        WorldArchive.Snapshot prior = archive.capture(new Box(p,p).halo());
        c.setItem(slot,stack);
        c.setChanged();
        level.updateNeighbourForOutputSignal(p,level.getBlockState(p).getBlock());
        remember(undo,prior);
        return inspect(p);
    }

    private JsonObject decor(String op,JsonObject a) {
        if(op.equals("decorations")) return json("decorations",WorldDecor.list(level,Box.of(a)));
        JsonArray rows=a.getAsJsonArray("decorations");
        Box box;
        if(op.equals("decorate")) {
            require(rows!=null && !rows.isEmpty() && rows.size()<=64,"Expected 1..64 decorations");
            List<BlockPos> points=new ArrayList<>();
            for(var row:rows) points.add(pos(row.getAsJsonObject().get("pos")));
            box=Box.of(points);
        } else if(op.equals("clear_decorations")) box=Box.of(a);
        else box=new Box(pos(a.get("pos")),pos(a.get("pos")));
        WorldArchive.Snapshot prior=archive.capture(box);
        JsonObject result;
        try {
            switch(op) {
                case "decorate" -> result=json("decorations",WorldDecor.add(level,rows,box));
                case "clear_decorations" -> result=json("removed",WorldDecor.clear(level,box));
                default -> {
                    WorldDecor.text(level,box.min(),a,op.equals("set_banner"));
                    result=inspect(box.min());
                }
            }
        } catch(RuntimeException e) {
            archive.apply(prior);
            throw e;
        }
        remember(undo,prior);
        return result;
    }

    private JsonObject build(JsonObject args, boolean verify) throws Exception {
        JsonArray blocks=args.getAsJsonArray("blocks");
        require(blocks!=null && !blocks.isEmpty() && blocks.size()<=EDIT_CAP,"Expected 1..8192 blocks");
        Map<BlockPos,BlockState> edits = new LinkedHashMap<>();
        Map<String,BlockStateParser.BlockResult> cache = new HashMap<>();
        Map<BlockPos,Set<Property<?>>> explicit = new HashMap<>();
        Box bounds=args.has("bounds")?Box.of(args.getAsJsonObject("bounds")):null;
        for(JsonElement e : blocks) {
            JsonObject op = e.getAsJsonObject();
            String spec = string(op,"state");
            var result = cache.get(spec);
            if(result==null) cache.put(spec,result=WorldPlacement.parse(level,spec));
            BlockPos p = pos(op.get("pos"));
            require(bounds==null || bounds.bounds().isInside(p),"Block outside authorized bounds: "+p);
            require(edits.put(p,result.blockState())==null,"Duplicate position: "+p);
            explicit.put(p,result.properties().keySet());
        }
        if(verify) return WorldPlacement.validate(level,edits,flag(args,"exact",false)?null:explicit);
        boolean architecture=WorldPlacement.architectural(args);
        if(architecture) WorldPlacement.pairs(level,edits,bounds);
        return edit(edits,architecture,explicit);
    }

    private JsonObject fill(Box box, BlockState s, boolean architecture) {
        require(box.size()<=EDIT_CAP,"Fill exceeds 8192 cells");
        Map<BlockPos,BlockState> edits = new LinkedHashMap<>();
        for (int i=0;i<box.size();i++) edits.put(box.at(i),s);
        return edit(edits,architecture,null);
    }

    private JsonObject transform(JsonObject a, boolean copy) throws Exception {
        BlockPos dest = pos(a.get("dest"));
        WorldPlacement.Transform transform=WorldPlacement.Transform.read(a);
        WorldArchive.Layout layout = copy ? archive.layout(Box.of(a)) : archive.readStructure(string(a,"name"));
        Map<BlockPos,BlockState> edits = new LinkedHashMap<>();
        int w=layout.dx(), d=layout.dz();
        for (var entry : layout.blocks().entrySet()) {
            BlockPos target=transform.point(entry.getKey(),w,d,dest);
            edits.put(target,transform.transform(entry.getValue()));
        }
        boolean architectural=WorldPlacement.architectural(a);
        JsonArray rows=null;
        Map<BlockPos,JsonObject> texts=new HashMap<>();
        if(copy && architectural) {
            Box source=Box.of(a);
            rows=WorldDecor.transformed(level,source,dest,transform);
            for(var e:layout.blocks().entrySet()) {
                if(!e.getValue().hasBlockEntity()) continue;
                var data=new JsonObject();
                WorldDecor.describe(level.getBlockEntity(source.min().offset(e.getKey())),data);
                if(!data.isEmpty()) texts.put(transform.point(e.getKey(),w,d,dest),data);
            }
        }
        JsonObject result=edit(edits,architectural,null,rows,texts);
        result.addProperty("sourceBlockEntitiesOmitted",layout.omitted()-texts.size());
        result.addProperty("decorationsCopied",rows==null?0:rows.size());
        result.addProperty("signsAndBannersCopied",texts.size());
        return result;
    }

    private JsonObject edit(Map<BlockPos,BlockState> edits, boolean architecture, Map<BlockPos,Set<Property<?>>> explicit) {
        return edit(edits,architecture,explicit,null,Map.of());
    }

    private JsonObject edit(Map<BlockPos,BlockState> edits,boolean architecture,Map<BlockPos,Set<Property<?>>> explicit,
                            JsonArray decor, Map<BlockPos,JsonObject> texts) {
        require(!edits.isEmpty() && edits.size()<=EDIT_CAP,"Edit exceeds 8192 cells or is empty");
        Box box = Box.of(edits.keySet());
        WorldArchive.Snapshot prior = archive.capture(box.halo());
        int changed = 0;
        int blockEntities=prior.entities().size();
        for(var e:edits.entrySet()) {
            if(level.getBlockState(e.getKey()).hasBlockEntity()) --blockEntities;
            if(e.getValue().hasBlockEntity()) ++blockEntities;
        }
        require(blockEntities<=1024,"Excessive block entity count for undo");
        try {
            if(architecture) changed=WorldPlacement.place(level,edits);
            // Place solids first. Neighbor updates, observers, piston events and dust propagate in vanilla.
            else for(int phase=0;phase<2;phase++) {
                for(var e:edits.entrySet()) {
                    BlockState s = e.getValue();
                    BlockPos p = e.getKey();
                    boolean attached = s.isSignalSource() || s.is(Blocks.REDSTONE_WIRE)
                        || s.is(Blocks.REDSTONE_TORCH) || s.is(Blocks.REDSTONE_WALL_TORCH);
                    if ((phase==1)!=attached) continue;
                    if (!s.isAir()) {
                        require(s.canSurvive(level,p),"Missing support at "+p);
                        if (s.is(Blocks.REDSTONE_WIRE)) s=Block.updateFromNeighbourShapes(s,level,p);
                    }
                    if (s == level.getBlockState(p)) continue;
                    boolean set = level.setBlock(p,s,Block.UPDATE_ALL | Block.UPDATE_SUPPRESS_DROPS
                        | Block.UPDATE_SKIP_BLOCK_ENTITY_SIDEEFFECTS);
                    require(set || level.getBlockState(p)==s, "Vanilla rejected block at "+p);
                    changed++;
                }
            }
            for(var e:texts.entrySet()) {
                BlockPos p=e.getKey();
                JsonObject metadata=e.getValue();
                if(metadata.has("patterns")) WorldDecor.text(level,p,metadata,true);
                else for(String side:List.of("front","back")) {
                    var lines=metadata.getAsJsonObject(side);
                    lines.addProperty("side",side);
                    WorldDecor.text(level,p,lines,false);
                }
            }
            if(decor!=null) WorldDecor.replace(level,box,decor);
        } catch (RuntimeException problem) {
            archive.apply(prior);
            throw problem;
        }
        if (changed!=0 || decor!=null || !texts.isEmpty()) remember(undo,prior);
        JsonObject result = box.info();
        result.addProperty("changed",changed);
        result.addProperty("requested",edits.size());
        result.add("validation",WorldPlacement.validate(level,edits,explicit));
        result.addProperty("undoDepth",undo.size());
        return result;
    }
}
