package redstoneai;

import com.google.gson.JsonArray;
import com.google.gson.JsonParser;
import java.nio.charset.StandardCharsets;
import com.google.gson.JsonObject;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Registry;
import net.minecraft.core.Vec3i;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.nbt.*;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.BlockEventData;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.structure.templatesystem.StructureTemplate;
import net.minecraft.world.ticks.*;
import redstoneai.mixin.WorldEvents;

import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import java.util.regex.Pattern;
import static redstoneai.WorldTools.*;

/** Protected server-side snapshots and an independent, state-only NBT interchange directory. */
final class WorldArchive {
    private static final Pattern NAME = Pattern.compile("[A-Za-z0-9_-]{1,64}");
    private static final Pattern DEVICE = Pattern.compile("(?i)CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]");
    private static final int MAX_RAW = 12*1024*1024;
    private static final int MAX_FILE = 4*1024*1024;
    private static final int MAX_TICKS = 16384;
    private static final int MAX_ENTITIES = 1024;

    private final ServerLevel level;
    private final Path snapshots, structures;
    private final Path root;
    private List<String> names;

    WorldArchive(ServerLevel level, Path data) throws IOException {
        this.level = level;
        root = data.toRealPath();
        snapshots = Files.createDirectories(root.resolve("checkpoints"));
        structures = Files.createDirectories(root.resolve("structures"));
        refresh();
    }

    private void directory(Path dir) throws IOException {
        require(dir.toRealPath().equals(dir) && dir.getParent().equals(root), "Linked data directory refused");
    }

    private Path path(String name, boolean structure) throws IOException {
        require(NAME.matcher(name).matches() && !DEVICE.matcher(name).matches(),"Invalid file name");
        Path dir = structure ? structures : snapshots;
        directory(dir);
        Path target = dir.resolve(name + (structure ? ".nbt" : ".rai"));
        if(Files.exists(target, LinkOption.NOFOLLOW_LINKS))
            require(Files.isRegularFile(target, LinkOption.NOFOLLOW_LINKS) && target.toRealPath().getParent().equals(dir),
                "Only regular files in the local data folder are supported");
        return target;
    }

    private void refresh() throws IOException {
        directory(snapshots);
        try(var files = Files.list(snapshots)) {
            names = files.filter(p -> Files.isRegularFile(p,LinkOption.NOFOLLOW_LINKS))
                .map(p -> p.getFileName().toString()).filter(n -> n.endsWith(".rai"))
                .map(n -> n.substring(0,n.length()-4)).filter(n -> NAME.matcher(n).matches())
                .limit(129).sorted().toList();
        }
    }

    List<String> names() { return names; }

    JsonObject dropTemp(String name) throws IOException {
        require(name.startsWith("tmp_"),"Only tmp_ checkpoints can be discarded");
        boolean removed = Files.deleteIfExists(path(name,false));
        refresh();
        return json("removed",removed);
    }

    private CompoundTag read(Path file) throws IOException {
        require(Files.size(file)<=MAX_FILE,"Archive exceeds 4 MiB");
        try(var in = Files.newInputStream(file, LinkOption.NOFOLLOW_LINKS)) {
            return NbtIo.readCompressed(in,NbtAccounter.create(MAX_RAW));
        }
    }

