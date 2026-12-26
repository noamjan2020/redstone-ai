package redstoneai.mixin;

import net.minecraft.gametest.framework.GameTestServer;
import net.minecraft.server.Services;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/** Use the same offline services as Minecraft's own automated tests. */
@Mixin(GameTestServer.class)
public interface LocalServices {
    @Accessor("NO_SERVICES")
    static Services redstoneai$offline() { throw new AssertionError("Mixin transformation required"); }
}
