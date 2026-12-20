import java.util.Locale;
import java.util.function.Consumer;

final class Moto2Coordinates {
    // AddressItem exposes signed microdegrees, including zero on the equator or meridian.
    static boolean copy(int latitude, int longitude, Consumer<String> clipboard) {
        if (latitude < -90_000_000 || latitude > 90_000_000
                || longitude < -180_000_000 || longitude > 180_000_000) return false;
        String text = String.format(Locale.ROOT, "%.6f, %.6f",
                latitude / 1_000_000.0, longitude / 1_000_000.0);
        try {
            clipboard.accept(text);
            return true;
        } catch (RuntimeException unavailable) {
            return false;
        }
    }
}
