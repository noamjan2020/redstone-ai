package redstoneai;

import com.google.gson.*;
import com.mojang.brigadier.StringReader;
import net.minecraft.commands.arguments.blocks.BlockStateParser;
import net.minecraft.core.*;
import net.minecraft.core.registries.Registries;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.*;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.*;
import net.minecraft.world.level.material.Fluids;
import java.util.*;
import static redstoneai.WorldTools.*;

/** Block-local geometry, support-aware placement and measured post-update validation. */
final class WorldPlacement {
    private static final Set<String> RESTRICTED = Set.of(
        "tnt","fire","soul_fire","lava","command_block","repeating_command_block","chain_command_block",
        "structure_block","structure_void","jigsaw","test_block","test_instance_block","light","barrier",
        "nether_portal","end_portal","end_portal_frame","end_gateway","spawner","trial_spawner","vault",
        "moving_piston","respawn_anchor","dragon_egg","wither_skeleton_skull","wither_skeleton_wall_skull",
        "sculk_shrieker","sculk_catalyst","cave_air","void_air");

    static BlockState allowed(BlockState state) {
        String key=id(state.getBlock());
        require(key.startsWith("minecraft:") && !RESTRICTED.contains(key.substring(10)),
                "Unsupported lab state: "+key);
        return state;
    }

    static BlockStateParser.BlockResult parse(ServerLevel level,String text) throws Exception {
        require(!text.isBlank() && text.length()<=512 && !text.contains("{"),"Expected vanilla state without NBT");
        StringReader reader=new StringReader(text);
        var result=BlockStateParser.parseForBlock(level.registryAccess().lookupOrThrow(Registries.BLOCK),reader,false);
        require(!reader.canRead(),"Trailing data in state");
        allowed(result.blockState());
        return result;
    }

    static boolean architectural(JsonObject a) {
        String mode=a.has("mode")?string(a,"mode"):"vanilla";
        require(mode.equals("vanilla") || mode.equals("architecture"),"mode must be vanilla or architecture");
        return mode.equals("architecture");
    }

    record Transform(Mirror mirror, Rotation rot) {
        static Transform read(JsonObject args) {
            Rotation rot=switch(args.has("rotation")?integer(args.get("rotation")):0) {
                case 0 -> Rotation.NONE;
                case 90 -> Rotation.CLOCKWISE_90;
                case 180 -> Rotation.CLOCKWISE_180;
                case 270 -> Rotation.COUNTERCLOCKWISE_90;
                default -> throw new IllegalArgumentException("Use clockwise 0/90/180/270");
            };
            Mirror mirror=switch(args.has("mirror")?string(args,"mirror"):"none") {
                case "none" -> Mirror.NONE;
                case "x" -> Mirror.FRONT_BACK;
                case "z" -> Mirror.LEFT_RIGHT;
                default -> throw new IllegalArgumentException("Use none, x or z mirror");
            };
            return new Transform(mirror,rot);
        }

        BlockPos point(BlockPos local, int w, int d, BlockPos dest) {
            int x=mirror==Mirror.FRONT_BACK?w-1-local.getX():local.getX();
            int y=local.getY();
            int z=mirror==Mirror.LEFT_RIGHT?d-1-local.getZ():local.getZ();
            return checked(switch(rot) {
                case NONE -> dest.offset(x,y,z);
                case CLOCKWISE_90 -> dest.offset(d-1-z,y,x);
                case CLOCKWISE_180 -> dest.offset(w-1-x,y,d-1-z);
                case COUNTERCLOCKWISE_90 -> dest.offset(z,y,w-1-x);
            });
        }

        Direction facing(Direction d) { return rot.rotate(mirror.mirror(d)); }
        int turns() { return rot.rotate(0,4); }

        BlockState transform(BlockState s) {
            BlockState out=s.mirror(mirror).rotate(rot);
            // ChestBlock.mirror rotates the facing only in 26.4.1. Recompute handed parts from source.
            if(mirror!=Mirror.NONE) {
                if(s.getBlock() instanceof ChestBlock) out=out.setValue(ChestBlock.TYPE,s.getValue(ChestBlock.TYPE).getOpposite());
                if(s.getBlock() instanceof DoorBlock)
                    out=out.setValue(DoorBlock.HINGE,s.getValue(DoorBlock.HINGE)==DoorHingeSide.LEFT
                        ?DoorHingeSide.RIGHT:DoorHingeSide.LEFT);
                if(s.getBlock() instanceof StairBlock) {
                    out=out.setValue(StairBlock.FACING,facing(s.getValue(StairBlock.FACING)));
                    out=out.setValue(StairBlock.SHAPE,switch(s.getValue(StairBlock.SHAPE)) {
                        case INNER_LEFT -> StairsShape.INNER_RIGHT;
                        case INNER_RIGHT -> StairsShape.INNER_LEFT;
                        case OUTER_LEFT -> StairsShape.OUTER_RIGHT;
                        case OUTER_RIGHT -> StairsShape.OUTER_LEFT;
                        default -> StairsShape.STRAIGHT;
                    });
                }
            }
            return out;
        }
    }

