package redstoneai;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.network.chat.Component;

/** The board reads server snapshots only. Vanilla owns focus, keyboard input and narration. */
final class VisualDashboard extends Screen {
    private static final int INK = 0xff10151b, RAIL = 0xff263341, LINE = 0xff465767,
            FG = 0xffeaf2f8, DIM = 0xffa6bac8, OK = 0xff80e3ae, RED = 0xffff7373, AMBER = 0xffffd178;
    private int x, y, w, h;
    private Button pause, resume, undo, stop;
    private JsonObject status = new JsonObject();
    private String notice;
    private int noticeTicks;
    private boolean error;

    VisualDashboard() {
        super(Component.literal("Redstone AI"));
    }

    @Override public boolean isPauseScreen() { return false; }
    @Override public void extractBackground(GuiGraphicsExtractor g) {
        g.fill(0, 0, width, height, 0x8005090f);
    }
    @Override public boolean keyPressed(KeyEvent event) {
        if (Visuals.isToggle(event)) { onClose(); return true; }
        return super.keyPressed(event);
    }

    @Override protected void init() {
        w = Math.min(476, width - 12);
        h = Math.min(272, height - 12);
        x = (width - w) / 2;
        y = (height - h) / 2;
        int b = (w - 20 - 12 - 94) / 3;
        pause = button("Pause", "freeze", x + 10, b);
        resume = button("Resume", "resume", x + 14 + b, b);
        undo = button("Undo", "undo", x + 18 + 2*b, b);
        stop = button("Emergency stop", "stop", x + 22 + 3*b, w - 32 - 3*b);
        refresh();
    }

    private Button button(String text, String action, int left, int size) {
        return addRenderableWidget(new Button(left, y + h - 30, size, 20, Component.literal(text),
                ignored -> control(action), supplier -> supplier.get()) {
            @Override protected void extractContents(GuiGraphicsExtractor g) {
                int bx = getX(), by = getY(), end = bx + getWidth();
                boolean danger = action.equals("stop");
                int base = !active ? RAIL : danger ? 0xffaa303b : 0xff354556;
                boolean focus = active && isHighlighted();
                g.fill(bx, by, end, by + 20, focus ? FG : 0xff05080d);
                g.fill(bx + 1, by + 1, end - 1, by + 19, base);
                if (active) g.fill(bx + 1, by + 1, end - 1, by + 2, danger ? RED : 0xff718595);
                g.centeredText(font, text, bx + getWidth() / 2, by + 6, active ? FG : DIM);
            }
        });
    }

    private void control(String action) {
        Lab.submit(action, new JsonObject(), "local").whenCompleteAsync((result, failure) -> {
            noticeTicks = 60;
            error = failure != null;
            notice = error ? failure.getMessage() : switch (action) {
                case "freeze" -> "Simulation paused";
                case "resume" -> "Simulation resumed";
                case "undo" -> "Change undone";
                default -> "Emergency stop applied";
            };
            if (notice == null) notice = "Control unavailable";
        }, minecraft);
    }

    private String field(String key, String fallback) {
        var value = status.get(key);
        if (value == null || value.isJsonNull()) return fallback;
        String text = value.isJsonPrimitive() ? value.getAsString() : value.toString();
        return text.isBlank() ? fallback : text;
    }
    private boolean flag(String key) { return "true".equals(field(key, "false")); }
    private JsonArray list(String key) {
        JsonElement v = status.get(key);
        return v != null && v.isJsonArray() ? v.getAsJsonArray() : new JsonArray();
    }
    private void refresh() {
        status = Lab.status();
        boolean active = flag("active") && !flag("stopped"), locked = flag("testing");
        pause.active = active && !flag("frozen") && !locked;
        resume.active = active && flag("frozen") && !locked;
        undo.active = active && !locked && (!status.has("canUndo") || flag("canUndo"));
        stop.active = active;
    }

    @Override public void tick() {
        super.tick();
        if (!Lab.active()) { onClose(); return; }
        if (noticeTicks > 0) noticeTicks--;
        refresh();
    }

