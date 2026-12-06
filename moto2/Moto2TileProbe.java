import android.content.Context;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteException;
import android.util.Log;
import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.Arrays;

/** Reads tiles already cached by the Waze map engine. */
final class Moto2TileProbe {
    private static final String TAG = "Moto2TileProbe";
    private static final byte[] SQLITE = "SQLite format 3\0".getBytes(StandardCharsets.US_ASCII);
    private static volatile File tileDatabase;

    static void start(Context context, long tileId) {
        Context app = context.getApplicationContext();
        new Thread(() -> export(app, tileId), TAG).start();
    }

    private static void export(Context context, long tileId) {
        try {
            byte[] tile = readCachedTile(context, tileId);
            if (tile == null) {
                Log.i(TAG, "Tile " + tileId + " was not found in the SQLite cache");
                return;
            }
            File directory = context.getExternalFilesDir(null);
            if (directory == null) {
                Log.w(TAG, "External files directory unavailable");
                return;
            }
            File output = new File(directory, "moto2-tile-" + tileId + ".bin");
            Files.write(output.toPath(), tile);
            Log.i(TAG, "Exported " + output.getName() + " bytes=" + tile.length);
        } catch (IOException error) {
            Log.w(TAG, "Could not export tile " + tileId, error);
        }
    }

    static byte[] readCachedTile(Context context, long tileId) {
        File database = tileDatabase;
        if (database != null && database.isFile()) {
            return readTile(database, tileId);
        }
        return findTile(context.getDataDir(), tileId, 5);
    }

    private static byte[] findTile(File directory, long tileId, int depth) {
        File[] files = directory.listFiles();
        if (files == null) {
            return null;
        }
        for (File file : files) {
            byte[] tile = null;
            if (file.isDirectory() && depth > 0 && !Files.isSymbolicLink(file.toPath())) {
                tile = findTile(file, tileId, depth - 1);
            } else if (file.isFile() && !Files.isSymbolicLink(file.toPath()) && isSqlite(file)) {
                tile = readTile(file, tileId);
            }
            if (tile != null) {
                return tile;
            }
        }
        return null;
    }

    private static boolean isSqlite(File file) {
        try (var input = Files.newInputStream(file.toPath())) {
            return Arrays.equals(SQLITE, input.readNBytes(SQLITE.length));
        } catch (IOException error) {
            return false;
        }
    }

    private static byte[] readTile(File file, long tileId) {
        try (var database = SQLiteDatabase.openDatabase(file.getPath(), null,
                SQLiteDatabase.OPEN_READONLY | SQLiteDatabase.NO_LOCALIZED_COLLATORS);
                var schema = database.rawQuery(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='tiles_table'", null)) {
            if (schema.moveToFirst()) {
                try (var row = database.rawQuery("SELECT data FROM tiles_table WHERE id=?",
                        new String[]{Long.toString(tileId)})) {
                    if (row.moveToFirst()) {
                        tileDatabase = file;
                        return row.getBlob(0);
                    }
                }
            }
        } catch (SQLiteException error) {
            Log.d(TAG, "Skipped an unavailable SQLite database");
        }
        return null;
    }
}
