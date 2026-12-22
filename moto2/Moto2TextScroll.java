import android.os.Handler;
import android.os.SystemClock;
import java.util.function.Consumer;

/** One scrolling line shared by navigation and the stop menu. */
final class Moto2TextScroll implements Runnable {
    private static final long HOLD_MS = 2_000;
    private static final long STEP_MS = 500;
    private final Handler handler;
    private final Consumer<String> send;
    private String label;
    private long started;

    Moto2TextScroll(Handler handler, Consumer<String> send) {
        this.handler = handler;
        this.send = send;
    }

    static long cycleMillis(String text) {
        int extra = text.length() - Moto2Strings.DISPLAY_LIMIT;
        return extra <= 0 ? 0 : 2 * HOLD_MS + (extra - 1L) * STEP_MS;
    }

    void stop() {
        handler.removeCallbacks(this);
        label = null;
    }

    void show(String text) {
        if (text.equals(label)) return;
        stop();
        label = text;
        started = SystemClock.elapsedRealtime();
        run();
    }

    @Override public void run() {
        if (label == null) return;
        long cycle = cycleMillis(label);
        if (cycle == 0) {
            send.accept(label);
            return;
        }
        long phase = (SystemClock.elapsedRealtime() - started) % cycle;
        int offset;
        long next;
        if (phase < HOLD_MS) {
            offset = 0;
            next = HOLD_MS;
        } else if (phase >= cycle - HOLD_MS) {
            offset = label.length() - Moto2Strings.DISPLAY_LIMIT;
            next = cycle;
        } else {
            offset = 1 + (int) ((phase - HOLD_MS) / STEP_MS);
            next = HOLD_MS + offset * STEP_MS;
        }
        handler.postDelayed(this, next - phase);
        send.accept(label.substring(offset, offset + Moto2Strings.DISPLAY_LIMIT));
    }
}
