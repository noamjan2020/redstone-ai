package redstoneai;

import com.google.gson.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.*;
import java.util.Base64;
import java.util.concurrent.*;

/** One bounded, authenticated request per connection. File lives only in this Windows profile. */
final class LocalLink implements AutoCloseable {
    private final ServerSocket socket;
    private final Path discovery;
    private final String key;
    private final ExecutorService workers = new ThreadPoolExecutor(1, 4, 15, TimeUnit.SECONDS,
        new SynchronousQueue<>(), Thread.ofPlatform().daemon().factory());
    static final Gson GSON = new GsonBuilder().disableHtmlEscaping().create();

    LocalLink(Path data) throws IOException {
        Files.createDirectories(data);
        discovery = data.resolve("endpoint.json");
        byte[] random = new byte[32];
        new SecureRandom().nextBytes(random);
        key = Base64.getUrlEncoder().encodeToString(random);
        socket = new ServerSocket(0, 8, InetAddress.getByName("127.0.0.1"));
        JsonObject details = new JsonObject();
        details.addProperty("port", socket.getLocalPort());
        details.addProperty("key", key);
        details.addProperty("pid", ProcessHandle.current().pid());
        Path tmp = Files.createTempFile(data,"discovery",".tmp");
        // Restrict the handoff to the account running this instance before writing the key.
        var acl=Files.getFileAttributeView(tmp,java.nio.file.attribute.AclFileAttributeView.class);
        if(acl!=null) {
            var entry=java.nio.file.attribute.AclEntry.newBuilder()
                .setType(java.nio.file.attribute.AclEntryType.ALLOW)
                .setPrincipal(acl.getOwner())
                .setPermissions(java.util.EnumSet.allOf(java.nio.file.attribute.AclEntryPermission.class)).build();
            acl.setAcl(java.util.List.of(entry));
        }
        Files.writeString(tmp,GSON.toJson(details));
        Files.move(tmp, discovery, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        Thread.ofPlatform().daemon().name("Redstone AI local listener").start(() -> {
            while (!socket.isClosed()) {
                try {
                    Socket conn = socket.accept();
                    try { workers.execute(() -> serve(conn)); }
                    catch (RejectedExecutionException busy) { conn.close(); }
                } catch (IOException e) { if (!socket.isClosed()) close(); }
            }
        });
    }

    private void serve(Socket conn) {
        try (conn) {
            conn.setSoTimeout(4000);
            DataInputStream in = new DataInputStream(new BufferedInputStream(conn.getInputStream()));
            var keyBytes = key.getBytes(StandardCharsets.US_ASCII);
            if (!MessageDigest.isEqual(in.readNBytes(keyBytes.length),keyBytes)) return;
            int size = in.readInt();
            if (size < 2 || size > 2_097_152) return;
            byte[] raw = in.readNBytes(size);
            if (raw.length != size) return;
            JsonObject response = new JsonObject();
            try {
                JsonObject request = JsonParser.parseString(new String(raw,StandardCharsets.UTF_8)).getAsJsonObject();
                String session = request.get("session").getAsString();
                if (!session.matches("[a-f0-9]{32}")) return;
                JsonObject result = Lab.submit(request.get("name").getAsString(),request.getAsJsonObject("args"),session)
                    .get(80,TimeUnit.SECONDS);
                response.add("result",result);
            } catch (Exception error) {
                Throwable e = error instanceof ExecutionException ? error.getCause() : error;
                response.addProperty("error",e.getClass().getSimpleName()+" "+String.valueOf(e.getMessage()));
            }
            byte[] bytes = GSON.toJson(response).getBytes(StandardCharsets.UTF_8);
            if (bytes.length>8_388_608) bytes = "{\"error\":\"Response too large. Reduce region.\"}".getBytes(StandardCharsets.UTF_8);
            var out = new DataOutputStream(conn.getOutputStream());
            out.writeInt(bytes.length);
            out.write(bytes);
            out.flush();
        } catch (IOException ignored) { /* socket was closed or client disconnected */ }
    }
    public void close() {
        try { socket.close(); } catch (IOException ignored) {}
        workers.shutdownNow();
        try {
            if (Files.exists(discovery) && Files.readString(discovery).contains(key)) Files.deleteIfExists(discovery);
        } catch (IOException ignored) {}
    }
}

