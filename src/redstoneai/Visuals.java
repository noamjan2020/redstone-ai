package redstoneai;

import com.google.gson.JsonObject;
import com.mojang.blaze3d.platform.NativeImage;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;
import net.fabricmc.fabric.api.client.keymapping.v1.KeyMappingHelper;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Screenshot;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.gui.screens.Screen;
import com.mojang.blaze3d.platform.InputConstants;

import java.nio.file.Files;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

/** One render request at a time. Does not spawn an entity or reposition the player. */
public final class Visuals {
    public record Pose(double x, double y, double z, float yaw, float pitch, float fov,
                       long clock, boolean hidePlayer) {}
    private static final AtomicBoolean busy = new AtomicBoolean();
    private static KeyMapping toggle;
    private static volatile Shot current;
    private static volatile Live live;

    private record Live(ClientLevel world, Pose pose, long start, double speed, double cx, double cz,
                        boolean restoreHud) {
        Pose now() {
            if (speed == 0) return pose;
            double degrees = (System.nanoTime()-start) * 1e-9 * speed;
            double a = Math.toRadians(degrees);
            double dx = pose.x-cx, dz = pose.z-cz;
            return new Pose(cx+dx*Math.cos(a)+dz*Math.sin(a), pose.y, cz+dz*Math.cos(a)-dx*Math.sin(a),
                    (float)Math.IEEEremainder(pose.yaw-degrees, 360), pose.pitch, pose.fov, pose.clock, pose.hidePlayer);
        }
    }

    private static final class Shot {
        final long start = System.nanoTime();
        final ClientLevel world;
        final Screen screen;
        final boolean closeScreen;
        final boolean restoreHud;
        final Pose pose;
        final CompletableFuture<JsonObject> reply;
        final int minX, minZ, maxX, maxZ;
        final int settleMs;
        int stable, elapsed;
        long tick;
        int frames;

        Shot(Minecraft mc, Screen screen, Pose pose, CompletableFuture<JsonObject> reply, JsonObject args) {
            this.world = mc.level;
            this.screen = screen;
            this.pose = pose;
            this.reply = reply;
            this.closeScreen = mc.gui.screen() != screen;
            this.restoreHud = !mc.gui.hud.isHidden();
            this.settleMs = args.has("settleMs") ? (int)number(args,"settleMs",350,4000) : 700;
            int x = pose == null ? 0 : (int)Math.floor(pose.x);
            int z = pose == null ? 0 : (int)Math.floor(pose.z);
            minX = (args.has("minX") ? (int)number(args,"minX",-80,80) : x) >> 4;
            minZ = (args.has("minZ") ? (int)number(args,"minZ",-80,80) : z) >> 4;
            maxX = (args.has("maxX") ? (int)number(args,"maxX",-80,80) : x) >> 4;
            maxZ = (args.has("maxZ") ? (int)number(args,"maxZ",-80,80) : z) >> 4;
            if (minX > maxX || minZ > maxZ) throw new IllegalArgumentException("Invalid focus area");
        }

        boolean settled(Minecraft mc) {
            elapsed = (int)((System.nanoTime()-start)/1_000_000);
            var source = world.getChunkSource();
            String waiting = null;
            if (pose != null) {
                for (int x=minX; x<=maxX; x++) {
                    for (int z=minZ; z<=maxZ; z++) {
                        if (!source.hasChunk(x,z)) waiting = "unloaded focus chunk " + x + "," + z;
                    }
                }
                if (waiting == null && !mc.levelRenderer.hasRenderedAllSections()) waiting = "pending mesh queue";
                if (waiting == null && source.getLightEngine().hasLightWork()) waiting = "pending lighting";
            }
            if (frames < 8) waiting = "not enough rendered frames";
            if (waiting != null && elapsed > 10500)
                throw new IllegalStateException("Camera waiting for " + waiting + ". Check view distance and window visibility.");
            stable = waiting == null ? stable+1 : 0;
            return stable >= 3 && elapsed >= settleMs;
        }

        boolean ready(Minecraft mc) {
            return mc.level == world && mc.player != null && mc.gui.screen() == screen &&
                    mc.gui.overlay() == null && Lab.active() && mc.hasSingleplayerServer();
        }
    }

