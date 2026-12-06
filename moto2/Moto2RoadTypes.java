import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.Executors;
import java.util.zip.InflaterInputStream;

/** Loads the per-line access classification in the Waze 5.28.5.0 tile cache. */
final class Moto2RoadTypes {
    private static final int HEADER_BYTES = 20;
    private static final int MAX_TILE_BYTES = 8 * 1024 * 1024;
    private static final int LINE_GEOMETRY_SECTION = 8;
    private static final int BASE_TYPE_SECTION = 29;
    private static final int EXTENDED_TYPE_SECTION = 43;
    private static final int PRIVATE_ROAD = 15;
    private static final int PARKING_ROAD = 16;
    private static final long RETRY_MS = 30_000;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final java.util.concurrent.Executor worker = Executors.newSingleThreadExecutor();
    private final Map<Long, Tile> tiles = new LinkedHashMap<>(16, 0.75f, true);
    private boolean loading;

    private record Tile(byte[] types, long retryAt) {}

    boolean isPrivateOrParking(Context context, long key, long now) {
        long tileId = key >>> 32;
        int lineId = (int) key;
        Tile tile = tiles.get(tileId);
        if (context != null && !loading && (tile == null || now >= tile.retryAt)) {
            loading = true;
            Context app = context.getApplicationContext();
            worker.execute(() -> load(app, tileId));
        }
        if (tile == null || tile.types == null || lineId < 0 || lineId >= tile.types.length) {
            return false;
        }
        int type = Byte.toUnsignedInt(tile.types[lineId]);
        return type == PRIVATE_ROAD || type == PARKING_ROAD;
    }

    private void load(Context context, long tileId) {
        byte[] types = null;
        try {
            types = decode(Moto2TileProbe.readCachedTile(context, tileId));
        } catch (IOException | RuntimeException error) {
            Log.w("Moto2Branches", "Could not read road types for tile " + tileId, error);
        }
        byte[] result = types;
        main.post(() -> {
            tiles.put(tileId, new Tile(result, result == null
                    ? SystemClock.elapsedRealtime() + RETRY_MS : Long.MAX_VALUE));
            if (tiles.size() > 24) {
                tiles.remove(tiles.keySet().iterator().next());
            }
            loading = false;
        });
    }

    static byte[] decode(byte[] compressed) throws IOException {
        if (compressed == null || compressed.length <= HEADER_BYTES) {
            return null;
        }
        ByteBuffer header = ByteBuffer.wrap(compressed).order(ByteOrder.LITTLE_ENDIAN);
        int size = header.getInt(16);
        // WZDF v1, tile data format 0x30000.
        if (header.getInt(0) != 0x46445a57 || header.getInt(4) != 1
                || header.getInt(8) != 0x30000 || header.getInt(12) != compressed.length - HEADER_BYTES
                || size < 8 || size > MAX_TILE_BYTES) {
            return null;
        }
        byte[] data;
        try (var input = new InflaterInputStream(new ByteArrayInputStream(
                compressed, HEADER_BYTES, compressed.length - HEADER_BYTES))) {
            data = input.readNBytes(size + 1);
        }
        if (data.length != size) {
            return null;
        }
        ByteBuffer tile = ByteBuffer.wrap(data).order(ByteOrder.LITTLE_ENDIAN);
        int sections = tile.getInt(0);
        if (sections <= EXTENDED_TYPE_SECTION + 1 || sections > (data.length - 8) / 4
                || tile.getInt(4) != 2) {
            return null;
        }
        int base = 8 + sections * 4;
        int[] offsets = new int[sections];
        int previous = 0;
        for (int i = 0; i < sections; i++) {
            int offset = tile.getInt(8 + i * 4);
            if (offset < previous || offset > data.length - base) {
                return null;
            }
            offsets[i] = base + offset;
            previous = offset;
        }
        int geometrySize = offsets[LINE_GEOMETRY_SECTION + 1] - offsets[LINE_GEOMETRY_SECTION];
        int lines = geometrySize / 8;
        if (lines == 0 || geometrySize % 8 != 0
                || !fits(offsets, BASE_TYPE_SECTION, lines)
                || !fits(offsets, EXTENDED_TYPE_SECTION, lines)) {
            return null;
        }
        int typeStart = offsets[BASE_TYPE_SECTION];
        int extendedStart = offsets[EXTENDED_TYPE_SECTION];
        byte[] types = Arrays.copyOfRange(data, typeStart, typeStart + lines);
        // The native reader uses the base type when the extended type is zero or invalid.
        for (int i = 0; i < types.length; i++) {
            int extended = Byte.toUnsignedInt(data[extendedStart + i]);
            if (extended > 0 && extended < 21) {
                types[i] = (byte) extended;
            }
        }
        return types;
    }

    private static boolean fits(int[] offsets, int section, int lines) {
        int length = offsets[section + 1] - offsets[section];
        return length >= lines && length - lines <= 3;
    }
}
