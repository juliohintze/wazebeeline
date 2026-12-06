import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.drawable.Drawable;

/** Beeline preferences exposed through Waze's native settings models. */
public final class Moto2Settings {
    static final String AUTO_CONNECT = "auto_connect";
    static final String SHOW_SPEED_LIMIT = "show_speed_limit";

    public static Drawable icon() {
        return Moto2Button.connectedDarkIcon();
    }

    public static boolean read(Context context, String key) {
        return preferences(context).getBoolean(key, false);
    }

    public static void write(Context context, String key, boolean enabled) {
        SharedPreferences settings = preferences(context);
        boolean hideSpeedLimit = SHOW_SPEED_LIMIT.equals(key) && !enabled
                && settings.getBoolean(key, false);
        settings.edit().putBoolean(key, enabled).apply();
        if (AUTO_CONNECT.equals(key)) {
            Moto2Waze.autoConnectChanged();
        }
        if (hideSpeedLimit) {
            Moto2Waze.clearSpeedLimit();
        }
    }

    private static SharedPreferences preferences(Context context) {
        return context.getSharedPreferences("moto2_settings", Context.MODE_PRIVATE);
    }
}
