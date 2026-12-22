import android.content.Context;
import android.content.pm.PackageManager;
import android.os.SystemClock;
import android.util.AtomicFile;
import android.util.Log;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.ArrayDeque;
import java.util.Comparator;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.Executor;
import java.util.concurrent.Executors;
import org.json.JSONException;
import org.json.JSONArray;
import org.json.JSONObject;
import org.json.JSONStringer;

/** Keeps complete minimap frames together, independently of the Logcat buffer. */
final class Moto2RenderLog {
    private static final String TAG = "Moto2Render";
    private static final String HEX = "0123456789abcdef";
    private static final int LIMIT = 50;
    private static final int CAPTURE_LIMIT = 20;
    private static final Executor WRITER = Executors.newSingleThreadExecutor();
    // Only accessed by WRITER, in the same order as frame and button events.
    private static final ArrayDeque<String> recentFrames = new ArrayDeque<>(CAPTURE_LIMIT);

    private Moto2RenderLog() {}

    static void startNavigation() {
        WRITER.execute(recentFrames::clear);
    }

    static void capture(Context context, String triggerHex, Runnable onSaved) {
        Context app = context.getApplicationContext();
        long timestampMillis = System.currentTimeMillis();
        long elapsedMillis = SystemClock.elapsedRealtime();
        WRITER.execute(() -> {
            try {
                JSONArray frames = new JSONArray();
                for (String frame : recentFrames) {
                    frames.put(new JSONObject(frame));
                }
                JSONObject capture = new JSONObject()
                        .put("schemaVersion", 1)
                        .put("timestampMillis", timestampMillis)
                        .put("elapsedRealtimeMillis", elapsedMillis)
                        .put("triggerRxHex", triggerHex)
                        .put("appVersionName", app.getPackageManager()
                                .getPackageInfo(app.getPackageName(), 0).versionName)
                        .put("frameCount", frames.length())
                        .put("frames", frames);
                File file = new File(directory(app, "moto2-debug"),
                        timestampMillis + "-" + UUID.randomUUID() + ".json");
                write(file, capture.toString());
                Log.i(TAG, "Saved " + frames.length() + " minimap frames to " + file.getName());
                onSaved.run();
            } catch (IOException | JSONException | PackageManager.NameNotFoundException
                    | RuntimeException error) {
                Log.w(TAG, "Could not save minimap capture", error);
            }
        });
    }

