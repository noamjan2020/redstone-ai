package redstoneai.mixin;

import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.BlockEventData;
import net.minecraft.world.level.block.Block;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.*;
import redstoneai.Trace;

@Mixin(ServerLevel.class)
abstract class TraceServer {
    @Inject(method="tickBlock",at=@At("HEAD"))
    private void redstoneai$tick(BlockPos pos, Block block, CallbackInfo ci) {
        if(Trace.enabled()) Trace.event((ServerLevel)(Object)this,pos,"scheduled",block,null,0,0);
    }
    @Inject(method="blockEvent",at=@At("HEAD"))
    private void redstoneai$queue(BlockPos pos, Block block, int a, int b, CallbackInfo ci) {
        if(Trace.enabled()) Trace.event((ServerLevel)(Object)this,pos,"request",block,null,a,b);
    }
    @Inject(method="doBlockEvent",at=@At("RETURN"))
    private void redstoneai$event(BlockEventData event, CallbackInfoReturnable<Boolean> ci) {
        if(Trace.enabled()) Trace.event((ServerLevel)(Object)this,event.pos(),"result",event.block(),
            ci.getReturnValue(),event.paramA(),event.paramB());
    }
}

