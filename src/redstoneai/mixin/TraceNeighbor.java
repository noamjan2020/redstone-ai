package redstoneai.mixin;

import net.minecraft.core.BlockPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.redstone.*;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import redstoneai.Trace;

@Mixin(NeighborUpdater.class)
interface TraceNeighbor {
    @Inject(method="executeUpdate",at=@At("HEAD"))
    private static void redstoneai$notify(Level level, BlockState state, BlockPos pos, Block source,
                                          Orientation orientation, boolean piston, CallbackInfo ci) {
        if(Trace.enabled()) Trace.event(level,pos,"neighbor",source,null,piston?1:0,0);
    }
}

