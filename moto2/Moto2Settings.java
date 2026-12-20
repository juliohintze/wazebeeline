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
    static final String SHOW_CLOCK = "show_clock";
    static final String SHOW_STREET = "show_street";
    static final String SHOW_PRESSURE = "show_pressure";
    static final String AUTO_CONNECT = "auto_connect";
    static final String SHOW_SPEED_LIMIT = "show_speed_limit";

    private static final int CONNECTED = Color.rgb(255, 207, 0);
    private static final Path ICON = createIcon();
    private static final Path TPMS_ICON = createTpmsIcon();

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

    private static Path createTpmsIcon() {
        Path wheel = new Path();
        wheel.moveTo(256.004f, 0f);
        wheel.cubicTo(114.613f, 0f, 0.001f, 114.613f, 0.001f, 256.004f);
        wheel.cubicTo(0.001f, 397.387f, 114.613f, 512f, 256.004f, 512f);
        wheel.rCubicTo(141.383f, 0f, 255.996f, -114.613f, 255.996f, -255.996f);
        wheel.cubicTo(511.999f, 114.613f, 397.387f, 0f, 256.004f, 0f);
        wheel.close();
        wheel.moveTo(256.004f, 419.18f);
        wheel.rCubicTo(-90.128f, 0f, -163.185f, -73.048f, -163.185f, -163.176f);
        wheel.cubicTo(92.819f, 165.876f, 165.876f, 92.82f, 256.004f, 92.82f);
        wheel.rCubicTo(90.12f, 0f, 163.176f, 73.057f, 163.176f, 163.185f);
        wheel.cubicTo(419.18f, 346.133f, 346.124f, 419.18f, 256.004f, 419.18f);
        wheel.close();

        wheel.moveTo(256.004f, 271.78f);
        wheel.rCubicTo(8.718f, 0f, 15.776f, -7.058f, 15.776f, -15.776f);
        wheel.rCubicTo(0f, -8.718f, -7.058f, -15.784f, -15.776f, -15.784f);
        wheel.rCubicTo(-8.725f, 0f, -15.784f, 7.066f, -15.784f, 15.784f);
        wheel.cubicTo(240.219f, 264.722f, 247.279f, 271.78f, 256.004f, 271.78f);
        wheel.close();

        wheel.moveTo(150.727f, 196.65f);
        wheel.rCubicTo(1.108f, 2.954f, 3.495f, 5.239f, 6.5f, 6.212f);
        wheel.rLineTo(56.239f, 18.289f);
        wheel.rCubicTo(5.239f, 1.684f, 10.977f, 0.787f, 15.429f, -2.446f);
        wheel.rCubicTo(4.444f, -3.25f, 7.092f, -8.421f, 7.092f, -13.923f);
        wheel.rLineTo(0f, -59.1f);
        wheel.rCubicTo(0f, -3.148f, -1.446f, -6.136f, -3.927f, -8.082f);
        wheel.rCubicTo(-2.471f, -1.972f, -5.704f, -2.683f, -8.768f, -1.972f);
        wheel.rCubicTo(0f, 0f, 0.838f, -0.634f, -4.85f, 1.152f);
        wheel.rCubicTo(-26.541f, 8.37f, -49.283f, 25.34f, -64.898f, 47.666f);
        wheel.rCubicTo(-3.216f, 4.587f, -1.98f, 3.275f, -1.98f, 3.275f);
        wheel.cubicTo(149.948f, 190.404f, 149.644f, 193.688f, 150.727f, 196.65f);
        wheel.close();

        wheel.moveTo(212.147f, 270.265f);
        wheel.rCubicTo(-1.701f, -5.248f, -5.807f, -9.361f, -11.045f, -11.045f);
        wheel.rLineTo(-56.215f, -18.264f);
        wheel.rCubicTo(-2.996f, -0.973f, -6.271f, -0.516f, -8.895f, 1.218f);
        wheel.rCubicTo(-2.624f, 1.752f, -4.308f, 4.604f, -4.579f, 7.752f);
        wheel.rCubicTo(0f, 0f, -0.338f, -0.998f, -0.398f, 4.96f);
        wheel.rCubicTo(-0.254f, 27.828f, 8.87f, 54.683f, 25.273f, 76.451f);
        wheel.rCubicTo(3.368f, 4.469f, 2.488f, 2.886f, 2.488f, 2.886f);
        wheel.rCubicTo(2.073f, 2.378f, 5.103f, 3.682f, 8.235f, 3.554f);
        wheel.rCubicTo(3.156f, -0.127f, 6.076f, -1.684f, 7.921f, -4.24f);
        wheel.rLineTo(34.768f, -47.861f);
        wheel.cubicTo(212.933f, 281.234f, 213.839f, 275.487f, 212.147f, 270.265f);
        wheel.close();

        wheel.moveTo(269.927f, 309.206f);
        wheel.rCubicTo(-3.25f, -4.443f, -8.422f, -7.084f, -13.923f, -7.084f);
        wheel.rCubicTo(-5.509f, 0f, -10.681f, 2.641f, -13.906f, 7.084f);
        wheel.rLineTo(-34.75f, 47.81f);
        wheel.rCubicTo(-1.845f, 2.547f, -2.438f, 5.814f, -1.575f, 8.861f);
        wheel.rCubicTo(0.838f, 3.038f, 3.03f, 5.51f, 5.95f, 6.738f);
        wheel.rCubicTo(0f, 0f, -1.066f, 0.025f, 4.596f, 1.921f);
        wheel.rCubicTo(26.389f, 8.844f, 54.75f, 8.454f, 80.505f, -0.424f);
        wheel.rCubicTo(5.289f, -1.819f, 3.52f, -1.473f, 3.52f, -1.473f);
        wheel.rCubicTo(2.912f, -1.218f, 5.095f, -3.706f, 5.933f, -6.736f);
        wheel.rCubicTo(0.846f, -3.047f, 0.245f, -6.297f, -1.6f, -8.845f);
        wheel.lineTo(269.927f, 309.206f);
        wheel.close();

        wheel.moveTo(367.155f, 240.939f);
        wheel.rLineTo(-56.248f, 18.281f);
        wheel.rCubicTo(-5.23f, 1.684f, -9.352f, 5.797f, -11.037f, 11.045f);
        wheel.rCubicTo(-1.709f, 5.222f, -0.804f, 10.968f, 2.446f, 15.403f);
        wheel.rLineTo(34.726f, 47.819f);
        wheel.rCubicTo(1.862f, 2.564f, 4.782f, 4.096f, 7.938f, 4.249f);
        wheel.rCubicTo(3.149f, 0.135f, 6.178f, -1.194f, 8.235f, -3.58f);
        wheel.rCubicTo(0f, 0f, -0.304f, 1.007f, 3.241f, -3.775f);
        wheel.rCubicTo(16.564f, -22.368f, 24.984f, -49.478f, 24.502f, -76.705f);
        wheel.rCubicTo(-0.094f, -5.586f, -0.33f, -3.792f, -0.33f, -3.792f);
        wheel.rCubicTo(-0.271f, -3.148f, -1.946f, -6f, -4.578f, -7.735f);
        wheel.cubicTo(373.426f, 240.423f, 370.16f, 239.957f, 367.155f, 240.939f);
        wheel.close();

        wheel.moveTo(283.112f, 218.706f);
        wheel.rCubicTo(4.461f, 3.225f, 10.182f, 4.13f, 15.421f, 2.446f);
        wheel.rLineTo(56.198f, -18.289f);
        wheel.rCubicTo(3.005f, -0.966f, 5.392f, -3.259f, 6.5f, -6.212f);
        wheel.rCubicTo(1.101f, -2.962f, 0.779f, -6.255f, -0.863f, -8.954f);
        wheel.rCubicTo(0f, 0f, 0.872f, 0.592f, -2.59f, -4.249f);
        wheel.rCubicTo(-16.148f, -22.674f, -39.321f, -39.042f, -65.372f, -47.006f);
        wheel.rCubicTo(-5.358f, -1.625f, -3.724f, -0.863f, -3.724f, -0.863f);
        wheel.rCubicTo(-3.072f, -0.711f, -6.296f, 0.016f, -8.751f, 1.98f);
        wheel.rCubicTo(-2.48f, 1.938f, -3.919f, 4.926f, -3.919f, 8.066f);
        wheel.rLineTo(0f, 59.152f);
        wheel.cubicTo(276.012f, 210.284f, 278.661f, 215.456f, 283.112f, 218.706f);
        wheel.close();
        return wheel;
    }

    public static Drawable icon() {
        return settingsIcon(ICON, 123.82f, 0.08f, Color.BLACK, CONNECTED);
    }

    public static Drawable tpmsIcon() {
        return settingsIcon(TPMS_ICON, 512, 0.16f, 0xFFFF3839, Color.WHITE);
    }

    private static Drawable settingsIcon(Path path, float viewport, float insetRatio,
                                         int background, int foreground) {
        return new Drawable() {
            private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);

            @Override public void draw(Canvas canvas) {
                canvas.save();
                canvas.translate(getBounds().left, getBounds().top);
                float size = Math.min(getBounds().width(), getBounds().height());
                paint.setColor(background);
                canvas.drawCircle(size / 2, size / 2, size / 2, paint);
                paint.setColor(foreground);
                float inset = size * insetRatio;
                float scale = (size - 2 * inset) / viewport;
                canvas.translate(inset, inset);
                canvas.scale(scale, scale);
                canvas.drawPath(path, paint);
                canvas.restore();
            }

            @Override public void setAlpha(int alpha) {}
            @Override public void setColorFilter(ColorFilter filter) {}
            @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
        };
    }

    public static boolean read(Context context, String key) {
        return preferences(context).getBoolean(key, SHOW_CLOCK.equals(key)
                || SHOW_STREET.equals(key) || SHOW_PRESSURE.equals(key));
    }

    public static void write(Context context, String key, boolean enabled) {
        SharedPreferences settings = preferences(context);
        boolean hideSpeedLimit = SHOW_SPEED_LIMIT.equals(key) && !enabled
                && settings.getBoolean(key, false);
        settings.edit().putBoolean(key, enabled).apply();
        if (AUTO_CONNECT.equals(key)) {
            Moto2Waze.autoConnectChanged();
        }
        if (SHOW_PRESSURE.equals(key)) Moto2Waze.refreshTpmsMonitoring();
        if (hideSpeedLimit) {
            Moto2Waze.clearSpeedLimit();
        }
    }

    private static SharedPreferences preferences(Context context) {
        return context.getSharedPreferences("moto2_settings", Context.MODE_PRIVATE);
    }
}
