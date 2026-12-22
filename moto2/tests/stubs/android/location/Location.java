package android.location;

/** GPS observations only. The production compile always uses android.jar. */
public final class Location {
    private final long millis;
    private final double latitude;
    private final float speed;
    private final float accuracy;

    public Location(Location other) {
        this(other.millis, other.latitude, other.speed, other.accuracy);
    }

    public Location(long millis, double latitude, float speed, float accuracy) {
        this.millis = millis;
        this.latitude = latitude;
        this.speed = speed;
        this.accuracy = accuracy;
    }

    public long getElapsedRealtimeNanos() { return millis * 1_000_000; }
    public double getLatitude() { return latitude; }
    public double getLongitude() { return 0; }
    public boolean hasSpeed() { return !Float.isNaN(speed); }
    public float getSpeed() { return speed; }
    public boolean hasAccuracy() { return !Float.isNaN(accuracy); }
    public float getAccuracy() { return accuracy; }
    public boolean isMock() { return false; }
    public boolean hasBearing() { return true; }
    public float getBearing() { return 0; }
    public float distanceTo(Location other) {
        return (float) (111195 * Math.abs(latitude - other.latitude));
    }
    public static void distanceBetween(double a, double b, double c, double d, float[] result) {
        result[0] = (float) (111195 * Math.hypot(a - c, b - d));
    }
}