    JsonObject save(Box box, String name, boolean external, boolean overwrite) throws IOException {
        Path file = path(name,external);
        boolean exists = Files.exists(file);
        require(!exists || overwrite,"Name already exists. Choose another name or set overwrite=true");
        if (!exists) {
            try(var files=Files.list(file.getParent())) {
                require(files.limit(128).count()<128,"128-file limit reached. Archive old files outside this folder.");
            }
        }
        JsonObject result = box.info();
        CompoundTag tag;
        if (external) {
            require(box.size()<=8192,"Schematic exceeds 8192 cells");
            Layout layout = layout(box);
            tag = StructureTemplate.createFromWorld(level,box.min(),new Vec3i(box.dx(),box.dy(),box.dz()),
                "Redstone AI",false,List.of()).save(new CompoundTag());
            for(Tag entry : tag.getListOrEmpty("blocks")) ((CompoundTag)entry).remove("nbt");
            result.addProperty("sourceBlockEntitiesOmitted",layout.omitted());
        } else {
            Snapshot snap = capture(box);
            tag = snap.encode();
            result.addProperty("pending",snap.pending().size());
            result.addProperty("blockEntities",snap.entities().size());
            result.addProperty("decorations",snap.decorations().size());
        }
        require(tag.sizeInBytes() < MAX_RAW,"Archive exceeds 12 MiB in memory");
        Path temp = Files.createTempFile(file.getParent(),"rai-", ".tmp");
        try {
            NbtIo.writeCompressed(tag,temp);
            require(Files.size(temp)<=MAX_FILE,"Compressed archive exceeds 4 MiB");
            if(overwrite) Files.move(temp,file,StandardCopyOption.ATOMIC_MOVE,StandardCopyOption.REPLACE_EXISTING);
            else Files.move(temp,file);
        } finally {
            Files.deleteIfExists(temp);
        }
        if(!external) refresh();
        result.addProperty("name",name);
        result.addProperty("file",file.getFileName().toString());
        result.addProperty("bytes",Files.size(file));
        return result;
    }

    record Layout(int dx, int dz, Map<BlockPos,BlockState> blocks, int omitted){}

    Layout layout(Box box) {
        require(box.size()<=8192,"Copy exceeds 8192 cells");
        int omitted=0;
        Map<BlockPos,BlockState> states = new LinkedHashMap<>();
        for(int i=0;i<box.size();i++) {
            BlockPos p = box.at(i);
            BlockState s = allowed(level.getBlockState(p));
            if (s.hasBlockEntity()) omitted++;
            states.put(p.subtract(box.min()),s);
        }
        require(omitted<=MAX_ENTITIES,"Too many block entities");
        return new Layout(box.dx(),box.dz(),states,omitted);
    }

    Layout readStructure(String name) throws IOException {
        CompoundTag tag = read(path(name,true));
        require(!tag.contains("palettes") && tag.getListOrEmpty("entities").isEmpty(),"Single palette without entities required");
        ListTag size = tag.getList("size").orElseThrow();
        int dx=size.getIntOr(0,0), dy=size.getIntOr(1,0), dz=size.getIntOr(2,0);
        require(size.size()==3 && dx>0 && dy>0 && dz>0 && dx<=96 && dy<=64 && dz<=96 && dx*dy*dz<=8192,
                "Invalid schematic dimensions");
        ListTag palette = tag.getList("palette").orElseThrow();
        require(!palette.isEmpty() && palette.size()<=8192,"Invalid palette");
        List<BlockState> states = new ArrayList<>();
        var registry = level.registryAccess().lookupOrThrow(Registries.BLOCK);
        for (Tag raw : palette) {
            CompoundTag entry = (CompoundTag)raw;
            String key = entry.getStringOr("id",entry.getStringOr("Name",""));
            require(!key.isEmpty() && registry.getOptional(Identifier.parse(key)).isPresent(),"Unknown block: "+key);
            CompoundTag normalized = new CompoundTag();
            normalized.putString("id",key);
            String props=entry.contains("properties")?"properties":"Properties";
            if(entry.contains(props)) normalized.put("properties",entry.getCompound(props).orElseThrow());
            BlockState s = allowed(NbtUtils.readBlockState(registry,normalized));
            require(id(s.getBlock()).equals(Identifier.parse(key).toString()),"Unsupported palette format");
            CompoundTag expected = NbtUtils.writeBlockState(s).getCompoundOrEmpty("properties");
            CompoundTag requested = normalized.getCompoundOrEmpty("properties");
            for(String field:requested.keySet())
                require(Objects.equals(requested.get(field),expected.get(field)),"Invalid palette property: "+field);
            states.add(s);
        }
        ListTag blocks = tag.getList("blocks").orElseThrow();
        require(!blocks.isEmpty() && blocks.size()<=dx*dy*dz,"Invalid blocks list");
        Map<BlockPos,BlockState> entries = new LinkedHashMap<>();
        int omitted=0;
        for (Tag raw : blocks) {
            CompoundTag entry=(CompoundTag)raw;
            ListTag pos=entry.getList("pos").orElseThrow();
            int x=pos.getIntOr(0,-1), y=pos.getIntOr(1,-1), z=pos.getIntOr(2,-1);
            require(pos.size()==3 && x>=0 && x<dx && y>=0 && y<dy && z>=0 && z<dz,"Position exceeds declared size");
            BlockState s=states.get(entry.getInt("state").orElseThrow());
            if(entry.contains("nbt")) omitted++;
            require(entries.put(new BlockPos(x,y,z),s)==null,"Duplicate position in structure");
        }
        return new Layout(dx,dz,entries,omitted);
    }