    public static void install() {
        toggle = KeyMappingHelper.registerKeyMapping(
                new KeyMapping("Redstone AI dashboard", InputConstants.KEY_K, KeyMapping.Category.MISC));
        ClientTickEvents.END_CLIENT_TICK.register(mc -> {
            while (toggle.consumeClick()) {
                if (Lab.active() && mc.player != null && mc.gui.screen() == null &&
                        mc.gui.overlay() == null && current == null) {
                    release(mc);
                    mc.gui.setScreen(new VisualDashboard());
                }
            }
            Shot shot = current;
            if (shot != null || live != null) {
                var status = Lab.status();
                if (status.has("stopped") && status.get("stopped").getAsBoolean()) {
                    if (shot != null) {
                        restore(mc,shot);
                        shot.reply.completeExceptionally(new IllegalStateException("Emergency stop"));
                    }
                    release(mc);
                    return;
                }
            }
            if (live != null && shot == null && (!Lab.active() || mc.level != live.world || mc.player == null ||
                    mc.gui.screen() != null || mc.gui.overlay() != null || !mc.gui.hud.isHidden() ||
                    System.nanoTime()-live.start > 600_000_000_000L)) release(mc);
            if (shot == null) return;
            try {
                if (!shot.ready(mc)) throw new IllegalStateException("Lab view changed during capture");
                if (!shot.settled(mc)) return;
                // Read the last fully rendered frame, before releasing the camera override.
                if (!mc.gui.hud.isHidden()) throw new IllegalStateException("HUD changed during capture");
                shot.tick = mc.level.getGameTime();
                Screenshot.takeScreenshot(mc.gameRenderer.mainRenderTarget(),
                        image -> Thread.startVirtualThread(() -> save(shot, image)));
                restore(mc, shot);
            } catch (Exception error) {
                restore(mc, shot);
                shot.reply.completeExceptionally(error);
            }
        });
    }

    static boolean isToggle(net.minecraft.client.input.KeyEvent event) {
        return toggle.matches(event);
    }

    /** Called only while vanilla extracts a camera, before it sets up the view frustum. */
    public static Pose samplePose() {
        Shot shot = current;
        if (shot == null) {
            var view = live;
            return view != null && Lab.active() && Minecraft.getInstance().level == view.world ? view.now() : null;
        }
        if (shot.pose == null || !shot.ready(Minecraft.getInstance())) return null;
        shot.frames++;
        return shot.pose;
    }

    private static Pose displayPose() {
        Shot shot = current;
        Live view = live;
        if (shot == null && view == null) return null;
        var level = Minecraft.getInstance().level;
        if (!Lab.active() || level == null) return null;
        if (shot != null) return shot.world == level ? shot.pose : null;
        return view.world == level ? view.pose : null;
    }

    public static float cameraFov() {
        var pose = displayPose();
        return pose == null ? -1 : pose.fov;
    }

    public static long previewTime() {
        var pose = displayPose();
        return pose == null ? -1 : pose.clock;
    }

    private static void invalidateLighting(Minecraft mc) {
        if (mc.level == null) return;
        mc.level.environmentAttributes().invalidateTickCache();
        var camera = mc.gameRenderer.mainCamera();
        camera.attributeProbe().reset();
        camera.attributeProbe().tick(mc.level,camera.position());
    }

    private static void release(Minecraft mc) {
        Live view = live;
        if (view == null) return;
        live = null;
        if (view.restoreHud && mc.gui.hud.isHidden()) mc.gui.hud.toggle();
        if (view.pose.clock >= 0) invalidateLighting(mc);
    }

    private static JsonObject cameraState(Minecraft mc) {
        var camera = mc.gameRenderer.mainCamera();
        var eye = camera.position();
        var pose = live != null ? live.now() : new Pose(eye.x,eye.y,eye.z,camera.yRot(), camera.xRot(),
                camera.getFov(),-1,true);
        var state = new JsonObject();
        state.addProperty("x",pose.x);
        state.addProperty("y",pose.y);
        state.addProperty("z",pose.z);
        state.addProperty("yaw",pose.yaw);
        state.addProperty("pitch",pose.pitch);
        state.addProperty("fov",pose.fov);
        state.addProperty("time",pose.clock < 0 ? "world" : pose.clock == 6000 ? "day" : pose.clock == 12500 ? "sunset" : "night");
        state.addProperty("hide_player",pose.hidePlayer);
        state.addProperty("active",live != null);
        state.addProperty("speed",live == null ? 0 : live.speed);
        state.addProperty("width",mc.getWindow().getWidth());
        state.addProperty("height",mc.getWindow().getHeight());
        return state;
    }

    private static Pose parsePose(JsonObject args) {
        long clock = switch (args.has("time") ? args.get("time").getAsString() : "world") {
            case "world" -> -1;
            case "day" -> 6000;
            case "sunset" -> 12500;
            case "night" -> 18000;
            default -> throw new IllegalArgumentException("Unknown lighting preset");
        };
        return new Pose(number(args,"x",-80,80),number(args,"y",-5,135),number(args,"z",-80,80),
                (float)number(args,"yaw",-360,360),(float)number(args,"pitch",-90,90),
                args.has("fov") ? (float)number(args,"fov",20,110) : 70f,clock,
                !args.has("hide_player") || args.get("hide_player").getAsBoolean());
    }

    static void dashboardFrame(Screen screen) {
        Shot shot = current;
        if (shot != null && shot.screen == screen) shot.frames++;
    }

    private static double number(JsonObject args, String key, double min, double max) {
        if (!args.has(key) || !args.get(key).isJsonPrimitive() || !args.get(key).getAsJsonPrimitive().isNumber())
            throw new IllegalArgumentException("Missing numeric " + key);
        double value = args.get(key).getAsDouble();
        if (!Double.isFinite(value) || value < min || value > max)
            throw new IllegalArgumentException(key + " outside " + min + ".." + max);
        return value;
    }