    static void record(Context context, long elapsedMillis, int[] route, Moto2Route.Markers markers,
            double latitude, double longitude, float bearing, boolean moving,
            android.location.Location gpsFix, boolean estimatingPosition,
            List<Moto2Route.Camera> cameras, Moto2Route.Camera alert, int routeDistanceRemaining,
            List<int[]> branches, List<Moto2Route.RouteReport> reports, List<byte[]> packets) {
        Context app = context.getApplicationContext();
        long timestampMillis = System.currentTimeMillis();
        // Route data and packets are built before publication and only read afterwards.
        WRITER.execute(() -> {
            try {
                JSONStringer json = new JSONStringer();
                json.object().key("timestampMillis").value(timestampMillis)
                        .key("elapsedRealtimeMillis").value(elapsedMillis)
                        .key("latitude").value(latitude).key("longitude").value(longitude)
                        .key("bearing").value(bearing).key("moving").value(moving)
                        .key("gpsLatitude").value(gpsFix.getLatitude())
                        .key("gpsLongitude").value(gpsFix.getLongitude())
                        .key("gpsAccuracyMeters").value(gpsFix.hasAccuracy() ? Float.valueOf(gpsFix.getAccuracy()) : null)
                        .key("gpsMock").value(gpsFix.isMock())
                        .key("estimatingPosition").value(estimatingPosition)
                        .key("routeDistanceRemainingMeters")
                        .value(routeDistanceRemaining < 0 ? null : Integer.valueOf(routeDistanceRemaining))
                        .key("routeE6");
                if (route == null) {
                    json.value(null);
                } else {
                    json.array();
                    for (int coordinate : route) {
                        json.value(coordinate);
                    }
                    json.endArray();
                }
                json.key("markersE6");
                if (markers == null) {
                    json.value(null);
                } else {
                    markers.writeRenderInputs(json);
                }
                json.key("camerasOnRouteE6").array();
                for (Moto2Route.Camera camera : cameras) {
                    writeCamera(json, camera);
                }
                json.endArray().key("cameraAlertE6");
                if (alert == null) {
                    json.value(null);
                } else {
                    writeCamera(json, alert);
                }
                json.key("branchesE6").array();
                for (int[] branch : branches) {
                    json.array();
                    for (int coordinate : branch) {
                        json.value(coordinate);
                    }
                    json.endArray();
                }
                for (boolean safety : new boolean[]{false, true}) {
                    json.endArray().key(safety ? "personalSafetyOnRouteE6" : "policeOnRouteE6").array();
                    for (Moto2Route.RouteReport report : reports) {
                        if (report.personalSafety() != safety) continue;
                        json.object().key("id").value(report.id())
                                .key("latitude").value(report.latitude())
                                .key("longitude").value(report.longitude()).endObject();
                    }
                }
                json.endArray().key("packetsHex").array();
                for (byte[] packet : packets) {
                    StringBuilder hex = new StringBuilder(packet.length * 2);
                    for (byte value : packet) {
                        hex.append(HEX.charAt((value & 0xff) >>> 4)).append(HEX.charAt(value & 0x0f));
                    }
                    json.value(hex.toString());
                }
                json.endArray().endObject();
                String frame = json.toString();
                remember(recentFrames, frame);
                save(directory(app, "moto2-render"), frame);
            } catch (IOException | JSONException | RuntimeException error) {
                Log.w(TAG, "Could not save minimap frame", error);
            }
        });
    }

    private static File directory(Context context, String name) throws IOException {
        File storage = context.getExternalFilesDir(null);
        if (storage == null) {
            throw new IOException("App external storage unavailable");
        }
        File directory = new File(storage, name);
        if (!directory.isDirectory() && !directory.mkdir()) {
            throw new IOException("Could not create " + name + " directory");
        }
        return directory;
    }

    private static void writeCamera(JSONStringer json, Moto2Route.Camera camera) throws JSONException {
        json.object().key("latitude").value(camera.latitude()).key("longitude").value(camera.longitude())
                .endObject();
    }

    static void remember(ArrayDeque<String> frames, String frame) {
        if (frames.size() == CAPTURE_LIMIT) frames.removeFirst();
        frames.addLast(frame);
    }

    static void save(File directory, String json) throws IOException {
        File[] history = directory.listFiles((dir, name) -> name.matches("[0-9]{19}\\.json"));
        if (history == null) {
            throw new IOException("Could not list render log directory");
        }
        Arrays.sort(history, Comparator.comparing(File::getName));
        long sequence = history.length == 0 ? 1
                : Long.parseLong(history[history.length - 1].getName().substring(0, 19)) + 1;
        File file = new File(directory, String.format(java.util.Locale.ROOT, "%019d.json", sequence));
        write(file, json);
        for (int i = 0; i <= history.length - LIMIT; i++) {
            if (!history[i].delete()) {
                Log.w(TAG, "Could not remove " + history[i].getName());
            }
        }
    }

    private static void write(File file, String json) throws IOException {
        AtomicFile target = new AtomicFile(file);
        FileOutputStream stream = target.startWrite();
        try {
            stream.write(json.getBytes(StandardCharsets.UTF_8));
            target.finishWrite(stream);
        } catch (IOException | RuntimeException error) {
            target.failWrite(stream);
            throw error;
        }
        if (!file.isFile()) {
            throw new IOException("Could not commit render log");
        }
    }
}