    // Numeric state IDs are internal to this exact vanilla release. Public schematics use named palettes.
    record Snapshot(Box box, int[] states, Map<Integer,CompoundTag> entities, List<Pending> pending, JsonArray decorations, long bytes) {
        CompoundTag encode() {
            CompoundTag tag = NbtUtils.addCurrentDataVersion(new CompoundTag());
            tag.putInt("format",1);
            tag.putLong("min",box.min().asLong()); tag.putLong("max",box.max().asLong());
            tag.putIntArray("states",states);
            CompoundTag contents=new CompoundTag();
            entities.forEach((i,nbt)->contents.put(i.toString(),nbt));
            tag.put("contents",contents);
            ListTag future = new ListTag();
            for (Pending p:pending) future.add(p.encode());
            tag.put("future",future);
            tag.putByteArray("decorations",decorations.toString().getBytes(StandardCharsets.UTF_8));
            return tag;
        }
    }

    Snapshot load(String name) throws IOException {
        CompoundTag tag = read(path(name,false));
        require(NbtUtils.getDataVersion(tag)==SharedConstants.getCurrentVersion().dataVersion().version()
                && tag.getIntOr("format",0)==1,"Checkpoint version mismatch");
        Box box = new Box(BlockPos.of(tag.getLong("min").orElseThrow()),BlockPos.of(tag.getLong("max").orElseThrow()));
        int[] states = tag.getIntArray("states").orElseThrow();
        require(states.length==box.size(),"Wrong state count");
        for(int id:states) {
            BlockState s=Block.stateById(id);
            require(Block.getId(s)==id,"Unknown block state");
            if(!s.is(Blocks.MOVING_PISTON)) allowed(s);
        }
        CompoundTag contents=tag.getCompound("contents").orElseThrow();
        require(contents.size()<=MAX_ENTITIES,"Too many block entities");
        Map<Integer,CompoundTag> entities=new HashMap<>();
        for(String key:contents.keySet()) {
            int index=Integer.parseInt(key);
            require(index>=0 && index<states.length && Block.stateById(states[index]).hasBlockEntity(),"Unexpected block entity");
            entities.put(index,contents.getCompound(key).orElseThrow());
        }
        ListTag future=tag.getList("future").orElseThrow();
        require(future.size()<=MAX_TICKS,"Too many pending updates");
        List<Pending> pending = new ArrayList<>();
        var bounds=box.bounds();
        for(Tag raw:future) {
            Pending p=Pending.decode((CompoundTag)raw);
            require(bounds.isInside(p.pos()),"Pending update outside checkpoint");
            pending.add(p);
        }
        JsonArray decor=tag.getByteArray("decorations")
            .map(b->JsonParser.parseString(new String(b,StandardCharsets.UTF_8)).getAsJsonArray())
            .orElse(null); // Legacy snapshots never controlled entities.
        if(decor!=null) require(decor.size()<=256,"Decoration limit exceeded");
        return new Snapshot(box,states,entities,pending,decor,tag.sizeInBytes());
    }

