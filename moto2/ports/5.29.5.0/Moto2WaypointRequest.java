/** Scope one waypoint request to the synchronous reroute on Waze's native thread. */
public final class Moto2WaypointRequest implements Runnable {
    private static final ThreadLocal<Boolean> pending = new ThreadLocal<>();
    private final Runnable reroute;

    public Moto2WaypointRequest(Runnable reroute) {
        this.reroute = reroute;
    }

    @Override public void run() {
        if (Boolean.TRUE.equals(pending.get())) return;
        pending.set(true);
        try {
            reroute.run();
        } finally {
            pending.remove();
        }
    }

    public static boolean consume() {
        if (!Boolean.TRUE.equals(pending.get())) return false;
        pending.remove();
        return true;
    }
}
