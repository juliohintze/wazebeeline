import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.drawable.Drawable;

/** Beeline preferences exposed through Waze's native settings models. */
public final class Moto2Settings {
    static final String AUTO_CONNECT = "auto_connect";
    static final String SHOW_SPEED_LIMIT = "show_speed_limit";

    private static final int CONNECTED = Color.rgb(255, 207, 0);
    private static final Path ICON = createIcon();

    private static Path createIcon() {
        Path icon = new Path();
        icon.setFillType(Path.FillType.EVEN_ODD);
        icon.moveTo(45.18f, 40.52f);
        icon.lineTo(58.18f, 33);
        icon.lineTo(58.18f, 52.3f);
        icon.lineTo(78.64f, 64);
        icon.lineTo(78.64f, 83.18f);
        icon.lineTo(61.82f, 92.88f);
        icon.lineTo(45.18f, 83.27f);
        icon.close();
        icon.moveTo(39.81f, 88.44f);
        icon.lineTo(60, 100.12f);
        icon.quadTo(61.79f, 101.08f, 63.58f, 100.12f);
        icon.lineTo(84, 88.35f);
        icon.quadTo(85.79f, 87.31f, 85.79f, 85.24f);
        icon.lineTo(85.79f, 61.89f);
        icon.quadTo(85.79f, 59.82f, 84, 58.78f);
        icon.lineTo(65.39f, 48.14f);
        icon.lineTo(65.39f, 26.8f);
        icon.quadTo(65.39f, 22.65f, 60, 23.69f);
        icon.lineTo(39.81f, 35.35f);
        icon.quadTo(38, 36.39f, 38, 38.45f);
        icon.lineTo(38, 85.34f);
        icon.quadTo(38, 87.4f, 39.81f, 88.44f);
        icon.close();
        return icon;
    }

    public static Drawable icon() {
        return new Drawable() {
            private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);

            @Override public void draw(Canvas canvas) {
                canvas.save();
                canvas.translate(getBounds().left, getBounds().top);
                float size = Math.min(getBounds().width(), getBounds().height());
                paint.setColor(Color.BLACK);
                canvas.drawCircle(size / 2, size / 2, size / 2, paint);
                paint.setColor(CONNECTED);
                drawIcon(canvas, paint, size);
                canvas.restore();
            }

            @Override public void setAlpha(int alpha) {}
            @Override public void setColorFilter(ColorFilter filter) {}
            @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
        };
    }

    private static void drawIcon(Canvas canvas, Paint paint, float size) {
        float inset = size * 0.08f;
        float scale = (size - 2 * inset) / 123.82f;
        canvas.save();
        canvas.translate(inset, inset);
        canvas.scale(scale, scale);
        canvas.drawPath(ICON, paint);
        canvas.restore();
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