    Snapshot capture(Box box) {
        int[] states = new int[box.size()];
        Map<Integer,CompoundTag> entities = new LinkedHashMap<>();
        long bytes = 4L*states.length;
        for(int i=0;i<states.length;i++) {
            BlockPos p=box.at(i);
            BlockState s=level.getBlockState(p);
            states[i]=Block.getId(s);
            if(!s.hasBlockEntity()) continue;
            BlockEntity be=level.getBlockEntity(p);
            if(be!=null) {
                CompoundTag tag=be.saveWithFullMetadata(level.registryAccess());
                bytes+=tag.sizeInBytes()+128;
                require(bytes<=MAX_RAW && entities.size()<MAX_ENTITIES,"Excess block entity data");
                entities.put(i,tag);
            }
        }
        List<Pending> future=collect(box);
        JsonArray decor=WorldDecor.list(level,box);
        bytes+=future.size()*400L+decor.size()*4096L;
        require(bytes<=MAX_RAW,"Checkpoint exceeds 12 MiB");
        return new Snapshot(box,states,entities,future,decor,bytes);
    }

    void apply(Snapshot snap) {
        Box box=snap.box();
        var bounds=box.bounds();
        // Construct and validate block entities before any block is changed.
        Map<Integer,BlockEntity> loaded = new HashMap<>();
        snap.entities().forEach((i,tag)->{
            BlockState s=Block.stateById(snap.states()[i]);
            BlockEntity be=BlockEntity.loadStatic(box.at(i),s,tag.copy(),level.registryAccess());
            require(be!=null && be.isValidBlockState(s),"Invalid checkpoint block entity at "+box.at(i));
            loaded.put(i,be);
        });
        for(int i=0;i<box.size();++i) {
            BlockPos pos=box.at(i);
            BlockState state=Block.stateById(snap.states()[i]);
            if(level.getBlockState(pos)!=state) {
                level.setBlock(pos,state,Block.UPDATE_SKIP_ALL_SIDEEFFECTS|Block.UPDATE_CLIENTS);
                require(level.getBlockState(pos)==state,"Restore failed at "+pos);
            }
            if(loaded.containsKey(i)) {
                level.setBlockEntity(loaded.get(i));
                level.blockEntityChanged(pos);
                level.sendBlockUpdated(pos,state,state,Block.UPDATE_CLIENTS);
            }
        }
        if(snap.decorations()!=null) WorldDecor.replace(level,box,snap.decorations());
        level.getBlockTicks().clearArea(bounds);
        level.getFluidTicks().clearArea(bounds);
        level.clearBlockEvents(bounds);
        for (Pending p:snap.pending()) p.replay(level);
    }

    JsonObject compare(Snapshot before) {
        Box box=before.box();
        JsonArray changes=new JsonArray();
        int count=0;
        for(int i=0;i<box.size();++i) {
            BlockPos pos=box.at(i);
            BlockState now=level.getBlockState(pos);
            BlockState old=Block.stateById(before.states()[i]);
            BlockEntity be=now.hasBlockEntity()?level.getBlockEntity(pos):null;
            boolean contents=!Objects.equals(before.entities().get(i),be==null?null:be.saveWithFullMetadata(level.registryAccess()));
            if(now==old && !contents) continue;
            if(++count<=512) changes.add(json("pos",xyz(pos),"before",state(old),"after",state(now),"entityChanged",contents));
        }
        JsonObject result=box.info();
        result.addProperty("changed",count);
        result.addProperty("decorationsChanged",before.decorations()!=null && !before.decorations().equals(WorldDecor.list(level,box)));
        result.add("changes",changes);
        result.addProperty("truncated",count>changes.size());
        // Vanilla allocates new absolute sub-tick IDs on replay. Compare the ordered payloads.
        result.addProperty("pendingChanged", !before.pending().stream().map(Pending::relative).toList()
            .equals(collect(box).stream().map(Pending::relative).toList()));
        return result;
    }

