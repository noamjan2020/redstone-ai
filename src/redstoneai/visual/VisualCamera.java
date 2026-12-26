package redstoneai.visual;

import net.minecraft.client.Camera;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;
import redstoneai.Visuals;

/** Overrides only camera extraction, after vanilla interpolation and before frustum setup. */
@Mixin(Camera.class)
abstract class VisualCamera {
    @Shadow protected abstract void setRotation(float yaw, float pitch);
    @Shadow protected abstract void setPosition(double x, double y, double z);
    @Shadow private boolean detached;

    @Inject(method = "calculateFov", at = @At("HEAD"), cancellable = true)
    private void redstoneai$lens(float delta, CallbackInfoReturnable<Float> callback) {
        float fov = Visuals.cameraFov();
        if (fov > 0) callback.setReturnValue(fov);
    }

    @Inject(method = "alignWithEntity", at = @At("TAIL"))
    private void redstoneai$align(float delta, CallbackInfo callback) {
        var pose = Visuals.samplePose();
        if (pose != null) {
            setRotation(pose.yaw(), pose.pitch());
            setPosition(pose.x(), pose.y(), pose.z());
            // Keep the local player hidden, as in the normal first-person view.
            detached = !pose.hidePlayer();
        }
    }
}