    private void label(GuiGraphicsExtractor g, String value, int dx, int dy, int max, int color) {
        value = value.replaceAll("[\\p{Cntrl}§]", " ");
        String visible = value;
        if (font.width(value) > max) {
            visible = font.plainSubstrByWidth(value, Math.max(0, max - font.width("..."))) + "...";
            if (g.mouseX() >= x + dx && g.mouseX() < x + dx + max &&
                    g.mouseY() >= y + dy && g.mouseY() < y + dy + 10) {
                g.setTooltipForNextFrame(font, Component.literal(value), g.mouseX(), g.mouseY());
            }
        }
        g.text(font, visible, x + dx, y + dy, color, false);
    }

    @Override public void extractRenderState(GuiGraphicsExtractor g) {
        int end = x + w;
        g.fill(x - 2, y - 2, end + 2, y + h + 2, 0xff05080d);
        g.fill(x - 1, y - 1, end + 1, y + h + 1, LINE);
        g.fill(x, y, end, y + h, INK);
        g.fill(x, y, end, y + 24, RAIL);
        g.fill(x, y, x + 4, y + 24, RED);
        label(g, "Redstone AI", 12, 8, 76, FG);
        boolean connected = flag("connected");
        label(g, connected ? "MCP connected" : "MCP offline", w - 134, 8, 86, connected ? OK : AMBER);
        label(g, "Esc", w - 28, 8, 24, DIM);
        label(g, "Objective", 10, 34, 72, DIM);
        label(g, field("objective", "Waiting for an objective"), 86, 34, w - 96, FG);
        boolean stopped = flag("stopped");
        label(g, stopped ? "Stop latched" : noticeTicks > 0 ? notice : field("operation", "Idle"),
                10, 50, w - 200, stopped || (noticeTicks > 0 && error) ? RED : AMBER);
        label(g, "Attempt " + field("attempt", "0"), w - 186, 50, 62, FG);
        label(g, field("passed", "0") + " passed", w - 116, 50, 52, OK);
        label(g, field("failed", "0") + " failed", w - 58, 50, 50, RED);
        int progress = status.has("progress") && status.get("progress").isJsonPrimitive() &&
                status.get("progress").getAsJsonPrimitive().isNumber()
                ? (int) Math.clamp(status.get("progress").getAsDouble() * (w - 20), 0, w - 20) : 0;
        g.fill(x + 10, y + 64, end - 10, y + 68, RAIL);
        if (progress > 0) g.fill(x + 10, y + 64, x + 10 + progress, y + 68, AMBER);
        label(g, "Region", 10, 76, 72, DIM);
        label(g, field("region", "No selection"), 86, 76, w - 96, FG);
        JsonArray checkpoints = list("checkpoints");
        StringBuilder names = new StringBuilder();
        for (var entry : checkpoints) {
            if (!names.isEmpty()) names.append("  /  ");
            names.append(entry.isJsonPrimitive() ? entry.getAsString() : entry);
        }
        label(g, "Checkpoints", 10, 92, 72, DIM);
        label(g, names.isEmpty() ? "None saved" : names.toString(), 86, 92, w - 96, FG);

        int bottom = y + h - 40;
        g.fill(x + 10, y + 108, end - 10, bottom, 0xff090e14);
        label(g, "Live events", 18, 116, 72, FG);
        label(g, stopped ? "Stopped" : flag("testing") ? "Testing" : flag("frozen") ? "Frozen" : "Running",
                104, 116, 54, stopped ? RED : flag("frozen") ? AMBER : OK);
        label(g, "Tick " + field("tick", "-"), w - 108, 116, 92, DIM);
        g.fill(x + 18, y + 130, end - 18, y + 131, RAIL);
        JsonArray events = list("timeline");
        int rows = Math.max(1, (bottom - y - 138) / 12);
        if (stopped) label(g, "Review the lab, then run python configure.py reset-stop", 18, 138, w - 36, RED);
        else if (events.isEmpty()) label(g, "No events recorded", 18, 138, w - 36, DIM);
        if (stopped) rows--;
        for (int i = Math.max(0, events.size() - rows), row = stopped ? 1 : 0; i < events.size(); i++, row++) {
            var event = events.get(i);
            label(g, event.isJsonPrimitive() ? event.getAsString() : event.toString(),
                    18, 138 + row * 12, w - 36, i == events.size() - 1 ? FG : DIM);
        }
        super.extractRenderState(g);
        Visuals.dashboardFrame(this);
    }
}
