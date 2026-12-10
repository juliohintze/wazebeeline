import android.location.Location;

/** Filters only the position used to draw the Moto II minimap. */
final class Moto2MinimapPosition {
    private static final float MIN_SPEED = 10f / 3.6f;
    private static final long ARM_MILLIS = 3_000;
    private static final long MAX_FIX_GAP_MILLIS = 2_000;
    private static final long MAX_PREDICTION_MILLIS = 5_000;
    private static final float GOOD_ACCURACY_METERS = 20;
    private static final long RECOVERY_MILLIS = 600;

    record Position(double latitude, double longitude, float bearing, boolean moving) {}

    private Location accepted;
    private Location candidate;
    private float bearing;
    private long movingSince = -1;
    private long recoverySince;
    private int[] predictionRoute;
    private Moto2Route.Prediction prediction;
    private Position held;
    private double latitudeCorrection;
    private double longitudeCorrection;
    private long correctionSince;

    void update(Location fix, long now, int[] route) {
        Location previous = candidate == null ? accepted : candidate;
        if (fix.isMock() || accepted == null || accepted.isMock()
                || (accurate(fix) && time(fix) - time(previous) >= MAX_FIX_GAP_MILLIS)) {
            movingSince = !fix.isMock() && movingReliably(fix) ? time(fix) : -1;
            latitudeCorrection = longitudeCorrection = 0;
            accept(fix);
            return;
        }

        long elapsed = time(fix) - time(accepted);
        boolean armed = movingSince >= 0 && time(accepted) - movingSince >= ARM_MILLIS;
        if (candidate == null && (!armed || (accurate(fix) && plausible(accepted, fix, elapsed)))) {
            if (!movingReliably(fix)) {
                movingSince = -1;
            } else if (movingSince < 0 || elapsed > MAX_FIX_GAP_MILLIS
                    || !plausible(accepted, fix, elapsed)) {
                movingSince = time(fix);
            }
            accept(fix);
            return;
        }

        if (candidate == null) {
            predictionRoute = route;
            prediction = accepted.hasBearing()
                    ? Moto2Route.prediction(route, accepted.getLatitude(), accepted.getLongitude(), bearing)
                    : null;
            recoverySince = time(fix);
        } else if (!accurate(candidate) || !plausible(candidate, fix, time(fix) - time(candidate))) {
            recoverySince = time(fix);
        }
        candidate = fix;

        Position displayed = position(now, route);
        float[] distance = new float[1];
        Location.distanceBetween(displayed.latitude(), displayed.longitude(),
                fix.getLatitude(), fix.getLongitude(), distance);
        if (accurate(fix) && (distance[0] <= 8 || time(fix) - recoverySince >= RECOVERY_MILLIS)) {
            latitudeCorrection = distance[0] <= 15 ? displayed.latitude() - fix.getLatitude() : 0;
            longitudeCorrection = distance[0] <= 15
                    ? Math.IEEEremainder(displayed.longitude() - fix.getLongitude(), 360) : 0;
            correctionSince = now;
            movingSince = movingReliably(fix) ? time(fix) : -1;
            accept(fix);
        }
    }

    Position position(long now, int[] route) {
        if (accepted == null) {
            return null;
        }
        Location latest = candidate == null ? accepted : candidate;
        if (now - time(latest) >= MAX_FIX_GAP_MILLIS) {
            return new Position(accepted.getLatitude(), accepted.getLongitude(), bearing, false);
        }
        if (candidate != null) {
            if (predictionRoute != route) {
                prediction = null;
            }
            long elapsed = Math.max(0, now - time(accepted));
            if (prediction != null) {
                held = prediction.advance(accepted.getSpeed() * Math.min(elapsed, MAX_PREDICTION_MILLIS) / 1_000,
                        elapsed < MAX_PREDICTION_MILLIS);
            }
            if (held != null) {
                return prediction != null ? held
                        : new Position(held.latitude(), held.longitude(), held.bearing(), false);
            }
            return new Position(accepted.getLatitude(), accepted.getLongitude(), bearing, false);
        }
        double correction = Math.max(0, 1 - (now - correctionSince) / 600.0);
        return new Position(accepted.getLatitude() + latitudeCorrection * correction,
                Math.IEEEremainder(accepted.getLongitude() + longitudeCorrection * correction, 360),
                bearing, accepted.hasSpeed() && accepted.getSpeed() > 0);
    }

    boolean isEstimating() {
        return candidate != null;
    }

    private void accept(Location fix) {
        if (fix.hasBearing() && Float.isFinite(fix.getBearing())) {
            bearing = fix.getBearing();
        }
        accepted = fix;
        candidate = null;
        held = null;
        prediction = null;
        predictionRoute = null;
    }

    private static boolean accurate(Location fix) {
        return fix.hasAccuracy() && fix.getAccuracy() <= GOOD_ACCURACY_METERS;
    }

    private static boolean movingReliably(Location fix) {
        return accurate(fix) && fix.hasSpeed() && fix.getSpeed() >= MIN_SPEED;
    }

    private static long time(Location fix) {
        return fix.getElapsedRealtimeNanos() / 1_000_000;
    }

    private static boolean plausible(Location from, Location to, long elapsed) {
        if (elapsed <= 0 || elapsed > MAX_FIX_GAP_MILLIS) {
            return false;
        }
        float speed = from.hasSpeed() ? from.getSpeed() : 0;
        double seconds = elapsed / 1_000.0;
        float tolerance = to.hasAccuracy() ? Math.min(12, Math.max(6, to.getAccuracy())) : 6;
        return from.distanceTo(to) <= tolerance + (speed + 3 * seconds) * seconds;
    }
}
