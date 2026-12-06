import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.view.View;
import android.view.accessibility.AccessibilityNodeInfo;

/** Map shortcut drawn in the coordinate system of the supplied Moto II SVG. */
final class Moto2Button extends View {
    private static final int CONNECTED = Color.rgb(255, 207, 0);
    private static final int LIGHT_IDLE = Color.rgb(96, 96, 96);
    private final GradientDrawable circle = new GradientDrawable();
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final Path ICON = createIcon();
    private boolean darkTheme = true;
    private boolean connected;
    private boolean busy;
    private ValueAnimator pulse;

    Moto2Button(Context context) {
        super(context);
        circle.setShape(GradientDrawable.OVAL);
        setBackground(circle);
        setFocusable(true);
        setElevation(3 * getResources().getDisplayMetrics().density);
        setConnectionState(false, false);
    }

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

    static Drawable connectedDarkIcon() {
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

    void setConnectionState(boolean connected, boolean busy) {
        this.connected = connected;
        this.busy = busy;
        setContentDescription(connected ? "Desconectar Moto II"
                : busy ? "Moto II em pareamento ou conexão" : "Moto II");
        updateColors();
    }

    void setDarkTheme(boolean darkTheme) {
        if (this.darkTheme != darkTheme) {
            this.darkTheme = darkTheme;
            stopPulse();
            updateColors();
        }
    }

    private void updateColors() {
        int idleColor = darkTheme ? Color.WHITE : LIGHT_IDLE;
        int activeColor = darkTheme ? CONNECTED : Color.BLACK;
        circle.setColor(darkTheme ? Color.BLACK : connected ? CONNECTED : Color.WHITE);
        if (busy && !connected) {
            if (pulse == null) {
                paint.setColor(idleColor);
                invalidate();
            }
            if (pulse == null && ValueAnimator.areAnimatorsEnabled()) {
                pulse = ValueAnimator.ofArgb(idleColor, activeColor);
                pulse.setDuration(650);
                pulse.setRepeatMode(ValueAnimator.REVERSE);
                pulse.setRepeatCount(ValueAnimator.INFINITE);
                pulse.addUpdateListener(frame -> {
                    paint.setColor((int) frame.getAnimatedValue());
                    invalidate();
                });
                pulse.start();
            }
        } else {
            stopPulse();
            paint.setColor(connected ? activeColor : idleColor);
            invalidate();
        }
    }

    private void stopPulse() {
        if (pulse != null) {
            pulse.cancel();
            pulse = null;
        }
    }

    @Override public void onInitializeAccessibilityNodeInfo(AccessibilityNodeInfo info) {
        super.onInitializeAccessibilityNodeInfo(info);
        info.setClassName("android.widget.Button");
    }

    @Override protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        Moto2Waze.mapButtonAttached(this);
    }

    @Override protected void onDetachedFromWindow() {
        Moto2Waze.mapButtonDetached(this);
        super.onDetachedFromWindow();
    }

    @Override protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        drawIcon(canvas, paint, getWidth());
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
}
