import android.Manifest;
import android.app.Activity;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.util.Log;

/** ADB-only queries of the Waze map data loaded by the app. */
public final class Moto2RoadProbe {
    private static final String ACTION = "com.waze.moto2.PROBE_ROAD";
    private static final String TAG = "Moto2RoadProbe";
    private static Activity owner;
    private static final BroadcastReceiver receiver = new BroadcastReceiver() {
        @Override public void onReceive(Context context, Intent intent) {
            long tileId = intent.getLongExtra("tileId", -1);
            if (tileId >= 0) {
                Moto2TileProbe.start(context, tileId);
                setResult(Activity.RESULT_OK, "tile export queued", null);
                return;
            }
            int latitude = intent.getIntExtra("latE6", Integer.MIN_VALUE);
            int longitude = intent.getIntExtra("lonE6", Integer.MIN_VALUE);
            if (latitude < -90_000_000 || latitude > 90_000_000
                    || longitude < -180_000_000 || longitude > 180_000_000) {
                setResult(Activity.RESULT_CANCELED, "provide latE6 and lonE6", null);
                return;
            }
            try {
                Class<?> bridge = Class.forName("com.waze.map.Moto2RoadProbeBridge");
                bridge.getMethod("query", Activity.class, int.class, int.class)
                        .invoke(null, owner, latitude, longitude);
                setResult(Activity.RESULT_OK, "queued", null);
            } catch (ReflectiveOperationException | LinkageError error) {
                Log.w(TAG, "Could not query the native map", error);
                setResult(Activity.RESULT_CANCELED, "query failed", null);
            }
        }
    };

    static void attach(Activity activity) {
        activity.registerReceiver(receiver, new IntentFilter(ACTION), Manifest.permission.DUMP,
                null, Context.RECEIVER_EXPORTED);
        owner = activity;
    }

    static void detach(Activity activity) {
        activity.unregisterReceiver(receiver);
        owner = null;
    }

    public static void log(String query, int latitude, int longitude, Object result) {
        String prefix = query + " " + latitude + "," + longitude + " ";
        String payload = String.valueOf(result).replace('\n', ' ');
        for (int offset = 0; offset < payload.length(); offset += 2500) {
            Log.i(TAG, prefix + offset + " " + payload.substring(offset,
                    Math.min(offset + 2500, payload.length())));
        }
    }
}
