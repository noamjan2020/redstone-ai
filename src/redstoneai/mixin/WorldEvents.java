package redstoneai.mixin;

import it.unimi.dsi.fastutil.objects.ObjectLinkedOpenHashSet;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.BlockEventData;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/** Read-only access to the vanilla ordered queue before the next event drain. */
@Mixin(ServerLevel.class)
public interface WorldEvents {
    @Accessor("blockEvents")
    ObjectLinkedOpenHashSet<BlockEventData> redstoneai$events();
}
