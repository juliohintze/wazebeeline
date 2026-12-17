package android.os;

public class Handler {
    public Handler(Looper l) {}
    public static long delay;
    public boolean post(Runnable task) { task.run(); return true; }
    public boolean postDelayed(Runnable task, long ms) { delay = ms; return true; }
    public void removeCallbacks(Runnable task) {}
}
