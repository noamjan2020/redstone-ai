package redstoneai;

import java.net.Proxy;
import java.nio.file.*;
import java.util.*;
import com.mojang.authlib.GameProfile;
import net.minecraft.SharedConstants;
import net.minecraft.SystemReport;
import net.minecraft.commands.Commands;
import net.minecraft.core.registries.Registries;
import net.minecraft.nbt.NbtUtils;
import net.minecraft.server.*;
import net.minecraft.server.level.TicketType;
import net.minecraft.server.level.progress.LoggingLevelLoadListener;
import net.minecraft.server.notifications.*;
import net.minecraft.server.packs.repository.*;
import net.minecraft.server.permissions.*;
import net.minecraft.server.players.*;
import net.minecraft.util.Util;
import net.minecraft.util.datafix.DataFixers;
import net.minecraft.util.debugchart.*;
import net.minecraft.world.Difficulty;
import net.minecraft.world.level.*;
import net.minecraft.world.level.levelgen.*;
import net.minecraft.world.level.levelgen.presets.WorldPresets;
import net.minecraft.world.level.storage.*;
import redstoneai.mixin.LocalServices;

/** Local, unadvertised MinecraftServer with no render thread, socket for players or game bots. */
final class Windowless extends MinecraftServer {
    private final LocalSampleLogger logger = new LocalSampleLogger(4);
    private static final UUID OWNER=UUID.randomUUID();
    private static volatile Windowless running;
    private boolean restart;
    private boolean initialized;

    private Windowless(Thread thread, LevelStorageSource.LevelStorageAccess save, PackRepository packs, WorldStem stem) {
        super(thread, save, packs, stem, Optional.empty(), Proxy.NO_PROXY, DataFixers.getDataFixer(),
            LocalServices.redstoneai$offline(), LoggingLevelLoadListener.forSingleplayer(), false,
            new NotificationManager(), DEFAULT_MIN_REKEY_TIME_MS);
        setSingleplayerProfile(new GameProfile(OWNER,"RedstoneLab"));
    }

    static void runLab() throws Exception {
        if(!Path.of("").toRealPath().equals(Lab.ROOT.toRealPath().resolve("lab")))
            throw new IllegalStateException("Run only from the lab directory");
        SharedConstants.tryDetectVersion();
        Bootstrap.bootStrap();
        Bootstrap.validate();
        net.fabricmc.loader.api.FabricLoader.getInstance().invokeEntrypoints("main",
            net.fabricmc.api.ModInitializer.class,net.fabricmc.api.ModInitializer::onInitialize);
        Lab.installServerHooks();
        Runtime.getRuntime().addShutdownHook(new Thread(() -> {
            var server=running;
            if(server!=null && server.isRunning()) server.halt(true);
        },"Save Redstone AI"));
        do {
            boolean fresh=Lab.validateSave();
            var storage=LevelStorageSource.createDefault(Lab.SAVE.getParent());
            var access=storage.validateAndCreateAccess(Lab.WORLD);
            var packs=ServerPacksSource.createPackRepository(access);
            var data=fresh?null:access.getUnfixedDataTag(false);
            if(data!=null && NbtUtils.getDataVersion(data)!=SharedConstants.getCurrentVersion().dataVersion().version())
                throw new IllegalStateException("Lab version changed");
            var config=fresh?new WorldLoader.PackConfig(packs,WorldDataConfiguration.DEFAULT,false,true)
                            :LevelStorageSource.getPackConfig(data,packs,false);
            var init=new WorldLoader.InitConfig(config,Commands.CommandSelection.INTEGRATED, LevelBasedPermissionSet.OWNER);
            WorldStem stem=Util.blockUntilDone(exec -> WorldLoader.load(init, ctx -> {
                var dims=ctx.datapackDimensions().lookupOrThrow(Registries.LEVEL_STEM);
                if (fresh) {
                    var settings = new LevelSettings(Lab.WORLD,GameType.CREATIVE,
                        new LevelSettings.DifficultySettings(Difficulty.PEACEFUL,false,false),true,ctx.dataConfiguration());
                    var preset=ctx.datapackWorldRegistries().getOrThrow(WorldPresets.FLAT).value().createWorldDimensions();
                    var complete=preset.bake(dims);
                    var world=new PrimaryLevelData(settings,complete.specialWorldProperty(),complete.lifecycle());
                    var generation=new WorldGenSettings(new WorldOptions(527039L,false,false),preset);
                    return new WorldLoader.DataLoadOutput<>(new LevelDataAndDimensions.WorldDataAndGenSettings(world,generation),
                            complete.dimensionsRegistryAccess());
                }
                var saved=LevelStorageSource.getLevelDataAndDimensions(access,data,ctx.dataConfiguration(),dims,
                        ctx.datapackWorldRegistries());
                return new WorldLoader.DataLoadOutput<>(saved.worldDataAndGenSettings(),saved.dimensions().dimensionsRegistryAccess());
            }, WorldStem::new, Util.backgroundExecutor(),exec)).get();
            if(stem.worldDataAndGenSettings().data().getGameType()!=GameType.CREATIVE)
                throw new IllegalStateException("Lab must be Creative");
            var server=MinecraftServer.spin(t -> new Windowless(t,access,packs,stem));
            running=server;
            server.getRunningThread().join();
            running=null;
            if (!server.initialized) throw new IllegalStateException("Lab did not start");
            if (!server.restart) break;
        } while(true);
    }

    void finish(boolean restart) {
        this.restart=restart;
        halt(false);
    }
    @Override protected boolean initServer() {
        setPlayerList(new PlayerList(this,registries(),playerDataStorage,new EmptyNotificationService()) {});
        loadLevel();
        // Transient tickets keep the 6x6 work area ticking. No permanent /forceload flags.
        var cache=overworld().getChunkSource();
        var origin=new ChunkPos(0,0);
        cache.addTicketWithRadius(TicketType.PLAYER_LOADING,origin,5);
        cache.addTicketWithRadius(TicketType.PLAYER_SIMULATION,origin,5);
        for(int x=-3;x<=2;x++) for(int z=-3;z<=2;z++) overworld().getChunk(x,z);
        initialized=true;
        return true;
    }

    @Override public int getMaxPlayers(){return 0;}
    @Override public boolean isDedicatedServer(){return false;}
    @Override public boolean isPublished(){return false;}
    @Override public boolean isSingleplayerOwner(NameAndId user){return OWNER.equals(user.id());}
    @Override public LevelBasedPermissionSet operatorUserPermissions(){return LevelBasedPermissionSet.OWNER;}
    @Override public PermissionSet getFunctionCompilationPermissions(){return LevelBasedPermissionSet.OWNER;}
    @Override public boolean shouldRconBroadcast(){return false;}
    @Override public boolean shouldInformAdmins(){return false;}
    @Override public boolean useNativeTransport(){return false;}
    @Override public int getRateLimitPacketsPerSecond(){return 0;}
    @Override public int getCommandSpamThresholdSeconds(){return 0;}
    @Override public int getChatSpamThresholdSeconds(){return 0;}
    @Override public boolean isTickTimeLoggingEnabled(){return false;}
    @Override protected SampleLogger getTickTimeLogger(){return logger;}
    @Override public SystemReport fillServerSystemReport(SystemReport report){
        report.setDetail("Mode","Redstone AI windowless lab");
        return report;
    }
}