    public static CompletableFuture<JsonObject> capture(JsonObject args) {
        if (!busy.compareAndSet(false, true))
            return CompletableFuture.failedFuture(new IllegalStateException("Another capture is in progress"));
        var reply = new CompletableFuture<JsonObject>();
        Minecraft mc = Minecraft.getInstance();
        var released = reply.orTimeout(12, TimeUnit.SECONDS).whenCompleteAsync((v, e) -> {
            try {
                if (current != null && current.reply == reply) restore(mc, current);
            } finally {
                busy.set(false);
            }
        }, mc);
        mc.execute(() -> {
            if (reply.isDone()) return;
            try {
                if (!Lab.active() || mc.level == null || mc.player == null || !mc.hasSingleplayerServer())
                    throw new IllegalStateException("Open the active lab first");
                String action = args.has("action") ? args.get("action").getAsString() : "capture";
                if (action.equals("state") || action.equals("release")) {
                    if (action.equals("release")) release(mc);
                    reply.complete(cameraState(mc));
                    return;
                }
                boolean dashboard = args.has("dashboard") && args.get("dashboard").getAsBoolean();
                Screen screen = mc.gui.screen();
                if (mc.gui.overlay() != null || (screen != null && !(dashboard && screen instanceof VisualDashboard)))
                    throw new IllegalStateException("Close all menus before taking a lab screenshot");
                if (dashboard && screen == null) screen = new VisualDashboard();
                Pose pose = dashboard ? null : parsePose(args);
                if (action.equals("live") && !dashboard) {
                    double speed = args.has("speed") ? number(args,"speed",-45,45) : 0;
                    double cx = speed == 0 ? 0 : number(args,"cx",-48,48);
                    double cz = speed == 0 ? 0 : number(args,"cz",-48,48);
                    if (speed != 0 && Math.hypot(pose.x-cx,pose.z-cz) + Math.max(Math.abs(cx),Math.abs(cz)) > 80.0001)
                        throw new IllegalArgumentException("Orbit exceeds camera range");
                    boolean showHud = live == null ? !mc.gui.hud.isHidden() : live.restoreHud;
                    live = new Live(mc.level,pose,System.nanoTime(),speed,cx,cz,showHud);
                    if (!mc.gui.hud.isHidden()) mc.gui.hud.toggle();
                    invalidateLighting(mc);
                    reply.complete(cameraState(mc));
                    return;
                }
                if (!action.equals("capture")) throw new IllegalArgumentException("Unknown camera action");
                Shot shot = new Shot(mc, screen, pose, reply, args);
                current = shot;
                if (shot.restoreHud) mc.gui.hud.toggle();
                if (shot.closeScreen) mc.gui.setScreen(screen);
                if (pose != null && (pose.clock >= 0 || live != null)) invalidateLighting(mc);
            } catch (Exception error) {
                reply.completeExceptionally(error);
            }
        });
        return released;
    }

    private static void restore(Minecraft mc, Shot shot) {
        if (current != shot) return;
        current = null;
        if (shot.restoreHud && mc.gui.hud.isHidden()) mc.gui.hud.toggle();
        if (shot.closeScreen && mc.gui.screen() == shot.screen) mc.gui.setScreen(null);
        if (shot.pose != null && (shot.pose.clock >= 0 || live != null)) invalidateLighting(mc);
    }

    private static void save(Shot shot, NativeImage image) {
        try (image) {
            if (shot.reply.isDone()) return;
            if (!Lab.permission("enabled") || !Lab.permission("images")) throw new IllegalStateException("Image permission revoked");
            var directory = Files.createDirectories(Lab.DATA.resolve("images")).toRealPath();
            if (!directory.equals(Lab.DATA.toRealPath().resolve("images"))) {
                throw new IllegalStateException("Unsafe image directory");
            }
            var path = directory.resolve("camera-" + UUID.randomUUID() + ".png");
            image.writeToFile(path);
            var result = new JsonObject();
            result.addProperty("image", path.toAbsolutePath().toString());
            result.addProperty("width", image.getWidth());
            result.addProperty("height", image.getHeight());
            result.addProperty("source", shot.pose == null ? "dashboard" : "Minecraft framebuffer");
            result.addProperty("cameraFrames", shot.frames);
            result.addProperty("settledMs", shot.elapsed);
            result.addProperty("clientTick", shot.tick);
            if (shot.pose != null) {
                result.addProperty("focusChunks", (shot.maxX-shot.minX+1)*(shot.maxZ-shot.minZ+1));
                result.addProperty("previewTicks", shot.pose.clock);
                result.addProperty("verticalFov", shot.pose.fov);
            }
            shot.reply.complete(result);
        } catch (Exception error) {
            shot.reply.completeExceptionally(error);
        }
    }
}

