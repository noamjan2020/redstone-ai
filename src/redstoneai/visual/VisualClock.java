package redstoneai.visual;

import net.minecraft.client.ClientClockManager;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;
import redstoneai.Visuals;

/** A display override. The vanilla client keeps receiving clock packets throughout a preview. */
@Mixin(ClientClockManager.ClientClockInstance.class)
abstract class VisualClock {
    @Inject(method = "totalTicks", at = @At("HEAD"), cancellable = true)
    private void redstoneai$preview(CallbackInfoReturnable<Long> result) {
        long ticks = Visuals.previewTime();
        if (ticks >= 0) result.setReturnValue(ticks);
    }
}
