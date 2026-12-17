import java.util.Comparator;
import java.util.List;
import java.util.function.IntSupplier;

/** Retry policy for one Moto II connection. Android owns the timers and the paired-device list. */
final class Moto2Reconnect {
    private static final long INITIAL_MS = 5_000;
    private static final long MAX_MS = 60_000;
    private long delayMs = INITIAL_MS;
    private boolean paused;

    void pause() { paused = true; }
    void resume() { paused = false; }
    boolean paused() { return paused; }
    void resetDelay() { delayMs = INITIAL_MS; }
    void failed() { delayMs = Math.min(MAX_MS, delayMs * 2); }
    long delay(boolean service) { return service ? delayMs : INITIAL_MS; }

    boolean canStart(boolean activity, boolean service, boolean connecting, boolean pairing, boolean ready) {
        return (activity || service) && !paused && !connecting && !pairing && !ready;
    }

    static int attempts(boolean automatic) { return automatic ? 1 : 3; }
    static long manualRetryDelay(boolean autoEnabled) { return autoEnabled ? INITIAL_MS : 1_000; }

    static boolean waitForDevice(boolean automatic, boolean service, boolean lastDevice, IntSupplier pairedCount) {
        return automatic && service && (lastDevice || pairedCount.getAsInt() == 1);
    }

    static <T> T next(List<T> paired, T selected, T last, boolean service, Comparator<T> order) {
        if (paired.isEmpty()) return null;
        if (service && last != null && paired.contains(last)) return last;
        paired.sort(order);
        return paired.get((paired.indexOf(selected) + 1) % paired.size());
    }
}