    /** Events preserve insertion order. Scheduled ticks preserve delay, priority and relative sub-tick order. */
    private record Pending(String kind, BlockPos pos, String type, int a, int b, long order) {
        Pending relative() { return new Pending(kind,pos,type,a,b,0); }
        JsonObject view() {
            JsonObject result=json("kind",kind,"pos",xyz(pos),"type",type);
            if(kind.equals("event")) {
                result.addProperty("paramA",a);
                result.addProperty("paramB",b);
            } else {
                result.addProperty("delay",a);
                result.addProperty("priority",b);
                result.addProperty("subTickOrder",order);
            }
            return result;
        }
        CompoundTag encode() {
            CompoundTag t=new CompoundTag();
            t.putString("kind",kind); t.putLong("pos",pos.asLong()); t.putString("type",type);
            t.putInt("a",a); t.putInt("b",b); t.putLong("order",order);
            return t;
        }
        static Pending decode(CompoundTag t) {
            String kind=t.getString("kind").orElseThrow();
            require(Set.of("block","fluid","event").contains(kind),"Invalid pending update");
            String type=t.getString("type").orElseThrow();
            Identifier key=Identifier.parse(type);
            if(kind.equals("fluid")) BuiltInRegistries.FLUID.getOptional(key).orElseThrow();
            else BuiltInRegistries.BLOCK.getOptional(key).orElseThrow();
            return new Pending(kind,BlockPos.of(t.getLong("pos").orElseThrow()),type,
                t.getInt("a").orElseThrow(),t.getInt("b").orElseThrow(),t.getLong("order").orElseThrow());
        }
        void replay(ServerLevel l) {
            Identifier key=Identifier.parse(type);
            if(kind.equals("fluid")) l.scheduleTick(pos,BuiltInRegistries.FLUID.getOptional(key).orElseThrow(),a,TickPriority.byValue(b));
            else {
                Block block=BuiltInRegistries.BLOCK.getOptional(key).orElseThrow();
                if(kind.equals("event")) l.blockEvent(pos,block,a,b);
                else l.scheduleTick(pos,block,a,TickPriority.byValue(b));
            }
        }
    }

    private <T> void ticks(TickContainerAccess<T> access, Registry<T> registry, String kind,
                           Box box, List<Pending> list) {
        var bounds=box.bounds();
        if(!(access instanceof LevelChunkTicks<T> queue)) throw new IllegalStateException("Unsupported tick queue");
        queue.getAll().filter(t -> bounds.isInside(t.pos())).forEach(t -> {
            require(list.size()<MAX_TICKS,"Too many pending updates");
            int delay=Math.toIntExact(Math.max(0,t.triggerTick()-level.getGameTime()));
            list.add(new Pending(kind,t.pos(),registry.getKey(t.type()).toString(),delay,
                t.priority().getValue(),t.subTickOrder()));
        });
    }

    private List<Pending> collect(Box box) {
        List<Pending> list=new ArrayList<>();
        for(int cx=box.min().getX()>>4;cx<=box.max().getX()>>4;++cx)
            for(int cz=box.min().getZ()>>4;cz<=box.max().getZ()>>4;++cz) {
                var chunk=level.getChunk(cx,cz);
                ticks(chunk.getBlockTicks(),BuiltInRegistries.BLOCK,"block",box,list);
                ticks(chunk.getFluidTicks(),BuiltInRegistries.FLUID,"fluid",box,list);
            }
        list.sort(Comparator.comparingLong(Pending::order));
        var bounds=box.bounds();
        for(BlockEventData e:((WorldEvents)level).redstoneai$events()) {
            if(bounds.isInside(e.pos())) {
                require(list.size()<MAX_TICKS,"Too many pending updates");
                list.add(new Pending("event",e.pos(),id(e.block()),e.paramA(),e.paramB(),0));
            }
        }
        return list;
    }

    JsonArray pending(Box box) {
        JsonArray array=new JsonArray();
        for(Pending p:collect(box)) array.add(p.view());
        return array;
    }
}
