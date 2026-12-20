package android.os;

public class Handler {
    public Handler(Looper l) {}
    public static long delay;
    public boolean post(Runnable task) { task.run(); return true; }
    private final java.util.Map<Runnable,Long> pending = new java.util.IdentityHashMap<>();
    public boolean postDelayed(Runnable task, long ms) { delay = ms; pending.put(task, ms); return true; }
    public boolean hasCallbacks(Runnable task) { return pending.containsKey(task); }
    public void removeCallbacks(Runnable task) { pending.remove(task); }
    public int fireDelay(long ms) {
        var tasks = pending.entrySet().stream().filter(e -> e.getValue() == ms)
                .map(java.util.Map.Entry::getKey).toList();
        for (Runnable task : tasks) if (pending.remove(task) != null) task.run();
        return tasks.size();
    }
}
