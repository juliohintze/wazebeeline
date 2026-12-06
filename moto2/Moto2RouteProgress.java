import android.location.Location;

/** Estimates forward movement from the last official distance and a reliable GPS fix. */
final class Moto2RouteProgress {
    private static final long MAX_FIX_GAP_MILLIS = 2_500;
    private static final long MAX_ESTIMATE_MILLIS = 8_000;

    private long anchorTime = -1;
    private long previousTime;
    private double previousOffset;
    private float previousSpeed;
    private double advance;

    void reset() {
        anchorTime = -1;
        advance = 0;
    }

    void anchor(int[] route, Location fix, long now) {
        reset();
        if (fix == null || now - time(fix) > MAX_FIX_GAP_MILLIS) {
            return;
        }
        double offset = offset(route, fix);
        if (Double.isFinite(offset)) {
            anchorTime = previousTime = time(fix);
            previousOffset = offset;
            previousSpeed = fix.getSpeed();
        }
    }

    void update(int[] route, Location fix) {
        if (anchorTime < 0) {
            return;
        }
        long now = time(fix);
        long interval = now - previousTime;
        double offset = offset(route, fix);
        double delta = offset - previousOffset;
        if (interval > MAX_FIX_GAP_MILLIS || now - anchorTime > MAX_ESTIMATE_MILLIS
                || !Double.isFinite(delta) || delta < -5
                || delta > Math.max(previousSpeed, fix.getSpeed()) * interval / 1_000 + 5) {
            // Hold the last reliable value until the next official distance.
            anchorTime = -1;
            return;
        }
        if (Math.max(previousSpeed, fix.getSpeed()) >= 1) {
            advance = Math.max(0, advance + delta);
        }
        previousTime = now;
        previousOffset = offset;
        previousSpeed = fix.getSpeed();
    }

    int remaining(int officialMeters) {
        return officialMeters < 0 ? officialMeters : officialMeters - (int) Math.min(officialMeters, Math.round(advance));
    }

    private static double offset(int[] route, Location fix) {
        if (!fix.hasAccuracy() || !(fix.getAccuracy() <= 20) || !fix.hasSpeed()
                || !Float.isFinite(fix.getSpeed()) || fix.getSpeed() < 0) {
            return Double.NaN;
        }
        return Moto2Route.progressOffset(route, fix.getLatitude(), fix.getLongitude());
    }

    private static long time(Location fix) {
        return fix.getElapsedRealtimeNanos() / 1_000_000;
    }
}
