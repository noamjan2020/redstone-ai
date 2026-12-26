package redstoneai;

import net.fabricmc.loader.api.entrypoint.PreLaunchEntrypoint;

/** Select the windowless lab before the client loads its graphics system. */
public final class Boot implements PreLaunchEntrypoint {
    @Override public void onPreLaunch() {
        if (!Boolean.getBoolean("redstoneai.headless") || !Lab.permission("enabled")) return;
        try {
            Windowless.runLab();
        } catch (Throwable problem) {
            problem.printStackTrace();
            System.exit(1);
        }
        System.exit(0);
    }
}