    static JsonObject transformStates(ServerLevel level, JsonObject a) throws Exception {
        Transform t=Transform.read(a);
        JsonArray input=a.getAsJsonArray("states"), output=new JsonArray();
        require(input!=null && !input.isEmpty() && input.size()<=8192,"Expected 1..8192 states");
        Map<String,String> cache=new HashMap<>();
        for(JsonElement e:input) {
            String source=e.getAsString();
            if(!cache.containsKey(source)) cache.put(source,state(t.transform(parse(level,source).blockState())));
            output.add(cache.get(source));
        }
        return json("states",output);
    }

    // Complete attachment pairs before any side effects. A missing mate cannot evict a different block.
    static void pairs(ServerLevel l, Map<BlockPos,BlockState> edits, Box bounds) {
        for(var entry:new ArrayList<>(edits.entrySet())) {
            BlockPos p=entry.getKey();
            BlockState s=entry.getValue();
            BlockPos q;
            BlockState other;
            if(s.getBlock() instanceof DoorBlock || s.getBlock() instanceof DoublePlantBlock) {
                var h=BlockStateProperties.DOUBLE_BLOCK_HALF;
                q=s.getValue(h)==DoubleBlockHalf.UPPER?p.below():p.above();
                other=s.cycle(h);
            } else if(s.getBlock() instanceof AbstractBedBlock) {
                q=p.relative(AbstractBedBlock.getConnectedDirection(s));
                other=s.cycle(AbstractBedBlock.PART);
            } else if(s.getBlock() instanceof ChestBlock && s.getValue(ChestBlock.TYPE)!=ChestType.SINGLE) {
                q=p.relative(ChestBlock.getConnectedDirection(s));
                other=s.setValue(ChestBlock.TYPE,s.getValue(ChestBlock.TYPE).getOpposite());
            } else continue;
            checked(q);
            if(edits.containsKey(q)) {
                require(edits.get(q).getBlock()==other.getBlock(),"Pair conflict at "+q);
                continue;
            }
            require(bounds==null || bounds.bounds().isInside(q),"Partner outside authorized bounds: "+q);
            BlockState current=l.getBlockState(q);
            require(current.isAir() || current==other,"Pair would overwrite another block at "+q);
            edits.put(q,other);
        }
    }

    static int place(ServerLevel l,Map<BlockPos,BlockState> edits) {
        // The complete neighborhood must exist before Minecraft evaluates doors, beds, stairs and walls.
        List<BlockPos> changed=new ArrayList<>();
        for(var e:edits.entrySet()) {
            BlockPos p=e.getKey();
            BlockState s=e.getValue();
            if(l.getBlockState(p)==s) continue;
            boolean ok=l.setBlock(p,s,Block.UPDATE_SKIP_ALL_SIDEEFFECTS | Block.UPDATE_CLIENTS);
            require(ok || l.getBlockState(p)==s,"Vanilla rejected block at "+p);
            changed.add(p);
        }
        for(BlockPos p:changed) {
            BlockState s=l.getBlockState(p);
            if(s.isAir()) continue;
            BlockState settled=s.canSurvive(l,p)?Block.updateFromNeighbourShapes(s,l,p):Blocks.AIR.defaultBlockState();
            if(settled!=s) l.setBlock(p,settled,Block.UPDATE_SKIP_ALL_SIDEEFFECTS|Block.UPDATE_CLIENTS);
            if(!settled.getFluidState().isEmpty())
                l.scheduleTick(p,settled.getFluidState().getType(),Fluids.WATER.getTickDelay(l));
        }
        for(BlockPos p:changed) {
            BlockState s=l.getBlockState(p);
            s.updateNeighbourShapes(l,p,Block.UPDATE_CLIENTS|Block.UPDATE_SUPPRESS_DROPS);
            l.updateNeighborsAt(p,s.getBlock());
        }
        return changed.size();
    }

    static JsonObject validate(ServerLevel level, Map<BlockPos,BlockState> expected,
                               Map<BlockPos,Set<Property<?>>> explicit) {
        int count=0;
        JsonArray rows=new JsonArray();
        for(var e:expected.entrySet()) {
            BlockPos p=e.getKey();
            BlockState wanted=e.getValue(), actual=level.getBlockState(p);
            boolean same=actual==wanted;
            if(!same && actual.getBlock()==wanted.getBlock() && explicit!=null && explicit.containsKey(p))
                same=explicit.get(p).stream().allMatch(prop->actual.getValue(prop).equals(wanted.getValue(prop)));
            if(!same && ++count<=128)
                rows.add(json("pos",xyz(p),"expected",state(wanted),"actual",state(actual)));
        }
        return json("requested",expected.size(),"matched",expected.size()-count,"mismatchCount",count,
            "mismatches",rows,"truncated",count>rows.size(),"tick",level.getGameTime());
    }
}
