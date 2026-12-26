package redstoneai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.*;
import net.minecraft.world.level.block.piston.PistonBaseBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.RedstoneSide;

import java.util.*;

import static redstoneai.WorldTools.*;

/** A bounded connectivity hypothesis, never used to simulate or drive a component. */
final class WorldPaths {
    static JsonObject trace(ServerLevel level, JsonObject args) {
        BlockPos start=pos(args.get("pos"));
        int depth=args.has("maxDepth")?integer(args.get("maxDepth")):16;
        int limit=args.has("limit")?integer(args.get("limit")):128;
        require(depth>=1 && depth<=64 && limit>=1 && limit<=256,"Use maxDepth=1..64, limit=1..256");
        JsonArray nodes=new JsonArray(), edges=new JsonArray();
        Map<BlockPos,Integer> ids=new HashMap<>();
        List<BlockPos> queue=new ArrayList<>();
        List<Integer> depths=new ArrayList<>();
        boolean capped=false;
        queue.add(start); ids.put(start,0); depths.add(0);
        for (int i=0;i<queue.size();++i) {
            BlockPos p=queue.get(i);
            BlockState s=level.getBlockState(p);
            nodes.add(json("pos",xyz(p),"state",state(s),"power",s.getOwnSignal(level,p),
                "bestNeighborSignal",level.getBestNeighborSignal(p)));
            if (depths.get(i)==depth) { capped=true; continue; }
            for (Direction d : Direction.values()) {
                boolean dustSide=s.is(Blocks.REDSTONE_WIRE) && d.getAxis()!=Direction.Axis.Y;
                for(int rise=dustSide?-1:0;rise<=(dustSide?1:0);rise++) {
                    BlockPos q=p.relative(d).offset(0,rise,0);
                    if(q.getX() < -48 || q.getX()>47 || q.getZ() < -48 || q.getZ()>47 || q.getY()<16 || q.getY()>79)
                        continue;
                    BlockState target=level.getBlockState(q);
                    String role=role(level,p,s,d,q,target,rise);
                    if (role==null) continue;
                    if (!ids.containsKey(q)) {
                        if (queue.size()==limit) { capped=true; continue; }
                        ids.put(q,queue.size()); queue.add(q); depths.add(depths.get(i)+1);
                    }
                    edges.add(json("from",i,"to",ids.get(q),"role",role));
                }
            }
        }
        return json("tick",level.getGameTime(),"observed",nodes,"inferredEdges",edges,"limitReached",capped);
    }

    private static String role(ServerLevel l, BlockPos p, BlockState s, Direction d,
                               BlockPos q, BlockState t, int rise) {
        if (t.isAir()) return null;
        if (rise!=0) {
            if(!t.is(Blocks.REDSTONE_WIRE)) return null;
            RedstoneSide out=s.getValue(RedstoneWireBlock.PROPERTY_BY_DIRECTION.get(d));
            RedstoneSide back=t.getValue(RedstoneWireBlock.PROPERTY_BY_DIRECTION.get(d.getOpposite()));
            return (rise==1?out:back)==RedstoneSide.UP?"dustStep":null;
        }
        if (t.is(Blocks.OBSERVER)) {
            return t.getValue(BlockStateProperties.FACING)==d.getOpposite()?"observedFace":null;
        }
        if (s.hasAnalogOutputSignal() && t.is(Blocks.COMPARATOR)
                && t.getValue(BlockStateProperties.HORIZONTAL_FACING)==d.getOpposite()) return "analog";
        if (s.getBlock() instanceof DiodeBlock && s.getValue(BlockStateProperties.HORIZONTAL_FACING)!=d.getOpposite())
            return null;
        if (s.is(Blocks.OBSERVER) && s.getValue(BlockStateProperties.FACING)!=d.getOpposite()) return null;
        if (s.is(Blocks.REDSTONE_WIRE)) {
            if (d==Direction.UP) return null;
            if (d!=Direction.DOWN && !s.getValue(RedstoneWireBlock.PROPERTY_BY_DIRECTION.get(d)).isConnected()) return null;
        }
        if (!s.isSignalSource() && !(s.isRedstoneConductor(l,p) && l.getDirectSignalTo(p)>0)) return null;
        if (t.getBlock() instanceof DiodeBlock) {
            Direction facing=t.getValue(BlockStateProperties.HORIZONTAL_FACING);
            if (facing==d.getOpposite()) return "rearInput";
            if (d.getAxis()==Direction.Axis.Y || facing==d) return null;
            if (t.is(Blocks.COMPARATOR)) return "sideInput";
            return s.getBlock() instanceof DiodeBlock?"repeaterLock":null;
        }
        if(t.is(Blocks.REDSTONE_WIRE)) return "dust";
        if(t.is(Blocks.REDSTONE_TORCH) || t.is(Blocks.REDSTONE_WALL_TORCH)) return "possibleInversion";
        if(t.getBlock() instanceof PistonBaseBlock || t.is(Blocks.REDSTONE_LAMP) || t.is(Blocks.NOTE_BLOCK)
                || t.is(Blocks.DROPPER) || t.is(Blocks.DISPENSER) || t.is(Blocks.HOPPER)
                || t.hasProperty(BlockStateProperties.POWERED)) return "actuator";
        if(t.isRedstoneConductor(l,q) && s.getDirectSignal(l,p,d.getOpposite())>0) return "conducted";
        return null;
    }
}
