package redstoneai.mixin;

import net.minecraft.core.BlockPos;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.block.state.BlockState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;
import redstoneai.Trace;

@Mixin(LevelChunk.class)
abstract class TraceChunk {
    // Capture the displaced state immediately after the palette write, before nested neighbor reactions.
    @Inject(method="setBlockState", at=@At(value="INVOKE_ASSIGN",
        target="Lnet/minecraft/world/level/chunk/LevelChunkSection;setBlockState(IIILnet/minecraft/world/level/block/state/BlockState;)Lnet/minecraft/world/level/block/state/BlockState;"),
        locals=org.spongepowered.asm.mixin.injection.callback.LocalCapture.CAPTURE_FAILHARD)
    private void redstoneai$changed(BlockPos pos, BlockState state, int flags, CallbackInfoReturnable<BlockState> ci,
        int y, net.minecraft.world.level.chunk.LevelChunkSection section, boolean wasAir, int x1, int y1, int z1, BlockState old) {
        if(old!=state) redstoneai.Lab.invalidate(((LevelChunk)(Object)this).getLevel());
        if (old!=state && Trace.enabled())
            Trace.change(((LevelChunk)(Object)this).getLevel(),pos,old,state,flags);
    }
}

